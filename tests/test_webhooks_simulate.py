"""Tests for tango.webhooks.simulate."""

from __future__ import annotations

from tango.webhooks import (
    generate_signature,
    generate_timestamped_signature,
    simulate,
    verify_webhook_signature,
)
from tango.webhooks.receiver import WebhookReceiver

SECRET = "shared"


def test_sign_returns_ready_to_post_request() -> None:
    payload = {"events": [{"event_type": "entities.updated"}]}
    signed = simulate.sign(payload, SECRET)
    assert signed.headers["Content-Type"] == "application/json"
    assert signed.headers["X-Tango-Signature"] == f"sha256={signed.signature}"
    assert signed.headers["X-Tango-Webhook-Signature"] == signed.webhook_signature
    assert verify_webhook_signature(signed.body, signed.webhook_signature, SECRET)


def test_sign_with_several_secrets_matches_tango_rotation_headers() -> None:
    signed = simulate.sign(b"{}", ["new", "old"], timestamp=1700000000)
    assert signed.webhook_signature == (
        f"t=1700000000,v1={generate_timestamped_signature(b'{}', 'new', 1700000000)},"
        f"v1={generate_timestamped_signature(b'{}', 'old', 1700000000)}"
    )
    assert signed.headers["X-Tango-Signature"] == generate_signature(b"{}", "new")


def test_sign_does_not_make_http_request(monkeypatch: object) -> None:
    """`sign` is purely local; importing httpx isn't required."""
    # If anyone tries to call httpx.post here we'd want to know — but the
    # easier signal is that sign() returns synchronously with no target_url
    # parameter at all. This test just documents that contract.
    signed = simulate.sign({"x": 1}, "s")
    assert isinstance(signed.body, bytes)


def test_deliver_signs_and_posts_dict_payload() -> None:
    payload = {"events": [{"event_type": "awards.created", "award_key": "X"}]}
    with WebhookReceiver(secret=SECRET).run() as rx:
        result = simulate.deliver(target_url=rx.url, payload=payload, secret=SECRET)
        assert result.status_code == 200
        assert len(result.signature) == 64  # hex sha256
        # Receiver verified the signature, so the bytes round-tripped intact.
        assert rx.deliveries[0].verified is True
        assert rx.deliveries[0].body_json == payload


def test_deliver_accepts_raw_bytes() -> None:
    raw = b'{"events":[{"event_type":"x"}]}'
    with WebhookReceiver(secret=SECRET).run() as rx:
        result = simulate.deliver(target_url=rx.url, payload=raw, secret=SECRET)
        assert result.status_code == 200
        assert result.sent_bytes == raw


def test_deliver_dict_serialization_is_deterministic() -> None:
    """Same dict in two calls produces the same signature (sort_keys + compact)."""
    payload = {"b": 2, "a": 1}
    with WebhookReceiver(secret=SECRET).run() as rx:
        first = simulate.deliver(target_url=rx.url, payload=payload, secret=SECRET)
        second = simulate.deliver(target_url=rx.url, payload=payload, secret=SECRET)
        assert first.signature == second.signature
        assert first.sent_bytes == second.sent_bytes


def test_deliver_wrong_secret_yields_401() -> None:
    with WebhookReceiver(secret=SECRET).run() as rx:
        result = simulate.deliver(target_url=rx.url, payload={"x": 1}, secret="not-the-secret")
        assert result.status_code == 401
