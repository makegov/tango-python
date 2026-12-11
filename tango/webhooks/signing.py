"""HMAC-SHA256 signing for Tango webhook deliveries.

Tango signs each delivery with two headers::

    X-Tango-Webhook-Signature: t=<unix seconds>,v1=<hex>[,v1=<hex>]
    X-Tango-Signature: sha256=<hex>        (deprecated, body only)

Verify `X-Tango-Webhook-Signature` with :func:`verify_webhook_signature`: its HMAC covers the timestamp, so a captured delivery stops verifying once it falls outside the tolerance. Verifiers must operate on the raw request body bytes; re-serializing parsed JSON produces a different signature.
"""

from __future__ import annotations

import hashlib
import hmac
import time
import warnings
from collections.abc import Sequence
from dataclasses import dataclass

WEBHOOK_SIGNATURE_HEADER = "X-Tango-Webhook-Signature"
LEGACY_SIGNATURE_HEADER = "X-Tango-Signature"
# Kept at the legacy header's name so existing `headers.get(SIGNATURE_HEADER)` + `verify_signature` callers keep working.
SIGNATURE_HEADER = LEGACY_SIGNATURE_HEADER
SIGNATURE_PREFIX = "sha256="
SIGNATURE_VERSION = "v1"
DEFAULT_TOLERANCE_SECONDS = 300


class WebhookSignatureError(ValueError):
    """A delivery failed `X-Tango-Webhook-Signature` verification. `reason` is a stable machine-readable code."""

    reason = "invalid_signature"


class SignatureHeaderMissingError(WebhookSignatureError):
    reason = "missing_header"


class SignatureHeaderMalformedError(WebhookSignatureError):
    reason = "malformed_header"


class SignatureTimestampError(WebhookSignatureError):
    reason = "timestamp_out_of_tolerance"


class SignatureMismatchError(WebhookSignatureError):
    reason = "signature_mismatch"


@dataclass(frozen=True)
class ParsedWebhookSignature:
    """The `t` and `v1` values of an `X-Tango-Webhook-Signature` header."""

    timestamp: int
    signatures: tuple[str, ...]


def generate_timestamped_signature(body: bytes, secret: str, timestamp: int) -> str:
    """Return the bare lowercase hex HMAC-SHA256 of `"<timestamp>." + body` keyed by `secret`."""
    payload = f"{timestamp}.".encode("ascii") + bytes(body)
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def generate_webhook_signature_header(
    body: bytes, secrets: str | Sequence[str], *, timestamp: int | None = None
) -> str:
    """Return an `X-Tango-Webhook-Signature` value for `body`, one `v1` per secret in order.

    `timestamp` defaults to the current Unix time. Pass several secrets to reproduce a delivery sent during a rotation overlap.
    """
    keys = _secret_list(secrets)
    t = int(time.time()) if timestamp is None else timestamp
    v1 = ",".join(
        f"{SIGNATURE_VERSION}={generate_timestamped_signature(body, key, t)}" for key in keys
    )
    return f"t={t},{v1}"


def parse_webhook_signature_header(value: str | None) -> ParsedWebhookSignature:
    """Parse an `X-Tango-Webhook-Signature` value by key, ignoring unknown keys and lowercasing each `v1`.

    Raises:
        SignatureHeaderMissingError: `value` is absent or empty.
        SignatureHeaderMalformedError: no `t`, more than one `t`, a non-integer `t`, or no `v1`.
    """
    if value is None or not value.strip():
        raise SignatureHeaderMissingError(f"{WEBHOOK_SIGNATURE_HEADER} header is missing")
    timestamp: int | None = None
    signatures: list[str] = []
    for element in value.split(","):
        key, _, item = element.strip().partition("=")
        item = item.strip()
        if key == "t":
            if timestamp is not None:
                raise SignatureHeaderMalformedError("signature header carries more than one t")
            if not (item.isascii() and item.isdigit()):
                raise SignatureHeaderMalformedError("signature header t is not an integer")
            timestamp = int(item)
        elif key == SIGNATURE_VERSION and item:
            signatures.append(item.lower())
    if timestamp is None:
        raise SignatureHeaderMalformedError("signature header has no t")
    if not signatures:
        raise SignatureHeaderMalformedError(f"signature header has no {SIGNATURE_VERSION}")
    return ParsedWebhookSignature(timestamp=timestamp, signatures=tuple(signatures))


def verify_webhook_signature(
    body: bytes,
    signature_header: str | None,
    secrets: str | Sequence[str],
    *,
    tolerance: int = DEFAULT_TOLERANCE_SECONDS,
    now: float | None = None,
) -> ParsedWebhookSignature:
    """Verify an `X-Tango-Webhook-Signature` header against the raw `body`.

    Succeeds when any secret in `secrets` signs `"<t>." + body` to any `v1`, so old and new secrets both verify during a rotation. `now` defaults to `time.time()`.

    Returns:
        The parsed header, so callers can log or dedupe on its timestamp.

    Raises:
        ValueError: `secrets` is empty or `tolerance` is not positive (caller errors, not verification failures).
        SignatureHeaderMissingError, SignatureHeaderMalformedError, SignatureTimestampError, SignatureMismatchError: all subclasses of `WebhookSignatureError`.
    """
    keys = _secret_list(secrets)
    if tolerance <= 0:
        raise ValueError("tolerance must be a positive number of seconds")
    parsed = parse_webhook_signature_header(signature_header)
    current = time.time() if now is None else now
    if abs(current - parsed.timestamp) > tolerance:
        raise SignatureTimestampError(
            f"signature timestamp {parsed.timestamp} is more than {tolerance}s from now"
        )
    for key in keys:
        expected = generate_timestamped_signature(body, key, parsed.timestamp)
        if any(_digest_equal(expected, candidate) for candidate in parsed.signatures):
            return parsed
    raise SignatureMismatchError("no v1 signature matches")


def generate_signature(body: bytes, secret: str) -> str:
    """Return the legacy `X-Tango-Signature` value (`sha256=<hex>`, HMAC of the body alone).

    Tango still sends this header during the transition; new receivers verify `X-Tango-Webhook-Signature` instead.
    """
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"{SIGNATURE_PREFIX}{digest}"


def parse_signature_header(value: str | None) -> str | None:
    """Strip the `sha256=` prefix from a legacy header value; return `None` if empty. Accepts bare hex too."""
    if not value:
        return None
    stripped = value.strip()
    if stripped.startswith(SIGNATURE_PREFIX):
        return stripped[len(SIGNATURE_PREFIX) :]
    return stripped


def verify_signature(body: bytes, secret: str, signature_header: str | None) -> bool:
    """Deprecated: verify the legacy `X-Tango-Signature` header. Use :func:`verify_webhook_signature`.

    The legacy header carries no timestamp, so a captured delivery verifies forever, and it is signed with the current secret only, so it gets no rotation overlap. Accepts the prefixed and bare-hex forms; returns False for an absent or malformed header rather than raising.
    """
    warnings.warn(
        "verify_signature checks the deprecated X-Tango-Signature header; "
        "use verify_webhook_signature on X-Tango-Webhook-Signature instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    return _verify_legacy_signature(body, secret, signature_header)


def _verify_legacy_signature(body: bytes, secret: str, signature_header: str | None) -> bool:
    received = parse_signature_header(signature_header)
    if not received:
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return _digest_equal(expected, received)


def _digest_equal(expected: str, received: str) -> bool:
    # Compare bytes: `compare_digest` raises TypeError on a non-ASCII str, and header values are attacker-controlled.
    return hmac.compare_digest(expected.encode("ascii"), received.encode("utf-8", "replace"))


def _secret_list(secrets: str | Sequence[str]) -> list[str]:
    keys = [secrets] if isinstance(secrets, str) else list(secrets)
    if not keys or not all(keys):
        raise ValueError("at least one non-empty signing secret is required")
    return keys
