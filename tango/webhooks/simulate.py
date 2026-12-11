"""Locally sign and POST a webhook payload to a URL.

This module is the offline counterpart to ``test_webhook_delivery``: it
never talks to the Tango API. Use it when you want to drive a downstream
receiver without provisioning a real alert, or when you want to
fuzz event shapes that Tango wouldn't naturally emit.

Example::

    from tango.webhooks import simulate

    result = simulate.deliver(
        target_url="http://localhost:4242/webhooks",
        payload={"events": [{"event_type": "entities.updated", "uei": "ABC123"}]},
        secret="dev_secret",
    )
    assert result.status_code == 200
"""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from tango.webhooks.signing import (
    LEGACY_SIGNATURE_HEADER,
    WEBHOOK_SIGNATURE_HEADER,
    generate_signature,
    generate_webhook_signature_header,
    parse_signature_header,
)


@dataclass(frozen=True)
class SignedRequest:
    """A Tango-shaped signed request, ready to be POSTed."""

    body: bytes
    signature: str  # bare lowercase hex of the legacy X-Tango-Signature
    headers: dict[str, str]  # Content-Type plus both signature headers
    webhook_signature: str = ""  # the X-Tango-Webhook-Signature value


@dataclass(frozen=True)
class SimulationResult:
    """Outcome of a simulated delivery."""

    status_code: int
    response_body: str
    signature: str
    sent_bytes: bytes
    webhook_signature: str = ""


def sign(
    payload: dict[str, Any] | list[Any] | bytes | str,
    secret: str | Sequence[str],
    *,
    timestamp: int | None = None,
) -> SignedRequest:
    """Serialize and sign `payload` without sending it, with both headers Tango sends.

    Pass several secrets (current first) to reproduce a delivery sent during a rotation overlap: `X-Tango-Webhook-Signature` gets one `v1` per secret and the legacy header uses the first, as Tango does. `timestamp` defaults to now.
    """
    secrets = [secret] if isinstance(secret, str) else list(secret)
    body = _to_bytes(payload)
    t = int(time.time()) if timestamp is None else timestamp
    webhook_signature = generate_webhook_signature_header(body, secrets, timestamp=t)
    legacy_value = generate_signature(body, secrets[0])
    return SignedRequest(
        body=body,
        signature=parse_signature_header(legacy_value) or "",
        headers={
            "Content-Type": "application/json",
            WEBHOOK_SIGNATURE_HEADER: webhook_signature,
            LEGACY_SIGNATURE_HEADER: legacy_value,
        },
        webhook_signature=webhook_signature,
    )


def deliver(
    *,
    target_url: str,
    payload: dict[str, Any] | list[Any] | bytes | str,
    secret: str | Sequence[str],
    extra_headers: dict[str, str] | None = None,
    timeout: float = 10.0,
) -> SimulationResult:
    """Sign ``payload`` with ``secret`` and POST it to ``target_url``.

    ``payload`` may be a ``dict``/``list`` (serialized via :func:`json.dumps`
    with ``sort_keys=True`` to keep signatures reproducible across runs),
    a pre-serialized ``str``, or raw ``bytes``. Signing is computed over the
    exact bytes that go on the wire.
    """
    import httpx

    signed = sign(payload, secret)
    headers = dict(signed.headers)
    if extra_headers:
        headers.update(extra_headers)

    resp = httpx.post(target_url, content=signed.body, headers=headers, timeout=timeout)
    return SimulationResult(
        status_code=resp.status_code,
        response_body=resp.text,
        signature=signed.signature,
        sent_bytes=signed.body,
        webhook_signature=signed.webhook_signature,
    )


def _to_bytes(payload: dict[str, Any] | list[Any] | bytes | str) -> bytes:
    if isinstance(payload, bytes):
        return payload
    if isinstance(payload, str):
        return payload.encode("utf-8")
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
