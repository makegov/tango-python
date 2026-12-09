"""Tango API exceptions"""

import re
from typing import Any

# The API names the tripped rate in its 429 detail: "Rate limit exceeded for daily. Please try again in 16 hours, 58 minutes."
_RATE_NAME = re.compile(r"exceeded for ([\w-]+)", re.IGNORECASE)
_LIMIT_TYPES = {"daily": "daily", "burst": "burst", "premium_daily": "premium_daily"}


class TangoAPIError(Exception):
    """Base exception for Tango API errors"""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        response_data: dict[str, Any] | None = None,
    ):
        self.message = message
        self.status_code = status_code
        self.response_data = response_data or {}
        super().__init__(self.message)

    @property
    def detail(self) -> str | None:
        """The API's human-readable explanation: the body's `detail`, or its `error` when it has no `detail`, which is how most errors arrive today."""
        for key in ("detail", "error"):
            val = self.response_data.get(key)
            if isinstance(val, str):
                return val
        return None

    @property
    def code(self) -> str | None:
        """The API's stable machine-readable error code, such as `tier_required` on a plan gate; `None` when the body has none, as most do today."""
        val = self.response_data.get("code")
        return val if isinstance(val, str) else None

    @property
    def issues(self) -> list[dict[str, Any]]:
        """Structured issues from the API response, one per rejected parameter or shape path; `[]` when the body has none.

        Today only a shape error sends them, each as `{"path": "recipient.uie", "reason": "unknown_field"}`.

        Later API releases add `location` and `suggestion`, and send them for rejected query parameters too.
        """
        val = self.response_data.get("issues")
        if not isinstance(val, list):
            return []
        return [item for item in val if isinstance(item, dict)]


class TangoAuthError(TangoAPIError):
    """Authentication error"""

    pass


class TangoNotFoundError(TangoAPIError):
    """Resource not found error"""

    pass


class TangoValidationError(TangoAPIError):
    """Request validation error"""

    @property
    def available_fields(self) -> dict[str, Any] | None:
        """The endpoint's valid field set, when the API includes one."""
        val = self.response_data.get("available_fields")
        return val if isinstance(val, dict) else None


class TangoAttachmentLinkError(TangoValidationError):
    """The requested attachment is an external link, not a stored document, so there is nothing to download."""

    @property
    def url(self) -> str | None:
        """The external link the entry points at."""
        val = self.response_data.get("url")
        return val if isinstance(val, str) else None


class TangoRateLimitError(TangoAPIError):
    """Rate limit exceeded error"""

    @property
    def wait_in_seconds(self) -> int | None:
        """Seconds to wait before retrying, from API response."""
        val = self.response_data.get("wait_in_seconds")
        if val is not None:
            try:
                return int(val)
            except (ValueError, TypeError):
                return None
        return None

    @property
    def limit_type(self) -> str | None:
        """Which limit was hit, parsed from detail.

        `"daily"` or `"burst"` for the account's own caps, or `"premium_daily"` for a per-feature daily cap
        (currently the CALC labor-rate endpoints). `None` when the detail names no limit the SDK recognizes.
        """
        d = self.detail
        if not d:
            return None
        match = _RATE_NAME.search(d)
        if match:
            return _LIMIT_TYPES.get(match.group(1).lower())
        # Exact words only: "minute" and "day" also appear in the wait text ("9 hours, 14 minutes"), so they can't identify the limit.
        lower = d.lower()
        if re.search(r"\bdaily\b", lower):
            return "daily"
        if re.search(r"\bburst\b", lower):
            return "burst"
        return None


class TangoTimeoutError(TangoAPIError):
    """The request got no response within the client's `timeout`. `status_code` is `None` because nothing came back."""

    pass


class ShapeError(TangoAPIError):
    """Base exception for shape-related errors"""

    pass


class ShapeValidationError(ShapeError):
    """Shape validation error

    Raised when a shape string contains invalid field names or structure
    that doesn't match the model schema.
    """

    def __init__(self, message: str, shape: str | None = None):
        super().__init__(message)
        self.shape = shape


class ShapeParseError(ShapeError):
    """Shape parsing error

    Raised when a shape string has invalid syntax and cannot be parsed.
    """

    def __init__(self, message: str, shape: str, position: int | None = None):
        super().__init__(message)
        self.shape = shape
        self.position = position


class TypeGenerationError(ShapeError):
    """Error during dynamic type generation

    Raised when the system cannot generate a dynamic type from a shape specification.
    """

    pass


class ModelInstantiationError(ShapeError):
    """Error during model instance creation

    Raised when creating a typed model instance from API response data fails.
    """

    def __init__(
        self,
        message: str,
        field_name: str | None = None,
        expected_type: type | None = None,
        actual_value: Any = None,
    ):
        super().__init__(message)
        self.field_name = field_name
        self.expected_type = expected_type
        self.actual_value = actual_value
