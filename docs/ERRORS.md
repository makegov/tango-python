# Error Handling

The SDK raises typed exceptions for HTTP errors and for shape-related failures. All exceptions are importable from `tango.exceptions` (and re-exported from the top-level `tango` package for the API errors).

For a compact reference of each class, see [`API_REFERENCE.md` § Error Handling](API_REFERENCE.md#error-handling). This guide covers the hierarchy, recovery patterns, and the shape-error classes that don't have a dedicated section there.

## Exception Hierarchy

```
TangoAPIError
├── TangoAuthError           (401 Unauthorized)
├── TangoNotFoundError       (404 Not Found)
├── TangoValidationError     (400 Bad Request)
├── TangoRateLimitError      (429 Too Many Requests)
├── TangoTimeoutError        (no response within the client's timeout)
└── ShapeError
    ├── ShapeValidationError    (invalid field names)
    ├── ShapeParseError         (invalid shape syntax)
    ├── TypeGenerationError     (dynamic type generation failure)
    └── ModelInstantiationError (model creation failure)
```

## API Errors

### TangoAPIError (base)

All API errors inherit from this class.

| Attribute | Type | Description |
|---|---|---|
| `status_code` | `int \| None` | HTTP status code |
| `response_data` | `dict` | Parsed response body (credentials redacted); `{}` when the body is empty or not JSON, such as a proxy's HTML error page |
| `message` | `str` | Human-readable error message |
| `detail` | `str \| None` | The API's explanation: the body's `detail`, or its `error` when it has no `detail` |
| `code` | `str \| None` | The API's stable error code, such as `tier_required` on a plan gate; `None` when the body has none |
| `issues` | `list[dict]` | One entry per rejected shape path, as `{path, reason}`; `[]` when the body has none |

```python
from tango import TangoClient
from tango.exceptions import TangoAPIError

client = TangoClient()

try:
    resp = client.list_contracts(limit=10)
except TangoAPIError as e:
    print(f"API error {e.status_code}: {e.message}")
```

### What the API sends today

Most error bodies are `{"error": "<message>"}`, which the SDK exposes as `detail`. Only a plan gate (`403`, `"code": "tier_required"`) carries a `code`, and only a shape error carries `issues`, each `{"path": ..., "reason": ...}`:

| Error | Body |
|---|---|
| Unknown query parameter (400) | `{"error": "Unknown query parameter: 'fiscal_yaer'. Did you mean: 'fiscal_yaer' -> 'fiscal_year'?"}` |
| Invalid shape (400) | `{"error": "Invalid shape", "issues": [{"path": "recipient.uie", "reason": "unknown_field"}], "available_fields": {...}}` |
| Plan gate (403) | `{"error": "This endpoint requires Small tier or above. Your current tier is Free.", "code": "tier_required", "required_tier": "Small", "current_tier": "Free", "upgrade_url": "..."}` |
| Not found (404) | ``{"error": "Unable to find contract matching `CONT_AWD_X`."}`` |
| Rate limited (429) | `{"detail": "Rate limit exceeded for burst. Please try again in 45 seconds.", "wait_in_seconds": 45}` |

A `code` on every error, and `issues` with `location` and `suggestion` for rejected query parameters, arrive with makegov/tango#4385. Until then, branch on `code` only for `tier_required`, and treat `issues` as possibly empty.

### TangoAuthError (401)

Raised when the API key is missing, invalid, or expired.

```python
from tango.exceptions import TangoAuthError

try:
    client = TangoClient(api_key="invalid-key")
    client.list_contracts(limit=1)
except TangoAuthError:
    print("Check your API key")
```

### TangoNotFoundError (404)

Raised when a resource doesn't exist.

```python
from tango.exceptions import TangoNotFoundError

try:
    entity = client.get_entity("INVALID_UEI")
except TangoNotFoundError:
    print("Entity not found")
```

### TangoValidationError (400)

Raised for invalid request parameters (bad date format, unknown filter, invalid shape, etc.). `detail` carries the API's message; a shape error also lists each rejected path in `issues`.

```python
from tango.exceptions import TangoValidationError

try:
    resp = client.list_contracts(award_date_gte="2026-13-01", limit=10)
except TangoValidationError as e:
    print(e.detail)
    for issue in e.issues:
        print(f"{issue['path']}: {issue['reason']}")
```

### TangoRateLimitError (429)

Raised when you exceed rate limits. Includes retry information.

| Attribute | Type | Description |
|---|---|---|
| `wait_in_seconds` | `int \| None` | Seconds to wait before retrying |
| `detail` | `str \| None` | Human-readable rate limit message |
| `limit_type` | `str \| None` | `"burst"`, `"daily"`, or `"premium_daily"` (a per-feature daily cap) |

```python
import time
from tango.exceptions import TangoRateLimitError

try:
    resp = client.list_contracts(limit=10)
except TangoRateLimitError as e:
    if e.wait_in_seconds:
        print(f"Rate limited ({e.limit_type}). Retrying in {e.wait_in_seconds}s...")
        time.sleep(e.wait_in_seconds)
        resp = client.list_contracts(limit=10)
```

> **Note:** The client retries a GET that gets a 429 only when the wait is 10 seconds or less (see [Retry Semantics](CLIENT.md#retry-semantics)). A longer wait, such as a daily limit, raises this error at once, so handling it is up to you. See the [Rate Limits guide](https://docs.makegov.com/guides/patterns/rate-limits/) for strategies.

### TangoTimeoutError

Raised when a request gets no response within the client's `timeout` (30 seconds unless you pass `TangoClient(timeout=...)`). `status_code` is `None`. Other transport failures, such as a refused connection, raise a plain `TangoAPIError` with `status_code=None`.

```python
from tango.exceptions import TangoTimeoutError

try:
    resp = client.list_contracts(limit=100)
except TangoTimeoutError:
    resp = client.list_contracts(limit=25)
```

## Shape Errors

These are raised when there's a problem with the response shaping configuration, not the API itself. See [`SHAPES.md`](SHAPES.md) for shape syntax.

### ShapeValidationError

Raised when a shape string references field names that don't exist on the model.

```python
from tango.exceptions import ShapeValidationError

try:
    resp = client.list_contracts(shape="key,piid,nonexistent_field", limit=1)
except ShapeValidationError as e:
    print(f"Invalid shape: {e}")
    print(f"Shape string: {e.shape}")
```

### ShapeParseError

Raised when the shape string has invalid syntax (unbalanced parentheses, etc.).

| Attribute | Type | Description |
|---|---|---|
| `shape` | `str` | The invalid shape string |
| `position` | `int \| None` | Character position where parsing failed |

### TypeGenerationError

Raised when the SDK fails to generate a dynamic TypedDict for a shaped response.

### ModelInstantiationError

Raised when the SDK fails to create a model instance from API data.

| Attribute | Type | Description |
|---|---|---|
| `field_name` | `str \| None` | Field that caused the failure |
| `expected_type` | `type \| None` | Expected Python type |
| `actual_value` | `Any` | Value that couldn't be coerced |

## Catching Everything

To handle any SDK-raised error in one place, catch `TangoAPIError` and `ShapeError` (or just `Exception` at the outermost boundary):

```python
from tango.exceptions import TangoAPIError, ShapeError

try:
    resp = client.list_contracts(shape="key,piid", limit=10)
except TangoAPIError as e:
    # HTTP-layer problems (auth, rate limit, validation, etc.)
    print(f"API error {e.status_code}: {e.message}")
except ShapeError as e:
    # Shape-string or model-construction problems
    print(f"Shape error: {e}")
```
