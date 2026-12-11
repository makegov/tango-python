"""Tests for tango.webhooks.signing.

The signing scheme has to match the tango server byte-for-byte; the vectors follow tango's `src/webhooks/tests/test_utils_signing_unit.py`.
"""

from __future__ import annotations

import hashlib
import hmac

import pytest

from tango.webhooks import (
    ParsedWebhookSignature,
    SignatureHeaderMalformedError,
    SignatureHeaderMissingError,
    SignatureMismatchError,
    SignatureTimestampError,
    WebhookSignatureError,
    generate_signature,
    generate_timestamped_signature,
    generate_webhook_signature_header,
    parse_signature_header,
    parse_webhook_signature_header,
    verify_signature,
    verify_webhook_signature,
)

pytestmark = pytest.mark.filterwarnings("ignore:verify_signature checks:DeprecationWarning")

T = 1700000000
GOOD = hmac.new(b"s", b"1700000000.{}", hashlib.sha256).hexdigest()

KNOWN_VECTORS: list[tuple[bytes, str, str]] = [
    # (body_bytes, secret, expected_wire_signature) — full sha256=<hex> form
    (b"", "dev_secret", "sha256=" + hmac.new(b"dev_secret", b"", hashlib.sha256).hexdigest()),
    (
        b'{"events":[{"event_type":"alerts.entity.match","alert_id":"ABC"}]}',
        "shh",
        "sha256="
        + hmac.new(
            b"shh",
            b'{"events":[{"event_type":"alerts.entity.match","alert_id":"ABC"}]}',
            hashlib.sha256,
        ).hexdigest(),
    ),
]


def test_generate_signature_matches_reference_algorithm() -> None:
    for body, secret, expected in KNOWN_VECTORS:
        assert generate_signature(body, secret) == expected


def test_generate_signature_returns_prefixed_wire_form() -> None:
    """generate_signature returns the full ``sha256=<hex>`` header value, so
    callers can assign it directly to X-Tango-Signature without wrapping."""
    sig = generate_signature(b"payload", "secret")
    assert sig.startswith("sha256=")
    bare = sig[len("sha256=") :]
    assert bare == bare.lower()
    int(bare, 16)  # must parse as hex


def test_verify_signature_round_trip() -> None:
    body = b'{"events":[{"event_type":"alerts.contract.match"}]}'
    secret = "rotating-secret"
    sig = generate_signature(body, secret)
    # Prefixed form (what generate_signature returns and what Tango sends)
    assert verify_signature(body, secret, sig) is True
    # Bare-hex form (callers passing pre-stripped headers)
    bare = parse_signature_header(sig)
    assert bare is not None
    assert verify_signature(body, secret, bare) is True


def test_verify_signature_accepts_both_prefixed_and_bare_hex() -> None:
    """Regression test: verify_signature must accept BOTH the wire form
    (sha256=<hex>) and the pre-stripped bare-hex form. Callers that strip
    the prefix themselves before passing in must keep working."""
    body = b"hello"
    secret = "k"
    sig = generate_signature(body, secret)
    bare = parse_signature_header(sig)
    assert bare is not None and bare != sig  # sanity: they really differ
    assert verify_signature(body, secret, sig) is True
    assert verify_signature(body, secret, bare) is True


def test_verify_signature_rejects_tampered_body() -> None:
    secret = "secret"
    sig = generate_signature(b"original", secret)
    assert verify_signature(b"tampered", secret, sig) is False


def test_verify_signature_rejects_wrong_secret() -> None:
    sig = generate_signature(b"body", "right")
    assert verify_signature(b"body", "wrong", sig) is False


def test_verify_signature_handles_missing_or_empty_header() -> None:
    assert verify_signature(b"body", "secret", None) is False
    assert verify_signature(b"body", "secret", "") is False
    assert verify_signature(b"body", "secret", "sha256=") is False


def test_parse_signature_header_strips_prefix() -> None:
    assert parse_signature_header("sha256=abc123") == "abc123"
    assert parse_signature_header("  sha256=abc  ") == "abc"
    assert parse_signature_header("abc123") == "abc123"
    assert parse_signature_header(None) is None
    assert parse_signature_header("") is None


def test_verify_signature_is_deprecated() -> None:
    with pytest.deprecated_call():
        assert verify_signature(b"x", "k", generate_signature(b"x", "k")) is True


def test_generate_timestamped_signature_signs_timestamp_dot_body() -> None:
    assert generate_timestamped_signature(b"{}", "s", T) == GOOD
    assert generate_timestamped_signature(b"{}", "s", T + 1) != GOOD


def test_generate_webhook_signature_header_emits_one_v1_per_secret() -> None:
    old = generate_timestamped_signature(b"{}", "old", T)
    assert generate_webhook_signature_header(b"{}", "s", timestamp=T) == f"t={T},v1={GOOD}"
    assert (
        generate_webhook_signature_header(b"{}", ["s", "old"], timestamp=T)
        == f"t={T},v1={GOOD},v1={old}"
    )


@pytest.mark.parametrize(
    "header, now",
    [
        (f"t={T},v1={GOOD}", T),
        (f"v1={GOOD},t={T}", T),
        (f"t={T},v1=deadbeef,v1={GOOD}", T),
        (f"t={T},v0=x,v1={GOOD}", T),
        (f" t={T} , v1={GOOD} ", T),
        (f"t={T},v1={GOOD.upper()}", T),
        (f"t={T},v1={GOOD}", T + 300),
        (f"t={T},v1={GOOD}", T - 300),
    ],
)
def test_verify_webhook_signature_accepts(header: str, now: int) -> None:
    assert verify_webhook_signature(b"{}", header, "s", now=now).timestamp == T


@pytest.mark.parametrize(
    "header, now, error",
    [
        (f"t={T},v1={GOOD}", T + 301, SignatureTimestampError),
        (f"t={T},v1={GOOD}", T - 301, SignatureTimestampError),
        (f"t={T},v1=deadbeef", T, SignatureMismatchError),
        (f"t={T},v1=éé", T, SignatureMismatchError),
        (f"t={T}", T, SignatureHeaderMalformedError),
        (f"v1={GOOD}", T, SignatureHeaderMalformedError),
        (f"t=abc,v1={GOOD}", T, SignatureHeaderMalformedError),
        (f"t=-{T},v1={GOOD}", T, SignatureHeaderMalformedError),
        (f"t=+{T},v1={GOOD}", T, SignatureHeaderMalformedError),
        (f"t={T},t={T},v1={GOOD}", T, SignatureHeaderMalformedError),
        ("garbage", T, SignatureHeaderMalformedError),
        (None, T, SignatureHeaderMissingError),
        ("", T, SignatureHeaderMissingError),
    ],
)
def test_verify_webhook_signature_rejects(
    header: str | None, now: int, error: type[WebhookSignatureError]
) -> None:
    with pytest.raises(error):
        verify_webhook_signature(b"{}", header, "s", now=now)


def test_verify_webhook_signature_rejects_tampered_body() -> None:
    with pytest.raises(SignatureMismatchError):
        verify_webhook_signature(b'{"a":1}', f"t={T},v1={GOOD}", "s", now=T)


def test_verify_webhook_signature_rejects_wrong_secret() -> None:
    with pytest.raises(SignatureMismatchError):
        verify_webhook_signature(b"{}", f"t={T},v1={GOOD}", "not-s", now=T)


def test_verify_webhook_signature_accepts_any_configured_secret_during_rotation() -> None:
    header = generate_webhook_signature_header(b"{}", ["new", "old"], timestamp=T)
    assert verify_webhook_signature(b"{}", header, ["old"], now=T).timestamp == T
    assert verify_webhook_signature(b"{}", header, ["new"], now=T).timestamp == T
    assert verify_webhook_signature(b"{}", f"t={T},v1={GOOD}", ["other", "s"], now=T)


def test_verify_webhook_signature_tolerance_is_configurable() -> None:
    header = f"t={T},v1={GOOD}"
    assert verify_webhook_signature(b"{}", header, "s", tolerance=600, now=T + 600)
    with pytest.raises(SignatureTimestampError):
        verify_webhook_signature(b"{}", header, "s", tolerance=10, now=T + 11)


def test_verify_webhook_signature_defaults_to_the_real_clock() -> None:
    header = generate_webhook_signature_header(b"{}", "s")
    assert verify_webhook_signature(b"{}", header, "s")


@pytest.mark.parametrize("tolerance", [0, -1])
def test_verify_webhook_signature_refuses_non_positive_tolerance(tolerance: int) -> None:
    with pytest.raises(ValueError, match="tolerance"):
        verify_webhook_signature(b"{}", f"t={T},v1={GOOD}", "s", tolerance=tolerance, now=T)


@pytest.mark.parametrize("secrets", [[], "", ["s", ""]])
def test_verify_webhook_signature_refuses_missing_secret(secrets: str | list[str]) -> None:
    with pytest.raises(ValueError, match="secret"):
        verify_webhook_signature(b"{}", f"t={T},v1={GOOD}", secrets, now=T)


def test_signature_errors_carry_distinct_reasons() -> None:
    reasons = {
        cls.reason
        for cls in (
            SignatureHeaderMissingError,
            SignatureHeaderMalformedError,
            SignatureTimestampError,
            SignatureMismatchError,
        )
    }
    assert reasons == {
        "missing_header",
        "malformed_header",
        "timestamp_out_of_tolerance",
        "signature_mismatch",
    }


def test_parse_webhook_signature_header_rejects_a_repeated_t_rather_than_taking_the_last() -> None:
    with pytest.raises(SignatureHeaderMalformedError, match="more than one t"):
        parse_webhook_signature_header(f"t=1,t={T},v1={GOOD}")


def test_parse_webhook_signature_header_lowercases_v1() -> None:
    assert parse_webhook_signature_header(f"t={T},v1=ABCDEF").signatures == ("abcdef",)


def test_parse_webhook_signature_header_ignores_unknown_keys() -> None:
    assert parse_webhook_signature_header(f"t={T},v2=future,v1=a,v1=b") == ParsedWebhookSignature(
        timestamp=T, signatures=("a", "b")
    )
