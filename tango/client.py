"""Tango API Client"""

import inspect
import math
import os
import re
import time
import warnings
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from types import GenericAlias
from typing import Any, Concatenate, Literal, cast, get_args, overload
from urllib.parse import parse_qs, quote, urljoin, urlparse

import httpx

from tango.exceptions import (
    TangoAPIError,
    TangoAttachmentLinkError,
    TangoAuthError,
    TangoNotFoundError,
    TangoRateLimitError,
    TangoTimeoutError,
    TangoValidationError,
)
from tango.models import (
    IDV,
    OTA,
    OTIDV,
    PSC,
    Agency,
    ApiKey,
    AssistanceAward,
    AssistanceAwardListing,
    AssistanceListing,
    AssistanceTransaction,
    AwardAnnouncement,
    AwardTransaction,
    BudgetAccount,
    BudgetAccountPage,
    BudgetAccountQuarter,
    BudgetAccountRecipient,
    BusinessType,
    CommaJoined,
    Contract,
    ContractAppeal,
    Department,
    DibbsAward,
    DibbsRfp,
    DibbsRfq,
    EbuyAccess,
    EbuyOpportunity,
    EbuyRequest,
    Entity,
    EntityBudgetFlow,
    EntityBudgetFlowPage,
    Exclusion,
    FederalRegisterDocument,
    Forecast,
    Grant,
    GsaElibraryContract,
    ITDashboardInvestment,
    Lcat,
    Location,
    MasSin,
    MetricsResponse,
    Naics,
    Notice,
    Office,
    Opportunity,
    Organization,
    PaginatedResponse,
    PipeJoined,
    Protest,
    RateLimitInfo,
    RepeatedKey,
    ResolveCandidate,
    ResolveResult,
    SbirSolicitation,
    SbirTopic,
    SearchFilters,
    ShapeConfig,
    SledCoverage,
    SledForecast,
    SledOpportunity,
    SledOpportunityRevision,
    Subaward,
    Subgrant,
    ValidateResult,
    Vehicle,
    VersionInfo,
    WebhookAlert,
    WebhookEndpoint,
    WebhookEventType,
    WebhookEventTypesResponse,
    WebhookSampleDelivery,
    WebhookSamplePayloadAllResponse,
    WebhookSamplePayloadResponse,
    WebhookSamplePayloadSingleResponse,
    WebhookTestDeliveryResult,
)
from tango.shapes import (
    ModelFactory,
    ShapedModel,
    ShapeParser,
    TypeGenerator,
    build_parser_registry_from_client,
)
from tango.shapes.factory import parse_date, parse_datetime, parse_decimal, parse_int

_DEFAULT_BASE_URL = "https://tango.makegov.com"

# The API's flattening separator. `joiner` goes out only when the caller picks another.
_DEFAULT_JOINER = "."

# Field names are letters, digits, and single underscores (Django forbids `__`), so a joiner of only these is ambiguous unless it holds `__`.
_FIELD_NAME_CHARS = re.compile(r"[A-Za-z0-9_]+")

# Where `_request` stores a list response's `X-Results-CountType` header so each `PaginatedResponse` reads its own, not the shared `last_response_headers`.
_COUNT_TYPE_KEY = "_tango_count_type"


def _is_value_list(value: object) -> bool:
    """A sequence of values, such as a list or tuple; a string is one value even though it is a `Sequence`."""
    return isinstance(value, Sequence) and not isinstance(value, str | bytes)


def _joined(value: str | Sequence[str | int] | None, separator: str) -> str | None:
    """A typed filter's wire value: a list or tuple joins on `separator`, a string goes as given."""
    if value is None or isinstance(value, str):
        return value
    if not _is_value_list(value) or not value:
        raise TangoValidationError(f"Expected a string or a non-empty list, got {value!r}")
    if not all(isinstance(item, str | int) and not isinstance(item, bool) for item in value):
        raise TangoValidationError(f"Expected a list of strings, got {value!r}")
    return separator.join(map(str, value))


def _segment(value: object) -> str:
    """A caller's value as one escaped URL path segment; raises `TangoValidationError` for one that could change the route."""
    text = str(value)
    # Escaping can't contain these: the API decodes `%2F` before routing, and URL joining drops empty and dot segments.
    if "/" in text or text in ("", ".", ".."):
        raise TangoValidationError(f"Not a valid path value: {text!r}")
    return quote(text, safe="")


def _pipe(value: str | Sequence[str] | None) -> str | None:
    """A filter the API ORs from `a|b`: a list joins with `|`."""
    return _joined(value, "|")


def _comma(value: str | Sequence[str | int] | None) -> str | None:
    """A filter the API reads from `a,b` (`*__in`, `group_by`, multi-field `ordering`): a list joins with commas."""
    return _joined(value, ",")


def _repeated(value: Sequence[str]) -> list[str]:
    """A filter the API reads from repeated `key=value` pairs: httpx sends a list that way."""
    if not _is_value_list(value) or not value or not all(isinstance(v, str) for v in value):
        raise TangoValidationError(
            f"Expected a string or a non-empty list of strings, got {value!r}"
        )
    return list(value)


# Query params a passthrough can't carry, because a typed argument owns them.
_PAGING_PARAMS = ("page", "cursor", "limit")
_SHAPING_PARAMS = ("shape", "flat", "flat_lists", "joiner")


def _scalar_param(method: str, key: str, value: str | int | float | bool) -> str:
    """One passthrough value as it goes on the wire: a bool as `true` or `false`, a number as its plain decimal string."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if not math.isfinite(value):
            raise TangoValidationError(
                f"{method}() can't send `{key}={value!r}`: not a finite number"
            )
        # `repr` is the shortest exact form; the `f` format drops its exponent (`1e-07` -> `0.0000001`).
        return format(Decimal(repr(value)), "f")
    return str(value)


def _passthrough(method: str, extra: dict[str, Any]) -> dict[str, str | list[str]]:
    """Check and encode a method's passthrough query params.

    A paging or shaping param raises, so a passthrough can't override the page an iterator asks for.
    A string, integer, float, or bool goes out as its wire string; a list raises unless wrapped in `PipeJoined`, `CommaJoined`, or `RepeatedKey`.
    """
    params: dict[str, str | list[str]] = {}
    for key, value in extra.items():
        if value is None:
            continue
        if key in _PAGING_PARAMS or key in _SHAPING_PARAMS:
            raise TangoValidationError(
                f"{method}() can't take `{key}` as a passthrough filter; use its `{key}` argument, or leave it to the iterator"
                if key in _PAGING_PARAMS
                else f"{method}() can't take `{key}` as a passthrough filter; use its `{key}` argument"
            )
        if isinstance(value, PipeJoined | CommaJoined | RepeatedKey):
            params[key] = value.encode()
        elif isinstance(value, str | int | float | bool):
            params[key] = _scalar_param(method, key, value)
        else:
            raise TangoValidationError(
                f"{method}() can't send `{key}={value!r}`: pass a string, number, or bool, or wrap several values in PipeJoined, CommaJoined, or RepeatedKey to say how the API reads them"
            )
    return params


_RETRYABLE_METHODS = frozenset({"GET", "HEAD"})
# Failures after the request may have left: a timeout, a dropped or refused connection, a malformed response.
_RETRYABLE_ERRORS = (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)
_BACKOFF_BASE_SECONDS = 0.25
_MAX_RETRY_WAIT_SECONDS = 10.0
_sleep = time.sleep


def _backoff(attempt: int) -> float:
    """Exponential backoff before retry `attempt` (0-based): 0.25 s, 0.5 s, 1 s, …, capped at 10 s."""
    return min(_BACKOFF_BASE_SECONDS * 2.0**attempt, _MAX_RETRY_WAIT_SECONDS)


def _seconds(value: Any) -> float | None:
    """A non-negative wait in seconds from a body number or a `Retry-After` header (seconds or an HTTP date), else `None`."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        return float(value) if value >= 0 else None
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - datetime.now(UTC)).total_seconds()
    return max(seconds, 0.0)


def _retry_delay(response: httpx.Response, attempt: int) -> float | None:
    """How long to wait before retrying a GET that got `response`, or `None` when it shouldn't be retried.

    Retries 408 and 5xx with backoff, honoring a `Retry-After` of up to 10 s, and a 429 only when the server's wait is 10 s or less.
    """
    status = response.status_code
    if response.is_success:
        return None
    retry_after = _seconds(response.headers.get("Retry-After"))
    if status == 429:
        wait = _seconds(_error_body(response).get("wait_in_seconds"))
        wait = retry_after if wait is None else wait
        return wait if wait is not None and wait <= _MAX_RETRY_WAIT_SECONDS else None
    if status == 408 or status >= 500:
        if retry_after is not None and retry_after <= _MAX_RETRY_WAIT_SECONDS:
            return retry_after
        return _backoff(attempt)
    return None


type _JSON = dict[str, Any] | list[Any] | str | int | float | bool | None


def _sample_delivery(delivery: dict[str, Any]) -> WebhookSampleDelivery:
    """A sample delivery with its `timestamp` parsed, as a live delivery's would be."""
    return cast(
        WebhookSampleDelivery, {**delivery, "timestamp": parse_datetime(delivery.get("timestamp"))}
    )


def _json_object(data: _JSON) -> dict[str, Any]:
    """`data` when it is a JSON object; any other JSON value raises, since only `list_api_keys()` reads a bare array."""
    if isinstance(data, dict):
        return data
    raise TangoAPIError(f"Expected a JSON object from the API, got {type(data).__name__}")


def _transport_error(error: httpx.HTTPError) -> TangoAPIError:
    """The SDK error for a request that got no HTTP response."""
    if isinstance(error, httpx.TimeoutException):
        return TangoTimeoutError(f"Request timed out: {error}")
    return TangoAPIError(f"Request failed: {error}")


def _error_body(response: httpx.Response) -> dict[str, Any]:
    """The JSON object an error response carries, or {} for an empty, non-JSON (a proxy's HTML page) or non-object body."""
    try:
        data = response.json() if response.content else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _error_reason(error_data: dict[str, Any]) -> str | None:
    """The server's own explanation from an error body, e.g. why a 403 refused the request.

    The API sends either ``{"detail": "..."}`` or a structured body such as a tier gate's ``{"error": "...", "code": "tier_required", ...}``, sometimes nested under ``detail``.
    """
    for body in (error_data, error_data.get("detail")):
        if isinstance(body, str) and body:
            return body
        if isinstance(body, dict):
            for key in ("error", "message", "detail"):
                value = body.get(key)
                if isinstance(value, str) and value:
                    return value
    return None


def _upstream_warnings(data: dict[str, Any]) -> list[str] | None:
    """A list response's top-level `upstream_warnings`, or `None` when it sends none."""
    warnings = data.get("upstream_warnings")
    if not isinstance(warnings, list) or not warnings:
        return None
    return [str(warning) for warning in warnings]


def _next_token(next_url: str | None, param: str) -> str | None:
    """The `page` or `cursor` value in a list response's `next` URL, or `None` on the last page."""
    if not next_url:
        return None
    values = parse_qs(urlparse(next_url).query).get(param)
    return values[0] if values else None


def _iterator[**P, T](
    list_method: Callable[Concatenate["TangoClient", P], PaginatedResponse[T]],
    paging: Literal["page", "cursor"],
) -> Callable[Concatenate["TangoClient", P], Iterator[T]]:
    """Build an `iterate_*` method over `list_method`: same arguments, yielding every row and following each page's `next`."""
    signature = inspect.signature(list_method)
    list_name = list_method.__name__
    fetch: Callable[..., PaginatedResponse[T]] = list_method
    row_type = next(iter(get_args(signature.return_annotation)), Any)

    def iterate(self: "TangoClient", *args: P.args, **kwargs: P.kwargs) -> Iterator[T]:
        bound = signature.bind(self, *args, **kwargs)
        seen: set[str] = set()
        while True:
            page = fetch(*bound.args, **bound.kwargs)
            yield from page.results
            token = _next_token(page.next, paging)
            if token is None or token in seen:
                return
            seen.add(token)
            bound.arguments[paging] = int(token) if paging == "page" else token

    name = "iterate_" + list_name.removeprefix("list_").removeprefix("get_")
    iterate.__name__ = name
    iterate.__qualname__ = f"TangoClient.{name}"
    iterate.__doc__ = f"Yield every row of `{list_name}()` across pages, following each `next`. Same arguments; `{paging}` sets the start."
    vars(iterate)["__signature__"] = signature.replace(
        return_annotation=GenericAlias(Iterator, (row_type,))
    )
    return iterate


# Funding-organization keys the metrics endpoints accept in `group_by`.
MetricsGroupBy = Literal["agency", "department"]

# What a shaped call sends when the caller passes no `shape`: the route's `ShapeConfig` preset, or no shape so the API applies its own default.
DefaultShapeMode = Literal["minimal", "api_default"]
DEFAULT_SHAPE_MODES: tuple[DefaultShapeMode, ...] = ("minimal", "api_default")


class TangoClient:
    """Tango API Client"""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        user_agent: str | None = None,
        extra_headers: dict[str, str] | None = None,
        *,
        timeout: float | httpx.Timeout = 30.0,
        retries: int = 3,
        default_shape_mode: DefaultShapeMode = "minimal",
    ):
        """
        Initialize the Tango API client

        Args:
            api_key: API key for authentication. If not provided, will attempt to load from
                    TANGO_API_KEY environment variable.
            base_url: Base URL for the API; defaults to the TANGO_BASE_URL environment variable, then https://tango.makegov.com.
            user_agent: User-Agent header value; defaults to `tango-python/<version>`, so the API can tell this SDK's requests apart.
            extra_headers: Additional headers to include in every request.
            timeout: Seconds to wait on each request before giving up, or an `httpx.Timeout` for per-phase limits. Defaults to 30.
            retries: GET retries after a timeout, connection error, 408, 5xx, or a 429 whose wait is 10 s or less; 0 disables. Defaults to 3.
            default_shape_mode: What a shaped call with no `shape` sends: `"minimal"` (the default), the route's `ShapeConfig` preset; `"api_default"`, none.
        """
        if retries < 0:
            raise ValueError("retries must be 0 or more")
        if default_shape_mode not in DEFAULT_SHAPE_MODES:
            raise ValueError(
                f"default_shape_mode must be one of {', '.join(map(repr, DEFAULT_SHAPE_MODES))}"
            )
        self.retries = retries
        self.default_shape_mode = default_shape_mode
        # Load API key from environment if not provided
        self.api_key = api_key or os.getenv("TANGO_API_KEY")
        self.base_url = (base_url or os.getenv("TANGO_BASE_URL") or _DEFAULT_BASE_URL).rstrip("/")

        # Build headers
        headers = {}
        if self.api_key:
            headers["X-API-KEY"] = self.api_key
        from tango import __version__

        headers["User-Agent"] = user_agent or f"tango-python/{__version__}"
        if extra_headers:
            headers.update(extra_headers)

        self.client = httpx.Client(headers=headers, timeout=timeout)
        self._last_rate_limit_info: RateLimitInfo | None = None
        self._last_response_headers: httpx.Headers | None = None

        # Use hardcoded sensible defaults
        cache_size = 100

        # Initialize components
        self._shape_parser = ShapeParser(cache_enabled=True)
        self._type_generator = TypeGenerator(cache_enabled=True, cache_size=cache_size)

        # Build parser registry from client methods
        parser_registry = build_parser_registry_from_client(self)

        # Initialize model factory
        self._model_factory = ModelFactory(
            type_generator=self._type_generator,
            parsers=parser_registry,
        )

    # ============================================================================
    # Core HTTP Request Utilities
    # ============================================================================

    @property
    def rate_limit_info(self) -> RateLimitInfo | None:
        """Rate limit info from the most recent API response."""
        return self._last_rate_limit_info

    @property
    def last_response_headers(self) -> httpx.Headers | None:
        """Full HTTP headers from the most recent API response."""
        return self._last_response_headers

    @staticmethod
    def _parse_rate_limit_headers(headers: httpx.Headers) -> RateLimitInfo:
        """Extract rate limit info from response headers."""

        def _int_or_none(val: str | None) -> int | None:
            if val is None:
                return None
            try:
                return int(val)
            except (ValueError, TypeError):
                return None

        return RateLimitInfo(
            limit=_int_or_none(headers.get("X-RateLimit-Limit")),
            remaining=_int_or_none(headers.get("X-RateLimit-Remaining")),
            reset=_int_or_none(headers.get("X-RateLimit-Reset")),
            daily_limit=_int_or_none(headers.get("X-RateLimit-Daily-Limit")),
            daily_remaining=_int_or_none(headers.get("X-RateLimit-Daily-Remaining")),
            daily_reset=_int_or_none(headers.get("X-RateLimit-Daily-Reset")),
            burst_limit=_int_or_none(headers.get("X-RateLimit-Burst-Limit")),
            burst_remaining=_int_or_none(headers.get("X-RateLimit-Burst-Remaining")),
            burst_reset=_int_or_none(headers.get("X-RateLimit-Burst-Reset")),
        )

    def _request(
        self,
        method: str,
        endpoint: str,
        params: dict[str, Any] | None = None,
        json_data: dict[str, Any] | None = None,
    ) -> _JSON:
        """Make an API request and return the JSON it answered with, `{}` for an empty body."""
        url = urljoin(f"{self.base_url}/", endpoint.lstrip("/"))
        response = self._send(method, url, params=params, json=json_data)
        self._last_response_headers = response.headers
        self._last_rate_limit_info = self._parse_rate_limit_headers(response.headers)

        self._raise_for_status(response)

        data = response.json() if response.content else {}
        count_type = response.headers.get("X-Results-CountType")
        if isinstance(count_type, str) and isinstance(data, dict) and "count" in data:
            data[_COUNT_TYPE_KEY] = count_type.lower()
        return data

    def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """Send one request, retrying a GET per the client's retry policy; a transport failure that outlasts it raises the SDK error."""
        retryable = method.upper() in _RETRYABLE_METHODS
        attempt = 0
        while True:
            try:
                response = self.client.request(method=method, url=url, **kwargs)
            except httpx.HTTPError as e:
                if retryable and attempt < self.retries and isinstance(e, _RETRYABLE_ERRORS):
                    _sleep(_backoff(attempt))
                    attempt += 1
                    continue
                raise _transport_error(e) from e
            delay = (
                _retry_delay(response, attempt) if retryable and attempt < self.retries else None
            )
            if delay is None:
                return response
            _sleep(delay)
            attempt += 1

    def _raise_for_status(self, response: httpx.Response) -> None:
        """Raise the SDK exception matching a non-success response; return quietly on success."""
        if response.status_code == 401:
            raise TangoAuthError(
                "Invalid API key or authentication required",
                response.status_code,
                _error_body(response),
            )
        elif response.status_code == 404:
            raise TangoNotFoundError(
                "Resource not found", response.status_code, _error_body(response)
            )
        elif response.status_code == 400:
            error_data = _error_body(response)
            error_msg = "Invalid request parameters"
            detail = (
                error_data.get("detail") or error_data.get("message") or error_data.get("error")
            )
            if detail:
                error_msg = f"Invalid request parameters: {detail}"
            issues = error_data.get("issues")
            if isinstance(issues, list):
                rejected = [
                    f"{issue['path']} ({issue['reason']})"
                    if issue.get("reason")
                    else str(issue["path"])
                    for issue in issues
                    if isinstance(issue, dict) and issue.get("path")
                ]
                if rejected:
                    error_msg = f"{error_msg}: {', '.join(rejected)}"
            raise TangoValidationError(
                error_msg,
                response.status_code,
                error_data,
            )
        elif response.status_code == 429:
            error_data = _error_body(response)
            detail = error_data.get("detail")
            raise TangoRateLimitError(
                detail if isinstance(detail, str) and detail else "Rate limit exceeded",
                response.status_code,
                error_data,
            )
        elif not response.is_success:
            error_data = _error_body(response)
            reason = _error_reason(error_data)
            message = f"API request failed with status {response.status_code}"
            raise TangoAPIError(
                f"{message}: {reason}" if reason else message,
                response.status_code,
                error_data,
            )

    def _get(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Make a GET request to an endpoint that answers with a JSON object"""
        return _json_object(self._request("GET", endpoint, params=params))

    def _post(
        self,
        endpoint: str,
        json_data: dict[str, Any] | None = None,
        *,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a POST request.

        Accepts either ``json_data`` (positional) or ``json=`` (keyword) for
        backward compatibility with internal callers and docs examples.
        Passing both raises ``TangoValidationError`` rather than silently
        picking one — that ambiguity would hide caller bugs.
        """
        if json_data is not None and json is not None:
            raise TangoValidationError("_post: pass `json_data` or `json`, not both.")
        body = json_data if json_data is not None else json
        if body is None:
            body = {}
        return _json_object(self._request("POST", endpoint, json_data=body))

    def _patch(
        self,
        endpoint: str,
        json_data: dict[str, Any] | None = None,
        *,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Make a PATCH request.

        Accepts either ``json_data`` (positional) or ``json=`` (keyword) for
        backward compatibility with internal callers and docs examples.
        Passing both raises ``TangoValidationError`` rather than silently
        picking one — that ambiguity would hide caller bugs.
        """
        if json_data is not None and json is not None:
            raise TangoValidationError("_patch: pass `json_data` or `json`, not both.")
        body = json_data if json_data is not None else json
        if body is None:
            body = {}
        return _json_object(self._request("PATCH", endpoint, json_data=body))

    def _delete(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Make a DELETE request"""
        return _json_object(self._request("DELETE", endpoint, params=params))

    # ============================================================================
    # Shape Parsing Utilities
    # ============================================================================

    def _default_shape(self, shape: str | None, preset: str) -> str:
        """The shape a call sends: the caller's own (`""` being the API's default), else `preset` in `minimal` mode and `""` in `api_default` mode."""
        if shape is not None:
            return shape
        return preset if self.default_shape_mode == "minimal" else ""

    @staticmethod
    def _apply_shaping(
        params: dict[str, Any], shape: str | None, flat: bool, flat_lists: bool, joiner: str
    ) -> None:
        """Add the shaping params to a request. `flat`, `flat_lists`, and `joiner` go out with or without a shape: the API flattens its own default fields too."""
        if not joiner or (_FIELD_NAME_CHARS.fullmatch(joiner) and "__" not in joiner):
            raise TangoValidationError(
                f"joiner={joiner!r} can occur inside a field name, so flat keys couldn't be split back apart; use punctuation such as '.', '/', or '__'"
            )
        if joiner != _DEFAULT_JOINER and not flat:
            raise TangoValidationError(
                f"joiner={joiner!r} only applies with flat=True, which joins nested keys"
            )
        if shape:
            params["shape"] = shape
        if flat:
            params["flat"] = "true"
            if joiner and joiner != _DEFAULT_JOINER:
                params["joiner"] = joiner
        if flat_lists:
            params["flat_lists"] = "true"

    def _parse_response_with_shape(
        self,
        data: dict[str, Any],
        shape: str,
        base_model: type,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """
        Parse API response using dynamic model generation

        Args:
            data: Raw API response data (dictionary)
            shape: Shape string specifying fields to include
            base_model: Base static model class (e.g., Contract, Agency)
            flat: Whether the response is flattened with dot notation
            flat_lists: Whether arrays are flattened with indexed keys

        Returns:
            Instance of dynamically generated type with parsed data

        Raises:
            ShapeError: If shape parsing or validation fails
            TypeGenerationError: If type generation fails
            ModelInstantiationError: If instance creation fails
        """
        # No shape went out, so the API sent its own default fields; hand them back as the plain dict, unflattened like a shaped one.
        if not shape:
            return self._unflatten_response(data, joiner=joiner) if flat else data

        # Parse shape string
        shape_spec = self._shape_parser.parse(shape)
        shape_spec.is_flat = flat
        shape_spec.is_flat_lists = flat_lists

        # Validate shape against model
        self._shape_parser.validate(shape_spec, base_model)

        # Generate dynamic type
        dynamic_type = self._type_generator.generate_type(
            shape_spec=shape_spec,
            base_model=base_model,
            type_name=f"{base_model.__name__}Shaped",
        )

        # Unflatten if necessary
        if flat:
            data = self._unflatten_response(data, joiner=joiner)

        # Create typed instance
        return self._model_factory.create_instance(
            data=data,
            shape_spec=shape_spec,
            base_model=base_model,
            dynamic_type=dynamic_type,
        )

    def _unflatten_response(self, data: dict[str, Any], joiner: str = ".") -> dict[str, Any]:
        """
        Unflatten a flat response into nested structure.

        When flat=True is used with response shaping, the API returns dot-notation keys
        like "recipient.display_name" instead of nested {"recipient": {"display_name": "..."}}.

        This utility converts flat responses back to nested format for existing parsers.

        Args:
            data: Flattened response data
            joiner: Character used to join nested keys (default: ".")

        Returns:
            Nested dictionary structure
        """
        # Check if response is actually flat (has dot-notation keys)
        has_flat_keys = any(joiner in str(key) for key in data.keys())
        if not has_flat_keys:
            return data  # Already nested, return as-is

        result: dict[str, Any] = {}

        for flat_key, value in data.items():
            # Split the key by joiner
            parts = str(flat_key).split(joiner)

            # Navigate/create nested structure
            current = result
            for part in parts[:-1]:
                if part not in current:
                    current[part] = {}
                elif not isinstance(current[part], dict):
                    # Key collision - flat key overwrites existing value
                    current[part] = {}
                current = current[part]

            # Set the final value
            current[parts[-1]] = value

        return result

    # ============================================================================
    # Data Parsing Utilities
    # ============================================================================

    def _parse_date(self, value: Any) -> date | None:
        """Parse an ISO 8601 date, extended (`2001-05-01`) or basic (`20010501`), or the date of a datetime string; anything else raises `ValueError`."""
        return parse_date(value)

    def _parse_datetime(self, value: Any) -> datetime | None:
        """Parse an ISO 8601 datetime, reading one without a UTC offset as UTC; anything else raises `ValueError`."""
        return parse_datetime(value)

    def _parse_decimal(self, value: Any) -> Decimal | None:
        """Parse a JSON number or numeric string to `Decimal`; anything else raises `ValueError`."""
        return parse_decimal(value)

    def _parse_agency(self, data: dict[str, Any]) -> Agency | None:
        """Parse agency data (for endpoints without shape support)

        Returns an Agency object.
        Handles both standard agency fields and office fields (office_code/office_name).
        """
        if not data:
            return None
        try:
            department = None
            if isinstance(data.get("department"), dict):
                department = self._model_factory.create_unshaped_instance(
                    data["department"], Department, Department
                )

            # Handle office fields (office_code/office_name) when standard fields aren't present
            code = data.get("code") or data.get("office_code") or data.get("agency_code", "")
            name = data.get("name") or data.get("office_name") or data.get("agency_name", "")

            return Agency(
                code=code,
                name=name,
                abbreviation=data.get("abbreviation"),
                department=department,
            )
        except (KeyError, TypeError):
            return None

    def _parse_location(self, data: dict[str, Any] | None) -> Location | None:
        """Parse location data

        Returns a Location object.
        """
        if not data:
            return None
        try:
            from .models import Location

            # Map zip to zip_code if zip_code is not present
            zip_code = data.get("zip_code") or data.get("zip")
            return Location(
                address_line1=data.get("address_line_1") or data.get("address_line1"),
                address_line2=data.get("address_line_2") or data.get("address_line2"),
                city=data.get("city"),
                state=data.get("state"),
                state_code=data.get("state_code"),
                zip_code=zip_code,
                zip=data.get("zip"),
                zip4=data.get("zip4"),
                country=data.get("country"),
                country_code=data.get("country_code"),
                county=data.get("county"),
                congressional_district=data.get("congressional_district"),
                latitude=data.get("latitude"),
                longitude=data.get("longitude"),
            )
        except (KeyError, TypeError):
            return None

    # ============================================================================
    # API Endpoints
    # ============================================================================

    # Agency endpoints
    def list_agencies(
        self,
        page: int = 1,
        limit: int = 25,
        search: str | Sequence[str] | None = None,
        *,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List all agencies (`/api/agencies/`).

        Rows are `Agency` instances, or, given any `shape` (`""` included), the dicts the API sent, unflattened when `flat` is True.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        if search:
            params["search"] = _pipe(search)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get("/api/agencies/", params)
        rows = [
            self._unflatten_response(row, joiner=joiner) if flat else row for row in data["results"]
        ]
        results: list[Any] = (
            rows
            if shape is not None
            else [ag for ag in (self._parse_agency(row) for row in rows) if ag is not None]
        )
        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_agencies = _iterator(list_agencies, "page")

    @overload
    def get_agency(
        self,
        code: str,
        *,
        shape: None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Agency: ...

    @overload
    def get_agency(
        self,
        code: str,
        *,
        shape: str,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> dict[str, Any]: ...

    def get_agency(
        self,
        code: str,
        *,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Agency | dict[str, Any]:
        """Get agency by code

        Args:
            code: Agency code
            shape: Response shape. Omitted, the API default applies and the result is an `Agency`; given, `""` included, the result is the dict the API sent
            flat: If True, flatten nested objects in the shaped response; the result is unflattened back into a nested dict
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True

        Returns:
            Agency object, or the shaped dict when `shape` is given
        """
        params: dict[str, Any] = {}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/agencies/{_segment(code)}/", params)
        if flat:
            data = self._unflatten_response(data, joiner=joiner)
        if shape is not None:
            return data
        agency = self._parse_agency(data)
        if agency is None:
            raise TangoNotFoundError(f"Agency '{code}' not found", 404)
        return agency

    def list_offices(
        self,
        page: int = 1,
        limit: int = 25,
        search: str | Sequence[str] | None = None,
        *,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List offices (`/api/offices/`).

        Rows are `Office` records, or, given any `shape` (`""` included), the dicts the API sent.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        if search is not None:
            params["search"] = _pipe(search)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get("/api/offices/", params)
        return PaginatedResponse(
            count=data.get("count", 0),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=self._reference_rows(data.get("results") or [], Office, shape, flat, joiner),
            meta=data.get("meta"),
        )

    iterate_offices = _iterator(list_offices, "page")

    @overload
    def get_office(
        self,
        code: str,
        *,
        shape: None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Office: ...

    @overload
    def get_office(
        self,
        code: str,
        *,
        shape: str,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> dict[str, Any]: ...

    def get_office(
        self,
        code: str,
        *,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Office | dict[str, Any]:
        """Get an office by code (`/api/offices/{code}/`): an `Office`, or, given any `shape` (`""` included), the dict the API sent."""
        params: dict[str, Any] = {}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/offices/{_segment(code)}/", params)
        return self._reference_row(data, Office, shape, flat, joiner)

    def list_organizations(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        cgac: str | None = None,
        include_inactive: bool | None = None,
        level: int | None = None,
        parent: str | None = None,
        search: str | Sequence[str] | None = None,
        type: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List organizations (`/api/organizations/`).

        `type` takes one organization type or a list, sent as repeated `type` keys; the API ignores `"AGENCY|OFFICE"`.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        shape = self._default_shape(shape, ShapeConfig.ORGANIZATIONS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        if cgac is not None:
            params["cgac"] = cgac
        if include_inactive is not None:
            params["include_inactive"] = include_inactive
        if level is not None:
            params["level"] = level
        if parent is not None:
            params["parent"] = parent
        if search is not None:
            params["search"] = _pipe(search)
        if type is not None:
            params["type"] = [type] if isinstance(type, str) else _repeated(type)
        data = self._get("/api/organizations/", params)
        results = [
            self._parse_response_with_shape(
                obj, shape, Organization, flat, flat_lists, joiner=joiner
            )
            for obj in data.get("results", [])
        ]
        return PaginatedResponse(
            count=data.get("count", 0),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_organizations = _iterator(list_organizations, "page")

    def get_organization(
        self,
        fh_key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """Get a single organization by fh_key (`/api/organizations/{fh_key}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.ORGANIZATIONS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/organizations/{_segment(fh_key)}/", params)
        return self._parse_response_with_shape(
            data, shape, Organization, flat, flat_lists, joiner=joiner
        )

    # Contract endpoints
    def list_contracts(
        self,
        cursor: str | None = None,
        limit: int | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        filters: SearchFilters | dict[str, Any] | None = None,
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        award_type: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        commercial_item_acquisition_procedures: str | Sequence[str] | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | Sequence[str] | None = None,
        obligated_gte: str | None = None,
        obligated_lte: str | None = None,
        ordering: str | Sequence[str] | None = None,
        piid: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        solicitation_identifier: str | Sequence[str] | None = None,
        keyword: str | None = None,
        naics_code: str | Sequence[str] | None = None,
        psc_code: str | Sequence[str] | None = None,
        recipient_name: str | None = None,
        recipient_uei: str | Sequence[str] | None = None,
        set_aside_type: str | Sequence[str] | None = None,
        sort: str | None = None,
        order: str | None = None,
        *,
        exact: bool = False,
        key: str | Sequence[str] | None = None,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List contracts with optional filtering

        Args:
            cursor: Cursor token for pagination (from previous response.cursor).
                   If not provided, starts from the beginning.
            limit: Results per page; 25 unless `filters` sets it
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.CONTRACTS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response using dot notation
            flat_lists: If True, flatten arrays using indexed keys (e.g., items.0.field)
            joiner: Separator for flattened keys when `flat` is True
            filters: Optional SearchFilters object or dict for backward compatibility. Its `limit` applies when `limit` isn't passed; a `cursor` or `page` in it raises, so pass `cursor=`.
            award_date: Award date (exact match, YYYY-MM-DD)
            award_date_gte: Award date >= (YYYY-MM-DD)
            award_date_lte: Award date <= (YYYY-MM-DD)
            award_type: Award type code
            awarding_agency: Awarding agency code (e.g., "4700" for GSA)
            commercial_item_acquisition_procedures: FPDS commercial item acquisition procedures code, case-insensitive: "A" (commercial products/services), "B" (products or services pursuant to FAR 12.102(f)), "C" (services pursuant to FAR 12.102(g)), "D" (commercial procedures not used) or "E" (DoD Section 803 Commercial Solutions Opening). Pipe-separate codes for OR, e.g. "A|E"; an unknown code matches nothing.
            expiring_gte: Expiring on or after date
            expiring_lte: Expiring on or before date
            fiscal_year: Fiscal year (exact match)
            fiscal_year_gte: Fiscal year >=
            fiscal_year_lte: Fiscal year <=
            funding_agency: Funding agency code
            obligated_gte: Obligated amount >=
            obligated_lte: Obligated amount <=
            ordering: Sort ordering (prefix with '-' for descending)
            piid: Procurement Instrument Identifier
            pop_end_date_gte: Period of performance end date >=
            pop_end_date_lte: Period of performance end date <=
            pop_start_date_gte: Period of performance start date >=
            pop_start_date_lte: Period of performance start date <=
            solicitation_identifier: Solicitation ID
            keyword: Search contract descriptions (mapped to 'search' API param)
            naics_code: NAICS code (mapped to 'naics' API param)
            psc_code: PSC code (mapped to 'psc' API param)
            recipient_name: Vendor/recipient name (mapped to 'recipient' API param)
            recipient_uei: Vendor UEI (mapped to 'uei' API param); join several with `|` for OR, up to 500
            set_aside_type: Set-aside type (mapped to 'set_aside' API param)
            sort: Field to sort by (combined with 'order' to produce 'ordering')
            order: Sort order ('asc' or 'desc', default 'asc')
            key: Contract award key; join several with `|` for OR
            exact: If True, ask the API for an exact count. A filtered list past 10,000 matches otherwise reports an estimate (``count_type == "approximate"``) that is only a lower bound.

        Examples:
            >>> contracts = client.list_contracts(limit=10)
            >>> contracts = client.list_contracts(
            ...     awarding_agency="4700",
            ...     award_date_gte="2023-01-01",
            ...     limit=25,
            ... )
            >>> contracts = client.list_contracts(keyword="software development")
        """
        # `filters` is the legacy SearchFilters (or dict) form of the named filters below; `sort` and `order` in it become `ordering`.
        filter_dict: dict[str, Any] = {}
        if filters is not None:
            filter_dict = filters.to_dict() if hasattr(filters, "to_dict") else dict(filters)
        legacy_sort = filter_dict.pop("sort", None)
        legacy_order = filter_dict.pop("order", None)
        legacy_limit = filter_dict.pop("limit", None)
        if limit is not None and legacy_limit is not None and legacy_limit != limit:
            raise TangoValidationError(
                f"list_contracts() got limit={limit} and a `filters` limit of {legacy_limit}; pass one"
            )
        legacy_params = _passthrough("list_contracts", filter_dict)

        # /api/contracts/ is cursor-only, so the first page sends no cursor at all.
        page_size = limit if limit is not None else legacy_limit
        params: dict[str, Any] = {"limit": 25 if page_size is None else page_size}
        if cursor:
            params["cursor"] = cursor

        shape = self._default_shape(shape, ShapeConfig.CONTRACTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        api_param_mapping = {
            "naics_code": "naics",
            "keyword": "search",
            "psc_code": "psc",
            "recipient_name": "recipient",
            "recipient_uei": "uei",
            "set_aside_type": "set_aside",
        }

        # Collect explicit filter params; legacy filter_dict values are used as fallback
        filter_params: dict[str, Any] = {}
        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("award_type", award_type),
            ("awarding_agency", _pipe(awarding_agency)),
            (
                "commercial_item_acquisition_procedures",
                _pipe(commercial_item_acquisition_procedures),
            ),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", _pipe(funding_agency)),
            ("obligated_gte", obligated_gte),
            ("obligated_lte", obligated_lte),
            ("ordering", _comma(ordering)),
            ("piid", piid),
            ("pop_end_date_gte", pop_end_date_gte),
            ("pop_end_date_lte", pop_end_date_lte),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("solicitation_identifier", _pipe(solicitation_identifier)),
            ("keyword", keyword),
            ("naics_code", _pipe(naics_code)),
            ("psc_code", _pipe(psc_code)),
            ("recipient_name", recipient_name),
            ("recipient_uei", _pipe(recipient_uei)),
            ("set_aside_type", _pipe(set_aside_type)),
            ("key", _pipe(key)),
        ):
            if val is not None:
                filter_params[name] = val

        # A named argument wins over the same filter in `filters`.
        for k, v in legacy_params.items():
            filter_params.setdefault(k, v)

        sort_field = sort or legacy_sort
        sort_order = order or legacy_order
        if sort_field and "ordering" not in filter_params:
            prefix = "-" if sort_order == "desc" else ""
            filter_params["ordering"] = f"{prefix}{sort_field}"

        # Apply parameter name mapping and add to params
        for key, value in filter_params.items():
            api_key = api_param_mapping.get(key, key)
            params[api_key] = value

        if exact:
            params["exact"] = "true"
        data = self._get("/api/contracts/", params)

        # Always use dynamic parsing
        results = [
            self._parse_response_with_shape(
                contract, shape, Contract, flat, flat_lists, joiner=joiner
            )
            for contract in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    iterate_contracts = _iterator(list_contracts, "cursor")

    def get_contract(
        self,
        key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single contract by key (`/api/contracts/{key}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.CONTRACTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/contracts/{_segment(key)}/", params)
        return self._parse_response_with_shape(
            data, shape, Contract, flat, flat_lists, joiner=joiner
        )

    def get_contract_subawards(
        self,
        key: str,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        ordering: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
        award_key: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | Sequence[str] | None = None,
        prime_uei: str | None = None,
        recipient: str | Sequence[str] | None = None,
        sub_uei: str | None = None,
    ) -> PaginatedResponse:
        """List subawards under a contract (`/api/contracts/{key}/subawards/`).

        Takes `list_subawards()`'s filters as keyword-only arguments.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        shape = self._default_shape(shape, ShapeConfig.SUBAWARDS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        if ordering:
            params["ordering"] = _comma(ordering)
        for name, val in (
            ("award_key", award_key),
            ("awarding_agency", _pipe(awarding_agency)),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", _pipe(funding_agency)),
            ("prime_uei", prime_uei),
            ("recipient", _pipe(recipient)),
            ("sub_uei", sub_uei),
        ):
            if val is not None:
                params[name] = val
        data = self._get(f"/api/contracts/{_segment(key)}/subawards/", params)
        raw_results = data.get("results") or []
        results = [
            self._parse_response_with_shape(obj, shape, Subaward, flat, flat_lists, joiner=joiner)
            for obj in raw_results
        ]
        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    iterate_contract_subawards = _iterator(get_contract_subawards, "page")

    def get_contract_transactions(
        self,
        key: str,
        limit: int = 100,
        *,
        page: int | None = None,
    ) -> PaginatedResponse[AwardTransaction]:
        """List transactions under a contract (`/api/contracts/{key}/transactions/`), each an `AwardTransaction`.

        Args:
            key: Contract key
            limit: Results per page (max 500)
            page: Page number, starting at 1; omitted, the API returns page 1
        """
        params: dict[str, Any] = {"limit": limit}
        if page is not None:
            params["page"] = page
        data = self._get(f"/api/contracts/{_segment(key)}/transactions/", params)
        results = self._unshaped_rows(data, AwardTransaction)
        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    iterate_contract_transactions = _iterator(get_contract_transactions, "page")

    # ============================================================================
    # IDVs (Awards)
    # ============================================================================

    def list_idvs(
        self,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        commercial_item_acquisition_procedures: str | Sequence[str] | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | Sequence[str] | None = None,
        idv_type: str | None = None,
        last_date_to_order_gte: str | None = None,
        last_date_to_order_lte: str | None = None,
        naics: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        piid: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | Sequence[str] | None = None,
        recipient: str | None = None,
        search: str | None = None,
        set_aside: str | Sequence[str] | None = None,
        solicitation_identifier: str | Sequence[str] | None = None,
        uei: str | Sequence[str] | None = None,
        *,
        exact: bool = False,
        key: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """
        List IDVs (indefinite delivery vehicles) with keyset pagination.

        This mirrors `/api/idvs/` and supports the same filter parameters as the API,
        plus shaping via `shape`.

        `commercial_item_acquisition_procedures` takes an FPDS commercial item acquisition procedures code `A`–`E` (case-insensitive; `E` is DoD Section 803 Commercial Solutions Opening), pipe-separated for OR, e.g. `"A|E"`; an unknown code matches nothing.

        `key` filters by IDV award key; join several with `|`.

        Pass `exact=True` for an exact `count`: a filtered list past 10,000 matches otherwise reports an estimate (`count_type == "approximate"`) that is only a lower bound.
        """
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor

        shape = self._default_shape(shape, ShapeConfig.IDVS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("awarding_agency", _pipe(awarding_agency)),
            (
                "commercial_item_acquisition_procedures",
                _pipe(commercial_item_acquisition_procedures),
            ),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", _pipe(funding_agency)),
            ("idv_type", idv_type),
            ("last_date_to_order_gte", last_date_to_order_gte),
            ("last_date_to_order_lte", last_date_to_order_lte),
            ("naics", _pipe(naics)),
            ("ordering", _comma(ordering)),
            ("piid", piid),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", _pipe(psc)),
            ("recipient", recipient),
            ("search", search),
            ("set_aside", _pipe(set_aside)),
            ("solicitation_identifier", _pipe(solicitation_identifier)),
            ("uei", _pipe(uei)),
            ("key", _pipe(key)),
        ):
            if val is not None:
                params[name] = val

        if exact:
            params["exact"] = "true"
        data = self._get("/api/idvs/", params)

        raw_results = data.get("results") or []
        results = [
            self._parse_response_with_shape(obj, shape, IDV, flat, flat_lists, joiner=joiner)
            for obj in raw_results
        ]

        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    iterate_idvs = _iterator(list_idvs, "cursor")

    def get_idv(
        self,
        key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single IDV by award key (`/api/idvs/{key}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.IDVS_COMPREHENSIVE)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/idvs/{_segment(key)}/", params)
        return self._parse_response_with_shape(data, shape, IDV, flat, flat_lists, joiner=joiner)

    def list_idv_awards(
        self,
        key: str,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        filters: SearchFilters | dict[str, Any] | None = None,
        *,
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        award_type: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        commercial_item_acquisition_procedures: str | Sequence[str] | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | Sequence[str] | None = None,
        award_key: str | Sequence[str] | None = None,
        naics: str | Sequence[str] | None = None,
        obligated_gte: str | None = None,
        obligated_lte: str | None = None,
        ordering: str | Sequence[str] | None = None,
        piid: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | Sequence[str] | None = None,
        recipient: str | None = None,
        search: str | None = None,
        set_aside: str | Sequence[str] | None = None,
        uei: str | Sequence[str] | None = None,
        exact: bool = False,
        **kwargs: Any,
    ) -> PaginatedResponse:
        """
        List child awards (contracts) under an IDV (`/api/idvs/{key}/awards/`).

        This endpoint behaves like `/api/contracts/`, but scoped to a specific IDV.

        Every filter is a keyword-only argument under its API name, except `award_key`, the child award key, which goes out as `key`.
        `solicitation_identifier`, which the API is renaming, goes through the passthrough until then.
        Pass `exact=True` for an exact `count`: a filtered list past 10,000 matches otherwise reports an estimate (`count_type == "approximate"`) that is only a lower bound.

        `filters` and extra keyword arguments still pass through as in `list_contracts()`; a named argument wins on a clash.
        """
        # Reuse list_contracts mapping and behavior by calling the endpoint directly.
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor

        shape = self._default_shape(shape, ShapeConfig.CONTRACTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        filter_dict: dict[str, Any] = {}
        if filters is not None:
            filter_dict = filters.to_dict() if hasattr(filters, "to_dict") else dict(filters)
        filter_params = {**filter_dict, **kwargs}

        # Same mapping used by list_contracts()
        api_param_mapping = {
            "naics_code": "naics",
            "keyword": "search",
            "psc_code": "psc",
            "recipient_name": "recipient",
            "recipient_uei": "uei",
            "set_aside_type": "set_aside",
        }
        sort_field = filter_params.pop("sort", None)
        sort_order = filter_params.pop("order", None)
        if sort_field:
            prefix = "-" if sort_order == "desc" else ""
            filter_params["ordering"] = f"{prefix}{sort_field}"

        for k, v in _passthrough("list_idv_awards", filter_params).items():
            params[api_param_mapping.get(k, k)] = v
        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("award_type", award_type),
            ("awarding_agency", _pipe(awarding_agency)),
            (
                "commercial_item_acquisition_procedures",
                _pipe(commercial_item_acquisition_procedures),
            ),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", _pipe(funding_agency)),
            ("key", _pipe(award_key)),
            ("naics", _pipe(naics)),
            ("obligated_gte", obligated_gte),
            ("obligated_lte", obligated_lte),
            ("ordering", _comma(ordering)),
            ("piid", piid),
            ("pop_end_date_gte", pop_end_date_gte),
            ("pop_end_date_lte", pop_end_date_lte),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", _pipe(psc)),
            ("recipient", recipient),
            ("search", search),
            ("set_aside", _pipe(set_aside)),
            ("uei", _pipe(uei)),
        ):
            if val is not None:
                params[name] = val
        if exact:
            params["exact"] = "true"

        data = self._get(f"/api/idvs/{_segment(key)}/awards/", params)
        raw_results = data.get("results") or []
        results = [
            self._parse_response_with_shape(obj, shape, Contract, flat, flat_lists, joiner=joiner)
            for obj in raw_results
        ]

        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    iterate_idv_awards = _iterator(list_idv_awards, "cursor")

    def list_idv_child_idvs(
        self,
        key: str,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        *,
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        commercial_item_acquisition_procedures: str | Sequence[str] | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | Sequence[str] | None = None,
        idv_type: str | None = None,
        idv_key: str | Sequence[str] | None = None,
        last_date_to_order_gte: str | None = None,
        last_date_to_order_lte: str | None = None,
        naics: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        piid: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | Sequence[str] | None = None,
        recipient: str | None = None,
        search: str | None = None,
        set_aside: str | Sequence[str] | None = None,
        uei: str | Sequence[str] | None = None,
        exact: bool = False,
        **filters: Any,
    ) -> PaginatedResponse:
        """List child IDVs under an IDV (`/api/idvs/{key}/idvs/`).

        Every filter is a keyword-only argument under its API name, except `idv_key`, the child IDV key, which goes out as `key`.
        Pass `exact=True` for an exact `count`: a filtered list past 10,000 matches otherwise reports an estimate (`count_type == "approximate"`) that is only a lower bound.

        Extra keyword arguments still pass through as query params; a named argument wins on a clash.
        """
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor

        shape = self._default_shape(shape, ShapeConfig.IDVS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        params.update(_passthrough("list_idv_child_idvs", filters))
        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("awarding_agency", _pipe(awarding_agency)),
            (
                "commercial_item_acquisition_procedures",
                _pipe(commercial_item_acquisition_procedures),
            ),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", _pipe(funding_agency)),
            ("idv_type", idv_type),
            ("key", _pipe(idv_key)),
            ("last_date_to_order_gte", last_date_to_order_gte),
            ("last_date_to_order_lte", last_date_to_order_lte),
            ("naics", _pipe(naics)),
            ("ordering", _comma(ordering)),
            ("piid", piid),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", _pipe(psc)),
            ("recipient", recipient),
            ("search", search),
            ("set_aside", _pipe(set_aside)),
            ("uei", _pipe(uei)),
        ):
            if val is not None:
                params[name] = val
        if exact:
            params["exact"] = "true"

        data = self._get(f"/api/idvs/{_segment(key)}/idvs/", params)
        raw_results = data.get("results") or []
        results = [
            self._parse_response_with_shape(obj, shape, IDV, flat, flat_lists, joiner=joiner)
            for obj in raw_results
        ]

        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    iterate_idv_child_idvs = _iterator(list_idv_child_idvs, "cursor")

    def list_idv_transactions(
        self, key: str, limit: int = 100, *, page: int | None = None
    ) -> PaginatedResponse[AwardTransaction]:
        """List transactions for an IDV (`/api/idvs/{key}/transactions/`), each an `AwardTransaction`.

        Args:
            key: IDV key
            limit: Results per page (max 500)
            page: Page number, starting at 1; omitted, the API returns page 1
        """
        params: dict[str, Any] = {"limit": limit}
        if page is not None:
            params["page"] = page
        data = self._get(f"/api/idvs/{_segment(key)}/transactions/", params)
        results = self._unshaped_rows(data, AwardTransaction)
        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    iterate_idv_transactions = _iterator(list_idv_transactions, "page")

    def list_otas(
        self,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        piid: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | Sequence[str] | None = None,
        recipient: str | None = None,
        search: str | None = None,
        uei: str | Sequence[str] | None = None,
        *,
        key: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List OTAs (Other Transaction Agreements) (`/api/otas/`). Keyset pagination."""
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        shape = self._default_shape(shape, ShapeConfig.OTAS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("awarding_agency", _pipe(awarding_agency)),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", _pipe(funding_agency)),
            ("ordering", _comma(ordering)),
            ("piid", piid),
            ("pop_end_date_gte", pop_end_date_gte),
            ("pop_end_date_lte", pop_end_date_lte),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", _pipe(psc)),
            ("recipient", recipient),
            ("search", search),
            ("uei", _pipe(uei)),
            ("key", _pipe(key)),
        ):
            if val is not None:
                params[name] = val
        data = self._get("/api/otas/", params)
        raw_results = data.get("results") or []
        results = [
            self._parse_response_with_shape(obj, shape, OTA, flat, flat_lists, joiner=joiner)
            for obj in raw_results
        ]
        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    iterate_otas = _iterator(list_otas, "cursor")

    def get_ota(
        self,
        key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single OTA by key (`/api/otas/{key}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.OTAS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/otas/{_segment(key)}/", params)
        return self._parse_response_with_shape(data, shape, OTA, flat, flat_lists, joiner=joiner)

    def list_otidvs(
        self,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        piid: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | Sequence[str] | None = None,
        recipient: str | None = None,
        search: str | None = None,
        uei: str | Sequence[str] | None = None,
        *,
        key: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List OTIDVs (Other Transaction IDVs) (`/api/otidvs/`). Keyset pagination."""
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        shape = self._default_shape(shape, ShapeConfig.OTIDVS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("awarding_agency", _pipe(awarding_agency)),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", _pipe(funding_agency)),
            ("ordering", _comma(ordering)),
            ("piid", piid),
            ("pop_end_date_gte", pop_end_date_gte),
            ("pop_end_date_lte", pop_end_date_lte),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", _pipe(psc)),
            ("recipient", recipient),
            ("search", search),
            ("uei", _pipe(uei)),
            ("key", _pipe(key)),
        ):
            if val is not None:
                params[name] = val
        data = self._get("/api/otidvs/", params)
        raw_results = data.get("results") or []
        results = [
            self._parse_response_with_shape(obj, shape, OTIDV, flat, flat_lists, joiner=joiner)
            for obj in raw_results
        ]
        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    iterate_otidvs = _iterator(list_otidvs, "cursor")

    def get_otidv(
        self,
        key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single OTIDV by key (`/api/otidvs/{key}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.OTIDVS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/otidvs/{_segment(key)}/", params)
        return self._parse_response_with_shape(data, shape, OTIDV, flat, flat_lists, joiner=joiner)

    def list_otidv_awards(
        self,
        key: str,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        ordering: str | Sequence[str] | None = None,
        *,
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | Sequence[str] | None = None,
        award_key: str | Sequence[str] | None = None,
        piid: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | Sequence[str] | None = None,
        recipient: str | None = None,
        search: str | None = None,
        uei: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List child awards under an OTIDV (`/api/otidvs/{key}/awards/`), which are OTAs; rows decode against the `OTA` schema.

        Args:
            key: The OTIDV key.
            limit: Results per page (max 100).
            cursor: Cursor token for keyset pagination.
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.CONTRACTS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects using dot notation.
            flat_lists: If True, flatten arrays using indexed keys.
            joiner: Separator used when flattening.
            ordering: Server-side sort (prefix with '-' for descending).
            award_key: Child award key, sent as `key`; join several with `|`.

        The other keyword-only filters are `list_otas()`'s.
        """
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        shape = self._default_shape(shape, ShapeConfig.CONTRACTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        if ordering:
            params["ordering"] = _comma(ordering)
        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("awarding_agency", _pipe(awarding_agency)),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", _pipe(funding_agency)),
            ("key", _pipe(award_key)),
            ("piid", piid),
            ("pop_end_date_gte", pop_end_date_gte),
            ("pop_end_date_lte", pop_end_date_lte),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", _pipe(psc)),
            ("recipient", recipient),
            ("search", search),
            ("uei", _pipe(uei)),
        ):
            if val is not None:
                params[name] = val
        data = self._get(f"/api/otidvs/{_segment(key)}/awards/", params)
        raw_results = data.get("results") or []
        results = [
            self._parse_response_with_shape(obj, shape, OTA, flat, flat_lists, joiner=joiner)
            for obj in raw_results
        ]
        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    iterate_otidv_awards = _iterator(list_otidv_awards, "cursor")

    def list_subawards(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        award_key: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        prime_uei: str | None = None,
        recipient: str | Sequence[str] | None = None,
        sub_uei: str | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List subawards (`/api/subawards/`)."""
        params: dict[str, Any] = {"page": page, "limit": limit}
        shape = self._default_shape(shape, ShapeConfig.SUBAWARDS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        for key, val in (
            ("award_key", award_key),
            ("awarding_agency", _pipe(awarding_agency)),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", _pipe(funding_agency)),
            ("ordering", _comma(ordering)),
            ("prime_uei", prime_uei),
            ("recipient", _pipe(recipient)),
            ("sub_uei", sub_uei),
        ):
            if val is not None:
                params[key] = val
        data = self._get("/api/subawards/", params)
        results = [
            self._parse_response_with_shape(obj, shape, Subaward, flat, flat_lists, joiner=joiner)
            for obj in data.get("results", [])
        ]
        return PaginatedResponse(
            count=data.get("count", 0),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_subawards = _iterator(list_subawards, "page")

    def get_subaward(
        self,
        key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single subaward by key (`/api/subawards/{key}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.SUBAWARDS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/subawards/{_segment(key)}/", params)
        return self._parse_response_with_shape(
            data, shape, Subaward, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # Subgrants (subawards under financial-assistance primes)
    # ============================================================================

    def _list_subgrants(
        self,
        path: str,
        *,
        page: int,
        limit: int,
        shape: str | None,
        flat: bool,
        flat_lists: bool,
        joiner: str,
        assistance_listing: str | None,
        award_key: str | None,
        fain: str | None,
        fiscal_year: int | None,
        fiscal_year_gte: int | None,
        fiscal_year_lte: int | None,
        include_retired: bool | None,
        key: str | None,
        prime_assistance_group: str | None,
        prime_uei: str | None,
        recipient: str | None,
        sub_uei: str | None,
        ordering: str | None,
    ) -> PaginatedResponse:
        """Shared body of the subgrant lists, which differ only in the route; `key` filters by subgrant report UUID."""
        params: dict[str, Any] = {"page": page, "limit": limit}
        shape = self._default_shape(shape, ShapeConfig.SUBGRANTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        for name, val in (
            ("assistance_listing", assistance_listing),
            ("award_key", award_key),
            ("fain", fain),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("include_retired", include_retired),
            ("key", key),
            ("prime_assistance_group", prime_assistance_group),
            ("prime_uei", prime_uei),
            ("recipient", recipient),
            ("sub_uei", sub_uei),
            ("ordering", ordering),
        ):
            if val is not None:
                params[name] = val
        data = self._get(path, params)
        results = [
            self._parse_response_with_shape(obj, shape, Subgrant, flat, flat_lists, joiner=joiner)
            for obj in (data.get("results") or [])
        ]
        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    def list_subgrants(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        *,
        assistance_listing: str | None = None,
        award_key: str | None = None,
        fain: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        include_retired: bool | None = None,
        key: str | Sequence[str] | None = None,
        prime_assistance_group: str | Sequence[str] | None = None,
        prime_uei: str | None = None,
        recipient: str | Sequence[str] | None = None,
        sub_uei: str | None = None,
        ordering: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List subawards reported under financial-assistance prime awards (`/api/assistance/subgrants/`).

        The API returns 400 for any query parameter it doesn't read.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.SUBGRANTS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in the shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            assistance_listing: Assistance listing (CFDA) number or title text, matched as a substring of the prime's listings, e.g. `"12.300"`
            award_key: Prime assistance award key
            fain: Prime award FAIN (case-insensitive)
            fiscal_year: Fiscal year (exact)
            fiscal_year_gte: Fiscal year >=
            fiscal_year_lte: Fiscal year <=
            include_retired: If True, include reports USAspending has retired (`retired_at` set); lists hide them otherwise
            key: Subgrant report UUID; a list ORs several
            prime_assistance_group: The prime's assistance table: `grant`, `loan`, `direct_payment`, or `other`; a list ORs several
            prime_uei: Prime recipient UEI
            recipient: Search the subgrant recipient by name (at least 2 characters); a list ORs several names
            sub_uei: Subgrant recipient UEI
            ordering: `last_modified_date` or `-last_modified_date`
        """
        return self._list_subgrants(
            "/api/assistance/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            assistance_listing=assistance_listing,
            award_key=award_key,
            fain=fain,
            fiscal_year=fiscal_year,
            fiscal_year_gte=fiscal_year_gte,
            fiscal_year_lte=fiscal_year_lte,
            include_retired=include_retired,
            key=_pipe(key),
            prime_assistance_group=_pipe(prime_assistance_group),
            prime_uei=prime_uei,
            recipient=_pipe(recipient),
            sub_uei=sub_uei,
            ordering=_comma(ordering),
        )

    iterate_subgrants = _iterator(list_subgrants, "page")

    def list_assistance_grant_subgrants(
        self,
        key: str,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        *,
        assistance_listing: str | None = None,
        award_key: str | None = None,
        fain: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        include_retired: bool | None = None,
        subgrant_key: str | Sequence[str] | None = None,
        prime_assistance_group: str | Sequence[str] | None = None,
        prime_uei: str | None = None,
        recipient: str | Sequence[str] | None = None,
        sub_uei: str | None = None,
        ordering: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List the subgrants under one grant or cooperative agreement (`/api/assistance/grants/{key}/subgrants/`).

        `key` is the prime assistance award key; a retired key still resolves.
        Every other argument is `list_subgrants()`'s, except `subgrant_key`, the subgrant report UUID, which is sent as `key`.
        """
        if not key:
            raise TangoValidationError("Award key is required")
        return self._list_subgrants(
            f"/api/assistance/grants/{_segment(key)}/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            assistance_listing=assistance_listing,
            award_key=award_key,
            fain=fain,
            fiscal_year=fiscal_year,
            fiscal_year_gte=fiscal_year_gte,
            fiscal_year_lte=fiscal_year_lte,
            include_retired=include_retired,
            key=_pipe(subgrant_key),
            prime_assistance_group=_pipe(prime_assistance_group),
            prime_uei=prime_uei,
            recipient=_pipe(recipient),
            sub_uei=sub_uei,
            ordering=_comma(ordering),
        )

    iterate_assistance_grant_subgrants = _iterator(list_assistance_grant_subgrants, "page")

    def list_assistance_loan_subgrants(
        self,
        key: str,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        *,
        assistance_listing: str | None = None,
        award_key: str | None = None,
        fain: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        include_retired: bool | None = None,
        subgrant_key: str | Sequence[str] | None = None,
        prime_assistance_group: str | Sequence[str] | None = None,
        prime_uei: str | None = None,
        recipient: str | Sequence[str] | None = None,
        sub_uei: str | None = None,
        ordering: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List the subgrants under one loan (`/api/assistance/loans/{key}/subgrants/`).

        `key` is the prime assistance award key; a retired key still resolves.
        Every other argument is `list_subgrants()`'s, except `subgrant_key`, the subgrant report UUID, which is sent as `key`.
        """
        if not key:
            raise TangoValidationError("Award key is required")
        return self._list_subgrants(
            f"/api/assistance/loans/{_segment(key)}/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            assistance_listing=assistance_listing,
            award_key=award_key,
            fain=fain,
            fiscal_year=fiscal_year,
            fiscal_year_gte=fiscal_year_gte,
            fiscal_year_lte=fiscal_year_lte,
            include_retired=include_retired,
            key=_pipe(subgrant_key),
            prime_assistance_group=_pipe(prime_assistance_group),
            prime_uei=prime_uei,
            recipient=_pipe(recipient),
            sub_uei=sub_uei,
            ordering=_comma(ordering),
        )

    iterate_assistance_loan_subgrants = _iterator(list_assistance_loan_subgrants, "page")

    def list_assistance_direct_payment_subgrants(
        self,
        key: str,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        *,
        assistance_listing: str | None = None,
        award_key: str | None = None,
        fain: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        include_retired: bool | None = None,
        subgrant_key: str | Sequence[str] | None = None,
        prime_assistance_group: str | Sequence[str] | None = None,
        prime_uei: str | None = None,
        recipient: str | Sequence[str] | None = None,
        sub_uei: str | None = None,
        ordering: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List the subgrants under one direct payment (`/api/assistance/direct_payments/{key}/subgrants/`).

        `key` is the prime assistance award key; a retired key still resolves.
        Every other argument is `list_subgrants()`'s, except `subgrant_key`, the subgrant report UUID, which is sent as `key`.
        """
        if not key:
            raise TangoValidationError("Award key is required")
        return self._list_subgrants(
            f"/api/assistance/direct_payments/{_segment(key)}/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            assistance_listing=assistance_listing,
            award_key=award_key,
            fain=fain,
            fiscal_year=fiscal_year,
            fiscal_year_gte=fiscal_year_gte,
            fiscal_year_lte=fiscal_year_lte,
            include_retired=include_retired,
            key=_pipe(subgrant_key),
            prime_assistance_group=_pipe(prime_assistance_group),
            prime_uei=prime_uei,
            recipient=_pipe(recipient),
            sub_uei=sub_uei,
            ordering=_comma(ordering),
        )

    iterate_assistance_direct_payment_subgrants = _iterator(
        list_assistance_direct_payment_subgrants, "page"
    )

    def list_assistance_other_subgrants(
        self,
        key: str,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        *,
        assistance_listing: str | None = None,
        award_key: str | None = None,
        fain: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        include_retired: bool | None = None,
        subgrant_key: str | Sequence[str] | None = None,
        prime_assistance_group: str | Sequence[str] | None = None,
        prime_uei: str | None = None,
        recipient: str | Sequence[str] | None = None,
        sub_uei: str | None = None,
        ordering: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List the subgrants under one other assistance award (`/api/assistance/other/{key}/subgrants/`).

        `key` is the prime assistance award key; a retired key still resolves.
        Every other argument is `list_subgrants()`'s, except `subgrant_key`, the subgrant report UUID, which is sent as `key`.
        """
        if not key:
            raise TangoValidationError("Award key is required")
        return self._list_subgrants(
            f"/api/assistance/other/{_segment(key)}/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            assistance_listing=assistance_listing,
            award_key=award_key,
            fain=fain,
            fiscal_year=fiscal_year,
            fiscal_year_gte=fiscal_year_gte,
            fiscal_year_lte=fiscal_year_lte,
            include_retired=include_retired,
            key=_pipe(subgrant_key),
            prime_assistance_group=_pipe(prime_assistance_group),
            prime_uei=prime_uei,
            recipient=_pipe(recipient),
            sub_uei=sub_uei,
            ordering=_comma(ordering),
        )

    iterate_assistance_other_subgrants = _iterator(list_assistance_other_subgrants, "page")

    def list_entity_subgrants(
        self,
        uei: str,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        *,
        assistance_listing: str | None = None,
        award_key: str | None = None,
        fain: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        include_retired: bool | None = None,
        key: str | Sequence[str] | None = None,
        prime_assistance_group: str | Sequence[str] | None = None,
        prime_uei: str | None = None,
        recipient: str | Sequence[str] | None = None,
        sub_uei: str | None = None,
        ordering: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List the subgrants an entity received (`/api/entities/{uei}/subgrants/`).

        `uei` is the subgrant recipient's UEI. Every other argument is `list_subgrants()`'s.
        """
        if not uei:
            raise TangoValidationError("UEI is required")
        return self._list_subgrants(
            f"/api/entities/{_segment(uei)}/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            assistance_listing=assistance_listing,
            award_key=award_key,
            fain=fain,
            fiscal_year=fiscal_year,
            fiscal_year_gte=fiscal_year_gte,
            fiscal_year_lte=fiscal_year_lte,
            include_retired=include_retired,
            key=_pipe(key),
            prime_assistance_group=_pipe(prime_assistance_group),
            prime_uei=prime_uei,
            recipient=_pipe(recipient),
            sub_uei=sub_uei,
            ordering=_comma(ordering),
        )

    iterate_entity_subgrants = _iterator(list_entity_subgrants, "page")

    def get_subgrant(
        self,
        key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get one subgrant by its report UUID (`/api/assistance/subgrants/{key}/`). A retired report is returned too, with `retired_at` set.

        Args:
            key: The subgrant report UUID
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.SUBGRANTS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in the shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        if not key:
            raise TangoValidationError("Subgrant key is required")
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.SUBGRANTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/assistance/subgrants/{_segment(key)}/", params)
        return self._parse_response_with_shape(
            data, shape, Subgrant, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # Financial-assistance awards (grants, loans, direct payments, other)
    # ============================================================================

    def _list_assistance_awards(
        self,
        segment: str,
        *,
        cursor: str | None,
        limit: int,
        shape: str | None,
        flat: bool,
        flat_lists: bool,
        joiner: str,
        exact: bool,
        **filters: Any,
    ) -> PaginatedResponse:
        """Shared body of the four `list_assistance_*` methods, which differ only in the route."""
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        shape = self._default_shape(shape, ShapeConfig.ASSISTANCE_AWARDS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        params.update({k: v for k, v in filters.items() if v is not None})
        if exact:
            params["exact"] = "true"

        data = self._get(f"/api/assistance/{segment}/", params)
        results = [
            self._parse_response_with_shape(
                obj, shape, AssistanceAward, flat, flat_lists, joiner=joiner
            )
            for obj in (data.get("results") or [])
        ]
        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    def _get_assistance_award(
        self,
        segment: str,
        key: str,
        *,
        shape: str | None,
        flat: bool,
        flat_lists: bool,
        joiner: str,
    ) -> Any:
        if not key:
            raise TangoValidationError("Award key is required")
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.ASSISTANCE_AWARDS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/assistance/{segment}/{_segment(key)}/", params)
        return self._parse_response_with_shape(
            data, shape, AssistanceAward, flat, flat_lists, joiner=joiner
        )

    def _reference_rows[R: ShapedModel](
        self, rows: list[Any], row_type: type[R], shape: str | None, flat: bool, joiner: str
    ) -> list[Any]:
        """A reference route's rows: the dicts the API sent when a `shape` went out, `""` included, else each a `row_type` record, unflattened first when `flat` is True."""
        return [self._reference_row(row, row_type, shape, flat, joiner) for row in rows]

    def _reference_row[R: ShapedModel](
        self, data: dict[str, Any], row_type: type[R], shape: str | None, flat: bool, joiner: str
    ) -> R | dict[str, Any]:
        """One reference record: the dict the API sent when a `shape` went out, `""` included, else a `row_type` with every key the API sent."""
        if shape is not None:
            return data
        if flat:
            data = self._unflatten_response(data, joiner=joiner)
        return self._model_factory.create_unshaped_instance(data, row_type, row_type)

    def _unshaped_rows[R: ShapedModel](self, data: dict[str, Any], row_type: type[R]) -> list[R]:
        """A page's `results` from a route the API doesn't shape, each decoded as `row_type` with every key the API sent."""
        return [
            self._model_factory.create_unshaped_instance(row, row_type, row_type)
            for row in (data.get("results") or [])
        ]

    def _list_assistance_award_rows[R: AssistanceTransaction | AssistanceAwardListing](
        self, segment: str, key: str, sub_route: str, row_type: type[R], *, page: int, limit: int
    ) -> PaginatedResponse[R]:
        """An award's `/transactions/` or `/listings/` page, each row decoded as `row_type` with every key the API sent."""
        if not key:
            raise TangoValidationError("Award key is required")
        data = self._get(
            f"/api/assistance/{segment}/{_segment(key)}/{sub_route}/",
            {"page": page, "limit": limit},
        )
        results = [
            self._model_factory.create_unshaped_instance(row, row_type, row_type)
            for row in (data.get("results") or [])
        ]
        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    def list_assistance_grants(
        self,
        cursor: str | None = None,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        key: str | Sequence[str] | None = None,
        fain: str | Sequence[str] | None = None,
        uri: str | Sequence[str] | None = None,
        uei: str | Sequence[str] | None = None,
        recipient: str | Sequence[str] | None = None,
        search: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        funding_agency: str | Sequence[str] | None = None,
        cfda_number: str | Sequence[str] | None = None,
        assistance_type: str | Sequence[str] | None = None,
        record_type: str | Sequence[str] | None = None,
        business_funds_indicator: str | Sequence[str] | None = None,
        disaster_emergency_fund_code: str | Sequence[str] | None = None,
        funding_opportunity_number: str | Sequence[str] | None = None,
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_state: str | Sequence[str] | None = None,
        pop_country: str | Sequence[str] | None = None,
        pop_zip: str | Sequence[str] | None = None,
        obligated_gte: float | str | None = None,
        obligated_lte: float | str | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        exact: bool = False,
    ) -> PaginatedResponse:
        """
        List grant and cooperative-agreement awards (`/api/assistance/grants/`).

        Holds every award whose latest action's GSDM assistance type is ``F001`` or ``F002``.
        Pagination is cursor-based: pass ``response.cursor`` back as ``cursor`` for the next page.

        Args:
            cursor: Cursor token from a previous response's ``cursor``; omit for the first page
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.ASSISTANCE_AWARDS_MINIMAL` by default, the API's own default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when ``flat`` is True
            key: Award key (exact). OR several with ``|``
            fain: Federal Award Identification Number (exact). OR several with ``|``
            uri: Unique Record Identifier, carried by aggregate records (exact). OR several with ``|``
            uei: Recipient UEI (exact). OR several with ``|``
            recipient: Recipient name or UEI. Each term matches the recipients closest to it by name; a term under three characters returns 400. A list ORs several
            search: Full-text search over identifiers, recipient names, assistance listing titles and descriptions, web-search style
            awarding_agency: Awarding agency (code, name or abbreviation). OR several with ``|``
            funding_agency: Funding agency or department, matched like ``awarding_agency``. OR several with ``|``
            cfda_number: The award's primary assistance listing (CFDA) number, e.g. ``93.778``. OR several with ``|``
            assistance_type: GSDM assistance type code (``F001``-``F010``), case-insensitive. OR several with ``|``
            record_type: ``1`` (aggregate), ``2`` (non-aggregate) or ``3`` (non-aggregate to an individual, PII-redacted). OR several with ``|``
            business_funds_indicator: ``NON`` (not Recovery Act) or ``REC`` (Recovery Act), case-insensitive. OR several with ``|``
            disaster_emergency_fund_code: Disaster Emergency Fund Code, e.g. ``L``, matched as a whole code within the award's list. OR several with ``|``
            funding_opportunity_number: The Grants.gov funding opportunity number the award was made under (exact). OR several with ``|``
            award_date: Award date (exact, YYYY-MM-DD)
            award_date_gte: Award date on or after (YYYY-MM-DD)
            award_date_lte: Award date on or before (YYYY-MM-DD)
            fiscal_year: Federal fiscal year of the award (exact)
            fiscal_year_gte: Fiscal year >=
            fiscal_year_lte: Fiscal year <=
            pop_start_date_gte: Period of performance start date on or after (YYYY-MM-DD)
            pop_start_date_lte: Period of performance start date on or before (YYYY-MM-DD)
            pop_end_date_gte: Period of performance current end date on or after (YYYY-MM-DD)
            pop_end_date_lte: Period of performance current end date on or before (YYYY-MM-DD)
            pop_state: Place of performance state code, e.g. ``VA``. OR several with ``|``
            pop_country: Place of performance country code, ISO 3166 alpha-3, e.g. ``USA``. OR several with ``|``
            pop_zip: Place of performance five-digit ZIP code. OR several with ``|``
            obligated_gte: Obligated amount >= (USD)
            obligated_lte: Obligated amount <= (USD)
            ordering: ``award_date``, ``obligated`` or ``pragmatic_obligations``; prefix ``-`` for descending. Defaults to ``-award_date``
            exact: If True, ask the API for an exact count. Past 10,000 matches a filtered list otherwise reports an estimate (``count_type == "approximate"``)

        Examples:
            >>> grants = client.list_assistance_grants(cfda_number="93.778", ordering="-obligated")
            >>> grants = client.list_assistance_grants(search="wildfire resilience", fiscal_year=2025)
        """
        return self._list_assistance_awards(
            "grants",
            cursor=cursor,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            exact=exact,
            key=_pipe(key),
            fain=_pipe(fain),
            uri=_pipe(uri),
            uei=_pipe(uei),
            recipient=_pipe(recipient),
            search=search,
            awarding_agency=_pipe(awarding_agency),
            funding_agency=_pipe(funding_agency),
            cfda_number=_pipe(cfda_number),
            assistance_type=_pipe(assistance_type),
            record_type=_pipe(record_type),
            business_funds_indicator=_pipe(business_funds_indicator),
            disaster_emergency_fund_code=_pipe(disaster_emergency_fund_code),
            funding_opportunity_number=_pipe(funding_opportunity_number),
            award_date=award_date,
            award_date_gte=award_date_gte,
            award_date_lte=award_date_lte,
            fiscal_year=fiscal_year,
            fiscal_year_gte=fiscal_year_gte,
            fiscal_year_lte=fiscal_year_lte,
            pop_start_date_gte=pop_start_date_gte,
            pop_start_date_lte=pop_start_date_lte,
            pop_end_date_gte=pop_end_date_gte,
            pop_end_date_lte=pop_end_date_lte,
            pop_state=_pipe(pop_state),
            pop_country=_pipe(pop_country),
            pop_zip=_pipe(pop_zip),
            obligated_gte=obligated_gte,
            obligated_lte=obligated_lte,
            ordering=_comma(ordering),
        )

    iterate_assistance_grants = _iterator(list_assistance_grants, "cursor")

    def get_assistance_grant(
        self,
        key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get one grant or cooperative-agreement award by key (`/api/assistance/grants/{key}/`).

        A retired key (one in an award's ``former_award_keys``) returns the award that carries it now, with its current ``key``.
        A key that names no award on this endpoint raises ``TangoNotFoundError``.
        """
        return self._get_assistance_award(
            "grants", key, shape=shape, flat=flat, flat_lists=flat_lists, joiner=joiner
        )

    def list_assistance_grant_transactions(
        self, key: str, page: int = 1, limit: int = 100
    ) -> PaginatedResponse[AssistanceTransaction]:
        """List an award's transactions, latest first (`/api/assistance/grants/{key}/transactions/`).

        Page-number pagination, max `limit` 500. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceTransaction`, a dict with typed attribute access that keeps every key the API sent.
        """
        return self._list_assistance_award_rows(
            "grants", key, "transactions", AssistanceTransaction, page=page, limit=limit
        )

    iterate_assistance_grant_transactions = _iterator(list_assistance_grant_transactions, "page")

    def list_assistance_grant_listings(
        self, key: str, page: int = 1, limit: int = 10
    ) -> PaginatedResponse[AssistanceAwardListing]:
        """List an award's money by assistance listing (CFDA), primary listing first (`/api/assistance/grants/{key}/listings/`).

        Page-number pagination, max `limit` 100. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceAwardListing`, a dict with typed attribute access that keeps every key the API sent.
        """
        return self._list_assistance_award_rows(
            "grants", key, "listings", AssistanceAwardListing, page=page, limit=limit
        )

    iterate_assistance_grant_listings = _iterator(list_assistance_grant_listings, "page")

    def list_assistance_loans(
        self,
        cursor: str | None = None,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        key: str | Sequence[str] | None = None,
        fain: str | Sequence[str] | None = None,
        uri: str | Sequence[str] | None = None,
        uei: str | Sequence[str] | None = None,
        recipient: str | Sequence[str] | None = None,
        search: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        funding_agency: str | Sequence[str] | None = None,
        cfda_number: str | Sequence[str] | None = None,
        assistance_type: str | Sequence[str] | None = None,
        record_type: str | Sequence[str] | None = None,
        business_funds_indicator: str | Sequence[str] | None = None,
        disaster_emergency_fund_code: str | Sequence[str] | None = None,
        funding_opportunity_number: str | Sequence[str] | None = None,
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_state: str | Sequence[str] | None = None,
        pop_country: str | Sequence[str] | None = None,
        pop_zip: str | Sequence[str] | None = None,
        obligated_gte: float | str | None = None,
        obligated_lte: float | str | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        exact: bool = False,
    ) -> PaginatedResponse:
        """
        List direct loan and loan guarantee awards (`/api/assistance/loans/`).

        Holds every award whose latest action's GSDM assistance type is ``F003`` or ``F004``.

        Takes the same filters, shapes and cursor pagination as :meth:`list_assistance_grants`.
        """
        return self._list_assistance_awards(
            "loans",
            cursor=cursor,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            exact=exact,
            key=_pipe(key),
            fain=_pipe(fain),
            uri=_pipe(uri),
            uei=_pipe(uei),
            recipient=_pipe(recipient),
            search=search,
            awarding_agency=_pipe(awarding_agency),
            funding_agency=_pipe(funding_agency),
            cfda_number=_pipe(cfda_number),
            assistance_type=_pipe(assistance_type),
            record_type=_pipe(record_type),
            business_funds_indicator=_pipe(business_funds_indicator),
            disaster_emergency_fund_code=_pipe(disaster_emergency_fund_code),
            funding_opportunity_number=_pipe(funding_opportunity_number),
            award_date=award_date,
            award_date_gte=award_date_gte,
            award_date_lte=award_date_lte,
            fiscal_year=fiscal_year,
            fiscal_year_gte=fiscal_year_gte,
            fiscal_year_lte=fiscal_year_lte,
            pop_start_date_gte=pop_start_date_gte,
            pop_start_date_lte=pop_start_date_lte,
            pop_end_date_gte=pop_end_date_gte,
            pop_end_date_lte=pop_end_date_lte,
            pop_state=_pipe(pop_state),
            pop_country=_pipe(pop_country),
            pop_zip=_pipe(pop_zip),
            obligated_gte=obligated_gte,
            obligated_lte=obligated_lte,
            ordering=_comma(ordering),
        )

    iterate_assistance_loans = _iterator(list_assistance_loans, "cursor")

    def get_assistance_loan(
        self,
        key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get one direct loan or loan guarantee award by key (`/api/assistance/loans/{key}/`).

        A retired key (one in an award's ``former_award_keys``) returns the award that carries it now, with its current ``key``.
        A key that names no award on this endpoint raises ``TangoNotFoundError``.
        """
        return self._get_assistance_award(
            "loans", key, shape=shape, flat=flat, flat_lists=flat_lists, joiner=joiner
        )

    def list_assistance_loan_transactions(
        self, key: str, page: int = 1, limit: int = 100
    ) -> PaginatedResponse[AssistanceTransaction]:
        """List an award's transactions, latest first (`/api/assistance/loans/{key}/transactions/`).

        Page-number pagination, max `limit` 500. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceTransaction`, a dict with typed attribute access that keeps every key the API sent.
        """
        return self._list_assistance_award_rows(
            "loans", key, "transactions", AssistanceTransaction, page=page, limit=limit
        )

    iterate_assistance_loan_transactions = _iterator(list_assistance_loan_transactions, "page")

    def list_assistance_loan_listings(
        self, key: str, page: int = 1, limit: int = 10
    ) -> PaginatedResponse[AssistanceAwardListing]:
        """List an award's money by assistance listing (CFDA), primary listing first (`/api/assistance/loans/{key}/listings/`).

        Page-number pagination, max `limit` 100. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceAwardListing`, a dict with typed attribute access that keeps every key the API sent.
        """
        return self._list_assistance_award_rows(
            "loans", key, "listings", AssistanceAwardListing, page=page, limit=limit
        )

    iterate_assistance_loan_listings = _iterator(list_assistance_loan_listings, "page")

    def list_assistance_direct_payments(
        self,
        cursor: str | None = None,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        key: str | Sequence[str] | None = None,
        fain: str | Sequence[str] | None = None,
        uri: str | Sequence[str] | None = None,
        uei: str | Sequence[str] | None = None,
        recipient: str | Sequence[str] | None = None,
        search: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        funding_agency: str | Sequence[str] | None = None,
        cfda_number: str | Sequence[str] | None = None,
        assistance_type: str | Sequence[str] | None = None,
        record_type: str | Sequence[str] | None = None,
        business_funds_indicator: str | Sequence[str] | None = None,
        disaster_emergency_fund_code: str | Sequence[str] | None = None,
        funding_opportunity_number: str | Sequence[str] | None = None,
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_state: str | Sequence[str] | None = None,
        pop_country: str | Sequence[str] | None = None,
        pop_zip: str | Sequence[str] | None = None,
        obligated_gte: float | str | None = None,
        obligated_lte: float | str | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        exact: bool = False,
    ) -> PaginatedResponse:
        """
        List direct payment awards, for specified or unrestricted use (`/api/assistance/direct_payments/`).

        Holds every award whose latest action's GSDM assistance type is ``F006`` or ``F007``.

        Takes the same filters, shapes and cursor pagination as :meth:`list_assistance_grants`.
        """
        return self._list_assistance_awards(
            "direct_payments",
            cursor=cursor,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            exact=exact,
            key=_pipe(key),
            fain=_pipe(fain),
            uri=_pipe(uri),
            uei=_pipe(uei),
            recipient=_pipe(recipient),
            search=search,
            awarding_agency=_pipe(awarding_agency),
            funding_agency=_pipe(funding_agency),
            cfda_number=_pipe(cfda_number),
            assistance_type=_pipe(assistance_type),
            record_type=_pipe(record_type),
            business_funds_indicator=_pipe(business_funds_indicator),
            disaster_emergency_fund_code=_pipe(disaster_emergency_fund_code),
            funding_opportunity_number=_pipe(funding_opportunity_number),
            award_date=award_date,
            award_date_gte=award_date_gte,
            award_date_lte=award_date_lte,
            fiscal_year=fiscal_year,
            fiscal_year_gte=fiscal_year_gte,
            fiscal_year_lte=fiscal_year_lte,
            pop_start_date_gte=pop_start_date_gte,
            pop_start_date_lte=pop_start_date_lte,
            pop_end_date_gte=pop_end_date_gte,
            pop_end_date_lte=pop_end_date_lte,
            pop_state=_pipe(pop_state),
            pop_country=_pipe(pop_country),
            pop_zip=_pipe(pop_zip),
            obligated_gte=obligated_gte,
            obligated_lte=obligated_lte,
            ordering=_comma(ordering),
        )

    iterate_assistance_direct_payments = _iterator(list_assistance_direct_payments, "cursor")

    def get_assistance_direct_payment(
        self,
        key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get one direct payment award by key (`/api/assistance/direct_payments/{key}/`).

        A retired key (one in an award's ``former_award_keys``) returns the award that carries it now, with its current ``key``.
        A key that names no award on this endpoint raises ``TangoNotFoundError``.
        """
        return self._get_assistance_award(
            "direct_payments", key, shape=shape, flat=flat, flat_lists=flat_lists, joiner=joiner
        )

    def list_assistance_direct_payment_transactions(
        self, key: str, page: int = 1, limit: int = 100
    ) -> PaginatedResponse[AssistanceTransaction]:
        """List an award's transactions, latest first (`/api/assistance/direct_payments/{key}/transactions/`).

        Page-number pagination, max `limit` 500. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceTransaction`, a dict with typed attribute access that keeps every key the API sent.
        """
        return self._list_assistance_award_rows(
            "direct_payments", key, "transactions", AssistanceTransaction, page=page, limit=limit
        )

    iterate_assistance_direct_payment_transactions = _iterator(
        list_assistance_direct_payment_transactions, "page"
    )

    def list_assistance_direct_payment_listings(
        self, key: str, page: int = 1, limit: int = 10
    ) -> PaginatedResponse[AssistanceAwardListing]:
        """List an award's money by assistance listing (CFDA), primary listing first (`/api/assistance/direct_payments/{key}/listings/`).

        Page-number pagination, max `limit` 100. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceAwardListing`, a dict with typed attribute access that keeps every key the API sent.
        """
        return self._list_assistance_award_rows(
            "direct_payments", key, "listings", AssistanceAwardListing, page=page, limit=limit
        )

    iterate_assistance_direct_payment_listings = _iterator(
        list_assistance_direct_payment_listings, "page"
    )

    def list_assistance_other(
        self,
        cursor: str | None = None,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        key: str | Sequence[str] | None = None,
        fain: str | Sequence[str] | None = None,
        uri: str | Sequence[str] | None = None,
        uei: str | Sequence[str] | None = None,
        recipient: str | Sequence[str] | None = None,
        search: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        funding_agency: str | Sequence[str] | None = None,
        cfda_number: str | Sequence[str] | None = None,
        assistance_type: str | Sequence[str] | None = None,
        record_type: str | Sequence[str] | None = None,
        business_funds_indicator: str | Sequence[str] | None = None,
        disaster_emergency_fund_code: str | Sequence[str] | None = None,
        funding_opportunity_number: str | Sequence[str] | None = None,
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_state: str | Sequence[str] | None = None,
        pop_country: str | Sequence[str] | None = None,
        pop_zip: str | Sequence[str] | None = None,
        obligated_gte: float | str | None = None,
        obligated_lte: float | str | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        exact: bool = False,
    ) -> PaginatedResponse:
        """
        List insurance, asset forfeiture, property sale and other financial-assistance awards (`/api/assistance/other/`).

        Holds every award whose latest action's GSDM assistance type is ``F005`` or ``F008``-``F010``.

        Takes the same filters, shapes and cursor pagination as :meth:`list_assistance_grants`.
        """
        return self._list_assistance_awards(
            "other",
            cursor=cursor,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            exact=exact,
            key=_pipe(key),
            fain=_pipe(fain),
            uri=_pipe(uri),
            uei=_pipe(uei),
            recipient=_pipe(recipient),
            search=search,
            awarding_agency=_pipe(awarding_agency),
            funding_agency=_pipe(funding_agency),
            cfda_number=_pipe(cfda_number),
            assistance_type=_pipe(assistance_type),
            record_type=_pipe(record_type),
            business_funds_indicator=_pipe(business_funds_indicator),
            disaster_emergency_fund_code=_pipe(disaster_emergency_fund_code),
            funding_opportunity_number=_pipe(funding_opportunity_number),
            award_date=award_date,
            award_date_gte=award_date_gte,
            award_date_lte=award_date_lte,
            fiscal_year=fiscal_year,
            fiscal_year_gte=fiscal_year_gte,
            fiscal_year_lte=fiscal_year_lte,
            pop_start_date_gte=pop_start_date_gte,
            pop_start_date_lte=pop_start_date_lte,
            pop_end_date_gte=pop_end_date_gte,
            pop_end_date_lte=pop_end_date_lte,
            pop_state=_pipe(pop_state),
            pop_country=_pipe(pop_country),
            pop_zip=_pipe(pop_zip),
            obligated_gte=obligated_gte,
            obligated_lte=obligated_lte,
            ordering=_comma(ordering),
        )

    iterate_assistance_other = _iterator(list_assistance_other, "cursor")

    def get_assistance_other(
        self,
        key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get one award of other financial assistance by key (`/api/assistance/other/{key}/`).

        A retired key (one in an award's ``former_award_keys``) returns the award that carries it now, with its current ``key``.
        A key that names no award on this endpoint raises ``TangoNotFoundError``.
        """
        return self._get_assistance_award(
            "other", key, shape=shape, flat=flat, flat_lists=flat_lists, joiner=joiner
        )

    def list_assistance_other_transactions(
        self, key: str, page: int = 1, limit: int = 100
    ) -> PaginatedResponse[AssistanceTransaction]:
        """List an award's transactions, latest first (`/api/assistance/other/{key}/transactions/`).

        Page-number pagination, max `limit` 500. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceTransaction`, a dict with typed attribute access that keeps every key the API sent.
        """
        return self._list_assistance_award_rows(
            "other", key, "transactions", AssistanceTransaction, page=page, limit=limit
        )

    iterate_assistance_other_transactions = _iterator(list_assistance_other_transactions, "page")

    def list_assistance_other_listings(
        self, key: str, page: int = 1, limit: int = 10
    ) -> PaginatedResponse[AssistanceAwardListing]:
        """List an award's money by assistance listing (CFDA), primary listing first (`/api/assistance/other/{key}/listings/`).

        Page-number pagination, max `limit` 100. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceAwardListing`, a dict with typed attribute access that keeps every key the API sent.
        """
        return self._list_assistance_award_rows(
            "other", key, "listings", AssistanceAwardListing, page=page, limit=limit
        )

    iterate_assistance_other_listings = _iterator(list_assistance_other_listings, "page")

    # ============================================================================
    # GSA eLibrary Contracts
    # ============================================================================

    def list_gsa_elibrary_contracts(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        contract_number: str | None = None,
        key: str | None = None,
        ordering: str | Sequence[str] | None = None,
        piid: str | None = None,
        schedule: str | None = None,
        search: str | Sequence[str] | None = None,
        sin: str | Sequence[str] | None = None,
        uei: str | Sequence[str] | None = None,
        *,
        active: bool | None = None,
        delisted: bool | None = None,
    ) -> PaginatedResponse:
        """List GSA eLibrary contracts (`/api/gsa_elibrary_contracts/`).

        With neither `active` nor `delisted` set, the API returns only active contracts: still listed on eLibrary, with a current option period ending today or later. Setting either one replaces that default: `active=False` returns the inactive contracts, `delisted=True` the ones GSA no longer lists, and `delisted=False` every listed contract, active or not. `get_gsa_elibrary_contract()` returns a contract whatever its status.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        shape = self._default_shape(shape, ShapeConfig.GSA_ELIBRARY_CONTRACTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        for flag, on in (("active", active), ("delisted", delisted)):
            if on is not None:
                params[flag] = "true" if on else "false"
        for k, val in (
            ("contract_number", contract_number),
            ("key", key),
            ("ordering", _comma(ordering)),
            ("piid", piid),
            ("schedule", schedule),
            ("search", _pipe(search)),
            ("sin", _pipe(sin)),
            ("uei", _pipe(uei)),
        ):
            if val is not None:
                params[k] = val
        data = self._get("/api/gsa_elibrary_contracts/", params)
        results = [
            self._parse_response_with_shape(
                obj, shape, GsaElibraryContract, flat, flat_lists, joiner=joiner
            )
            for obj in data.get("results", [])
        ]
        return PaginatedResponse(
            count=data.get("count", 0),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_gsa_elibrary_contracts = _iterator(list_gsa_elibrary_contracts, "page")

    def get_gsa_elibrary_contract(
        self,
        uuid: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single GSA eLibrary contract by UUID (`/api/gsa_elibrary_contracts/{uuid}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.GSA_ELIBRARY_CONTRACTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/gsa_elibrary_contracts/{_segment(uuid)}/", params)
        return self._parse_response_with_shape(
            data, shape, GsaElibraryContract, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # IT Dashboard Investments
    # ============================================================================

    def list_itdashboard_investments(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        search: str | Sequence[str] | None = None,
        agency_code: int | None = None,
        agency_name: str | Sequence[str] | None = None,
        type_of_investment: str | None = None,
        updated_time_after: str | date | datetime | None = None,
        updated_time_before: str | date | datetime | None = None,
        cio_rating: int | None = None,
        cio_rating_max: int | None = None,
        performance_risk: bool | None = None,
        previous_uii: str | None = None,
        agency: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List federal IT investments from the IT Dashboard (`/api/itdashboard/`).

        Filters are tier-gated by the API:

        - **Free**: ``search`` (full-text across UII, title, description, agency, bureau), ``agency_name`` (text), ``agency`` and ``previous_uii`` — following a retired identifier forward to whatever superseded it is recovery, not analysis, so it is ungated
        - **Pro**: ``agency_code``, ``type_of_investment``,
          ``updated_time_after`` / ``updated_time_before``
        - **Business+**: ``cio_rating``, ``cio_rating_max``, ``performance_risk``

        ``agency`` takes a Tango agency name, abbreviation, code or organization key, e.g. ``DOT``, and matches the whole organization subtree, so a department includes its sub-agencies. OR several with ``|``.

        Hitting a gated filter on a lower tier returns a 403 with upgrade info.

        CIO ratings: 1=High Risk, 2=Moderately High, 3=Medium, 4=Moderately Low, 5=Low.
        ``performance_risk=True`` returns investments with at least one NOT MET metric.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        shape = self._default_shape(shape, ShapeConfig.ITDASHBOARD_INVESTMENTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        for k, val in (
            ("search", _pipe(search)),
            ("agency", _pipe(agency)),
            ("agency_code", agency_code),
            ("agency_name", _pipe(agency_name)),
            ("type_of_investment", type_of_investment),
            ("updated_time_after", updated_time_after),
            ("updated_time_before", updated_time_before),
            ("cio_rating", cio_rating),
            ("cio_rating_max", cio_rating_max),
            ("performance_risk", performance_risk),
            ("previous_uii", previous_uii),
        ):
            if val is None:
                continue
            if isinstance(val, bool):
                params[k] = "true" if val else "false"
            elif isinstance(val, (date, datetime)):
                params[k] = val.isoformat()
            else:
                params[k] = val
        data = self._get("/api/itdashboard/", params)
        results = [
            self._parse_response_with_shape(
                obj, shape, ITDashboardInvestment, flat, flat_lists, joiner=joiner
            )
            for obj in data.get("results", [])
        ]
        return PaginatedResponse(
            count=data.get("count", 0),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_itdashboard_investments = _iterator(list_itdashboard_investments, "page")

    def get_itdashboard_investment(
        self,
        uii: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single IT Dashboard investment by UII (`/api/itdashboard/{uii}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.ITDASHBOARD_INVESTMENTS_COMPREHENSIVE)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/itdashboard/{_segment(uii)}/", params)
        return self._parse_response_with_shape(
            data, shape, ITDashboardInvestment, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # Vehicles (Awards)
    # ============================================================================

    @staticmethod
    def _warn_deprecated_vehicle_shape(shape: str | None) -> None:
        # Upstream sends `Deprecation: true` for these fields/expansions; warn
        # callers who request them explicitly so they have time to migrate
        # before tango publishes a Sunset timeline.
        from tango.shapes.explicit_schemas import DEPRECATED_VEHICLE_SHAPE_FIELDS

        if not shape:
            return
        # Match top-level field tokens, ignoring nesting inside parentheses.
        depth = 0
        token = ""
        tokens: list[str] = []
        for ch in shape:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                tokens.append(token.strip())
                token = ""
                continue
            token += ch
        tokens.append(token.strip())
        used = {t.split("(", 1)[0] for t in tokens} & DEPRECATED_VEHICLE_SHAPE_FIELDS
        if used:
            warnings.warn(
                f"Vehicle shape field(s) {sorted(used)!r} are deprecated upstream "
                "and may be removed in a future tango API version. The API currently "
                "returns a `Deprecation: true` header for these.",
                DeprecationWarning,
                stacklevel=3,
            )

    def list_vehicles(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        search: str | None = None,
        vehicle_type: str | Sequence[str] | None = None,
        type_of_idc: str | Sequence[str] | None = None,
        contract_type: str | Sequence[str] | None = None,
        set_aside: str | Sequence[str] | None = None,
        who_can_use: str | None = None,
        naics_code: int | None = None,
        psc_code: str | None = None,
        program_acronym: str | None = None,
        agency: str | Sequence[str] | None = None,
        organization_id: str | None = None,
        total_obligated_min: float | int | Decimal | None = None,
        total_obligated_max: float | int | Decimal | None = None,
        idv_count_min: int | None = None,
        idv_count_max: int | None = None,
        order_count_min: int | None = None,
        order_count_max: int | None = None,
        fiscal_year: int | None = None,
        award_date_after: str | date | datetime | None = None,
        award_date_before: str | date | datetime | None = None,
        last_date_to_order_after: str | date | datetime | None = None,
        last_date_to_order_before: str | date | datetime | None = None,
        ordering: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List Vehicles (solicitation-centric groupings of IDVs).

        Multi-value filters (``vehicle_type``, ``type_of_idc``, ``contract_type``,
        ``set_aside``) accept pipe-separated values for OR semantics, e.g.
        ``vehicle_type="A|B|C"``.

        ``ordering`` accepts: ``vehicle_obligations``, ``latest_award_date``,
        ``total_obligated``, ``award_date``, ``last_date_to_order``,
        ``fiscal_year``, ``idv_count``, ``order_count``. Prefix with ``-`` for
        descending.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        self._warn_deprecated_vehicle_shape(shape)
        shape = self._default_shape(shape, ShapeConfig.VEHICLES_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for k, val in (
            ("search", search),
            ("vehicle_type", _pipe(vehicle_type)),
            ("type_of_idc", _pipe(type_of_idc)),
            ("contract_type", _pipe(contract_type)),
            ("set_aside", _pipe(set_aside)),
            ("who_can_use", who_can_use),
            ("naics_code", naics_code),
            ("psc_code", psc_code),
            ("program_acronym", program_acronym),
            ("agency", _pipe(agency)),
            ("organization_id", organization_id),
            ("total_obligated_min", total_obligated_min),
            ("total_obligated_max", total_obligated_max),
            ("idv_count_min", idv_count_min),
            ("idv_count_max", idv_count_max),
            ("order_count_min", order_count_min),
            ("order_count_max", order_count_max),
            ("fiscal_year", fiscal_year),
            ("award_date_after", award_date_after),
            ("award_date_before", award_date_before),
            ("last_date_to_order_after", last_date_to_order_after),
            ("last_date_to_order_before", last_date_to_order_before),
            ("ordering", _comma(ordering)),
        ):
            if val is None:
                continue
            if isinstance(val, (date, datetime)):
                params[k] = val.isoformat()
            else:
                params[k] = val

        data = self._get("/api/vehicles/", params)

        results = [
            self._parse_response_with_shape(
                vehicle, shape, Vehicle, flat, flat_lists, joiner=joiner
            )
            for vehicle in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_vehicles = _iterator(list_vehicles, "page")

    def get_vehicle(
        self,
        uuid: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        search: str | None = None,
    ) -> Any:
        """Get a Vehicle by UUID."""
        params: dict[str, Any] = {}

        self._warn_deprecated_vehicle_shape(shape)
        shape = self._default_shape(shape, ShapeConfig.VEHICLES_COMPREHENSIVE)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        # On vehicle detail, `search` filters expanded awardees when shaping includes `awardees(...)`.
        if search:
            params["search"] = search

        data = self._get(f"/api/vehicles/{_segment(uuid)}/", params)
        return self._parse_response_with_shape(
            data, shape, Vehicle, flat, flat_lists, joiner=joiner
        )

    def list_vehicle_awardees(
        self,
        uuid: str,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        search: str | None = None,
    ) -> PaginatedResponse:
        """List the IDV awardees for a Vehicle (`/api/vehicles/{uuid}/awardees/`).

        ``search`` runs entity-aware full-text search across IDV fields
        (PIID, key, solicitation_identifier, NAICS, PSC, idv_type,
        fiscal_year) and recipient entity details (name, address).
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.VEHICLE_AWARDEES_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        if search:
            params["search"] = search

        data = self._get(f"/api/vehicles/{_segment(uuid)}/awardees/", params)

        results = [
            self._parse_response_with_shape(awardee, shape, IDV, flat, flat_lists, joiner=joiner)
            for awardee in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_vehicle_awardees = _iterator(list_vehicle_awardees, "page")

    def list_vehicle_orders(
        self,
        uuid: str,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        ordering: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List task orders under a Vehicle's IDVs (``/api/vehicles/{uuid}/orders/``).

        Args:
            ordering: Server-side sort. Allowed: ``award_date`` (default),
                ``obligated``, ``total_contract_value``. Prefix with ``-`` for
                descending.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.VEHICLE_ORDERS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        if ordering:
            params["ordering"] = _comma(ordering)

        data = self._get(f"/api/vehicles/{_segment(uuid)}/orders/", params)

        results = [
            self._parse_response_with_shape(order, shape, Contract, flat, flat_lists, joiner=joiner)
            for order in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_vehicle_orders = _iterator(list_vehicle_orders, "page")

    # Business Types endpoints
    def list_business_types(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List business types (`/api/business_types/`).

        Rows are `BusinessType` records, or, given any `shape` (`""` included), the dicts the API sent.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get("/api/business_types/", params)
        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=self._reference_rows(data["results"], BusinessType, shape, flat, joiner),
            meta=data.get("meta"),
        )

    iterate_business_types = _iterator(list_business_types, "page")

    def list_naics(
        self,
        page: int = 1,
        limit: int = 25,
        employee_limit: int | None = None,
        employee_limit_gte: int | None = None,
        employee_limit_lte: int | None = None,
        revenue_limit: int | None = None,
        revenue_limit_gte: int | None = None,
        revenue_limit_lte: int | None = None,
        search: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List NAICS codes (`/api/naics/`).

        Rows are `Naics` records, or, given any `shape` (`""` included), the dicts the API sent.
        When ``shape`` is omitted the API applies its own default. Passing any
        of the ``revenue_limit*`` / ``employee_limit*`` filters causes the API
        to widen the default shape to include ``size_standards`` and
        ``federal_obligations``.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        if employee_limit is not None:
            params["employee_limit"] = employee_limit
        if employee_limit_gte is not None:
            params["employee_limit_gte"] = employee_limit_gte
        if employee_limit_lte is not None:
            params["employee_limit_lte"] = employee_limit_lte
        if revenue_limit is not None:
            params["revenue_limit"] = revenue_limit
        if revenue_limit_gte is not None:
            params["revenue_limit_gte"] = revenue_limit_gte
        if revenue_limit_lte is not None:
            params["revenue_limit_lte"] = revenue_limit_lte
        if search is not None:
            params["search"] = search
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get("/api/naics/", params)
        return PaginatedResponse(
            count=data.get("count", 0),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=self._reference_rows(data.get("results") or [], Naics, shape, flat, joiner),
            meta=data.get("meta"),
        )

    iterate_naics = _iterator(list_naics, "page")

    # Entity endpoints
    def list_entities(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        search: str | Sequence[str] | None = None,
        cage_code: str | None = None,
        naics: str | Sequence[str] | None = None,
        name: str | None = None,
        psc: str | Sequence[str] | None = None,
        purpose_of_registration_code: str | None = None,
        socioeconomic: str | Sequence[str] | None = None,
        state: str | None = None,
        total_awards_obligated_gte: str | None = None,
        total_awards_obligated_lte: str | None = None,
        uei: str | None = None,
        zip_code: str | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List entities (vendors/recipients)

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.ENTITIES_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            search: Search query
            cage_code: CAGE code filter
            naics: NAICS code filter
            name: Entity name filter
            psc: PSC code filter
            purpose_of_registration_code: Purpose of registration code
            socioeconomic: Socioeconomic status filter; takes SAM business-type codes (e.g. "OY" Black American Owned, "A6" SBA-certified 8(a), "A2" Woman Owned — see `GET /api/business_types/`), not set-aside codes, and accepts pipe-separated values for OR semantics, e.g. ``socioeconomic="OY|A2"``
            state: State filter
            total_awards_obligated_gte: Total awards obligated >=
            total_awards_obligated_lte: Total awards obligated <=
            uei: Unique Entity Identifier
            zip_code: ZIP code filter
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.ENTITIES_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("search", _pipe(search)),
            ("cage_code", cage_code),
            ("naics", _pipe(naics)),
            ("name", name),
            ("psc", _pipe(psc)),
            ("purpose_of_registration_code", purpose_of_registration_code),
            ("socioeconomic", _pipe(socioeconomic)),
            ("state", state),
            ("total_awards_obligated_gte", total_awards_obligated_gte),
            ("total_awards_obligated_lte", total_awards_obligated_lte),
            ("uei", uei),
            ("zip_code", zip_code),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/entities/", params)

        # Always use dynamic parsing
        results = [
            self._parse_response_with_shape(entity, shape, Entity, flat, flat_lists, joiner=joiner)
            for entity in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_entities = _iterator(list_entities, "page")

    def get_entity(
        self,
        key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get entity by key (UEI or CAGE code)

        Args:
            key: Entity identifier (UEI or CAGE code)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.ENTITIES_COMPREHENSIVE` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.ENTITIES_COMPREHENSIVE)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/entities/{_segment(key)}/", params)
        return self._parse_response_with_shape(data, shape, Entity, flat, flat_lists, joiner=joiner)

    def get_entity_budget_flows(
        self,
        uei: str,
        page: int = 1,
        limit: int = 25,
        fiscal_year: int | None = None,
    ) -> EntityBudgetFlowPage:
        """Get budget flows for an entity (`/api/entities/{uei}/budget-flows/`).

        Standard page/limit pagination (default 25, max 100). Each row is an `EntityBudgetFlow`; the route is not shaped.

        Args:
            uei: Entity UEI. Required.
            page: Page number.
            limit: Results per page (max 100).
            fiscal_year: Optional fiscal year filter.
        """
        if not uei:
            raise TangoValidationError("UEI is required")
        params: dict[str, Any] = {"page": page, "limit": limit}
        if fiscal_year is not None:
            params["fiscal_year"] = fiscal_year
        data = self._get(f"/api/entities/{_segment(uei)}/budget-flows/", params)
        return EntityBudgetFlowPage(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=self._unshaped_rows(data, EntityBudgetFlow),
            meta=data.get("meta"),
            uei=data.get("uei"),
            fiscal_year=parse_int(data["fiscal_year"])
            if data.get("fiscal_year") is not None
            else None,
        )

    iterate_entity_budget_flows = _iterator(get_entity_budget_flows, "page")

    # Forecast endpoints
    def list_forecasts(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        agency: str | Sequence[str] | None = None,
        award_date_after: str | None = None,
        award_date_before: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        modified_after: str | None = None,
        modified_before: str | None = None,
        naics_code: str | Sequence[str] | None = None,
        naics_starts_with: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        search: str | Sequence[str] | None = None,
        source_system: str | Sequence[str] | None = None,
        status: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
        id: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """
        List contract forecasts

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.FORECASTS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            agency: Agency filter
            award_date_after: Award date after (YYYY-MM-DD)
            award_date_before: Award date before (YYYY-MM-DD)
            fiscal_year: Fiscal year (exact match)
            fiscal_year_gte: Fiscal year >=
            fiscal_year_lte: Fiscal year <=
            modified_after: Modified after date
            modified_before: Modified before date
            naics_code: NAICS code filter
            naics_starts_with: NAICS code prefix filter
            ordering: Sort field (prefix with '-' for descending)
            search: Search query
            source_system: Source system filter
            status: Status filter
            id: Forecast id; join several with `|`
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.FORECASTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("agency", _pipe(agency)),
            ("award_date_after", award_date_after),
            ("award_date_before", award_date_before),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("modified_after", modified_after),
            ("modified_before", modified_before),
            ("naics_code", _pipe(naics_code)),
            ("naics_starts_with", _pipe(naics_starts_with)),
            ("ordering", _comma(ordering)),
            ("search", _pipe(search)),
            ("source_system", _pipe(source_system)),
            ("status", _pipe(status)),
            ("id", _pipe(id)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/forecasts/", params)

        # Always use dynamic parsing
        results = [
            self._parse_response_with_shape(
                forecast, shape, Forecast, flat, flat_lists, joiner=joiner
            )
            for forecast in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_forecasts = _iterator(list_forecasts, "page")

    def get_forecast(
        self,
        id: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single forecast by id (`/api/forecasts/{id}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.FORECASTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/forecasts/{_segment(id)}/", params)
        return self._parse_response_with_shape(
            data, shape, Forecast, flat, flat_lists, joiner=joiner
        )

    # Opportunity endpoints
    def list_opportunities(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        active: bool | None = None,
        agency: str | Sequence[str] | None = None,
        first_notice_date_after: str | None = None,
        first_notice_date_before: str | None = None,
        last_notice_date_after: str | None = None,
        last_notice_date_before: str | None = None,
        naics: str | Sequence[str] | None = None,
        notice_type: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        place_of_performance: str | Sequence[str] | None = None,
        psc: str | Sequence[str] | None = None,
        response_deadline_after: str | None = None,
        response_deadline_before: str | None = None,
        search: str | None = None,
        set_aside: str | Sequence[str] | None = None,
        solicitation_number: str | Sequence[str] | None = None,
        *,
        awarded: bool | None = None,
        awardee_uei: str | Sequence[str] | None = None,
        exact: bool = False,
        domain: str | Sequence[str] | None = None,
        joiner: str = ".",
        opportunity_id: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """
        List contract opportunities/solicitations

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.OPPORTUNITIES_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            active: Filter by active status
            agency: Agency filter
            awarded: Filter by whether the opportunity has an award, either posted on it or linked to it from a separate award notice. Searches every opportunity rather than only active ones. Requires Tango API 5.5.0
            awardee_uei: Filter by the awardee's UEI (case-insensitive). OR several with ``|``. Searches every opportunity rather than only active ones. Requires Tango API 5.5.0
            first_notice_date_after: First notice date after
            first_notice_date_before: First notice date before
            last_notice_date_after: Last notice date after
            last_notice_date_before: Last notice date before
            naics: NAICS code filter
            notice_type: Notice type filter
            opportunity_id: Opportunity id; join several with `|`
            ordering: Sort field (prefix with '-' for descending)
            place_of_performance: Place of performance filter
            psc: PSC code filter
            response_deadline_after: Response deadline after
            response_deadline_before: Response deadline before
            search: Search query
            set_aside: Set-aside type filter
            solicitation_number: Solicitation number filter
            exact: If True, ask the API for an exact count. A filtered list past 10,000 matches otherwise reports an estimate (``count_type == "approximate"``) that is only a lower bound. Requires Tango API 5.11.1
            domain: Which listing to search, or a list to combine (`["sam", "ebuy"]` sends `sam,ebuy`); the API defaults to `"sam"` and returns 400 for a value it doesn't accept

        Returns:
            A `PaginatedResponse` whose `results` hold one entry per row: a shaped opportunity for a row from the default SAM.gov listing, an `EbuyOpportunity` for a row from the eBuy listing (`domain` includes `"ebuy"`), and, when a combined listing returns SAM.gov rows, the plain dict the API sent, because the API doesn't apply `shape` to those. `upstream_warnings` lists the parts of a combined listing the API couldn't include in this page, such as `"ebuy: unavailable"`.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.OPPORTUNITIES_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("active", active),
            ("agency", _pipe(agency)),
            ("awarded", awarded),
            ("awardee_uei", _pipe(awardee_uei)),
            ("domain", _comma(domain)),
            ("first_notice_date_after", first_notice_date_after),
            ("first_notice_date_before", first_notice_date_before),
            ("last_notice_date_after", last_notice_date_after),
            ("last_notice_date_before", last_notice_date_before),
            ("naics", _pipe(naics)),
            ("notice_type", _pipe(notice_type)),
            ("opportunity_id", _pipe(opportunity_id)),
            ("ordering", _comma(ordering)),
            ("place_of_performance", _pipe(place_of_performance)),
            ("psc", _pipe(psc)),
            ("response_deadline_after", response_deadline_after),
            ("response_deadline_before", response_deadline_before),
            ("search", search),
            ("set_aside", _pipe(set_aside)),
            ("solicitation_number", _pipe(solicitation_number)),
        ):
            if val is not None:
                params[key] = val

        if exact:
            params["exact"] = "true"
        data = self._get("/api/opportunities/", params)

        results: list[Any] = []
        for opp in data["results"]:
            if "domain" not in opp:
                results.append(
                    self._parse_response_with_shape(
                        opp, shape, Opportunity, flat, flat_lists, joiner=joiner
                    )
                )
            elif opp["domain"] == "ebuy":
                results.append(EbuyOpportunity.from_api(opp))
            else:
                # The API doesn't apply `shape` to rows that carry a `domain`, so parsing one against the shape would drop the fields it did send.
                results.append(opp)

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
            upstream_warnings=_upstream_warnings(data),
        )

    iterate_opportunities = _iterator(list_opportunities, "page")

    def get_opportunity(
        self,
        opportunity_id: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single opportunity by id (`/api/opportunities/{opportunity_id}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.OPPORTUNITIES_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/opportunities/{_segment(opportunity_id)}/", params)
        return self._parse_response_with_shape(
            data, shape, Opportunity, flat, flat_lists, joiner=joiner
        )

    # Notice endpoints
    def list_notices(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        active: bool | None = None,
        agency: str | Sequence[str] | None = None,
        naics: str | Sequence[str] | None = None,
        notice_type: str | Sequence[str] | None = None,
        posted_date_after: str | None = None,
        posted_date_before: str | None = None,
        psc: str | Sequence[str] | None = None,
        response_deadline_after: str | None = None,
        response_deadline_before: str | None = None,
        search: str | None = None,
        set_aside: str | Sequence[str] | None = None,
        solicitation_number: str | Sequence[str] | None = None,
        *,
        exact: bool = False,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List contract notices

        Note: the notices viewset rejects every ``?ordering=`` value at
        runtime, so this method does not expose an ``ordering`` kwarg.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.NOTICES_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            active: Filter by active status
            agency: Agency filter
            naics: NAICS code filter
            notice_type: Notice type filter
            posted_date_after: Posted date after
            posted_date_before: Posted date before
            psc: PSC code filter
            response_deadline_after: Response deadline after
            response_deadline_before: Response deadline before
            search: Search query
            set_aside: Set-aside type filter
            solicitation_number: Solicitation number filter
            exact: If True, ask the API for an exact count. A filtered list past 10,000 matches otherwise reports an estimate (``count_type == "approximate"``) that is only a lower bound. Requires Tango API 5.11.1
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.NOTICES_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("active", active),
            ("agency", _pipe(agency)),
            ("naics", _pipe(naics)),
            ("notice_type", _pipe(notice_type)),
            ("posted_date_after", posted_date_after),
            ("posted_date_before", posted_date_before),
            ("psc", _pipe(psc)),
            ("response_deadline_after", response_deadline_after),
            ("response_deadline_before", response_deadline_before),
            ("search", search),
            ("set_aside", _pipe(set_aside)),
            ("solicitation_number", _pipe(solicitation_number)),
        ):
            if val is not None:
                params[key] = val

        if exact:
            params["exact"] = "true"
        data = self._get("/api/notices/", params)

        # Always use dynamic parsing
        results = [
            self._parse_response_with_shape(notice, shape, Notice, flat, flat_lists, joiner=joiner)
            for notice in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_notices = _iterator(list_notices, "page")

    def get_notice(
        self,
        notice_id: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single notice by id (`/api/notices/{notice_id}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.NOTICES_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/notices/{_segment(notice_id)}/", params)
        return self._parse_response_with_shape(data, shape, Notice, flat, flat_lists, joiner=joiner)

    # Protest endpoints
    # See https://tango.makegov.com/docs/api-reference/protests.md
    # Note: Protests API does not support ordering (returns 400 if provided).
    # Use shape=...,dockets(...) to request nested dockets.
    def list_protests(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        source_system: str | Sequence[str] | None = None,
        outcome: str | Sequence[str] | None = None,
        case_type: str | Sequence[str] | None = None,
        agency: str | Sequence[str] | None = None,
        case_number: str | Sequence[str] | None = None,
        solicitation_number: str | Sequence[str] | None = None,
        protester: str | Sequence[str] | None = None,
        filed_date_after: str | None = None,
        filed_date_before: str | None = None,
        decision_date_after: str | None = None,
        decision_date_before: str | None = None,
        naics_code: str | None = None,
        search: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List bid protests.

        Returns case-level protest records. Use shape=...,dockets(...) to include
        nested dockets. API reference: https://tango.makegov.com/docs/api-reference/protests.md

        Note: the protests viewset does not advertise ``ordering`` and
        rejects every value at runtime, so this method does not expose an
        ``ordering`` kwarg.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.PROTESTS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            source_system: Filter by source system: gao, cofc, or sba_oha
            outcome: Filter by outcome (e.g. Denied, Dismissed, Withdrawn, Sustained)
            case_type: Filter by case type
            agency: Filter by protested agency text
            case_number: Filter by base case number, matched case-insensitively (e.g. b-423274 for GAO, 26-1391 for COFC, SIZ-6100 for SBA OHA)
            solicitation_number: Filter by exact solicitation number
            protester: Filter by protester name text
            filed_date_after: Filed date on or after
            filed_date_before: Filed date on or before
            decision_date_after: Decision date on or after
            decision_date_before: Decision date on or before
            naics_code: Filter by the NAICS code at issue in an SBA OHA size or NAICS appeal (e.g. 541519); GAO and COFC protests carry no NAICS code and never match
            search: Full-text search over protest searchable fields
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.PROTESTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("source_system", _pipe(source_system)),
            ("outcome", _pipe(outcome)),
            ("case_type", _pipe(case_type)),
            ("agency", _pipe(agency)),
            ("case_number", _pipe(case_number)),
            ("solicitation_number", _pipe(solicitation_number)),
            ("protester", _pipe(protester)),
            ("filed_date_after", filed_date_after),
            ("filed_date_before", filed_date_before),
            ("decision_date_after", decision_date_after),
            ("decision_date_before", decision_date_before),
            ("naics_code", naics_code),
            ("search", _pipe(search)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/protests/", params)

        results = [
            self._parse_response_with_shape(item, shape, Protest, flat, flat_lists, joiner=joiner)
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_protests = _iterator(list_protests, "page")

    def get_protest(
        self,
        case_id: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single protest by case_id (RFC 4122 UUID).

        Use shape=...,dockets(...) to include nested dockets.
        API reference: https://tango.makegov.com/docs/api-reference/protests.md

        Args:
            case_id: Deterministic case UUID (from source_system + base_case_number)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.PROTESTS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.PROTESTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/protests/{_segment(case_id)}/", params)
        return self._parse_response_with_shape(
            data, shape, Protest, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # Contract Disputes Act appeals (CBCA and ASBCA)
    # ============================================================================

    def list_contract_appeals(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        board: str | Sequence[str] | None = None,
        docket: str | Sequence[str] | None = None,
        appellant: str | Sequence[str] | None = None,
        judge: str | Sequence[str] | None = None,
        decision_type: str | Sequence[str] | None = None,
        decision_date_after: str | None = None,
        decision_date_before: str | None = None,
        listed: bool | None = None,
        document_id: str | None = None,
        search: str | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List Contract Disputes Act appeal decisions.

        Decisions of the Civilian Board of Contract Appeals (CBCA) and the Armed
        Services Board of Contract Appeals (ASBCA) — appeals of a contracting
        officer's decision, which is a different dispute from a bid protest. For
        protests, use :meth:`list_protests`.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.CONTRACT_APPEALS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            board: ``cbca`` or ``asbca``. Multi-value: ``cbca|asbca``
            docket: Exact docket match, e.g. ``3288-R``, ``59116`` or
                ``7092-C(6682, 6765, 6767)``. A leading ``CBCA`` / ``ASBCA`` and
                ``No.`` / ``Nos.`` are ignored, so a docket can be pasted as it is
                cited. Commas are part of a docket, never a separator; OR several
                with ``|``
            appellant: Case-insensitive substring match on the appellant's name
                (min 2 characters)
            judge: Case-insensitive exact match on the judge as the listing names
                them
            decision_type: CBCA only — ``Decision``, ``Dismissal``, ``Order``,
                ``Full Board Order``, or the listing's own text where it matches
                none of those. ASBCA rows carry no type
            decision_date_after: Decided on or after (YYYY-MM-DD)
            decision_date_before: Decided on or before (YYYY-MM-DD)
            listed: Whether the board's newest listing still carries the decision.
                ``False`` returns the ones it has dropped, which are kept here
                rather than deleted
            document_id: The board's own document id
            search: Ranked full-text search over the appellant and the full
                decision text (min 2 characters). Wrap in double quotes for a
                phrase. Free at every plan, and it returns no fragment of the
                text — only reading ``decision_text`` needs Enterprise
            ordering: Sort field — ``decision_date`` (the default, as
                ``-decision_date``), ``appellant``, ``first_listed_at`` or
                ``rank``. ``rank`` requires a non-empty ``search``
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.CONTRACT_APPEALS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("board", _pipe(board)),
            ("docket", _pipe(docket)),
            ("appellant", _pipe(appellant)),
            ("judge", _pipe(judge)),
            ("decision_type", _pipe(decision_type)),
            ("decision_date_after", decision_date_after),
            ("decision_date_before", decision_date_before),
            ("listed", listed),
            ("document_id", document_id),
            ("search", search),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/contract_appeals/", params)

        results = [
            self._parse_response_with_shape(
                item, shape, ContractAppeal, flat, flat_lists, joiner=joiner
            )
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_contract_appeals = _iterator(list_contract_appeals, "page")

    def get_contract_appeal(
        self,
        appeal_id: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single Contract Disputes Act appeal decision by uuid.

        Args:
            appeal_id: Decision UUID
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.CONTRACT_APPEALS_COMPREHENSIVE` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.CONTRACT_APPEALS_COMPREHENSIVE)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/contract_appeals/{_segment(appeal_id)}/", params)
        return self._parse_response_with_shape(
            data, shape, ContractAppeal, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # Federal Register documents
    # ============================================================================

    def list_federal_register_documents(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        search: str | None = None,
        document_number: str | Sequence[str] | None = None,
        type: str | Sequence[str] | None = None,
        agency: str | Sequence[str] | None = None,
        fr_agency: str | Sequence[str] | None = None,
        publication_date_after: str | None = None,
        publication_date_before: str | None = None,
        effective_on_after: str | None = None,
        effective_on_before: str | None = None,
        comments_close_on_after: str | None = None,
        comments_close_on_before: str | None = None,
        comments_open: bool | None = None,
        cfr_title: str | None = None,
        cfr_part: str | None = None,
        significant: bool | None = None,
        rin: str | Sequence[str] | None = None,
        executive_order_number: str | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List Federal Register documents.

        Rules, proposed rules, notices and presidential documents published in the Federal Register since 1994.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.FEDERAL_REGISTER_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            search: Ranked full-text search over the title, abstract and action. Wrap in double quotes for a phrase
            document_number: Exact FR document number, e.g. ``2016-31922``. OR several with ``|``. A number the Federal Register reused before 2016 matches every document that carries it
            type: ``Notice``, ``Rule``, ``Proposed Rule``, ``Presidential Document``, ``Correction``, ``Sunshine Act Document`` or ``Uncategorized Document`` (case-insensitive). OR several with ``|``. Documents published before 2008 are mostly ``Uncategorized Document``
            agency: A Tango agency name, abbreviation, code or organization key, e.g. ``EPA``. Matches a document when any agency it lists falls within that organization, so a department includes its sub-agencies. OR several with ``|``
            fr_agency: The Federal Register's own agency slug, e.g. ``environmental-protection-agency``. OR several with ``|``
            publication_date_after: Published on or after (YYYY-MM-DD)
            publication_date_before: Published on or before (YYYY-MM-DD)
            effective_on_after: Effective on or after (YYYY-MM-DD)
            effective_on_before: Effective on or before (YYYY-MM-DD)
            comments_close_on_after: Comment period closes on or after (YYYY-MM-DD)
            comments_close_on_before: Comment period closes on or before (YYYY-MM-DD)
            comments_open: ``True`` for documents whose comment period closes today or later, ``False`` for those already closed. Documents with no comment deadline match neither
            cfr_title: A CFR title number, e.g. ``40``
            cfr_part: A CFR part number, e.g. ``52``. Requires ``cfr_title``, and both must match the same CFR reference
            significant: Significant under Executive Order 12866
            rin: A Regulation Identifier Number, e.g. ``2060-AV16``. OR several with ``|``
            executive_order_number: Exact executive order number
            ordering: Sort field — ``publication_date`` (the default, as ``-publication_date``), ``effective_on``, ``comments_close_on``, ``document_number`` or ``rank``. ``rank`` requires a non-empty ``search``
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.FEDERAL_REGISTER_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("search", search),
            ("document_number", _pipe(document_number)),
            ("type", _pipe(type)),
            ("agency", _pipe(agency)),
            ("fr_agency", _pipe(fr_agency)),
            ("publication_date_after", publication_date_after),
            ("publication_date_before", publication_date_before),
            ("effective_on_after", effective_on_after),
            ("effective_on_before", effective_on_before),
            ("comments_close_on_after", comments_close_on_after),
            ("comments_close_on_before", comments_close_on_before),
            ("comments_open", comments_open),
            ("cfr_title", cfr_title),
            ("cfr_part", cfr_part),
            ("significant", significant),
            ("rin", _pipe(rin)),
            ("executive_order_number", executive_order_number),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/federal_register/", params)

        results = [
            self._parse_response_with_shape(
                item, shape, FederalRegisterDocument, flat, flat_lists, joiner=joiner
            )
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_federal_register_documents = _iterator(list_federal_register_documents, "page")

    def get_federal_register_document(
        self,
        document_uuid: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single Federal Register document by uuid.

        The detail route takes the document's ``uuid``, not its ``document_number``, which is not unique on its own.
        To look a document up by number, use ``list_federal_register_documents(document_number=...)``.

        Args:
            document_uuid: Document UUID
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.FEDERAL_REGISTER_COMPREHENSIVE` by default), and `""` sends none. Name `full_text` here to get the document's plain text, which can run to several MB
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.FEDERAL_REGISTER_COMPREHENSIVE)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/federal_register/{_segment(document_uuid)}/", params)
        return self._parse_response_with_shape(
            data, shape, FederalRegisterDocument, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # Award announcements
    # ============================================================================

    def list_award_announcements(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        search: str | None = None,
        source: str | None = None,
        agency: str | Sequence[str] | None = None,
        component: str | Sequence[str] | None = None,
        published_date_after: str | None = None,
        published_date_before: str | None = None,
        award_date_after: str | None = None,
        award_date_before: str | None = None,
        amount_min: int | float | str | None = None,
        amount_max: int | float | str | None = None,
        piid: str | Sequence[str] | None = None,
        awardee: str | None = None,
        uei: str | None = None,
        action_type: str | Sequence[str] | None = None,
        announcement_type: str | Sequence[str] | None = None,
        civilian: bool | None = None,
        small_business: bool | None = None,
        is_modification: bool | None = None,
        is_multiple_award: bool | None = None,
        include_withdrawn: bool | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List federal award announcements (Tango API 5.14.0).

        Announcements come from two sources, named on every row in ``source``.
        ``official_release`` rows are the awards of $7.5 million or more in the Department of War's daily contracts release, with the text as published.
        ``makegov_generated`` rows cover new civilian IDVs of $25 million or more and every new OTA and OT IDV: MakeGov writes them from FPDS data with a language model, and they are not government text.

        A generated announcement is dropped when an official release covers the same award.
        Announcements DoD later withdrew are hidden unless ``include_withdrawn=True``.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.AWARD_ANNOUNCEMENTS_MINIMAL` by default, which leaves out `text`), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            search: Full-text search over the title and text; a match in the title ranks above a match in the text. Wrap in double quotes for a phrase
            source: ``official_release`` or ``makegov_generated``
            agency: A Tango agency name, abbreviation, code or organization key for the awarding organization, e.g. ``Navy``. OR several with ``|``
            component: DoD component as printed in the official release's section header, e.g. ``NAVY``. Case-insensitive exact match. OR several with ``|``. Generated announcements have no component
            published_date_after: Published on or after (YYYY-MM-DD)
            published_date_before: Published on or before (YYYY-MM-DD)
            award_date_after: Awarded on or after (YYYY-MM-DD)
            award_date_before: Awarded on or before (YYYY-MM-DD)
            amount_min: Amount at least this many US dollars
            amount_max: Amount at most this many US dollars
            piid: A contract number named in the announcement, e.g. ``N00019-25-C-0070`` or ``N0001925C0070``. Dashes and case are ignored. OR several with ``|``
            awardee: Case-insensitive substring of an awardee name, at least 3 characters
            uei: An exact awardee UEI. Official releases print no UEI, so this matches only where one was resolved
            action_type: Action type, e.g. ``new_award``. OR several with ``|``
            announcement_type: Announcement type. OR several with ``|``
            civilian: Announces a civilian award
            small_business: ``True`` keeps announcements with at least one small-business awardee, ``False`` those whose awardees are stated not to be small. Generated announcements state neither, so they match neither
            is_modification: Announces a modification to an existing contract
            is_multiple_award: Names more than one awardee
            include_withdrawn: Include announcements DoD later withdrew
            ordering: Sort field — ``published_date``, ``amount`` or ``rank``, with a leading ``-`` for descending. Defaults to ``-published_date``, or to ``-rank`` under ``search``. ``rank`` requires a non-empty ``search``
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.AWARD_ANNOUNCEMENTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("search", search),
            ("source", source),
            ("agency", _pipe(agency)),
            ("component", _pipe(component)),
            ("published_date_after", published_date_after),
            ("published_date_before", published_date_before),
            ("award_date_after", award_date_after),
            ("award_date_before", award_date_before),
            ("amount_min", amount_min),
            ("amount_max", amount_max),
            ("piid", _pipe(piid)),
            ("awardee", awardee),
            ("uei", uei),
            ("action_type", _pipe(action_type)),
            ("announcement_type", _pipe(announcement_type)),
            ("civilian", civilian),
            ("small_business", small_business),
            ("is_modification", is_modification),
            ("is_multiple_award", is_multiple_award),
            ("include_withdrawn", include_withdrawn),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/news/award_announcements/", params)

        results = [
            self._parse_response_with_shape(
                item, shape, AwardAnnouncement, flat, flat_lists, joiner=joiner
            )
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_award_announcements = _iterator(list_award_announcements, "page")

    def get_award_announcement(
        self,
        announcement_uuid: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single award announcement by uuid (Tango API 5.14.0).

        A withdrawn announcement stays retrievable here, with ``is_withdrawn`` set, even though lists hide it by default.
        Rows with ``source="makegov_generated"`` are written by MakeGov from FPDS data with a language model and are not government text.

        Args:
            announcement_uuid: Announcement UUID
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.AWARD_ANNOUNCEMENTS_COMPREHENSIVE` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.AWARD_ANNOUNCEMENTS_COMPREHENSIVE)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/news/award_announcements/{_segment(announcement_uuid)}/", params)
        return self._parse_response_with_shape(
            data, shape, AwardAnnouncement, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # GSA eBuy requests
    # ============================================================================

    def list_ebuy_requests(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        search: str | Sequence[str] | None = None,
        rfq_id: str | Sequence[str] | None = None,
        reference_number: str | Sequence[str] | None = None,
        request_type: str | Sequence[str] | None = None,
        status: str | Sequence[str] | None = None,
        sin: str | Sequence[str] | None = None,
        schedule: str | Sequence[str] | None = None,
        buyer_agency: str | Sequence[str] | None = None,
        agency: str | Sequence[str] | None = None,
        contract_number: str | Sequence[str] | None = None,
        issue_date_after: str | None = None,
        issue_date_before: str | None = None,
        close_date_after: str | None = None,
        close_date_before: str | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List GSA eBuy requests (RFQs, RFPs and RFIs).

        Requires the Pro tier or above; below it the API returns 403.
        Results are scoped to your account: you see only requests posted under the GSA schedule contracts linked to it.
        With no linked contract the page is empty rather than an error, so use ``get_ebuy_access()`` to tell "no access" from "no matches".

        ``status`` is frozen at the last state the request was seen in.
        Only currently-active requests are carried, so a request that closes stops appearing rather than getting a final row, and ``Open`` means "open the last time it was seen".
        Read ``last_seen`` for staleness.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.EBUY_REQUESTS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            search: Full-text search over the title, description, reference number, request id and attachment text. Results rank by relevance unless ``ordering`` is given
            rfq_id: Exact request id, e.g. ``RFQ1835158``. OR several with ``|``
            reference_number: The buyer's own solicitation number; dashes are ignored
            request_type: ``RFQ``, ``RFP`` or ``RFI``. OR several with ``|``
            status: ``Open`` or ``Cancelled``, as last seen. OR several with ``|``
            sin: Special Item Number, e.g. ``54151S``. OR several with ``|``
            schedule: GSA schedule. OR several with ``|``
            buyer_agency: The buyer agency as eBuy names it (free text). OR several with ``|``
            agency: A Tango agency name, abbreviation, code or organization key, e.g. ``GSA``. Matches the whole organization subtree, so a department includes its sub-agencies. OR several with ``|``. Requires Tango API 5.3.0
            contract_number: Narrow to requests posted under one of your own linked contracts; a list ORs several. A contract not linked to your account returns an empty page, not an error
            issue_date_after: Issued on or after (YYYY-MM-DD)
            issue_date_before: Issued on or before (YYYY-MM-DD)
            close_date_after: Closes on or after (YYYY-MM-DD)
            close_date_before: Closes on or before (YYYY-MM-DD)
            ordering: Sort field — ``issue_date`` (the default, as ``-issue_date``), ``close_date``, ``last_seen`` or ``modified``. Prefix ``-`` for descending
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.EBUY_REQUESTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("search", _pipe(search)),
            ("rfq_id", _pipe(rfq_id)),
            ("reference_number", _pipe(reference_number)),
            ("request_type", _pipe(request_type)),
            ("status", _pipe(status)),
            ("sin", _pipe(sin)),
            ("schedule", _pipe(schedule)),
            ("buyer_agency", _pipe(buyer_agency)),
            ("agency", _pipe(agency)),
            ("contract_number", _pipe(contract_number)),
            ("issue_date_after", issue_date_after),
            ("issue_date_before", issue_date_before),
            ("close_date_after", close_date_after),
            ("close_date_before", close_date_before),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/ebuy/requests/", params)

        results = [
            self._parse_response_with_shape(
                item, shape, EbuyRequest, flat, flat_lists, joiner=joiner
            )
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_ebuy_requests = _iterator(list_ebuy_requests, "page")

    def get_ebuy_request(
        self,
        rfq_id: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single GSA eBuy request by its request id.

        A request outside your account's scope raises ``TangoNotFoundError``, the same as an id that does not exist.

        Args:
            rfq_id: Request id, e.g. ``RFQ1835158``
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.EBUY_REQUESTS_COMPREHENSIVE` by default: every field plus the `organization` and `attachments` expands), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.EBUY_REQUESTS_COMPREHENSIVE)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/ebuy/requests/{_segment(rfq_id)}/", params)
        return self._parse_response_with_shape(
            data, shape, EbuyRequest, flat, flat_lists, joiner=joiner
        )

    def get_ebuy_attachment_url(self, rfq_id: str, doc_seq_num: int) -> str:
        """
        Get a short-lived download URL for one attachment on a GSA eBuy request.

        The API answers with a redirect to a signed URL that expires after about five minutes; this returns that URL without downloading the document.
        Fetch it promptly, and call this again rather than storing it.

        Args:
            rfq_id: Request id, e.g. ``RFQ1835158``
            doc_seq_num: The attachment's ``doc_seq_num`` from ``get_ebuy_request()``

        Raises:
            TangoAttachmentLinkError: The entry is an external link (``is_link``), not a stored document. The link is on ``.url`` and in the message. Subclasses ``TangoValidationError``.
            TangoNotFoundError: The request is unknown or outside your scope, the attachment does not exist, or its document has not been captured yet.
        """
        endpoint = f"/api/ebuy/requests/{_segment(rfq_id)}/attachments/{int(doc_seq_num)}/download/"
        url = urljoin(f"{self.base_url}/", endpoint.lstrip("/"))

        response = self._send("GET", url, follow_redirects=False)
        self._last_response_headers = response.headers
        self._last_rate_limit_info = self._parse_rate_limit_headers(response.headers)

        location = response.headers.get("Location")
        if response.is_redirect and location:
            return str(location)

        if response.status_code in (400, 404):
            try:
                error_data = response.json() if response.content else {}
            except ValueError:
                error_data = {}
            if not isinstance(error_data, dict):
                error_data = {}
            if response.status_code == 400 and error_data.get("url"):
                raise TangoAttachmentLinkError(
                    f"Attachment {doc_seq_num} on {rfq_id} is an external link, not a stored document: {error_data['url']}",
                    response.status_code,
                    error_data,
                )
            if response.status_code == 404:
                raise TangoNotFoundError(
                    error_data.get("detail") or "Resource not found",
                    response.status_code,
                    error_data,
                )

        self._raise_for_status(response)
        raise TangoAPIError(
            f"Expected a redirect to the attachment, got status {response.status_code}",
            response.status_code,
        )

    def get_ebuy_access(self) -> EbuyAccess:
        """
        Check whether your account can read GSA eBuy requests.

        ``list_ebuy_requests()`` returns an empty page, not an error, when no contract is linked; this tells the two apart.
        ``reason`` is ``"tier_required"`` below the Pro tier (it wins when both apply), ``"no_contract_grant"`` when no contract is linked, and ``None`` when ``enabled`` is true.
        ``contracts`` lists your own linked contracts, sorted.
        """
        data = self._get("/api/ebuy/access/")
        return EbuyAccess(
            enabled=bool(data.get("enabled")),
            reason=data.get("reason"),
            contracts=list(data.get("contracts") or []),
        )

    # ============================================================================
    # DLA DIBBS (RFQs, RFPs, awards)
    # ============================================================================

    def list_dibbs_rfqs(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        nsn: str | Sequence[str] | None = None,
        part_number: str | Sequence[str] | None = None,
        solicitation: str | Sequence[str] | None = None,
        purchase_request: str | Sequence[str] | None = None,
        organization: str | Sequence[str] | None = None,
        status_code: str | Sequence[str] | None = None,
        set_aside: str | Sequence[str] | None = None,
        open: bool | None = None,
        quantity_min: int | None = None,
        quantity_max: int | None = None,
        issue_date_after: str | None = None,
        issue_date_before: str | None = None,
        return_by_date_after: str | None = None,
        return_by_date_before: str | None = None,
        search: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        fsc: str | Sequence[str] | None = None,
        approved_source_cage_code: str | Sequence[str] | None = None,
        approved_part_number: str | Sequence[str] | None = None,
        reference_cage_code: str | Sequence[str] | None = None,
        prior_awardee_cage_code: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List DLA DIBBS request-for-quote solicitations.

        API reference: https://tango.makegov.com/docs/api-reference/dibbs.md

        On the Small plan and above, `shape` takes the expands parsed from the RFQ's solicitation document: `details`, `approved_sources`, `reference_drawings`, `procurement_history` (the NSN's prior awards), and `text`.
        On a list page `text` carries only the counts and status: naming `text(extracted_text)` here raises `TangoValidationError` (a 400 `unknown_field`), and `text(*)` leaves the body out, so fetch it with `get_dibbs_rfq()`.
        Below Small the API strips those expands rather than refusing the request, and names them in `meta.upgrade_hints.fields`.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.DIBBS_RFQS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            nsn: Filter by National Stock Number
            part_number: Filter by manufacturer part number
            fsc: Filter by four-digit Federal Supply Class (NSN prefix), e.g. "6515" or "6515|6530"
            solicitation: Filter by solicitation number
            purchase_request: Filter by purchase request number
            organization: Filter by buying organization id
            status_code: Filter by DIBBS status code
            set_aside: Filter by set-aside code
            open: True returns only RFQs whose return_by_date has not passed.
                ``is_open`` is derived at query time, so filter with this rather
                than shaping on ``is_open``
            quantity_min: Minimum quantity
            quantity_max: Maximum quantity
            issue_date_after: Issue date on or after (YYYY-MM-DD)
            issue_date_before: Issue date on or before (YYYY-MM-DD)
            return_by_date_after: Return-by date on or after (YYYY-MM-DD)
            return_by_date_before: Return-by date on or before (YYYY-MM-DD)
            search: Full-text search
            ordering: Sort field (issue_date, return_by_date, quantity, rank, modified)
            approved_source_cage_code: RFQs listing this CAGE code as an approved source (Small plan and above)
            approved_part_number: RFQs listing this part number for an approved source (Small plan and above)
            reference_cage_code: RFQs citing a reference drawing under this CAGE code (Small plan and above)
            prior_awardee_cage_code: RFQs whose NSN this CAGE code has won before (Small plan and above)

        The four parsed-document filters raise `TangoAPIError` with `code="tier_required"` below the Small plan.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.DIBBS_RFQS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("nsn", _pipe(nsn)),
            ("part_number", _pipe(part_number)),
            ("fsc", _pipe(fsc)),
            ("approved_source_cage_code", _pipe(approved_source_cage_code)),
            ("approved_part_number", _pipe(approved_part_number)),
            ("reference_cage_code", _pipe(reference_cage_code)),
            ("prior_awardee_cage_code", _pipe(prior_awardee_cage_code)),
            ("solicitation", _pipe(solicitation)),
            ("purchase_request", _pipe(purchase_request)),
            ("organization", _pipe(organization)),
            ("status_code", _pipe(status_code)),
            ("set_aside", _pipe(set_aside)),
            ("open", open),
            ("quantity_min", quantity_min),
            ("quantity_max", quantity_max),
            ("issue_date_after", issue_date_after),
            ("issue_date_before", issue_date_before),
            ("return_by_date_after", return_by_date_after),
            ("return_by_date_before", return_by_date_before),
            ("search", _pipe(search)),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/dibbs/rfqs/", params)

        results = [
            self._parse_response_with_shape(item, shape, DibbsRfq, flat, flat_lists, joiner=joiner)
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_dibbs_rfqs = _iterator(list_dibbs_rfqs, "page")

    def get_dibbs_rfq(
        self,
        uuid: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single DIBBS RFQ by uuid.

        API reference: https://tango.makegov.com/docs/api-reference/dibbs.md

        Retrieve is the only place the solicitation document's full text is served: name it as `text(extracted_text)` (Small plan and above), e.g. `shape="uuid,solicitation,text(extracted_text,page_count)"`.
        Bodies average about 68,000 characters and reach about 1.2 million, which is why the list endpoint leaves them out.

        Args:
            uuid: RFQ UUID
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.DIBBS_RFQS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.DIBBS_RFQS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/dibbs/rfqs/{_segment(uuid)}/", params)
        return self._parse_response_with_shape(
            data, shape, DibbsRfq, flat, flat_lists, joiner=joiner
        )

    def list_dibbs_rfps(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        nsn: str | Sequence[str] | None = None,
        part_number: str | Sequence[str] | None = None,
        solicitation: str | Sequence[str] | None = None,
        organization: str | Sequence[str] | None = None,
        buyer_code: str | Sequence[str] | None = None,
        open: bool | None = None,
        issued_date_after: str | None = None,
        issued_date_before: str | None = None,
        closes_date_after: str | None = None,
        closes_date_before: str | None = None,
        search: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        fsc: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List DLA DIBBS request-for-proposal solicitations.

        API reference: https://tango.makegov.com/docs/api-reference/dibbs.md

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.DIBBS_RFPS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            nsn: Filter by National Stock Number
            part_number: Filter by manufacturer part number
            fsc: Filter by four-digit Federal Supply Class (NSN prefix), e.g. "6515" or "6515|6530"
            solicitation: Filter by solicitation number
            organization: Filter by buying organization id
            buyer_code: Filter by buyer code
            open: True returns only RFPs whose closes_date has not passed.
                ``is_open`` is derived at query time, so filter with this rather
                than shaping on ``is_open``
            issued_date_after: Issued date on or after (YYYY-MM-DD)
            issued_date_before: Issued date on or before (YYYY-MM-DD)
            closes_date_after: Closes date on or after (YYYY-MM-DD)
            closes_date_before: Closes date on or before (YYYY-MM-DD)
            search: Full-text search
            ordering: Sort field (issued_date, closes_date, rank, modified)
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.DIBBS_RFPS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("nsn", _pipe(nsn)),
            ("part_number", _pipe(part_number)),
            ("fsc", _pipe(fsc)),
            ("solicitation", _pipe(solicitation)),
            ("organization", _pipe(organization)),
            ("buyer_code", _pipe(buyer_code)),
            ("open", open),
            ("issued_date_after", issued_date_after),
            ("issued_date_before", issued_date_before),
            ("closes_date_after", closes_date_after),
            ("closes_date_before", closes_date_before),
            ("search", _pipe(search)),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/dibbs/rfps/", params)

        results = [
            self._parse_response_with_shape(item, shape, DibbsRfp, flat, flat_lists, joiner=joiner)
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_dibbs_rfps = _iterator(list_dibbs_rfps, "page")

    def get_dibbs_rfp(
        self,
        uuid: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single DIBBS RFP by uuid.

        API reference: https://tango.makegov.com/docs/api-reference/dibbs.md

        Args:
            uuid: RFP UUID
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.DIBBS_RFPS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.DIBBS_RFPS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/dibbs/rfps/{_segment(uuid)}/", params)
        return self._parse_response_with_shape(
            data, shape, DibbsRfp, flat, flat_lists, joiner=joiner
        )

    def list_dibbs_awards(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        award_number: str | Sequence[str] | None = None,
        delivery_order_number: str | Sequence[str] | None = None,
        solicitation: str | Sequence[str] | None = None,
        purchase_request: str | Sequence[str] | None = None,
        nsn: str | Sequence[str] | None = None,
        part_number: str | Sequence[str] | None = None,
        awardee_cage: str | Sequence[str] | None = None,
        entity: str | Sequence[str] | None = None,
        organization: str | Sequence[str] | None = None,
        total_contract_price_min: float | None = None,
        total_contract_price_max: float | None = None,
        award_date_after: str | None = None,
        award_date_before: str | None = None,
        posted_date_after: str | None = None,
        posted_date_before: str | None = None,
        search: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        fsc: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List DLA DIBBS awards.

        WARNING: ``total_contract_price`` is the *order* total repeated on every
        line item of the award. Never sum it across rows — doing so multiplies the
        value by the line-item count. Deduplicate on ``award_number`` +
        ``delivery_order_number`` first.

        API reference: https://tango.makegov.com/docs/api-reference/dibbs.md

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.DIBBS_AWARDS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            award_number: Filter by award (contract) number
            delivery_order_number: Filter by delivery order number
            solicitation: Filter by solicitation number
            purchase_request: Filter by purchase request number
            nsn: Filter by National Stock Number
            part_number: Filter by manufacturer part number
            fsc: Filter by four-digit Federal Supply Class (NSN prefix), e.g. "6515" or "6515|6530"
            awardee_cage: Filter by awardee CAGE code
            entity: Filter by awardee entity id
            organization: Filter by buying organization id
            total_contract_price_min: Minimum order total
            total_contract_price_max: Maximum order total
            award_date_after: Award date on or after (YYYY-MM-DD)
            award_date_before: Award date on or before (YYYY-MM-DD)
            posted_date_after: Posted date on or after (YYYY-MM-DD)
            posted_date_before: Posted date on or before (YYYY-MM-DD)
            search: Full-text search
            ordering: Sort field (award_date, posted_date, total_contract_price, rank, modified)
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.DIBBS_AWARDS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("award_number", _pipe(award_number)),
            ("delivery_order_number", _pipe(delivery_order_number)),
            ("solicitation", _pipe(solicitation)),
            ("purchase_request", _pipe(purchase_request)),
            ("nsn", _pipe(nsn)),
            ("part_number", _pipe(part_number)),
            ("fsc", _pipe(fsc)),
            ("awardee_cage", _pipe(awardee_cage)),
            ("entity", _pipe(entity)),
            ("organization", _pipe(organization)),
            ("total_contract_price_min", total_contract_price_min),
            ("total_contract_price_max", total_contract_price_max),
            ("award_date_after", award_date_after),
            ("award_date_before", award_date_before),
            ("posted_date_after", posted_date_after),
            ("posted_date_before", posted_date_before),
            ("search", _pipe(search)),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/dibbs/awards/", params)

        results = [
            self._parse_response_with_shape(
                item, shape, DibbsAward, flat, flat_lists, joiner=joiner
            )
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_dibbs_awards = _iterator(list_dibbs_awards, "page")

    def get_dibbs_award(
        self,
        uuid: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single DIBBS award by uuid.

        API reference: https://tango.makegov.com/docs/api-reference/dibbs.md

        Args:
            uuid: Award UUID
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.DIBBS_AWARDS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.DIBBS_AWARDS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/dibbs/awards/{_segment(uuid)}/", params)
        return self._parse_response_with_shape(
            data, shape, DibbsAward, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # Exclusions (SAM.gov debarments)
    # ============================================================================

    def list_exclusions(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        uei: str | Sequence[str] | None = None,
        entity_uei: str | Sequence[str] | None = None,
        cage_code: str | Sequence[str] | None = None,
        npi: str | Sequence[str] | None = None,
        classification_type: str | Sequence[str] | None = None,
        exclusion_type: str | Sequence[str] | None = None,
        exclusion_program: str | Sequence[str] | None = None,
        excluding_agency_code: str | Sequence[str] | None = None,
        excluding_agency_name: str | Sequence[str] | None = None,
        active: bool | None = None,
        delisted: bool | None = None,
        activate_date_after: str | None = None,
        activate_date_before: str | None = None,
        termination_date_after: str | None = None,
        termination_date_before: str | None = None,
        update_date_after: str | None = None,
        update_date_before: str | None = None,
        search: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        agency: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List SAM.gov exclusion (debarment) records.

        API reference: https://tango.makegov.com/docs/api-reference/exclusions.md

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.EXCLUSIONS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            uei: Filter by UEI
            entity_uei: Filter by the linked entity's UEI
            cage_code: Filter by CAGE code
            npi: Filter by NPI (National Provider Identifier)
            classification_type: Filter by classification (Firm, Individual, Vessel, ...)
            exclusion_type: Filter by exclusion type
            exclusion_program: Filter by exclusion program
            agency: Excluding agency as a Tango organization. A Tango agency name, abbreviation, code or organization key, e.g. ``EPA``. Matches the whole organization subtree, so a department includes its sub-agencies. OR several with ``|``
            excluding_agency_code: Filter by excluding agency code
            excluding_agency_name: Filter by excluding agency name
            active: True returns only records currently in effect.
                ``is_currently_excluded`` is derived at query time, so filter with
                this rather than shaping on ``is_currently_excluded``
            delisted: Filter by delisted state
            activate_date_after: Activate date on or after (YYYY-MM-DD)
            activate_date_before: Activate date on or before (YYYY-MM-DD)
            termination_date_after: Termination date on or after (YYYY-MM-DD)
            termination_date_before: Termination date on or before (YYYY-MM-DD)
            update_date_after: Update date on or after (YYYY-MM-DD)
            update_date_before: Update date on or before (YYYY-MM-DD)
            search: Full-text search
            ordering: Sort field (activate_date, termination_date, create_date,
                update_date, rank, modified)
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.EXCLUSIONS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("uei", _pipe(uei)),
            ("entity_uei", _pipe(entity_uei)),
            ("cage_code", _pipe(cage_code)),
            ("npi", _pipe(npi)),
            ("classification_type", _pipe(classification_type)),
            ("exclusion_type", _pipe(exclusion_type)),
            ("exclusion_program", _pipe(exclusion_program)),
            ("agency", _pipe(agency)),
            ("excluding_agency_code", _pipe(excluding_agency_code)),
            ("excluding_agency_name", _pipe(excluding_agency_name)),
            ("active", active),
            ("delisted", delisted),
            ("activate_date_after", activate_date_after),
            ("activate_date_before", activate_date_before),
            ("termination_date_after", termination_date_after),
            ("termination_date_before", termination_date_before),
            ("update_date_after", update_date_after),
            ("update_date_before", update_date_before),
            ("search", _pipe(search)),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/exclusions/", params)

        results = [
            self._parse_response_with_shape(item, shape, Exclusion, flat, flat_lists, joiner=joiner)
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_exclusions = _iterator(list_exclusions, "page")

    def get_exclusion(
        self,
        exclusion_key: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single exclusion by exclusion_key.

        API reference: https://tango.makegov.com/docs/api-reference/exclusions.md

        Args:
            exclusion_key: Deterministic exclusion key
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.EXCLUSIONS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.EXCLUSIONS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/exclusions/{_segment(exclusion_key)}/", params)
        return self._parse_response_with_shape(
            data, shape, Exclusion, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # SBIR/STTR (topics, DoD DSIP solicitations)
    # ============================================================================

    def list_sbir_topics(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        topic_number: str | None = None,
        solicitation_number: str | None = None,
        cycle_name: str | None = None,
        agency: str | Sequence[str] | None = None,
        activity: str | None = None,
        year: int | None = None,
        doc_source: str | None = None,
        open_date_after: str | None = None,
        open_date_before: str | None = None,
        close_date_after: str | None = None,
        close_date_before: str | None = None,
        release_date_after: str | None = None,
        release_date_before: str | None = None,
        search: str | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List SBIR/STTR topics.

        API reference: https://tango.makegov.com/docs/api-reference/sbir.md

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.SBIR_TOPICS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            topic_number: Filter by topic number
            solicitation_number: Filter by solicitation number
            cycle_name: Filter by DSIP solicitation cycle, exact (e.g. "DOD_SBIR_2026_P1_CBZ"; requires Tango API 5.3.1)
            agency: Filter by agency
            activity: Filter by activity (component/branch)
            year: Filter by solicitation year
            doc_source: Filter by document source
            open_date_after: Open date on or after (YYYY-MM-DD)
            open_date_before: Open date on or before (YYYY-MM-DD)
            close_date_after: Close date on or after (YYYY-MM-DD)
            close_date_before: Close date on or before (YYYY-MM-DD)
            release_date_after: Release date on or after (YYYY-MM-DD)
            release_date_before: Release date on or before (YYYY-MM-DD)
            search: Full-text search
            ordering: Sort field (open_date, close_date, release_date, year, rank, modified)
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.SBIR_TOPICS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("topic_number", topic_number),
            ("solicitation_number", solicitation_number),
            ("cycle_name", cycle_name),
            ("agency", _pipe(agency)),
            ("activity", activity),
            ("year", year),
            ("doc_source", doc_source),
            ("open_date_after", open_date_after),
            ("open_date_before", open_date_before),
            ("close_date_after", close_date_after),
            ("close_date_before", close_date_before),
            ("release_date_after", release_date_after),
            ("release_date_before", release_date_before),
            ("search", search),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/sbir/topics/", params)

        results = [
            self._parse_response_with_shape(item, shape, SbirTopic, flat, flat_lists, joiner=joiner)
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_sbir_topics = _iterator(list_sbir_topics, "page")

    def get_sbir_topic(
        self,
        topic_id: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single SBIR/STTR topic by topic_id.

        API reference: https://tango.makegov.com/docs/api-reference/sbir.md

        Args:
            topic_id: Topic id
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.SBIR_TOPICS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.SBIR_TOPICS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/sbir/topics/{_segment(topic_id)}/", params)
        return self._parse_response_with_shape(
            data, shape, SbirTopic, flat, flat_lists, joiner=joiner
        )

    def list_sbir_solicitations(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        solicitation_number: str | None = None,
        solicitation_status: str | None = None,
        program: str | None = None,
        activity: str | None = None,
        cycle_name: str | None = None,
        out_of_cycle: bool | None = None,
        year: int | None = None,
        start_date_after: str | None = None,
        start_date_before: str | None = None,
        end_date_after: str | None = None,
        end_date_before: str | None = None,
        search: str | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List DoD DSIP SBIR/STTR solicitations.

        API reference: https://tango.makegov.com/docs/api-reference/sbir.md

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.SBIR_SOLICITATIONS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            solicitation_number: Filter by solicitation number
            solicitation_status: Filter by solicitation status
            program: Filter by program (SBIR, STTR)
            activity: Filter by activity (component/branch)
            cycle_name: Filter by cycle name
            out_of_cycle: Filter by out-of-cycle flag
            year: Filter by solicitation year
            start_date_after: Start date on or after (YYYY-MM-DD)
            start_date_before: Start date on or before (YYYY-MM-DD)
            end_date_after: End date on or after (YYYY-MM-DD)
            end_date_before: End date on or before (YYYY-MM-DD)
            search: Full-text search
            ordering: Sort field (start_date, end_date, year, rank, modified)
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.SBIR_SOLICITATIONS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("solicitation_number", solicitation_number),
            ("solicitation_status", solicitation_status),
            ("program", program),
            ("activity", activity),
            ("cycle_name", cycle_name),
            ("out_of_cycle", out_of_cycle),
            ("year", year),
            ("start_date_after", start_date_after),
            ("start_date_before", start_date_before),
            ("end_date_after", end_date_after),
            ("end_date_before", end_date_before),
            ("search", search),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/sbir/solicitations/", params)

        results = [
            self._parse_response_with_shape(
                item, shape, SbirSolicitation, flat, flat_lists, joiner=joiner
            )
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_sbir_solicitations = _iterator(list_sbir_solicitations, "page")

    def get_sbir_solicitation(
        self,
        solicitation_id: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single DoD DSIP SBIR/STTR solicitation by solicitation_id.

        API reference: https://tango.makegov.com/docs/api-reference/sbir.md

        Args:
            solicitation_id: Solicitation id
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.SBIR_SOLICITATIONS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.SBIR_SOLICITATIONS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/sbir/solicitations/{_segment(solicitation_id)}/", params)
        return self._parse_response_with_shape(
            data, shape, SbirSolicitation, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # State, local and education (SLED) procurement
    # ============================================================================

    def list_sled_opportunities(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        state: str | Sequence[str] | None = None,
        jurisdiction: str | Sequence[str] | None = None,
        status: str | Sequence[str] | None = None,
        active: bool | None = None,
        agency: str | Sequence[str] | None = None,
        solicitation_number: str | Sequence[str] | None = None,
        solicitation_type: str | Sequence[str] | None = None,
        has_documents: bool | None = None,
        revision_kind: str | Sequence[str] | None = None,
        naics: str | Sequence[str] | None = None,
        nigp: str | Sequence[str] | None = None,
        unspsc: str | Sequence[str] | None = None,
        category: str | Sequence[str] | None = None,
        category_code: str | Sequence[str] | None = None,
        posted_after: str | None = None,
        posted_before: str | None = None,
        response_deadline_after: str | None = None,
        response_deadline_before: str | None = None,
        first_seen_after: str | None = None,
        first_seen_before: str | None = None,
        change_seen_after: str | None = None,
        modified_after: str | None = None,
        modified_before: str | None = None,
        platform: str | Sequence[str] | None = None,
        native_id: str | Sequence[str] | None = None,
        external_id: str | Sequence[str] | None = None,
        search: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
        verbose: bool = False,
    ) -> PaginatedResponse:
        """
        List state, local and education (SLED) solicitations.

        API reference: https://tango.makegov.com/docs/api-reference/sled.md

        Beta. Coverage is partial and grows one jurisdiction at a time, so a thin
        per-state result is at least as likely to be a portal Tango does not read
        as a quiet market. Call :meth:`get_sled_coverage` before treating a
        per-state count as market size.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.SLED_OPPORTUNITIES_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            verbose: If True, sends `verbose=true`, adding `description` and `contact(*)` to the API's default shape; it matters only when no shape goes out, with `shape=""` or in `api_default` mode
            state: Two-letter state or territory code. Multi-value: ``TX|OK``
            jurisdiction: Level of government — `state`, `local`, `education`, or `unknown` for aggregator rows that cannot tell state from local; a list ORs several
            status: Tango-derived liveness — ``open``, ``closed``, ``awarded``,
                ``cancelled`` or ``unknown``. **Passing neither this nor**
                ``active`` **returns open solicitations only.** ``unknown``
                (standing rosters, dateless RFIs) is hidden by that default —
                reach it with ``status="open|unknown"``
            active: Sugar for federal-shaped callers. ``True`` is
                ``status="open"``; ``False`` is its complement, so it includes
                ``unknown``
            agency: Substring match on the buyer's published text (min 2
                characters). There is no code resolution behind it — state
                agencies have no entry in the federal organization tree
            solicitation_number: The number a human would quote. Null on roughly
                a third of the corpus, where the portal publishes none
            solicitation_type: `rfp`, `ifb`, `rfq`, `rfi`, `itb`, `sole_source`, `grant`, or `other`; a list ORs several. `null` (the portal states no type) is a distinct answer from `other`
            has_documents: Whether the solicitation advertises at least one
                document
            revision_kind: Kind of the most recent substantive revision —
                ``deadline_change``, ``status_change``, ``documents_added``,
                ``documents_removed``, ``documents_replaced``, ``title_change``
                or ``content_change``
            naics: Exact match within the ``naics`` category scheme. Thin on
                purpose: scheme tagging is mid-migration, so only a small share
                of entries are tagged NAICS. Use ``category_code`` instead unless
                you need scheme precision
            nigp: Exact match within the ``nigp`` scheme
            unspsc: Exact match within the ``unspsc`` scheme
            category: Exact match within the ``text`` scheme, where the code is
                the portal's own human label
            category_code: Match a code under ANY scheme, including the untagged
                pre-migration strings. The escape hatch when a scheme-specific
                filter returns less than you expected
            posted_after: Posted date on or after (YYYY-MM-DD)
            posted_before: Posted date on or before (YYYY-MM-DD)
            response_deadline_after: Response deadline on or after (YYYY-MM-DD)
            response_deadline_before: Response deadline on or before (YYYY-MM-DD)
            first_seen_after: When Tango FIRST OBSERVED the solicitation, on or
                after (YYYY-MM-DD). The polling primitive
            first_seen_before: First observed on or before (YYYY-MM-DD)
            change_seen_after: When Tango OBSERVED the last substantive change,
                on or after (YYYY-MM-DD). A scrape date, not an amendment date
            modified_after: Tango row last changed on or after (YYYY-MM-DD)
            modified_before: Tango row last changed on or before (YYYY-MM-DD)
            platform: Support filter identifying the source portal's platform
                family. Not in any response shape, and not a stable value
            native_id: Support filter — the portal's own identifier
            external_id: Support filter — Tango's opaque lake key. At most 500
                values
            search: Ranked full-text search over title, agency, identifiers,
                category labels and description, widened by the solicitations
                whose ATTACHMENT text matched (min 2 characters). Adds a
                ``snippet`` to rows that matched on their description
            ordering: Sort field — ``rank``, ``response_deadline``,
                ``posted_date``, ``first_seen_at``, ``last_seen_at``,
                ``last_change_seen_at``, ``modified``. ``rank`` requires a
                non-empty ``search``
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.SLED_OPPORTUNITIES_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("state", _pipe(state)),
            ("jurisdiction", _pipe(jurisdiction)),
            ("status", _pipe(status)),
            ("active", active),
            ("agency", _pipe(agency)),
            ("solicitation_number", _pipe(solicitation_number)),
            ("solicitation_type", _pipe(solicitation_type)),
            ("has_documents", has_documents),
            ("revision_kind", _pipe(revision_kind)),
            ("naics", _pipe(naics)),
            ("nigp", _pipe(nigp)),
            ("unspsc", _pipe(unspsc)),
            ("category", _pipe(category)),
            ("category_code", _pipe(category_code)),
            ("posted_after", posted_after),
            ("posted_before", posted_before),
            ("response_deadline_after", response_deadline_after),
            ("response_deadline_before", response_deadline_before),
            ("first_seen_after", first_seen_after),
            ("first_seen_before", first_seen_before),
            ("change_seen_after", change_seen_after),
            ("modified_after", modified_after),
            ("modified_before", modified_before),
            ("platform", _pipe(platform)),
            ("native_id", _pipe(native_id)),
            ("external_id", _pipe(external_id)),
            ("search", _pipe(search)),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        if verbose:
            params["verbose"] = "true"
        data = self._get("/api/sled/opportunities/", params)

        results = [
            self._parse_response_with_shape(
                item, shape, SledOpportunity, flat, flat_lists, joiner=joiner
            )
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_sled_opportunities = _iterator(list_sled_opportunities, "page")

    def get_sled_opportunity(
        self,
        opportunity_id: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single SLED solicitation by opportunity_id, whatever its status.

        API reference: https://tango.makegov.com/docs/api-reference/sled.md

        The open-only default applies to the list endpoint, not here — a closed
        solicitation still resolves on its own URL.

        Args:
            opportunity_id: Solicitation UUID
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.SLED_OPPORTUNITIES_COMPREHENSIVE` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.SLED_OPPORTUNITIES_COMPREHENSIVE)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/sled/opportunities/{_segment(opportunity_id)}/", params)
        return self._parse_response_with_shape(
            data, shape, SledOpportunity, flat, flat_lists, joiner=joiner
        )

    def list_sled_opportunity_revisions(
        self,
        opportunity_id: str,
        page: int = 1,
        limit: int = 25,
        *,
        kind: str | Sequence[str] | None = None,
        source_declared: bool | None = None,
        observed_after: str | None = None,
        observed_before: str | None = None,
    ) -> PaginatedResponse[SledOpportunityRevision]:
        """
        List one SLED solicitation's observed revision history, each row a `SledOpportunityRevision`.

        API reference: https://tango.makegov.com/docs/api-reference/sled.md

        ``observed_at`` is the scrape that saw the change, not the date the agency
        made it: no state portal emits amendment notices, so resolution is that
        state's crawl cadence and history starts when Tango began reading the
        jurisdiction rather than when the solicitation was posted.

        Unlike the ``revisions(*)`` expand on the solicitation, this route serves
        ``enrichment`` rows — Tango's own detail fetch filling in coverage rather
        than an agency amendment. Pass ``kind="enrichment"`` to see only those.

        Rows carry every field the API sends; `changes` is `None` when the caller's plan doesn't include it.

        Args:
            opportunity_id: Solicitation UUID
            page: Page number
            limit: Results per page (max 100)
            kind: Revision kind, plus ``enrichment``. Multi-value: use ``|``
            source_declared: Whether the portal's own amendment marker moved at
                this emission. True on about 5% of revisions; everything else is
                Tango inferring the change from the diff
            observed_after: Observed on or after (YYYY-MM-DD)
            observed_before: Observed on or before (YYYY-MM-DD)
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        for key, val in (
            ("kind", _pipe(kind)),
            ("source_declared", source_declared),
            ("observed_after", observed_after),
            ("observed_before", observed_before),
        ):
            if val is not None:
                params[key] = val

        data = self._get(f"/api/sled/opportunities/{_segment(opportunity_id)}/revisions/", params)

        results = self._unshaped_rows(data, SledOpportunityRevision)

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_sled_opportunity_revisions = _iterator(list_sled_opportunity_revisions, "page")

    def get_sled_coverage(self) -> SledCoverage:
        """
        Get the per-state SLED coverage rollup.

        API reference: https://tango.makegov.com/docs/api-reference/sled.md

        Returns corpus totals plus one row per jurisdiction — the total, the count
        in each of the five statuses, the jurisdiction levels present, and when a
        solicitation there last changed. It answers one question: whether a thin
        result for a state is a thin market or a portal Tango does not read.

        Every state row carries all five status buckets whether or not they have
        rows, so a total and two buckets never invite subtraction. Takes no
        parameters and is not shaped or paginated.
        """
        data = self._get("/api/sled/opportunities/coverage/", {})
        return self._model_factory.create_unshaped_instance(data, SledCoverage, SledCoverage)

    def list_sled_forecasts(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        state: str | Sequence[str] | None = None,
        agency: str | Sequence[str] | None = None,
        procurement_category: str | Sequence[str] | None = None,
        procurement_method: str | Sequence[str] | None = None,
        contract_number: str | Sequence[str] | None = None,
        incumbent_name: str | Sequence[str] | None = None,
        advertisement_after: str | None = None,
        advertisement_before: str | None = None,
        first_seen_after: str | None = None,
        first_seen_before: str | None = None,
        modified_after: str | None = None,
        modified_before: str | None = None,
        search: str | Sequence[str] | None = None,
        ordering: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List planned state procurements (SLED forecasts).

        API reference: https://tango.makegov.com/docs/api-reference/sled.md

        Forecasts carry no liveness at all — there is no deadline to have passed,
        so there is no ``status`` filter and no open-only default. Currency is the
        caller's call from ``estimated_advertisement_date``, which is the START of
        the published quarter rather than a posting date.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.SLED_FORECASTS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            state: Two-letter state code. Multi-value: use ``|``
            agency: Substring match on the buyer's published text (min 2
                characters)
            procurement_category: The portal's own category word, verbatim
            procurement_method: The portal's own method word, verbatim
            contract_number: The number the state expects to award under, where it
                publishes one in advance
            incumbent_name: Substring match on the incumbent vendor's name as
                published. NOT resolved to a Tango entity
            advertisement_after: Estimated advertisement date on or after
                (YYYY-MM-DD). Remember the date is a quarter start
            advertisement_before: Estimated advertisement date on or before
                (YYYY-MM-DD)
            first_seen_after: When Tango first observed the forecast, on or after
                (YYYY-MM-DD)
            first_seen_before: First observed on or before (YYYY-MM-DD)
            modified_after: Tango row last changed on or after (YYYY-MM-DD)
            modified_before: Tango row last changed on or before (YYYY-MM-DD)
            search: Ranked full-text search over title, agency and description
                (min 2 characters)
            ordering: Sort field — ``rank``, ``estimated_advertisement_date``,
                ``first_seen_at``, ``last_seen_at``, ``modified``. ``rank``
                requires a non-empty ``search``
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.SLED_FORECASTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("state", _pipe(state)),
            ("agency", _pipe(agency)),
            ("procurement_category", _pipe(procurement_category)),
            ("procurement_method", _pipe(procurement_method)),
            ("contract_number", _pipe(contract_number)),
            ("incumbent_name", _pipe(incumbent_name)),
            ("advertisement_after", advertisement_after),
            ("advertisement_before", advertisement_before),
            ("first_seen_after", first_seen_after),
            ("first_seen_before", first_seen_before),
            ("modified_after", modified_after),
            ("modified_before", modified_before),
            ("search", _pipe(search)),
            ("ordering", _comma(ordering)),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/sled/forecasts/", params)

        results = [
            self._parse_response_with_shape(
                item, shape, SledForecast, flat, flat_lists, joiner=joiner
            )
            for item in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_sled_forecasts = _iterator(list_sled_forecasts, "page")

    def get_sled_forecast(
        self,
        forecast_id: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Any:
        """
        Get a single SLED forecast by forecast_id.

        API reference: https://tango.makegov.com/docs/api-reference/sled.md

        Args:
            forecast_id: Forecast UUID
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.SLED_FORECASTS_COMPREHENSIVE` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.SLED_FORECASTS_COMPREHENSIVE)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        data = self._get(f"/api/sled/forecasts/{_segment(forecast_id)}/", params)
        return self._parse_response_with_shape(
            data, shape, SledForecast, flat, flat_lists, joiner=joiner
        )

    # ============================================================================
    # Budget (federal account x fiscal year rollups)
    # ============================================================================

    def list_budget_accounts(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        federal_account_symbol: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        agency_code: str | None = None,
        bureau_name: str | None = None,
        account_title: str | None = None,
        bea_category: str | None = None,
        on_off_budget: str | None = None,
        subfunction_code: str | None = None,
        account_category: str | None = None,
        account_category_in: str | Sequence[str] | None = None,
        data_through_period: int | None = None,
        data_through_period_gte: int | None = None,
        data_through_period_lte: int | None = None,
        data_through_period_isnull: bool | None = None,
        # Range-numeric filters: each field also accepts ``__gte`` / ``__lte``.
        requested_ba: float | None = None,
        requested_ba_gte: float | None = None,
        requested_ba_lte: float | None = None,
        enacted_ba: float | None = None,
        enacted_ba_gte: float | None = None,
        enacted_ba_lte: float | None = None,
        apportioned: float | None = None,
        apportioned_gte: float | None = None,
        apportioned_lte: float | None = None,
        obligated_total: float | None = None,
        obligated_total_gte: float | None = None,
        obligated_total_lte: float | None = None,
        outlayed_total: float | None = None,
        outlayed_total_gte: float | None = None,
        outlayed_total_lte: float | None = None,
        unobligated_balance: float | None = None,
        unobligated_balance_gte: float | None = None,
        unobligated_balance_lte: float | None = None,
        contract_obligated: float | None = None,
        contract_obligated_gte: float | None = None,
        contract_obligated_lte: float | None = None,
        contract_outlayed: float | None = None,
        contract_outlayed_gte: float | None = None,
        contract_outlayed_lte: float | None = None,
        assistance_obligated: float | None = None,
        assistance_obligated_gte: float | None = None,
        assistance_obligated_lte: float | None = None,
        assistance_outlayed: float | None = None,
        assistance_outlayed_gte: float | None = None,
        assistance_outlayed_lte: float | None = None,
        contract_share_of_obligated_capped: float | None = None,
        contract_share_of_obligated_capped_gte: float | None = None,
        contract_share_of_obligated_capped_lte: float | None = None,
        obligated_to_apportioned_pct: float | None = None,
        obligated_to_apportioned_pct_gte: float | None = None,
        obligated_to_apportioned_pct_lte: float | None = None,
        obligated_to_apportioned_pct_capped: float | None = None,
        obligated_to_apportioned_pct_capped_gte: float | None = None,
        obligated_to_apportioned_pct_capped_lte: float | None = None,
        apportioned_to_enacted_pct: float | None = None,
        apportioned_to_enacted_pct_gte: float | None = None,
        apportioned_to_enacted_pct_lte: float | None = None,
        apportioned_to_enacted_pct_capped: float | None = None,
        apportioned_to_enacted_pct_capped_gte: float | None = None,
        apportioned_to_enacted_pct_capped_lte: float | None = None,
        obligated_to_enacted_pct: float | None = None,
        obligated_to_enacted_pct_gte: float | None = None,
        obligated_to_enacted_pct_lte: float | None = None,
        obligated_to_enacted_pct_capped: float | None = None,
        obligated_to_enacted_pct_capped_gte: float | None = None,
        obligated_to_enacted_pct_capped_lte: float | None = None,
        outlayed_to_obligated_pct: float | None = None,
        outlayed_to_obligated_pct_gte: float | None = None,
        outlayed_to_obligated_pct_lte: float | None = None,
        outlayed_to_obligated_pct_capped: float | None = None,
        outlayed_to_obligated_pct_capped_gte: float | None = None,
        outlayed_to_obligated_pct_capped_lte: float | None = None,
        unobligated_pct: float | None = None,
        unobligated_pct_gte: float | None = None,
        unobligated_pct_lte: float | None = None,
        enacted_ba_yoy_pct: float | None = None,
        enacted_ba_yoy_pct_gte: float | None = None,
        enacted_ba_yoy_pct_lte: float | None = None,
        obligated_yoy_pct: float | None = None,
        obligated_yoy_pct_gte: float | None = None,
        obligated_yoy_pct_lte: float | None = None,
        enacted_ba_5yr_cagr: float | None = None,
        enacted_ba_5yr_cagr_gte: float | None = None,
        enacted_ba_5yr_cagr_lte: float | None = None,
        ba_growth_next_year_pct: float | None = None,
        ba_growth_next_year_pct_gte: float | None = None,
        ba_growth_next_year_pct_lte: float | None = None,
        actual_vs_requested_contract: float | None = None,
        actual_vs_requested_contract_gte: float | None = None,
        actual_vs_requested_contract_lte: float | None = None,
        actual_vs_requested_contract_capped: float | None = None,
        actual_vs_requested_contract_capped_gte: float | None = None,
        actual_vs_requested_contract_capped_lte: float | None = None,
        search: str | None = None,
        ordering: str | Sequence[str] | None = None,
        agency: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
        agency_code_in: str | Sequence[str] | None = None,
        bea_category_in: str | Sequence[str] | None = None,
        bureau_name_icontains: str | None = None,
        bureau_name_in: str | Sequence[str] | None = None,
        federal_account_symbol_in: str | Sequence[str] | None = None,
        fiscal_year_in: str | Sequence[int] | None = None,
        subfunction_code_in: str | Sequence[str] | None = None,
    ) -> PaginatedResponse:
        """List budget accounts (`/api/budget/accounts/`).

        One row per ``(federal_account_symbol, fiscal_year)`` covering the full
        budget lifecycle, pre-computed ratios + trends, the
        contract/assistance/unlinked breakdown, and request-vs-actual spend.

        Args:
            page: Page number.
            limit: Results per page (max 100).
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.BUDGET_ACCOUNTS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects using dot notation.
            flat_lists: If True, flatten arrays using indexed keys.
            joiner: Separator for flattened keys when `flat` is True
            federal_account_symbol: Exact federal account symbol.
            fiscal_year: Fiscal year (exact).
            fiscal_year_gte: Fiscal year >=.
            fiscal_year_lte: Fiscal year <=.
            agency: A Tango agency name, abbreviation, code or organization key, e.g. ``EPA``. Matches the whole organization subtree, so a department includes its sub-agencies. OR several with ``|``.
            agency_code: Agency code (exact).
            bureau_name: Bureau name (exact).
            account_title: Account title (icontains).
            bea_category: BEA category (exact).
            on_off_budget: On/off budget flag (exact).
            subfunction_code: Subfunction code (exact).
            account_category: Account category (exact), e.g. ``budgetary`` or
                ``credit_financing``. Treat the value as an open string; new
                categories may be added.
            account_category_in: Account categories to match any of, as a list or a comma-separated string, e.g. `"budgetary,credit_financing"`.
            agency_code_in: Agency codes to match any of, as a list or a comma-separated string.
            bea_category_in: BEA categories to match any of, as a list or a comma-separated string.
            bureau_name_icontains: Bureau name contains (case-insensitive).
            bureau_name_in: Bureau names to match any of, as a list or a comma-separated string.
            federal_account_symbol_in: Federal account symbols to match any of, as a list or a comma-separated string.
            fiscal_year_in: Fiscal years to match any of, as a list or a comma-separated string.
            subfunction_code_in: Subfunction codes to match any of, as a list or a comma-separated string.
            data_through_period: File A period (1-12) the account-year's figures run through (exact). Also ``data_through_period_gte`` / ``data_through_period_lte``; a value below 12 means a partial year.
            data_through_period_isnull: ``True`` for accounts with no File A data, ``False`` for accounts with it.
            requested_ba: President's-budget requested BA (exact). Also
                ``requested_ba_gte`` / ``requested_ba_lte`` for range queries.
            enacted_ba: Enacted budget authority (exact / gte / lte).
            apportioned: Apportioned amount (exact / gte / lte).
            obligated_total: Total obligated (exact / gte / lte).
            outlayed_total: Total outlayed (exact / gte / lte).
            unobligated_balance: Apportioned minus obligated, in dollars
                (exact / gte / lte). Use ``__gte`` to surface accounts with
                appropriated headroom that hasn't yet hit contract.
            contract_obligated: Contract-only obligated (exact / gte / lte).
            contract_outlayed: Contract-only outlayed (exact / gte / lte).
            assistance_obligated: Assistance-only obligated (exact / gte / lte).
            assistance_outlayed: Assistance-only outlayed (exact / gte / lte).
            contract_share_of_obligated_capped: Contracts as share of
                obligated, capped at 1.0 (exact / gte / lte). Use ``__gte`` to
                filter to contract-heavy accounts.
            obligated_to_apportioned_pct: Burn ratio
                (obligated / apportioned). Also ``_capped`` variant capped at
                1.0. Both expose exact / gte / lte.
            apportioned_to_enacted_pct: Apportionment ratio
                (apportioned / enacted). Also ``_capped`` variant. Exact / gte / lte.
            obligated_to_enacted_pct: Obligated-to-enacted ratio. Also
                ``_capped`` variant. Exact / gte / lte.
            outlayed_to_obligated_pct: Spendout ratio (outlayed / obligated).
                Also ``_capped`` variant. Exact / gte / lte.
            unobligated_pct: Unobligated share of apportioned (exact / gte / lte).
            enacted_ba_yoy_pct: Year-over-year enacted BA growth
                (exact / gte / lte).
            obligated_yoy_pct: Year-over-year obligated growth
                (exact / gte / lte).
            enacted_ba_5yr_cagr: 5-year compound annual growth of enacted BA
                (exact / gte / lte).
            ba_growth_next_year_pct: Next-year requested BA growth
                (exact / gte / lte). Use ``__gte`` for forward-looking
                pipeline discovery.
            actual_vs_requested_contract: Realization ratio of contract
                obligated against the prior-year request (exact / gte / lte).
                Also ``_capped`` variant.
            search: Full-text search over account_title/agency_name/bureau_name.
            ordering: Sort field (prefix with '-' for descending). Any of the
                numeric fields above is a valid ordering target — e.g.
                ``ordering="-unobligated_balance"`` to rank by largest
                headroom first. The default ordering is the latest fiscal year
                first, then largest ``enacted_ba`` first, with accounts that
                have no ``enacted_ba`` sorted last.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        shape = self._default_shape(shape, ShapeConfig.BUDGET_ACCOUNTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        scalar_filters: tuple[tuple[str, Any], ...] = (
            ("federal_account_symbol", federal_account_symbol),
            ("fiscal_year", fiscal_year),
            ("fiscal_year__gte", fiscal_year_gte),
            ("fiscal_year__lte", fiscal_year_lte),
            ("agency", _pipe(agency)),
            ("agency_code", agency_code),
            ("bureau_name", bureau_name),
            ("account_title__icontains", account_title),
            ("bea_category", bea_category),
            ("on_off_budget", on_off_budget),
            ("subfunction_code", subfunction_code),
            ("account_category", account_category),
            ("account_category__in", _comma(account_category_in)),
            ("agency_code__in", _comma(agency_code_in)),
            ("bea_category__in", _comma(bea_category_in)),
            ("bureau_name__icontains", bureau_name_icontains),
            ("bureau_name__in", _comma(bureau_name_in)),
            ("federal_account_symbol__in", _comma(federal_account_symbol_in)),
            ("fiscal_year__in", _comma(fiscal_year_in)),
            ("subfunction_code__in", _comma(subfunction_code_in)),
            ("data_through_period", data_through_period),
            ("data_through_period__gte", data_through_period_gte),
            ("data_through_period__lte", data_through_period_lte),
            ("data_through_period__isnull", data_through_period_isnull),
            ("search", search),
            ("ordering", _comma(ordering)),
        )
        for key, val in scalar_filters:
            if isinstance(val, bool):
                params[key] = "true" if val else "false"
            elif val is not None:
                params[key] = val
        # Range-numeric filters: each field has exact / __gte / __lte forms.
        range_filters: tuple[tuple[str, float | None, float | None, float | None], ...] = (
            ("requested_ba", requested_ba, requested_ba_gte, requested_ba_lte),
            ("enacted_ba", enacted_ba, enacted_ba_gte, enacted_ba_lte),
            ("apportioned", apportioned, apportioned_gte, apportioned_lte),
            ("obligated_total", obligated_total, obligated_total_gte, obligated_total_lte),
            ("outlayed_total", outlayed_total, outlayed_total_gte, outlayed_total_lte),
            (
                "unobligated_balance",
                unobligated_balance,
                unobligated_balance_gte,
                unobligated_balance_lte,
            ),
            (
                "contract_obligated",
                contract_obligated,
                contract_obligated_gte,
                contract_obligated_lte,
            ),
            (
                "contract_outlayed",
                contract_outlayed,
                contract_outlayed_gte,
                contract_outlayed_lte,
            ),
            (
                "assistance_obligated",
                assistance_obligated,
                assistance_obligated_gte,
                assistance_obligated_lte,
            ),
            (
                "assistance_outlayed",
                assistance_outlayed,
                assistance_outlayed_gte,
                assistance_outlayed_lte,
            ),
            (
                "contract_share_of_obligated_capped",
                contract_share_of_obligated_capped,
                contract_share_of_obligated_capped_gte,
                contract_share_of_obligated_capped_lte,
            ),
            (
                "obligated_to_apportioned_pct",
                obligated_to_apportioned_pct,
                obligated_to_apportioned_pct_gte,
                obligated_to_apportioned_pct_lte,
            ),
            (
                "obligated_to_apportioned_pct_capped",
                obligated_to_apportioned_pct_capped,
                obligated_to_apportioned_pct_capped_gte,
                obligated_to_apportioned_pct_capped_lte,
            ),
            (
                "apportioned_to_enacted_pct",
                apportioned_to_enacted_pct,
                apportioned_to_enacted_pct_gte,
                apportioned_to_enacted_pct_lte,
            ),
            (
                "apportioned_to_enacted_pct_capped",
                apportioned_to_enacted_pct_capped,
                apportioned_to_enacted_pct_capped_gte,
                apportioned_to_enacted_pct_capped_lte,
            ),
            (
                "obligated_to_enacted_pct",
                obligated_to_enacted_pct,
                obligated_to_enacted_pct_gte,
                obligated_to_enacted_pct_lte,
            ),
            (
                "obligated_to_enacted_pct_capped",
                obligated_to_enacted_pct_capped,
                obligated_to_enacted_pct_capped_gte,
                obligated_to_enacted_pct_capped_lte,
            ),
            (
                "outlayed_to_obligated_pct",
                outlayed_to_obligated_pct,
                outlayed_to_obligated_pct_gte,
                outlayed_to_obligated_pct_lte,
            ),
            (
                "outlayed_to_obligated_pct_capped",
                outlayed_to_obligated_pct_capped,
                outlayed_to_obligated_pct_capped_gte,
                outlayed_to_obligated_pct_capped_lte,
            ),
            ("unobligated_pct", unobligated_pct, unobligated_pct_gte, unobligated_pct_lte),
            (
                "enacted_ba_yoy_pct",
                enacted_ba_yoy_pct,
                enacted_ba_yoy_pct_gte,
                enacted_ba_yoy_pct_lte,
            ),
            (
                "obligated_yoy_pct",
                obligated_yoy_pct,
                obligated_yoy_pct_gte,
                obligated_yoy_pct_lte,
            ),
            (
                "enacted_ba_5yr_cagr",
                enacted_ba_5yr_cagr,
                enacted_ba_5yr_cagr_gte,
                enacted_ba_5yr_cagr_lte,
            ),
            (
                "ba_growth_next_year_pct",
                ba_growth_next_year_pct,
                ba_growth_next_year_pct_gte,
                ba_growth_next_year_pct_lte,
            ),
            (
                "actual_vs_requested_contract",
                actual_vs_requested_contract,
                actual_vs_requested_contract_gte,
                actual_vs_requested_contract_lte,
            ),
            (
                "actual_vs_requested_contract_capped",
                actual_vs_requested_contract_capped,
                actual_vs_requested_contract_capped_gte,
                actual_vs_requested_contract_capped_lte,
            ),
        )
        for field, exact, gte, lte in range_filters:
            if exact is not None:
                params[field] = exact
            if gte is not None:
                params[f"{field}__gte"] = gte
            if lte is not None:
                params[f"{field}__lte"] = lte
        data = self._get("/api/budget/accounts/", params)
        results = [
            self._parse_response_with_shape(
                obj, shape, BudgetAccount, flat, flat_lists, joiner=joiner
            )
            for obj in data.get("results", [])
        ]
        return PaginatedResponse(
            count=data.get("count", 0),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_budget_accounts = _iterator(list_budget_accounts, "page")

    def get_budget_account(
        self,
        id: str | int,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single budget account by id (`/api/budget/accounts/{id}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.BUDGET_ACCOUNTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/budget/accounts/{_segment(id)}/", params)
        return self._parse_response_with_shape(
            data, shape, BudgetAccount, flat, flat_lists, joiner=joiner
        )

    def get_budget_account_quarters(
        self,
        id: str | int,
        tas: str | None = None,
        limit: int = 25,
        *,
        page: int | None = None,
    ) -> BudgetAccountPage[BudgetAccountQuarter]:
        """Get quarterly TAS-grain flow for a budget account, each row a `BudgetAccountQuarter`.

        (`/api/budget/accounts/{id}/quarters/`). FY21+ only.

        Args:
            id: Budget account id.
            tas: Narrow to a single Treasury Account Symbol.
            limit: Results per page (max 100).
            page: Page number, starting at 1; omitted, the API returns page 1.
        """
        params: dict[str, Any] = {"limit": limit}
        if page is not None:
            params["page"] = page
        if tas:
            params["tas"] = tas
        data = self._get(f"/api/budget/accounts/{_segment(id)}/quarters/", params)
        results = self._unshaped_rows(data, BudgetAccountQuarter)
        return BudgetAccountPage(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
            federal_account_symbol=data.get("federal_account_symbol"),
            fiscal_year=parse_int(data["fiscal_year"])
            if data.get("fiscal_year") is not None
            else None,
        )

    iterate_budget_account_quarters = _iterator(get_budget_account_quarters, "page")

    def get_budget_account_recipients(
        self,
        id: str | int,
        funding_organization_id: str | None = None,
        limit: int = 25,
        *,
        page: int | None = None,
    ) -> BudgetAccountPage[BudgetAccountRecipient]:
        """Get funding-office x recipient contract-flow detail for a budget account, each row a `BudgetAccountRecipient`.

        (`/api/budget/accounts/{id}/recipients/`).

        Args:
            id: Budget account id.
            funding_organization_id: Narrow to a single funding office
                (Organization UUID).
            limit: Results per page (max 100).
            page: Page number, starting at 1; omitted, the API returns page 1.
        """
        params: dict[str, Any] = {"limit": limit}
        if page is not None:
            params["page"] = page
        if funding_organization_id:
            params["funding_organization_id"] = funding_organization_id
        data = self._get(f"/api/budget/accounts/{_segment(id)}/recipients/", params)
        results = self._unshaped_rows(data, BudgetAccountRecipient)
        return BudgetAccountPage(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
            federal_account_symbol=data.get("federal_account_symbol"),
            fiscal_year=parse_int(data["fiscal_year"])
            if data.get("fiscal_year") is not None
            else None,
        )

    iterate_budget_account_recipients = _iterator(get_budget_account_recipients, "page")

    # Grant endpoints
    def list_grants(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        agency: str | Sequence[str] | None = None,
        applicant_types: str | None = None,
        cfda_number: str | None = None,
        funding_categories: str | None = None,
        funding_instruments: str | None = None,
        grant_id: str | Sequence[str] | None = None,
        opportunity_number: str | None = None,
        ordering: str | Sequence[str] | None = None,
        posted_date_after: str | None = None,
        posted_date_before: str | None = None,
        response_date_after: str | None = None,
        response_date_before: str | None = None,
        search: str | Sequence[str] | None = None,
        status: str | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List grants

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string; omitted, `default_shape_mode` picks it (`ShapeConfig.GRANTS_MINIMAL` by default), and `""` sends none.
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            agency: Agency filter
            applicant_types: Applicant types filter
            cfda_number: CFDA number filter
            funding_categories: Funding categories filter
            funding_instruments: Funding instruments filter
            grant_id: Filter by grant ID (matches the detail-endpoint
                identifier). Supports multi-value OR via '|' (e.g. "123|456").
            opportunity_number: Opportunity number filter
            ordering: Sort field (prefix with '-' for descending)
            posted_date_after: Posted date after
            posted_date_before: Posted date before
            response_date_after: Response date after
            response_date_before: Response date before
            search: Search query
            status: Status filter
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        shape = self._default_shape(shape, ShapeConfig.GRANTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)

        for key, val in (
            ("agency", _pipe(agency)),
            ("applicant_types", applicant_types),
            ("cfda_number", cfda_number),
            ("funding_categories", funding_categories),
            ("funding_instruments", funding_instruments),
            ("grant_id", _pipe(grant_id)),
            ("opportunity_number", opportunity_number),
            ("ordering", _comma(ordering)),
            ("posted_date_after", posted_date_after),
            ("posted_date_before", posted_date_before),
            ("response_date_after", response_date_after),
            ("response_date_before", response_date_before),
            ("search", _pipe(search)),
            ("status", status),
        ):
            if val is not None:
                params[key] = val

        data = self._get("/api/grants/", params)

        # Always use dynamic parsing
        results = [
            self._parse_response_with_shape(grant, shape, Grant, flat, flat_lists, joiner=joiner)
            for grant in data["results"]
        ]

        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_grants = _iterator(list_grants, "page")

    def get_grant(
        self,
        grant_id: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Any:
        """Get a single grant by its grant id (`/api/grants/{grant_id}/`)."""
        params: dict[str, Any] = {}
        shape = self._default_shape(shape, ShapeConfig.GRANTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/grants/{_segment(grant_id)}/", params)
        return self._parse_response_with_shape(data, shape, Grant, flat, flat_lists, joiner=joiner)

    # ============================================================================
    # Webhooks (v2)
    # ============================================================================

    def list_webhook_event_types(self) -> WebhookEventTypesResponse:
        """Discover supported webhook event types."""
        data = self._get("/api/webhooks/event-types/")

        event_types = [
            WebhookEventType(
                event_type=str(e.get("event_type", "")),
                description=str(e.get("description", "")),
                schema_version=int(e.get("schema_version", 1)),
            )
            for e in (data.get("event_types") or [])
            if isinstance(e, dict)
        ]

        return WebhookEventTypesResponse(event_types=event_types)

    @staticmethod
    def _parse_webhook_endpoint(data: dict[str, Any]) -> WebhookEndpoint:
        """Hydrate an endpoint from `/api/webhooks/endpoints/`, its timestamps parsed."""
        return WebhookEndpoint(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            callback_url=str(data.get("callback_url", "")),
            secret=str(data.get("secret")) if data.get("secret") is not None else None,
            is_active=bool(data.get("is_active", False)),
            created_at=parse_datetime(data.get("created_at")),
            updated_at=parse_datetime(data.get("updated_at")),
            disabled_reason=data.get("disabled_reason"),
            disabled_at=parse_datetime(data.get("disabled_at")),
            previous_secret_expires_at=parse_datetime(data.get("previous_secret_expires_at")),
        )

    def get_webhook_endpoint(self, endpoint_id: str) -> WebhookEndpoint:
        """Get a webhook endpoint by id (UUID)."""
        if not endpoint_id:
            raise TangoValidationError("Webhook endpoint_id is required")
        data = self._get(f"/api/webhooks/endpoints/{_segment(endpoint_id)}/")
        return self._parse_webhook_endpoint(data)

    def list_webhook_endpoints(
        self, page: int = 1, limit: int = 25
    ) -> PaginatedResponse[WebhookEndpoint]:
        """
        List webhook endpoints accessible to the authenticated user.

        Notes:
        - In typical production usage, MakeGov provisions the initial endpoint for you.
        - The API is opinionated: endpoints are "owned" by you (name == username/email).
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        data = self._get("/api/webhooks/endpoints/", params)

        results = [
            self._parse_webhook_endpoint(item)
            for item in (data.get("results") or [])
            if isinstance(item, dict)
        ]

        return PaginatedResponse(
            count=int(data.get("count", len(results))),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_webhook_endpoints = _iterator(list_webhook_endpoints, "page")

    def create_webhook_endpoint(
        self,
        callback_url: str,
        is_active: bool = True,
        *,
        name: str | None = None,
    ) -> WebhookEndpoint:
        """
        Create a webhook endpoint for the authenticated user.

        Args:
            callback_url: HTTPS URL to receive POSTed webhook events.
            is_active: Whether deliveries are enabled.
            name: Human-readable name for this endpoint. Required by the
                Tango API (the server enforces ``unique(user, name)``).
                Currently keyword-optional in the SDK for backward
                compatibility — passing it explicitly is strongly
                recommended; a future major version will make it required.
                When omitted, callers will see a server-side 400
                ``"name: This field is required"``.

        Note:
            The server generates `secret` and returns it only here and from :meth:`rotate_webhook_endpoint_secret`; store it now. A user may have multiple endpoints (unique on `(user, name)`).
        """
        if not callback_url:
            raise TangoValidationError("Webhook callback_url is required")
        if name is None:
            # `name` was a deprecation warning in 0.7.0 (never publicly
            # released). 1.0.0 makes it a hard error since the server
            # enforces unique(user, name) and the warn-then-400 path
            # was a worse DX than just raising client-side.
            raise TangoValidationError(
                "create_webhook_endpoint(): `name=` is required. "
                "The Tango API enforces unique(user, name) on endpoints; "
                "omitting it would return a 400 server-side. "
                "Pass name='your-endpoint-name'."
            )

        body: dict[str, Any] = {"callback_url": callback_url, "is_active": is_active, "name": name}

        data = self._post("/api/webhooks/endpoints/", body)
        return self._parse_webhook_endpoint(data)

    def update_webhook_endpoint(
        self,
        endpoint_id: str,
        *,
        name: str | None = None,
        callback_url: str | None = None,
        is_active: bool | None = None,
    ) -> WebhookEndpoint:
        """Patch a webhook endpoint."""
        if not endpoint_id:
            raise TangoValidationError("Webhook endpoint_id is required")

        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        if callback_url is not None:
            body["callback_url"] = callback_url
        if is_active is not None:
            body["is_active"] = is_active

        data = self._patch(f"/api/webhooks/endpoints/{_segment(endpoint_id)}/", body)
        return self._parse_webhook_endpoint(data)

    def rotate_webhook_endpoint_secret(
        self, endpoint_id: str, *, overlap_hours: int | None = None
    ) -> WebhookEndpoint:
        """
        Issue a new signing secret for an endpoint and return it once, on `secret`.

        Args:
            endpoint_id: Endpoint UUID.
            overlap_hours: Hours the old secret keeps signing alongside the new one (server default 24, range 0-168; 0 retires it at once).
        """
        if not endpoint_id:
            raise TangoValidationError("Webhook endpoint_id is required")
        body: dict[str, Any] = {}
        if overlap_hours is not None:
            body["overlap_hours"] = overlap_hours
        data = self._post(f"/api/webhooks/endpoints/{_segment(endpoint_id)}/rotate-secret/", body)
        return self._parse_webhook_endpoint(data)

    def delete_webhook_endpoint(self, endpoint_id: str) -> None:
        """Delete a webhook endpoint."""
        if not endpoint_id:
            raise TangoValidationError("Webhook endpoint_id is required")
        self._delete(f"/api/webhooks/endpoints/{_segment(endpoint_id)}/")

    def test_webhook_delivery(self, endpoint_id: str | None = None) -> WebhookTestDeliveryResult:
        """
        Send an immediate test webhook to your endpoint.

        If endpoint_id is not provided, the server will use your default
        endpoint. The kwarg is named ``endpoint_id`` for backwards-compat;
        the wire payload uses the canonical ``endpoint`` key (the server
        still accepts ``endpoint_id`` as a deprecated alias on this route).
        """
        body: dict[str, Any] = {}
        if endpoint_id:
            body["endpoint"] = endpoint_id
        data = self._post("/api/webhooks/endpoints/test-delivery/", body)
        return WebhookTestDeliveryResult(
            success=bool(data.get("success", False)),
            status_code=int(data["status_code"]) if data.get("status_code") is not None else None,
            response_time_ms=int(data["response_time_ms"])
            if data.get("response_time_ms") is not None
            else None,
            endpoint_url=str(data.get("endpoint_url"))
            if data.get("endpoint_url") is not None
            else None,
            message=str(data.get("message")) if data.get("message") is not None else None,
            error=str(data.get("error")) if data.get("error") is not None else None,
            test_payload=data.get("test_payload"),
        )

    def get_webhook_sample_payload(
        self, event_type: str | None = None
    ) -> WebhookSamplePayloadResponse:
        """
        Fetch Tango-shaped sample webhook deliveries.

        - If ``event_type`` is provided, returns a :class:`WebhookSamplePayloadSingleResponse`.
        - Otherwise returns a :class:`WebhookSamplePayloadAllResponse` with a ``samples``
          mapping keyed by event type.
        """
        params: dict[str, Any] = {}
        if event_type:
            params["event_type"] = event_type
        data = self._get("/api/webhooks/endpoints/sample-payload/", params)
        if "sample_delivery" in data:
            return cast(
                WebhookSamplePayloadSingleResponse,
                {**data, "sample_delivery": _sample_delivery(data["sample_delivery"])},
            )
        if "samples" in data:
            samples = {
                name: {**sample, "sample_delivery": _sample_delivery(sample["sample_delivery"])}
                for name, sample in data["samples"].items()
            }
            return cast(WebhookSamplePayloadAllResponse, {**data, "samples": samples})
        return cast(WebhookSamplePayloadAllResponse, data)

    # ============================================================================
    # Webhook Alerts (filter-based subscriptions)
    # ============================================================================

    @staticmethod
    def _parse_webhook_alert(data: dict[str, Any]) -> WebhookAlert:
        """Hydrate an Alert dict from /api/webhooks/alerts/ into a WebhookAlert."""
        return WebhookAlert(
            alert_id=str(data.get("alert_id") or data.get("id") or ""),
            name=str(data.get("name") or data.get("subscription_name") or ""),
            query_type=str(data.get("query_type") or ""),
            filters=data.get("filters") or data.get("filter_definition") or {},
            frequency=str(data.get("frequency", "realtime")),
            cron_expression=(
                str(data["cron_expression"]) if data.get("cron_expression") is not None else None
            ),
            status=cast("Literal['active', 'paused']", data.get("status", "active")),
            created_at=parse_datetime(data.get("created_at")),
            last_checked_at=parse_datetime(data.get("last_checked_at")),
            match_count=int(data.get("match_count", 0) or 0),
        )

    def list_webhook_alerts(
        self, page: int = 1, page_size: int | None = None
    ) -> PaginatedResponse[WebhookAlert]:
        """List filter-based webhook subscriptions (alerts).

        Backed by ``GET /api/webhooks/alerts/`` — the canonical (and only)
        write surface for webhook subscriptions. Uses the cleaner ``alert_id``
        / ``name`` / ``filters`` shape rather than the raw subscriptions
        model fields.
        """
        params: dict[str, Any] = {"page": page}
        if page_size is not None:
            params["page_size"] = page_size
        data = self._get("/api/webhooks/alerts/", params)
        results = [
            self._parse_webhook_alert(item)
            for item in (data.get("results") or [])
            if isinstance(item, dict)
        ]
        return PaginatedResponse(
            count=int(data.get("count", len(results))),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_webhook_alerts = _iterator(list_webhook_alerts, "page")

    def get_webhook_alert(self, alert_id: str) -> WebhookAlert:
        """Get a single filter-based webhook subscription by alert_id (UUID)."""
        if not alert_id:
            raise TangoValidationError("Webhook alert_id is required")
        data = self._get(f"/api/webhooks/alerts/{_segment(alert_id)}/")
        return self._parse_webhook_alert(data)

    def create_webhook_alert(
        self,
        name: str,
        query_type: str,
        filters: dict[str, Any],
        *,
        frequency: str = "realtime",
        cron_expression: str | None = None,
        endpoint: str | None = None,
    ) -> WebhookAlert:
        """Create a filter-based webhook subscription (alert).

        Args:
            name: Human-readable name for this alert.
            query_type: One of ``opportunity``, ``contract``, ``idv``, ``ota``,
                ``otidv``, ``entity``, ``grant``, ``forecast``, ``exclusion``,
                ``dibbs_rfq``, ``dibbs_rfp``, ``sled_opportunity``,
                ``contract_appeal``, ``federal_register``, ``ebuy_request`` or
                ``award_announcement``. :meth:`list_webhook_event_types` is the
                current authority — this list can only go stale.
            filters: Dict of query parameters that the alert matches against
                (e.g. ``{"naics": "541330", "set_aside": "SBA"}``).
            frequency: `realtime` | `daily` | `custom`.
                ``custom`` requires ``cron_expression`` and Pro+ tier.
            cron_expression: 5-field cron expression, only valid when
                ``frequency="custom"``.
            endpoint: Optional UUID of the :class:`WebhookEndpoint` this
                alert delivers to. Required when the account has multiple
                endpoints (the server returns 400 otherwise); for
                single-endpoint accounts the server auto-resolves.

        Returns:
            The created (or, if a dedup-matched alert already exists, the
            existing) :class:`WebhookAlert`. Both 201-Created and 200-OK
            (dedup) responses are normalized to the same shape.
        """
        if not name:
            raise TangoValidationError("Webhook alert name is required")
        if not query_type:
            raise TangoValidationError("Webhook alert query_type is required")
        if not filters or not isinstance(filters, dict):
            raise TangoValidationError(
                "Webhook alert filters must be a non-empty dict of query params"
            )

        body: dict[str, Any] = {
            "name": name,
            "query_type": query_type,
            "filters": filters,
            "frequency": frequency,
        }
        if cron_expression is not None:
            body["cron_expression"] = cron_expression
        if endpoint is not None:
            body["endpoint"] = endpoint

        data = self._post("/api/webhooks/alerts/", body)
        return self._parse_webhook_alert(data)

    def update_webhook_alert(
        self,
        alert_id: str,
        *,
        name: str | None = None,
        frequency: str | None = None,
        cron_expression: str | None = None,
        is_active: bool | None = None,
    ) -> WebhookAlert:
        """Patch a webhook alert (filter subscription).

        Only ``name``, ``frequency``, ``cron_expression``, and ``is_active``
        are writable — ``query_type`` and ``filters`` are read-only after
        creation (the server treats them as part of the alert's identity
        via ``filter_hash``).
        """
        if not alert_id:
            raise TangoValidationError("Webhook alert_id is required")

        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        if frequency is not None:
            body["frequency"] = frequency
        if cron_expression is not None:
            body["cron_expression"] = cron_expression
        if is_active is not None:
            body["is_active"] = is_active

        data = self._patch(f"/api/webhooks/alerts/{_segment(alert_id)}/", body)
        return self._parse_webhook_alert(data)

    def delete_webhook_alert(self, alert_id: str) -> None:
        """Delete a webhook alert (filter subscription)."""
        if not alert_id:
            raise TangoValidationError("Webhook alert_id is required")
        self._delete(f"/api/webhooks/alerts/{_segment(alert_id)}/")

    # ============================================================================
    # Resolve & Validate (POST endpoints)
    # ============================================================================

    def resolve(
        self,
        name: str,
        target_type: str,
        *,
        state: str | None = None,
        city: str | None = None,
        context: str | None = None,
    ) -> ResolveResult:
        """Resolve a free-text name to ranked entity or organization candidates.

        ``POST /api/resolve/``

        Args:
            name: Name to resolve.
            target_type: ``"entity"`` or ``"organization"``.
            state: Optional 2-letter US state code to bias matching.
            city: Optional city name to bias matching.
            context: Optional freeform additional context for better matching.

        Returns:
            :class:`ResolveResult` with ranked candidates. Free-tier callers
            get up to 3 candidates with ``identifier`` and ``display_name``;
            Pro+ callers get up to 5 with an additional ``match_tier`` field.
            Other server-returned fields are preserved on each candidate's
            ``extra`` dict.
        """
        if not name:
            raise TangoValidationError("resolve(): name is required")
        if target_type not in ("entity", "organization"):
            raise TangoValidationError("resolve(): target_type must be 'entity' or 'organization'")

        body: dict[str, Any] = {"name": name, "target_type": target_type}
        if state is not None:
            body["state"] = state
        if city is not None:
            body["city"] = city
        if context is not None:
            body["context"] = context

        data = self._post("/api/resolve/", body)
        candidates: list[ResolveCandidate] = []
        for raw in data.get("candidates") or []:
            if not isinstance(raw, dict):
                continue
            extras = {
                k: v
                for k, v in raw.items()
                if k not in {"identifier", "display_name", "match_tier"}
            }
            candidates.append(
                ResolveCandidate(
                    identifier=raw.get("identifier"),
                    display_name=raw.get("display_name"),
                    match_tier=raw.get("match_tier"),
                    extra=extras or None,
                )
            )
        return ResolveResult(
            candidates=candidates,
            count=int(data.get("count", len(candidates))),
        )

    def validate(self, identifier_type: str, value: str) -> ValidateResult:
        """Validate the format of a PIID, solicitation number, or UEI.

        ``POST /api/validate/``

        Args:
            identifier_type: One of ``"piid"``, ``"solicitation"``, ``"uei"``.
                (Maps to the API's ``type`` field — ``identifier_type`` here
                avoids shadowing the Python builtin.)
            value: The identifier value to validate.

        Returns:
            :class:`ValidateResult` with ``result`` in ``{"valid",
            "not_valid", "low_confidence"}``. ``low_confidence`` applies only
            to solicitation numbers that pass basic checks but don't match a
            named pattern.
        """
        if identifier_type not in ("piid", "solicitation", "uei"):
            raise TangoValidationError(
                "validate(): identifier_type must be 'piid', 'solicitation', or 'uei'"
            )
        if not value:
            raise TangoValidationError("validate(): value is required")

        data = self._post("/api/validate/", {"type": identifier_type, "value": value})
        return ValidateResult(
            result=str(data.get("result", "")),
            type=str(data.get("type", identifier_type)),
            value=str(data.get("value", value)),
            errors=list(data.get("errors") or []) or None,
        )

    # ============================================================================
    # Reference data
    # ============================================================================

    def list_departments(
        self,
        page: int = 1,
        limit: int = 25,
        *,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List departments (`/api/departments/`).

        Rows are `Department` records, or, given any `shape` (`""` included), the dicts the API sent.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get("/api/departments/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=self._reference_rows(
                data.get("results") or [], Department, shape, flat, joiner
            ),
            meta=data.get("meta"),
        )

    iterate_departments = _iterator(list_departments, "page")

    @overload
    def get_department(
        self,
        code: str,
        *,
        shape: None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Department: ...

    @overload
    def get_department(
        self,
        code: str,
        *,
        shape: str,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> dict[str, Any]: ...

    def get_department(
        self,
        code: str,
        *,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> Department | dict[str, Any]:
        """Get a department by code (`/api/departments/{code}/`): a `Department`, or, given any `shape` (`""` included), the dict the API sent."""
        if not code:
            raise TangoValidationError("Department code is required")
        params: dict[str, Any] = {}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/departments/{_segment(code)}/", params)
        return self._reference_row(data, Department, shape, flat, joiner)

    def list_psc(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        has_awards: bool | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List Product Service Codes (`/api/psc/`).

        Rows are `PSC` records, or, given any `shape` (`""` included), the dicts the API sent.

        Args:
            has_awards: When True, return only codes with contract award history.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        if has_awards is not None:
            params["has_awards"] = "true" if has_awards else "false"
        data = self._get("/api/psc/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=self._reference_rows(data.get("results") or [], PSC, shape, flat, joiner),
            meta=data.get("meta"),
        )

    iterate_psc = _iterator(list_psc, "page")

    @overload
    def get_psc(
        self,
        code: str,
        shape: None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> PSC: ...

    @overload
    def get_psc(
        self,
        code: str,
        shape: str,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> dict[str, Any]: ...

    def get_psc(
        self,
        code: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> PSC | dict[str, Any]:
        """Get a Product Service Code by code (`/api/psc/{code}/`): a `PSC`, or, given any `shape` (`""` included), the dict the API sent."""
        if not code:
            raise TangoValidationError("PSC code is required")
        params: dict[str, Any] = {}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/psc/{_segment(code)}/", params)
        return self._reference_row(data, PSC, shape, flat, joiner)

    def get_psc_metrics(
        self,
        code: str,
        months: int,
        period_grouping: str,
        group_by: MetricsGroupBy | Sequence[MetricsGroupBy] | None = None,
        fiscal_year: bool = False,
        rolling: bool = False,
    ) -> MetricsResponse:
        """Get rolling PSC metrics (`/api/psc/{code}/metrics/{months}/{period_grouping}/`).

        Args:
            code: PSC code.
            months: Window size in months (e.g. 6, 12, 24, 36).
            period_grouping: ``"month"``, ``"quarter"``, or ``"year"`` (the
                values the API accepts on the path segment).
            group_by: Split each period by the funding ``"agency"`` (an L2 short code such as ``"2100"``) or ``"department"`` (the CGAC code, e.g. ``"97"`` for DoD), or both.
            fiscal_year: Bucket by federal fiscal year (October-September) instead of calendar periods.
            rolling: Add rolling averages. The API skips them, with a ``warning``, when ``group_by`` is set.
        """
        if not code:
            raise TangoValidationError("PSC code is required")
        data = self._get(
            f"/api/psc/{_segment(code)}/metrics/{_segment(months)}/{_segment(period_grouping)}/",
            self._metrics_params(group_by, fiscal_year, rolling),
        )
        return self._model_factory.create_unshaped_instance(data, MetricsResponse, MetricsResponse)

    @staticmethod
    def _metrics_params(
        group_by: MetricsGroupBy | Sequence[MetricsGroupBy] | None,
        fiscal_year: bool,
        rolling: bool,
    ) -> dict[str, Any]:
        """Query params shared by the entity, NAICS and PSC metrics endpoints."""
        params: dict[str, Any] = {}
        if group_by:
            params["group_by"] = _comma(group_by)
        if fiscal_year:
            params["fiscal_year"] = "true"
        if rolling:
            params["rolling"] = "true"
        return params

    @overload
    def get_naics(
        self,
        code: str,
        shape: None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Naics: ...

    @overload
    def get_naics(
        self,
        code: str,
        shape: str,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> dict[str, Any]: ...

    def get_naics(
        self,
        code: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> Naics | dict[str, Any]:
        """Get a NAICS code by code (`/api/naics/{code}/`): a `Naics`, or, given any `shape` (`""` included), the dict the API sent."""
        if not code:
            raise TangoValidationError("NAICS code is required")
        params: dict[str, Any] = {}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/naics/{_segment(code)}/", params)
        return self._reference_row(data, Naics, shape, flat, joiner)

    def get_naics_metrics(
        self,
        code: str,
        months: int,
        period_grouping: str,
        group_by: MetricsGroupBy | Sequence[MetricsGroupBy] | None = None,
        fiscal_year: bool = False,
        rolling: bool = False,
    ) -> MetricsResponse:
        """Get rolling NAICS metrics (`/api/naics/{code}/metrics/{months}/{period_grouping}/`).

        Takes the same ``group_by``, ``fiscal_year`` and ``rolling`` options as :meth:`get_psc_metrics`.
        """
        if not code:
            raise TangoValidationError("NAICS code is required")
        data = self._get(
            f"/api/naics/{_segment(code)}/metrics/{_segment(months)}/{_segment(period_grouping)}/",
            self._metrics_params(group_by, fiscal_year, rolling),
        )
        return self._model_factory.create_unshaped_instance(data, MetricsResponse, MetricsResponse)

    @overload
    def get_business_type(
        self,
        code: str,
        shape: None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> BusinessType: ...

    @overload
    def get_business_type(
        self,
        code: str,
        shape: str,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> dict[str, Any]: ...

    def get_business_type(
        self,
        code: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> BusinessType | dict[str, Any]:
        """Get a business type by code (`/api/business_types/{code}/`): a `BusinessType`, or, given any `shape` (`""` included), the dict the API sent."""
        if not code:
            raise TangoValidationError("Business type code is required")
        params: dict[str, Any] = {}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/business_types/{_segment(code)}/", params)
        return self._reference_row(data, BusinessType, shape, flat, joiner)

    def list_assistance_listings(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List Assistance Listings (CFDA programs) (`/api/assistance_listings/`).

        Rows are `AssistanceListing` records, or, given any `shape` (`""` included), the dicts the API sent.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get("/api/assistance_listings/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=self._reference_rows(
                data.get("results") or [], AssistanceListing, shape, flat, joiner
            ),
            meta=data.get("meta"),
        )

    iterate_assistance_listings = _iterator(list_assistance_listings, "page")

    @overload
    def get_assistance_listing(
        self,
        number: str,
        shape: None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> AssistanceListing: ...

    @overload
    def get_assistance_listing(
        self,
        number: str,
        shape: str,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> dict[str, Any]: ...

    def get_assistance_listing(
        self,
        number: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> AssistanceListing | dict[str, Any]:
        """Get an Assistance Listing by CFDA number (`/api/assistance_listings/{number}/`): an `AssistanceListing`, or, given any `shape` (`""` included), the dict the API sent."""
        if not number:
            raise TangoValidationError("Assistance listing number is required")
        params: dict[str, Any] = {}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/assistance_listings/{_segment(number)}/", params)
        return self._reference_row(data, AssistanceListing, shape, flat, joiner)

    def list_mas_sins(
        self,
        page: int = 1,
        limit: int = 25,
        search: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List GSA MAS SINs (`/api/mas_sins/`).

        Rows are `MasSin` records, or, given any `shape` (`""` included), the dicts the API sent.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        if search is not None:
            params["search"] = search
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get("/api/mas_sins/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=self._reference_rows(data.get("results") or [], MasSin, shape, flat, joiner),
            meta=data.get("meta"),
        )

    iterate_mas_sins = _iterator(list_mas_sins, "page")

    @overload
    def get_mas_sin(
        self,
        sin: str,
        shape: None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> MasSin: ...

    @overload
    def get_mas_sin(
        self,
        sin: str,
        shape: str,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> dict[str, Any]: ...

    def get_mas_sin(
        self,
        sin: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> MasSin | dict[str, Any]:
        """Get a MAS SIN by code (`/api/mas_sins/{sin}/`): a `MasSin`, or, given any `shape` (`""` included), the dict the API sent."""
        if not sin:
            raise TangoValidationError("MAS SIN is required")
        params: dict[str, Any] = {}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/mas_sins/{_segment(sin)}/", params)
        return self._reference_row(data, MasSin, shape, flat, joiner)

    # ============================================================================
    # Entity sub-resources
    # ============================================================================

    def _entity_subresource_contracts(
        self,
        uei: str,
        endpoint_segment: str,
        model: type,
        *,
        shape: str,
        limit: int = 25,
        cursor: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        ordering: str | None,
        search: str | None,
        method: str,
        extra: dict[str, Any],
    ) -> PaginatedResponse:
        """Shared helper for /api/entities/{uei}/{contracts,idvs,otas,otidvs}/; `shape` is the caller's resolved shape and `extra` its passthrough filters."""
        params: dict[str, Any] = {"limit": limit, **_passthrough(method, extra)}
        if cursor:
            params["cursor"] = cursor
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        for name, val in (("ordering", ordering), ("search", search)):
            if val is not None:
                params[name] = val
        data = self._get(f"/api/entities/{_segment(uei)}/{endpoint_segment}/", params)
        results = [
            self._parse_response_with_shape(obj, shape, model, flat, flat_lists, joiner=joiner)
            for obj in (data.get("results") or [])
        ]
        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    def list_entity_contracts(
        self,
        uei: str,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        ordering: str | Sequence[str] | None = None,
        search: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List contracts awarded to an entity (`/api/entities/{uei}/contracts/`).

        Supports the same filter set as /api/contracts/ scoped to the recipient.
        """
        if not uei:
            raise TangoValidationError("UEI is required")
        shape = self._default_shape(shape, ShapeConfig.CONTRACTS_MINIMAL)
        return self._entity_subresource_contracts(
            uei,
            "contracts",
            Contract,
            limit=limit,
            cursor=cursor,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            ordering=_comma(ordering),
            search=search,
            method="list_entity_contracts",
            extra=filters,
        )

    iterate_entity_contracts = _iterator(list_entity_contracts, "cursor")

    def list_entity_idvs(
        self,
        uei: str,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        ordering: str | Sequence[str] | None = None,
        search: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List IDVs held by an entity (`/api/entities/{uei}/idvs/`)."""
        if not uei:
            raise TangoValidationError("UEI is required")
        shape = self._default_shape(shape, ShapeConfig.IDVS_MINIMAL)
        return self._entity_subresource_contracts(
            uei,
            "idvs",
            IDV,
            limit=limit,
            cursor=cursor,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            ordering=_comma(ordering),
            search=search,
            method="list_entity_idvs",
            extra=filters,
        )

    iterate_entity_idvs = _iterator(list_entity_idvs, "cursor")

    def list_entity_otas(
        self,
        uei: str,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        ordering: str | Sequence[str] | None = None,
        search: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List OTAs held by an entity (`/api/entities/{uei}/otas/`)."""
        if not uei:
            raise TangoValidationError("UEI is required")
        shape = self._default_shape(shape, ShapeConfig.OTAS_MINIMAL)
        return self._entity_subresource_contracts(
            uei,
            "otas",
            OTA,
            limit=limit,
            cursor=cursor,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            ordering=_comma(ordering),
            search=search,
            method="list_entity_otas",
            extra=filters,
        )

    iterate_entity_otas = _iterator(list_entity_otas, "cursor")

    def list_entity_otidvs(
        self,
        uei: str,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        ordering: str | Sequence[str] | None = None,
        search: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List OTIDVs held by an entity (`/api/entities/{uei}/otidvs/`)."""
        if not uei:
            raise TangoValidationError("UEI is required")
        shape = self._default_shape(shape, ShapeConfig.OTIDVS_MINIMAL)
        return self._entity_subresource_contracts(
            uei,
            "otidvs",
            OTIDV,
            limit=limit,
            cursor=cursor,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            ordering=_comma(ordering),
            search=search,
            method="list_entity_otidvs",
            extra=filters,
        )

    iterate_entity_otidvs = _iterator(list_entity_otidvs, "cursor")

    def list_entity_subawards(
        self,
        uei: str,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        ordering: str | Sequence[str] | None = None,
        *,
        joiner: str = ".",
        award_key: str | None = None,
        awarding_agency: str | Sequence[str] | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | Sequence[str] | None = None,
        prime_uei: str | None = None,
        recipient: str | Sequence[str] | None = None,
        sub_uei: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List subawards for an entity (`/api/entities/{uei}/subawards/`).

        Takes `list_subawards()`'s filters as keyword-only arguments.
        """
        if not uei:
            raise TangoValidationError("UEI is required")
        params: dict[str, Any] = {"page": page, "limit": limit}
        shape = self._default_shape(shape, ShapeConfig.SUBAWARDS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        if ordering:
            params["ordering"] = _comma(ordering)
        for name, val in (
            ("award_key", award_key),
            ("awarding_agency", _pipe(awarding_agency)),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", _pipe(funding_agency)),
            ("prime_uei", prime_uei),
            ("recipient", _pipe(recipient)),
            ("sub_uei", sub_uei),
        ):
            if val is not None:
                params[name] = val
        params.update(_passthrough("list_entity_subawards", filters))
        data = self._get(f"/api/entities/{_segment(uei)}/subawards/", params)
        results = [
            self._parse_response_with_shape(obj, shape, Subaward, flat, flat_lists, joiner=joiner)
            for obj in (data.get("results") or [])
        ]
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            meta=data.get("meta"),
        )

    iterate_entity_subawards = _iterator(list_entity_subawards, "page")

    def list_entity_lcats(
        self,
        uei: str,
        page: int = 1,
        limit: int = 25,
        ordering: str | Sequence[str] | None = None,
        search: str | None = None,
        *,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        **filters: Any,
    ) -> PaginatedResponse:
        """List GSA-eLibrary Labor Categories (LCATs) for an entity (`/api/entities/{uei}/lcats/`).

        Rows are `Lcat` records, or, given any `shape` (`""` included), the dicts the API sent.
        """
        if not uei:
            raise TangoValidationError("UEI is required")
        params: dict[str, Any] = {"page": page, "limit": limit}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        if ordering:
            params["ordering"] = _comma(ordering)
        if search is not None:
            params["search"] = search
        params.update(_passthrough("list_entity_lcats", filters))
        data = self._get(f"/api/entities/{_segment(uei)}/lcats/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=self._reference_rows(data.get("results") or [], Lcat, shape, flat, joiner),
            meta=data.get("meta"),
        )

    iterate_entity_lcats = _iterator(list_entity_lcats, "page")

    def get_entity_metrics(
        self,
        uei: str,
        months: int,
        period_grouping: str,
        group_by: MetricsGroupBy | Sequence[MetricsGroupBy] | None = None,
        fiscal_year: bool = False,
        rolling: bool = False,
    ) -> MetricsResponse:
        """Get rolling metrics for an entity
        (`/api/entities/{uei}/metrics/{months}/{period_grouping}/`).

        Takes the same ``group_by``, ``fiscal_year`` and ``rolling`` options as :meth:`get_psc_metrics`.
        """
        if not uei:
            raise TangoValidationError("UEI is required")
        data = self._get(
            f"/api/entities/{_segment(uei)}/metrics/{_segment(months)}/{_segment(period_grouping)}/",
            self._metrics_params(group_by, fiscal_year, rolling),
        )
        return self._model_factory.create_unshaped_instance(data, MetricsResponse, MetricsResponse)

    # ============================================================================
    # IDV sub-resources
    # ============================================================================

    def list_idv_lcats(
        self,
        key: str,
        page: int = 1,
        limit: int = 25,
        ordering: str | Sequence[str] | None = None,
        search: str | None = None,
        *,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        **filters: Any,
    ) -> PaginatedResponse:
        """List Labor Categories under an IDV (`/api/idvs/{key}/lcats/`).

        Rows are `Lcat` records, or, given any `shape` (`""` included), the dicts the API sent.
        """
        if not key:
            raise TangoValidationError("IDV key is required")
        params: dict[str, Any] = {"page": page, "limit": limit}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        if ordering:
            params["ordering"] = _comma(ordering)
        if search is not None:
            params["search"] = search
        params.update(_passthrough("list_idv_lcats", filters))
        data = self._get(f"/api/idvs/{_segment(key)}/lcats/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=self._reference_rows(data.get("results") or [], Lcat, shape, flat, joiner),
            meta=data.get("meta"),
        )

    iterate_idv_lcats = _iterator(list_idv_lcats, "page")

    # ============================================================================
    # Agency sub-resources
    # ============================================================================

    def _agency_contracts(
        self,
        code: str,
        which: str,
        *,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        ordering: str | None = None,
        search: str | None = None,
        method: str,
        extra: dict[str, Any],
    ) -> PaginatedResponse:
        if not code:
            raise TangoValidationError("Agency code is required")
        if which not in ("awarding", "funding"):
            raise TangoValidationError("Agency contracts which= must be 'awarding' or 'funding'")
        params: dict[str, Any] = {"limit": limit, **_passthrough(method, extra)}
        if cursor:
            params["cursor"] = cursor
        shape = self._default_shape(shape, ShapeConfig.CONTRACTS_MINIMAL)
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        if ordering:
            params["ordering"] = ordering
        if search is not None:
            params["search"] = search
        data = self._get(f"/api/agencies/{_segment(code)}/contracts/{which}/", params)
        results = [
            self._parse_response_with_shape(obj, shape, Contract, flat, flat_lists, joiner=joiner)
            for obj in (data.get("results") or [])
        ]
        return PaginatedResponse(
            count=int(data.get("count") or len(results)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
            cursor=data.get("cursor"),
            meta=data.get("meta"),
        )

    def list_agency_awarding_contracts(
        self,
        code: str,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        ordering: str | Sequence[str] | None = None,
        search: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List contracts where this agency is the awarding agency
        (`/api/agencies/{code}/contracts/awarding/`).
        """
        return self._agency_contracts(
            code,
            "awarding",
            limit=limit,
            cursor=cursor,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            ordering=_comma(ordering),
            search=search,
            method="list_agency_awarding_contracts",
            extra=filters,
        )

    iterate_agency_awarding_contracts = _iterator(list_agency_awarding_contracts, "cursor")

    def list_agency_funding_contracts(
        self,
        code: str,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        ordering: str | Sequence[str] | None = None,
        search: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List contracts where this agency is the funding agency
        (`/api/agencies/{code}/contracts/funding/`).
        """
        return self._agency_contracts(
            code,
            "funding",
            limit=limit,
            cursor=cursor,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            ordering=_comma(ordering),
            search=search,
            method="list_agency_funding_contracts",
            extra=filters,
        )

    iterate_agency_funding_contracts = _iterator(list_agency_funding_contracts, "cursor")

    # ============================================================================
    # Misc
    # ============================================================================

    def get_version(self) -> VersionInfo:
        """Get the Tango API version info (`/api/version/`)."""
        data = self._get("/api/version/")
        return self._model_factory.create_unshaped_instance(data, VersionInfo, VersionInfo)

    def list_api_keys(self) -> list[ApiKey]:
        """List your API keys (`/api/api-keys/`): a bare array, not a page, each an `ApiKey` with `created` a `datetime`."""
        data = self._request("GET", "/api/api-keys/")
        if not isinstance(data, list):
            raise TangoAPIError(
                f"Expected a JSON array from /api/api-keys/, got {type(data).__name__}"
            )
        return [
            self._model_factory.create_unshaped_instance(_json_object(key), ApiKey, ApiKey)
            for key in data
        ]
