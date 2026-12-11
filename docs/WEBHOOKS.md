# Webhooks Guide

This guide covers everything `tango-python` provides for **building, testing, and operating webhook integrations against the Tango API**: signing helpers, a local receiver, a command-line tool, and management commands for the underlying endpoints and alerts.

If you only need the SDK method signatures, see [`API_REFERENCE.md` § Webhooks](API_REFERENCE.md#webhooks). For the API-level contract (signing scheme, event taxonomy, retry behavior), see the [Tango Webhooks Partner Guide](https://docs.makegov.com/webhooks-user-guide/).

---

## Contents

- [Install](#install)
- [Concepts in 60 seconds](#concepts-in-60-seconds)
- [Quickstart: zero to receiving](#quickstart-zero-to-receiving)
- [CLI reference](#cli-reference)
  - [`tango webhooks listen`](#tango-webhooks-listen)
  - [`tango webhooks simulate`](#tango-webhooks-simulate)
  - [`tango webhooks trigger`](#tango-webhooks-trigger)
  - [`tango webhooks fetch-sample`](#tango-webhooks-fetch-sample)
  - [`tango webhooks list-event-types`](#tango-webhooks-list-event-types)
  - [`tango webhooks endpoints`](#tango-webhooks-endpoints)
- [Programmatic use](#programmatic-use)
  - [Signature verification in your handler](#signature-verification-in-your-handler)
  - [Rotating a secret without dropping deliveries](#rotating-a-secret-without-dropping-deliveries)
  - [Migrating off `X-Tango-Signature`](#migrating-off-x-tango-signature)
  - [`WebhookReceiver` in pytest fixtures](#webhookreceiver-in-pytest-fixtures)
  - [`simulate.sign` and `simulate.deliver`](#simulatesign-and-simulatedeliver)
- [Common workflows](#common-workflows)
- [Troubleshooting](#troubleshooting)

---

## Install

The signing helpers ship with the default install:

```bash
pip install tango-python
```

The CLI (`tango webhooks ...`) and the local receiver class are gated behind an optional extra:

```bash
pip install 'tango-python[webhooks]'
```

This adds [`click`](https://palletsprojects.com/projects/click) as a runtime dependency. The base SDK install stays unchanged.

After installing the extra, the `tango` console script is on your `PATH`:

```bash
tango webhooks --help
```

---

## Concepts in 60 seconds

Tango webhooks have two pieces of state:

| Concept | What it is | Tango term |
|---|---|---|
| **Endpoint** | The URL Tango POSTs to, plus a generated signing secret | `WebhookEndpoint` |
| **Alert** | A saved-search filter saying *which matches* to deliver | `WebhookAlert` (filter subscription) |
| **Delivery** | A single signed POST Tango makes when a matching event fires | (the request itself) |

A typical setup:

1. **Create an endpoint** (`POST /api/webhooks/endpoints/`) with the public URL of your handler. Tango returns a `secret` once — save it; it's used to sign every delivery and no later read returns it. Lost it? Rotate it (`rotate_webhook_endpoint_secret`).
2. **Create one or more alerts** (`POST /api/webhooks/alerts/`) describing the saved-search matches you want delivered (e.g. opportunities matching `naics=541511`). Each alert maps to one of five `alerts.*.match` event types.
3. **Tango POSTs** to your endpoint when matching events fire. The body is JSON; the header `X-Tango-Webhook-Signature: t=<unix seconds>,v1=<hex>` carries the HMAC-SHA256 of `"<t>." + raw body` keyed by your endpoint's secret. The deprecated `X-Tango-Signature: sha256=<hex>` (body only) is still sent alongside it for now.
4. **Your handler verifies the signature**, parses the body, and acts on it.

---

## Quickstart: zero to receiving

Assumes you have a `TANGO_API_KEY` and want to receive entity-update webhooks for a specific UEI.

### 1. See what you can subscribe to

```bash
export TANGO_API_KEY=...
tango webhooks list-event-types
# alerts.opportunity.match   New/updated opportunity matched a saved alert
# alerts.contract.match      New/updated contract matched a saved alert
# alerts.entity.match        Entity matched a saved alert
# alerts.grant.match         Grant matched a saved alert
# alerts.forecast.match      Forecast matched a saved alert
# alerts.exclusion.match     SAM.gov exclusion matched a saved alert
# alerts.dibbs_rfq.match     DLA DIBBS RFQ matched a saved alert
# alerts.dibbs_rfp.match     DLA DIBBS RFP matched a saved alert
# alerts.sled_opportunity.match  State/local/education solicitation matched a saved alert
# alerts.contract_appeal.match  CBCA/ASBCA appeal decision matched a saved alert
# alerts.federal_register.match  Federal Register document matched a saved alert
# alerts.ebuy_request.match  GSA eBuy request matched a saved alert
# alerts.award_announcement.match  Award announcement matched a saved alert
```

This list is served by the API, so it is always current — the SDK does not hardcode
event types anywhere. Always trust `list-event-types` over any list written down
here.

Two things that surprise people:

- **DIBBS awards are not alertable.** There is no `alerts.dibbs_award.match`;
  only RFQs and RFPs emit alerts.
- **Nothing fires when a record merely lapses — except SLED.** An exclusion
  reaching its termination date, or an RFQ/RFP passing its close date, emits no
  event: open/closed and in-force are derived at query time, so no stored row
  changes. Poll with `list_exclusions(active=...)` /
  `list_dibbs_rfqs(open=...)` if you need to observe expiry.

  `sled_opportunity` is the exception, and the only one. A SLED solicitation's
  liveness is a stored `status` column that Tango recomputes every fifteen
  minutes rather than deriving per request, so a deadline passing **is** a write
  and `alerts.sled_opportunity.match` can follow it. There is no
  `sled_forecast` query type — a forecast has no deadline, so nothing
  transitions — and SLED revisions and attachments are not separately
  alertable: subscribe to `sled_opportunity` and filter on
  `change_seen_after` or `revision_kind`.

### 2. See what a payload looks like

```bash
tango webhooks fetch-sample --event-type alerts.entity.match
```

Prints the canonical JSON shape Tango will deliver. No POST, no signature — just the body.

### 3. Run a local receiver

In one shell, start a listener with a chosen secret:

```bash
export TANGO_WEBHOOK_SECRET=dev_secret
tango webhooks listen --port 8011
```

In another shell, drive it with the canonical sample, signed locally:

```bash
tango webhooks simulate \
  --secret $TANGO_WEBHOOK_SECRET \
  --event-type alerts.entity.match \
  --to http://127.0.0.1:8011/tango/webhooks
```

The listener should print a `verified` delivery with the alerts.entity.match body. You now have a feedback loop: edit your handler, re-run `simulate`, see the result.

### 4. Wire up the real Tango → your handler path

When you're ready for end-to-end testing against Tango itself, expose your local listener via a tunnel (`ngrok http 8011`, `cloudflared tunnel`, etc.) and register that public URL with Tango, then create an alert via the SDK:

```bash
# Use the public URL the tunnel gave you.
tango webhooks endpoints create --name dev --url https://<your-tunnel>.ngrok.io/tango/webhooks
# Save the `secret` from the response — that's what your handler uses to verify.
```

```python
# Create an alert (filter subscription) via the SDK
from tango import TangoClient

client = TangoClient()
client.create_webhook_alert(
    name="watch UEI ABC123",
    query_type="entity",
    filters={"uei": "ABC123"},
)
```

To force a real test delivery from Tango (without waiting for an actual event):

```bash
tango webhooks trigger
```

You should see a `verified` delivery in your local listener with the signature value generated by Tango — not by `simulate`.

---

## CLI reference

All commands live under `tango webhooks`. Options that talk to Tango's API (`--api-key`, `--base-url`) read `TANGO_API_KEY` and `TANGO_BASE_URL` if not passed explicitly.

### `tango webhooks listen`

Run a local HTTP receiver. Verifies signatures, optionally forwards each delivery downstream, prints a one-line summary plus the JSON body for each delivery.

```bash
tango webhooks listen \
  --port 8011 \
  --host 127.0.0.1 \
  --path /tango/webhooks \
  --secret $TANGO_WEBHOOK_SECRET \
  --forward-to http://127.0.0.1:4242/wh
```

Options:

- `--port` (default `8011`)
- `--host` (default `127.0.0.1` — loopback only, by design)
- `--path` (default `/tango/webhooks`)
- `--secret` / `TANGO_WEBHOOK_SECRET` — if empty, signatures are not verified (the listener accepts everything; useful for inspecting payloads when you don't have the right secret yet)
- `--forward-to URL` — mirror each delivery to a downstream URL, preserving body bytes and the `X-Tango-Signature` header
- `--require-signature / --allow-unsigned` — override the default policy (default: require when `--secret` is set)
- `--tolerance SECONDS` — how far the signed timestamp may be from now (default 300)
- `--allow-legacy-signature` — also accept a delivery that carries only a valid deprecated `X-Tango-Signature`

Press Ctrl+C to stop. Rejected (signature-mismatch) deliveries are still printed with the label `UNVERIFIED` so you can debug what arrived.

### `tango webhooks simulate`

Sign a payload locally with the same scheme Tango uses, then either print the signed request or POST it to a receiver.

**Without `--to`** — just print the headers + body a real Tango delivery would have:

```bash
tango webhooks simulate --secret dev_secret --event-type alerts.entity.match
```

Output includes `delivered: false`, the headers (`Content-Type`, `X-Tango-Signature`), and the JSON payload.

**With `--to`** — also POST the signed body to a receiver:

```bash
tango webhooks simulate \
  --secret dev_secret \
  --event-type alerts.entity.match \
  --to http://127.0.0.1:8011/tango/webhooks
```

Output includes `delivered: true`, the receiver's status code, and the receiver's response body.

Three sources for the payload (mutually exclusive):

| Flag | Source | When to use |
|---|---|---|
| `--event-type X` | Fetches the canonical sample for `X` from Tango | You want a realistic body without setting up an alert |
| `--payload-file PATH` | Reads a JSON file | You're testing a specific shape (regression, edge case) |
| *(neither)* | A built-in placeholder envelope | Smoke-testing the wiring |

### `tango webhooks trigger`

Ask Tango to send a real test delivery to your configured endpoint. Wraps `POST /api/webhooks/endpoints/test-delivery/`. Requires `--api-key`.

```bash
tango webhooks trigger
tango webhooks trigger --endpoint-id <uuid>
```

Output is JSON: `success`, `status_code` (the HTTP code Tango got from your endpoint), `response_time_ms`, `endpoint_url`, `message`, `error`. Exit code is non-zero if delivery failed.

### `tango webhooks fetch-sample`

Print the canonical sample payload for one event type, or the full mapping if `--event-type` is omitted. Wraps `GET /api/webhooks/endpoints/sample-payload/`. Read-only.

```bash
tango webhooks fetch-sample --event-type alerts.entity.match
tango webhooks fetch-sample  # all event types
```

### `tango webhooks list-event-types`

List every event type Tango supports with a one-line description.

```bash
tango webhooks list-event-types
```

### `tango webhooks endpoints`

Manage **where Tango delivers**.

```bash
tango webhooks endpoints list [--page N] [--limit N]
tango webhooks endpoints get  ENDPOINT_ID
tango webhooks endpoints create --name NAME --url URL [--inactive]
tango webhooks endpoints rotate-secret ENDPOINT_ID [--overlap-hours N]
tango webhooks endpoints delete ENDPOINT_ID [--yes]
```

`create` and `rotate-secret` return the `secret` once — save it; `list` and `get` never show it. `rotate-secret` keeps the old secret signing alongside the new one for `--overlap-hours` (server default 24, 0 to 168; 0 retires it at once), and the endpoint then reports `previous_secret_expires_at`. `--name` is required and must be unique per user (uniqueness is enforced on `(user, name)`, so you can have multiple endpoints with distinct names). `delete` prompts for confirmation; `--yes` skips. `--inactive` registers the endpoint disabled (no deliveries until you re-enable it).

### Managing alerts

Alerts (filter subscriptions) are the canonical way to control what Tango delivers. There is no CLI subgroup for them — use the SDK directly:

```python
from tango import TangoClient

client = TangoClient()

client.list_webhook_alerts()
client.get_webhook_alert("ALERT_UUID")
client.create_webhook_alert(
    name="watch UEI ABC123",
    query_type="entity",
    filters={"uei": "ABC123"},
)
client.update_webhook_alert("ALERT_UUID", name="Renamed")
client.delete_webhook_alert("ALERT_UUID")
```

For multi-endpoint accounts, pass `endpoint=<uuid>` to `create_webhook_alert` to pin which endpoint the alert delivers to.

---

## Programmatic use

The CLI is built on top of small importable pieces. You can use them directly in your own code — most usefully, in tests.

### Signature verification in your handler

`verify_webhook_signature` is pure stdlib (no SDK dependencies, no `click`). Call it on the raw request body, not on a re-serialized parsed body — the HMAC is computed over exact bytes.

```python
from tango.webhooks import WebhookSignatureError, verify_webhook_signature

# In your Flask / FastAPI / Django / Starlette / whatever handler:
def handle_webhook(request):
    body = request.body  # raw bytes
    header = request.headers.get("X-Tango-Webhook-Signature")
    try:
        verify_webhook_signature(body, header, ENDPOINT_SECRET)
    except WebhookSignatureError as exc:
        return 401, {"error": exc.reason}
    payload = json.loads(body)
    # ... act on the events ...
    return 200, {"ok": True}
```

How it verifies:

- The header is `t=<unix seconds>,v1=<hex>[,v1=<hex>]`, parsed by key; unknown keys (a future `v2`) are ignored.
- Each `v1` is `HMAC-SHA256(secret, "<t>." + raw body)` in lowercase hex. The check passes if any `v1` matches, compared in constant time.
- A `t` more than `tolerance` seconds (default 300) from now fails, in either direction, so a captured delivery stops verifying after five minutes. Pass `tolerance=` to change it, and `now=` to pin the clock in tests.
- Each failure raises a distinct subclass of `WebhookSignatureError` with a stable `reason`: `SignatureHeaderMissingError` (`missing_header`), `SignatureHeaderMalformedError` (`malformed_header`: no `t`, more than one `t`, a non-integer `t`, or no `v1`), `SignatureTimestampError` (`timestamp_out_of_tolerance`), and `SignatureMismatchError` (`signature_mismatch`). An empty secret list or a non-positive tolerance raises a plain `ValueError`, since that's a bug in the caller rather than a bad delivery.
- On success it returns the parsed header (`timestamp`, `signatures`), which is handy for logging or deduplicating retries.

### Rotating a secret without dropping deliveries

`client.rotate_webhook_endpoint_secret(endpoint_id, overlap_hours=24)` returns the endpoint with the new `secret`, shown only this once, and `previous_secret_expires_at`. Until then Tango sends one `v1` per active secret, new first. Pass both secrets while you roll out, and drop the old one after the overlap:

```python
verify_webhook_signature(body, header, [NEW_SECRET, OLD_SECRET])
```

`WebhookReceiver(secret=[NEW_SECRET, OLD_SECRET])` does the same for the local receiver.

### Migrating off `X-Tango-Signature`

`X-Tango-Signature: sha256=<hex>` signs the body alone, so a captured delivery verifies forever, and it is always signed with the current secret only, so it gets no rotation overlap. Tango still sends it during the transition; removing it is a future major API version. To migrate:

1. Read `X-Tango-Webhook-Signature` instead of `X-Tango-Signature` and verify it with `verify_webhook_signature` (above). Use the same endpoint secret; nothing changes on Tango's side.
2. Make sure the receiver's clock is NTP-synced, since deliveries outside the tolerance now fail.
3. Delete your `verify_signature` call. It still works, but emits a `DeprecationWarning`.

The local `WebhookReceiver` and `tango webhooks listen` now verify only the new header. Pass `allow_legacy_signature=True` (`--allow-legacy-signature`) to also accept a valid legacy header when `X-Tango-Webhook-Signature` is absent, for example from an old sender you are testing against. A delivery whose new header is present but fails never falls back.

### `WebhookReceiver` in pytest fixtures

The CLI's `listen` command is a thin wrapper around `tango.webhooks.WebhookReceiver`, which is a context-manager-friendly local HTTP server. Use it directly in tests to verify your code emits webhook calls correctly, or to drive your handler with realistic deliveries.

```python
from tango import WebhookReceiver  # WebhookReceiver is exported from the top-level tango package
from tango.webhooks import generate_webhook_signature_header
import httpx

def test_my_handler_processes_entity_update():
    with WebhookReceiver(secret="test_secret").run() as rx:
        # Trigger whatever in your code-under-test should send a webhook
        # (e.g. a publisher, or in this case a manual POST).
        body = b'{"events":[{"event_type":"alerts.entity.match","alert_id":"ABC"}]}'
        header = generate_webhook_signature_header(body, "test_secret")
        httpx.post(rx.url, content=body, headers={"X-Tango-Webhook-Signature": header})

        assert len(rx.deliveries) == 1
        assert rx.deliveries[0].verified
        assert rx.deliveries[0].body_json["events"][0]["uei"] == "ABC"
```

`WebhookReceiver` options:

- `secret: str | Sequence[str] = ""` — shared secret, or several (new and old) during a rotation. Empty means "don't verify."
- `path: str = "/tango/webhooks"` — URL path to accept.
- `host: str = "127.0.0.1"` / `port: int = 0` — bind address. `0` lets the OS pick a free port.
- `forward_to: str | None = None` — mirror each delivery to a downstream URL.
- `max_history: int = 256` — cap on the in-memory `deliveries` deque.
- `on_delivery: Callable[[Delivery], None] | None = None` — fires for every recorded delivery, including signature-failed ones.
- `require_signature: bool | None = None` — override default (require iff `secret` is set).
- `tolerance: int = 300` — seconds the signed timestamp may differ from now.
- `allow_legacy_signature: bool = False` — also accept a valid deprecated `X-Tango-Signature` when `X-Tango-Webhook-Signature` is absent. A failing new header never falls back.

Each `Delivery` has: `received_at`, `path`, `signature_header` (the legacy `X-Tango-Signature`), `webhook_signature_header` (`X-Tango-Webhook-Signature`), `body_bytes`, `body_json`, `verified`, `signature_error` (the failure `reason`, or `None`), `remote_addr`, `forward_status`, `forward_error`.

### `simulate.sign` and `simulate.deliver`

`simulate.sign` is the offline counterpart — it produces the exact wire form a Tango delivery would have, so you can drive your handler from a unit test:

```python
from tango.webhooks import sign

signed = sign({"events": [{"event_type": "alerts.entity.match"}]}, secret="s")
assert signed.headers["X-Tango-Webhook-Signature"].startswith("t=")

# Use `signed.body` as the raw bytes and `signed.headers` directly:
response = my_app.test_client().post(
    "/webhooks", data=signed.body, headers=signed.headers
)
```

`simulate.deliver` does the same but POSTs the result to a URL — `WebhookReceiver` works as a target:

```python
from tango.webhooks import simulate
from tango import WebhookReceiver

with WebhookReceiver(secret="s").run() as rx:
    result = simulate.deliver(target_url=rx.url, payload={...}, secret="s")
    assert result.status_code == 200
```

---

## Common workflows

### "I'm starting fresh — set me up to receive entity updates"

```bash
export TANGO_API_KEY=...
# 1. Confirm event types
tango webhooks list-event-types
# 2. Stand up a tunnel so Tango can reach you
ngrok http 8011 &
# 3. Register your endpoint
tango webhooks endpoints create --name dev --url https://<id>.ngrok.io/tango/webhooks
# (save the `secret` from the response into TANGO_WEBHOOK_SECRET)
# 4. Create an alert via the SDK
python -c '
from tango import TangoClient
TangoClient().create_webhook_alert(
    name="entities", query_type="entity", filters={"uei": "<UEI>"}
)'
# 5. Run the listener pointed at your downstream handler
tango webhooks listen --port 8011 --secret $TANGO_WEBHOOK_SECRET \
  --forward-to http://localhost:4242/wh
# 6. Force a test delivery
tango webhooks trigger
```

### "I want to develop my handler offline"

You don't need a Tango account or any tunnel:

```bash
# Run the handler however you normally would on, e.g., :4242
tango webhooks listen --port 8011 --secret dev --forward-to http://127.0.0.1:4242/wh

# In another shell, drive it. Use Tango-shaped bodies if you have an API key:
tango webhooks simulate --secret dev --event-type alerts.entity.match \
  --to http://127.0.0.1:8011/tango/webhooks

# Or use a custom shape from a file (no API key required):
tango webhooks simulate --secret dev --payload-file ./fixtures/edge.json \
  --to http://127.0.0.1:8011/tango/webhooks
```

### "I want to test my handler in CI, no network"

In pytest, use `WebhookReceiver` and `simulate.deliver` together — both are pure-Python and don't talk to Tango:

```python
from tango.webhooks import simulate
from tango import WebhookReceiver

def test_handler_round_trip():
    with WebhookReceiver(secret="s").run() as rx:
        result = simulate.deliver(
            target_url=rx.url,
            payload={"events": [{"event_type": "alerts.entity.match", "alert_id": "X"}]},
            secret="s",
        )
        assert result.status_code == 200
        assert rx.deliveries[0].verified
```

### "I need to inspect what bytes Tango actually sends"

```bash
tango webhooks simulate --secret $TANGO_WEBHOOK_SECRET --event-type alerts.entity.match
# Prints { "delivered": false, "headers": {...}, "sent_payload": {...} }
```

This is the shape your handler will receive — including the exact `X-Tango-Webhook-Signature` value it should verify. `sign` stamps the current time; pass `timestamp=` for a fixed value, or several secrets to reproduce a delivery sent during a rotation overlap.

---

## Troubleshooting

**Signature always fails.** Verify on raw bytes, not on a re-serialized parsed body. The HMAC is over exact bytes; reformatting whitespace or reordering keys breaks it. Most web frameworks expose the raw body separately from a parsed JSON shortcut — use the raw one.

**Fails with `timestamp_out_of_tolerance`.** The receiver's clock is more than five minutes off, or you're replaying a captured delivery. Sync the clock; re-sign replayed fixtures with `sign(..., timestamp=...)` and pass a matching `now=` in tests.

**Listener rejects a delivery with `missing_header`.** The sender only set the deprecated `X-Tango-Signature`. Real Tango deliveries carry both headers; for an old sender, start the listener with `--allow-legacy-signature`.

**`tango: command not found`.** Install the extra: `pip install 'tango-python[webhooks]'`. The console script is registered only when `click` is available.

**Listener prints `WARNING: no --secret provided`.** You started `listen` without `--secret` and without `TANGO_WEBHOOK_SECRET` set. Every delivery will be accepted with `verified=False`. Useful for inspecting payloads when you don't have the secret yet, but unsafe in any shared environment.

**`fetch-sample` returns 401.** Set `TANGO_API_KEY` (or pass `--api-key`). `fetch-sample` reads from Tango's API.

**`endpoints create` returns 400 or "endpoint already exists".** Endpoint names are unique per user — if you've already created one with that `--name`, either pick a different name or use `endpoints list` to find the existing one and reuse it.

**`simulate --event-type X` fails with HTTP 4xx.** Tango doesn't recognize the event type. Run `list-event-types` to see the current list.

**`trigger` returns `success: false`.** Tango reached your endpoint but got a non-2xx response. Check `endpoint_url`, `status_code`, and `message` in the output, then look at your handler's logs; the API doesn't return your handler's response body.
