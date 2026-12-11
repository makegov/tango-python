"""Local webhook receiver for development and integration testing.

A small stdlib-based HTTP server that accepts Tango-style POSTs, verifies
the `X-Tango-Webhook-Signature` header against a shared secret, optionally
forwards the request to a downstream URL (e.g. your real handler running on
another port), and records each delivery in memory for later inspection.

Typical use from the CLI::

    tango webhooks listen --port 8011 --secret $TANGO_WEBHOOK_SECRET \\
        --forward-to http://localhost:4242/webhooks

Or programmatically inside an integration test::

    from tango.webhooks import WebhookReceiver

    with WebhookReceiver(secret="dev_secret").run() as rx:
        # ... cause a webhook to fire at rx.url ...
        deliveries = rx.deliveries
"""

from __future__ import annotations

import contextlib
import json
import threading
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from tango.webhooks.signing import (
    DEFAULT_TOLERANCE_SECONDS,
    LEGACY_SIGNATURE_HEADER,
    WEBHOOK_SIGNATURE_HEADER,
    SignatureHeaderMissingError,
    WebhookSignatureError,
    _verify_legacy_signature,
    verify_webhook_signature,
)

DEFAULT_PATH = "/tango/webhooks"
DEFAULT_MAX_HISTORY = 256


@dataclass
class Delivery:
    """A recorded webhook delivery."""

    received_at: str
    path: str
    signature_header: str | None
    body_bytes: bytes
    body_json: Any
    verified: bool
    remote_addr: str | None = None
    forward_status: int | None = None
    forward_error: str | None = None
    webhook_signature_header: str | None = None
    signature_error: str | None = None


@dataclass
class WebhookReceiver:
    """A configurable local receiver for Tango webhook deliveries.

    Args:
        secret: Shared secret, or several (old and new) to accept either
            during a rotation. If empty, signatures are not verified and
            every delivery is recorded with ``verified=False`` — useful for
            inspecting payloads without a configured endpoint.
        path: URL path to accept deliveries on. Defaults to ``/tango/webhooks``.
        host: Bind address. Defaults to ``127.0.0.1`` (loopback only).
        port: TCP port. ``0`` lets the OS choose a free port.
        forward_to: Optional URL to mirror each delivery to, preserving body
            bytes and the signature header.
        max_history: Cap on the in-memory ``deliveries`` deque.
        on_delivery: Optional callback invoked for each recorded delivery.
        require_signature: If True (the default when a secret is set),
            unsigned or invalid deliveries get a 401 response.
        tolerance: Seconds a delivery's signed timestamp may differ from now.
        allow_legacy_signature: Also accept a valid deprecated `X-Tango-Signature` when `X-Tango-Webhook-Signature` is absent.
    """

    secret: str | Sequence[str] = ""
    path: str = DEFAULT_PATH
    host: str = "127.0.0.1"
    port: int = 0
    forward_to: str | None = None
    max_history: int = DEFAULT_MAX_HISTORY
    on_delivery: Callable[[Delivery], None] | None = None
    require_signature: bool | None = None
    tolerance: int = DEFAULT_TOLERANCE_SECONDS
    allow_legacy_signature: bool = False

    _server: ThreadingHTTPServer | None = field(default=None, init=False, repr=False)
    _thread: threading.Thread | None = field(default=None, init=False, repr=False)
    _deliveries: deque[Delivery] = field(default_factory=deque, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.tolerance <= 0:
            raise ValueError("tolerance must be a positive number of seconds")
        if not isinstance(self.secret, str) and self.secret and not all(self.secret):
            raise ValueError("every secret must be non-empty")

    @property
    def deliveries(self) -> list[Delivery]:
        """Snapshot of recorded deliveries, oldest first."""
        return list(self._deliveries)

    @property
    def url(self) -> str:
        """Full URL the receiver is bound to (only valid while running)."""
        if self._server is None:
            raise RuntimeError("Receiver is not running")
        host_addr, port = self._server.server_address[:2]
        host = host_addr.decode() if isinstance(host_addr, bytes) else str(host_addr)
        return f"http://{host}:{port}{self.path}"

    def start(self) -> None:
        """Bind the socket and start serving in a background thread."""
        if self._server is not None:
            raise RuntimeError("Receiver already started")
        receiver = self
        deliveries = self._deliveries
        max_history = self.max_history

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                # Suppress stderr access logging; users see deliveries through
                # the on_delivery callback or the deliveries list instead.
                return

            def do_POST(self) -> None:  # noqa: N802 (stdlib API)
                # Always drain the request body before responding, even on
                # error paths. Windows surfaces an undrained body as
                # `WinError 10053` (connection aborted by the host) when
                # the server closes the socket mid-request; Linux/macOS
                # absorb it silently. Reading first keeps the response
                # cycle clean across platforms.
                length = int(self.headers.get("Content-Length", "0") or 0)
                body = self.rfile.read(length) if length > 0 else b""

                if self.path != receiver.path:
                    self._write_json(404, {"ok": False, "error": "not_found"})
                    return
                signature = self.headers.get(LEGACY_SIGNATURE_HEADER)
                webhook_signature = self.headers.get(WEBHOOK_SIGNATURE_HEADER)
                verified, signature_error = receiver._verify(body, webhook_signature, signature)

                require = (
                    receiver.require_signature
                    if receiver.require_signature is not None
                    else bool(receiver.secret)
                )
                if require and not verified:
                    self._record(
                        body,
                        signature,
                        webhook_signature,
                        verified=False,
                        signature_error=signature_error,
                    )
                    self._write_json(401, {"ok": False, "error": "invalid_signature"})
                    return

                forward_status: int | None = None
                forward_error: str | None = None
                if receiver.forward_to:
                    forward_status, forward_error = _forward(
                        receiver.forward_to, body, signature, webhook_signature
                    )

                self._record(
                    body,
                    signature,
                    webhook_signature,
                    verified=verified,
                    signature_error=signature_error,
                    forward_status=forward_status,
                    forward_error=forward_error,
                )
                self._write_json(200, {"ok": True})

            def _write_json(self, status: int, body: dict[str, Any]) -> None:
                payload = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def _record(
                self,
                body: bytes,
                signature: str | None,
                webhook_signature: str | None,
                *,
                verified: bool,
                signature_error: str | None = None,
                forward_status: int | None = None,
                forward_error: str | None = None,
            ) -> None:
                try:
                    parsed: Any = json.loads(body.decode("utf-8")) if body else None
                except (UnicodeDecodeError, json.JSONDecodeError):
                    parsed = None
                delivery = Delivery(
                    received_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                    path=self.path,
                    signature_header=signature,
                    body_bytes=body,
                    body_json=parsed,
                    verified=verified,
                    remote_addr=self.client_address[0] if self.client_address else None,
                    forward_status=forward_status,
                    forward_error=forward_error,
                    webhook_signature_header=webhook_signature,
                    signature_error=signature_error,
                )
                while len(deliveries) >= max_history:
                    deliveries.popleft()
                deliveries.append(delivery)
                if receiver.on_delivery is not None:
                    receiver.on_delivery(delivery)

        self._server = ThreadingHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="tango-webhook-receiver",
            daemon=True,
        )
        self._thread.start()

    def _verify(
        self, body: bytes, webhook_signature: str | None, legacy_signature: str | None
    ) -> tuple[bool, str | None]:
        """Return `(verified, reason)`; `reason` is a `WebhookSignatureError.reason` code when verification fails."""
        if not self.secret:
            return False, None
        secrets = [self.secret] if isinstance(self.secret, str) else list(self.secret)
        try:
            verify_webhook_signature(body, webhook_signature, secrets, tolerance=self.tolerance)
            return True, None
        except SignatureHeaderMissingError as exc:
            # A present-but-failing new header never falls back: that would reopen replay.
            if self.allow_legacy_signature and any(
                _verify_legacy_signature(body, key, legacy_signature) for key in secrets
            ):
                return True, None
            return False, exc.reason
        except WebhookSignatureError as exc:
            return False, exc.reason

    def stop(self) -> None:
        """Stop the server and join the background thread."""
        if self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._server = None
        self._thread = None

    @contextlib.contextmanager
    def run(self) -> Iterator[WebhookReceiver]:
        """Context manager that starts the receiver and stops it on exit."""
        self.start()
        try:
            yield self
        finally:
            self.stop()


def _forward(
    url: str, body: bytes, signature: str | None, webhook_signature: str | None
) -> tuple[int | None, str | None]:
    """POST `body` to `url` preserving both signature headers.

    Returns ``(status, error_message)``. httpx is imported lazily so unit
    tests that don't exercise forwarding don't pay the import cost.
    """
    import httpx

    headers = {"Content-Type": "application/json"}
    if signature:
        headers[LEGACY_SIGNATURE_HEADER] = signature
    if webhook_signature:
        headers[WEBHOOK_SIGNATURE_HEADER] = webhook_signature
    try:
        resp = httpx.post(url, content=body, headers=headers, timeout=10.0)
    except httpx.HTTPError as exc:
        return None, str(exc)
    return resp.status_code, None
