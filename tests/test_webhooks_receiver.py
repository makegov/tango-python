"""Tests for tango.webhooks.receiver.WebhookReceiver."""

from __future__ import annotations

import json

import httpx
import pytest

from tango.webhooks import generate_signature, generate_webhook_signature_header, sign
from tango.webhooks.receiver import WebhookReceiver

SECRET = "test_secret"
PAYLOAD = {"events": [{"event_type": "entities.updated", "uei": "TEST123"}]}


def _post_signed(url: str, body: bytes, secret: str) -> httpx.Response:
    return httpx.post(url, content=body, headers=sign(body, secret).headers, timeout=5.0)


def _post_with(url: str, body: bytes, headers: dict[str, str]) -> httpx.Response:
    return httpx.post(url, content=body, headers=headers, timeout=5.0)


def test_receiver_records_verified_delivery() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    with WebhookReceiver(secret=SECRET).run() as rx:
        resp = _post_signed(rx.url, body, SECRET)
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "application/json"
        assert resp.json() == {"ok": True}
        assert rx.deliveries[0].verified is True
        assert rx.deliveries[0].body_bytes == body
        assert rx.deliveries[0].body_json == PAYLOAD


def test_receiver_rejects_bad_signature_with_401() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    with WebhookReceiver(secret=SECRET).run() as rx:
        resp = httpx.post(
            rx.url,
            content=body,
            headers={"X-Tango-Signature": "sha256=deadbeef"},
            timeout=5.0,
        )
        assert resp.status_code == 401
        assert resp.headers["content-type"] == "application/json"
        assert resp.json() == {"ok": False, "error": "invalid_signature"}
        # The bad delivery is still recorded, marked unverified, so devs
        # can debug what arrived.
        assert len(rx.deliveries) == 1
        assert rx.deliveries[0].verified is False
        assert rx.deliveries[0].signature_error == "missing_header"


def test_receiver_rejects_missing_signature_with_401() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    with WebhookReceiver(secret=SECRET).run() as rx:
        resp = httpx.post(rx.url, content=body, timeout=5.0)
        assert resp.status_code == 401


def test_receiver_with_no_secret_accepts_unsigned() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    with WebhookReceiver(secret="").run() as rx:
        resp = httpx.post(rx.url, content=body, timeout=5.0)
        assert resp.status_code == 200
        assert rx.deliveries[0].verified is False


def test_receiver_404s_on_unknown_path() -> None:
    with WebhookReceiver(secret=SECRET, path="/tango/webhooks").run() as rx:
        wrong = rx.url.replace("/tango/webhooks", "/elsewhere")
        resp = httpx.post(wrong, content=b"{}", timeout=5.0)
        assert resp.status_code == 404
        assert resp.headers["content-type"] == "application/json"
        assert resp.json() == {"ok": False, "error": "not_found"}


def test_receiver_invokes_on_delivery_callback() -> None:
    seen: list[str] = []
    body = json.dumps(PAYLOAD).encode("utf-8")
    with WebhookReceiver(
        secret=SECRET, on_delivery=lambda d: seen.append(d.body_bytes.decode())
    ).run() as rx:
        _post_signed(rx.url, body, SECRET)
    assert seen == [body.decode()]


def test_receiver_max_history_caps_deliveries() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    with WebhookReceiver(secret=SECRET, max_history=3).run() as rx:
        for _ in range(5):
            _post_signed(rx.url, body, SECRET)
        assert len(rx.deliveries) == 3


def test_receiver_forwards_to_downstream() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    with WebhookReceiver(secret=SECRET, max_history=10).run() as downstream:
        with WebhookReceiver(secret=SECRET, forward_to=downstream.url, port=0).run() as upstream:
            resp = _post_signed(upstream.url, body, SECRET)
            assert resp.status_code == 200
        # Downstream should have received the same bytes with the same signature.
        assert len(downstream.deliveries) == 1
        assert downstream.deliveries[0].body_bytes == body
        assert downstream.deliveries[0].verified is True
        assert downstream.deliveries[0].webhook_signature_header is not None
        assert downstream.deliveries[0].signature_header == generate_signature(body, SECRET)


def test_receiver_verifies_the_timestamped_header_alone() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    header = generate_webhook_signature_header(body, SECRET)
    with WebhookReceiver(secret=SECRET).run() as rx:
        resp = _post_with(rx.url, body, {"X-Tango-Webhook-Signature": header})
        assert resp.status_code == 200
        assert rx.deliveries[0].verified is True
        assert rx.deliveries[0].webhook_signature_header == header


def test_receiver_rejects_legacy_only_delivery_by_default() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    with WebhookReceiver(secret=SECRET).run() as rx:
        resp = _post_with(rx.url, body, {"X-Tango-Signature": generate_signature(body, SECRET)})
        assert resp.status_code == 401
        assert rx.deliveries[0].signature_error == "missing_header"


def test_receiver_accepts_legacy_only_delivery_when_opted_in() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    with WebhookReceiver(secret=SECRET, allow_legacy_signature=True).run() as rx:
        resp = _post_with(rx.url, body, {"X-Tango-Signature": generate_signature(body, SECRET)})
        assert resp.status_code == 200
        assert rx.deliveries[0].verified is True


def test_receiver_rejects_stale_timestamp_even_with_valid_legacy_signature() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    with WebhookReceiver(secret=SECRET).run() as rx:
        resp = _post_with(rx.url, body, sign(body, SECRET, timestamp=1700000000).headers)
        assert resp.status_code == 401
        assert rx.deliveries[0].signature_error == "timestamp_out_of_tolerance"


def test_receiver_accepts_either_secret_during_rotation() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    with WebhookReceiver(secret=["new", "old"]).run() as rx:
        assert _post_signed(rx.url, body, "old").status_code == 200
        assert _post_signed(rx.url, body, "new").status_code == 200
        assert _post_signed(rx.url, body, "other").status_code == 401


def test_receiver_never_falls_back_to_legacy_when_new_header_fails() -> None:
    body = json.dumps(PAYLOAD).encode("utf-8")
    headers = sign(body, SECRET, timestamp=1700000000).headers
    with WebhookReceiver(secret=SECRET, allow_legacy_signature=True).run() as rx:
        resp = _post_with(rx.url, body, headers)
        assert resp.status_code == 401
        assert rx.deliveries[0].signature_error == "timestamp_out_of_tolerance"


@pytest.mark.parametrize("kwargs", [{"tolerance": 0}, {"tolerance": -5}, {"secret": ["ok", ""]}])
def test_receiver_refuses_invalid_config_at_construction(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        WebhookReceiver(**kwargs)  # type: ignore[arg-type]


def test_url_property_raises_before_start() -> None:
    rx = WebhookReceiver(secret=SECRET)
    with pytest.raises(RuntimeError):
        _ = rx.url


def test_double_start_raises() -> None:
    rx = WebhookReceiver(secret=SECRET)
    rx.start()
    try:
        with pytest.raises(RuntimeError):
            rx.start()
    finally:
        rx.stop()
