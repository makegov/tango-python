### Breaking

- **`WebhookReceiver` and `tango webhooks listen` verify `X-Tango-Webhook-Signature` by default**: a delivery carrying only `X-Tango-Signature` now gets a 401 unless `allow_legacy_signature=True` (`--allow-legacy-signature`), which applies only when the new header is absent, never when it is present but fails. A tolerance of zero or less raises `ValueError` at construction. Real Tango deliveries carry both headers.

### Added

- **`verify_webhook_signature` verifies the new `X-Tango-Webhook-Signature` header**: `t=<unix>,v1=<hex>[,v1=<hex>]`, an HMAC-SHA256 over `"<t>." + raw body`, so a captured delivery stops verifying after the tolerance (default 300 seconds, configurable). It accepts a list of secrets for rotation, compares in constant time, and raises a `WebhookSignatureError` subclass with a stable `reason` per failure. `parse_webhook_signature_header`, `generate_webhook_signature_header`, and `generate_timestamped_signature` ship alongside it. Needs the Tango API that sends the header (API 5.22.0).
- **`TangoClient.rotate_webhook_endpoint_secret(endpoint_id, overlap_hours=...)` and `tango webhooks endpoints rotate-secret`**: issue a new signing secret, returned once, while the old one keeps signing for the overlap.
- **`WebhookEndpoint.previous_secret_expires_at`**: when a rotated-out secret stops signing.
- **`WebhookReceiver` and `tango webhooks listen` take `tolerance` and `allow_legacy_signature`, and `secret` accepts a list**: `Delivery` gains `webhook_signature_header` and `signature_error`.

### Changed

- **`simulate.sign`, `simulate.deliver`, and `tango webhooks simulate` send both signature headers**: `SignedRequest` and `SimulationResult` gain `webhook_signature`, and `sign` takes `timestamp=` and a list of secrets.
- **`WebhookEndpoint.secret` is set only by create and rotation**: Tango stops returning it from endpoint list, get, and update.

### Deprecated

- **`verify_signature` and the body-only `X-Tango-Signature` header**: it carries no timestamp, so a captured delivery verifies forever. `verify_signature` still works but emits a `DeprecationWarning`; migrate to `verify_webhook_signature` (see `docs/WEBHOOKS.md`). Tango stops sending the header in API v6.1.0 (January 2027).
