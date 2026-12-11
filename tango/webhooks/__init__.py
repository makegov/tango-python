"""Tango webhooks: signature helpers and developer tooling.

The signing helpers (:func:`verify_webhook_signature` and friends) are pure stdlib and importable from a default `pip install tango-python`. The CLI (`tango webhooks ...`) and the in-process :class:`~tango.webhooks.receiver.WebhookReceiver` ship with the `tango-python[webhooks]` extra.
"""

from tango.webhooks.signing import (
    DEFAULT_TOLERANCE_SECONDS,
    LEGACY_SIGNATURE_HEADER,
    SIGNATURE_HEADER,
    SIGNATURE_PREFIX,
    WEBHOOK_SIGNATURE_HEADER,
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
from tango.webhooks.simulate import SignedRequest, sign

__all__ = [
    "DEFAULT_TOLERANCE_SECONDS",
    "LEGACY_SIGNATURE_HEADER",
    "ParsedWebhookSignature",
    "SIGNATURE_HEADER",
    "SIGNATURE_PREFIX",
    "SignatureHeaderMalformedError",
    "SignatureHeaderMissingError",
    "SignatureMismatchError",
    "SignatureTimestampError",
    "SignedRequest",
    "WEBHOOK_SIGNATURE_HEADER",
    "WebhookSignatureError",
    "generate_signature",
    "generate_timestamped_signature",
    "generate_webhook_signature_header",
    "parse_signature_header",
    "parse_webhook_signature_header",
    "sign",
    "verify_signature",
    "verify_webhook_signature",
]
