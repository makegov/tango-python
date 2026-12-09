"""Tango API Client"""

import inspect
import os
import time
import warnings
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from typing import Any, Concatenate, Literal, cast, overload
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
    Agency,
    AssistanceAward,
    AssistanceAwardListing,
    AssistanceTransaction,
    AwardAnnouncement,
    BudgetAccount,
    BusinessType,
    Contract,
    ContractAppeal,
    DibbsAward,
    DibbsRfp,
    DibbsRfq,
    EbuyAccess,
    EbuyOpportunity,
    EbuyRequest,
    Entity,
    Exclusion,
    FederalRegisterDocument,
    Forecast,
    Grant,
    GsaElibraryContract,
    ITDashboardInvestment,
    Location,
    Notice,
    Opportunity,
    Organization,
    PaginatedResponse,
    Protest,
    RateLimitInfo,
    ResolveCandidate,
    ResolveResult,
    SbirSolicitation,
    SbirTopic,
    SearchFilters,
    ShapeConfig,
    SledForecast,
    SledOpportunity,
    SledOpportunityRevision,
    Subaward,
    Subgrant,
    ValidateResult,
    Vehicle,
    WebhookAlert,
    WebhookEndpoint,
    WebhookEventType,
    WebhookEventTypesResponse,
    WebhookSamplePayloadResponse,
    WebhookTestDeliveryResult,
)
from tango.shapes import (
    ModelFactory,
    ShapeParser,
    TypeGenerator,
    build_parser_registry_from_client,
)

_DEFAULT_BASE_URL = "https://tango.makegov.com"

# The API's own flattening separator; methods that gained `joiner` later send it only when the caller picks another, so their default request is unchanged.
_DEFAULT_JOINER = "."

# Where `_request` stores a list response's `X-Results-CountType` header so each `PaginatedResponse` reads its own, not the shared `last_response_headers`.
_COUNT_TYPE_KEY = "_tango_count_type"


class _RepeatedParam(list[str]):
    """A query value httpx sends as one `key=value` pair per item, for filters the API reads as repeated keys rather than `a|b`."""


# Every field `AssistanceTransactionSerializer` and `AssistanceAwardListingSerializer` send, keyed by sub-route. The sub-routes aren't shaped, so these decode rows client-side and are never sent.
_ASSISTANCE_ROW_MODELS: dict[str, tuple[str, type]] = {
    "transactions": (
        "key,modification_number,transaction_date,action_type,assistance_type_code,"
        "correction_delete_indicator,cfda_number,obligated,pragmatic_obligations,"
        "non_federal_funding_amount,indirect_cost_federal_share_amount,face_value_of_loan,"
        "loan_subsidy_cost,award_amount_basis,award_recipient_basis,action_date_fiscal_year,"
        "last_modified_date,initial_report_date",
        AssistanceTransaction,
    ),
    "listings": (
        "cfda_number,is_primary,obligated,pragmatic_obligations,non_federal_funding_amount,"
        "indirect_cost_federal_share_amount,face_value_of_loan,loan_subsidy_cost,"
        "transactions_count,first_action_date,last_action_date",
        AssistanceAwardListing,
    ),
}

# Every field `SledRevisionSerializer` sends. The revisions route is not shaped, so this decodes rows client-side and is never sent.
_SLED_REVISION_FIELDS = "observed_at,sequence,kind,changed_fields,changes,source_declared"


# List values for these keys join with commas: django-filter's CSV `__in` filters, metrics `group_by`, and multi-field `ordering`.
_COMMA_JOINED_KEYS = frozenset({"group_by", "ordering"})


def _encode_query(params: dict[str, Any] | None) -> dict[str, Any] | None:
    """Encode list values the way the API reads them: `a|b` by default, commas for `_COMMA_JOINED_KEYS` and `*__in`, repeated keys for a `_RepeatedParam`. Strings pass through verbatim."""
    if not params:
        return params
    encoded: dict[str, Any] = {}
    for key, value in params.items():
        if isinstance(value, _RepeatedParam) or not isinstance(value, list | tuple):
            encoded[key] = value
            continue
        separator = "," if key in _COMMA_JOINED_KEYS or key.endswith("__in") else "|"
        encoded[key] = separator.join(str(item) for item in value)
    return encoded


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
    if response.is_success or not isinstance(status, int):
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


def _warn_ignored_transaction_params(method: str, **deprecated: str | None) -> None:
    """Warn about the transaction-list args the SDK accepts but no longer sends: the endpoint pages by number and has no ordering, so the API answers either with a 400."""
    for name, value in deprecated.items():
        if value:
            replacement = " Pass `page=` instead." if name == "cursor" else ""
            warnings.warn(
                f"`{name}` on {method}() is deprecated and ignored: the transactions endpoint does not accept it.{replacement}",
                DeprecationWarning,
                stacklevel=3,
            )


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
    list_method: Callable[Concatenate[Any, P], PaginatedResponse[T]],
    paging: Literal["page", "cursor"],
) -> Callable[Concatenate[Any, P], Iterator[T]]:
    """Build an `iterate_*` method over `list_method`: same arguments, yielding every row and following each page's `next`."""
    signature = inspect.signature(list_method)
    list_name = list_method.__name__

    def iterate(self: Any, *args: P.args, **kwargs: P.kwargs) -> Iterator[T]:
        bound = signature.bind(self, *args, **kwargs)
        seen: set[str] = set()
        while True:
            page = cast(Any, list_method)(*bound.args, **bound.kwargs)
            yield from page.results
            token = _next_token(page.next, paging)
            if token is None or token in seen:
                return
            seen.add(token)
            bound.arguments[paging] = int(token) if paging == "page" else token

    name = "iterate_" + list_name.removeprefix("list_").removeprefix("get_")
    iterate.__name__ = name
    iterate.__qualname__ = f"TangoClient.{name}"
    iterate.__doc__ = f"Yield every row of `{list_name}()`, following each page's `next` until the last page. Takes the same arguments; `{paging}` sets where it starts."
    iterate.__signature__ = signature.replace(return_annotation=Iterator[Any])  # type: ignore[attr-defined]
    return iterate


# Funding-organization keys the metrics endpoints accept in `group_by`.
MetricsGroupBy = Literal["agency", "department"]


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
    ):
        """
        Initialize the Tango API client

        Args:
            api_key: API key for authentication. If not provided, will attempt to load from
                    TANGO_API_KEY environment variable.
            base_url: Base URL for the API. If not provided, reads the TANGO_BASE_URL environment variable, then falls back to https://tango.makegov.com.
            user_agent: Custom User-Agent header value.
            extra_headers: Additional headers to include in every request.
            timeout: Seconds to wait on each request before giving up, or an `httpx.Timeout` for per-phase limits. Defaults to 30.
            retries: How many times to retry a GET after a timeout, a connection error, a 408, a 5xx, or a 429 whose wait is 10 seconds or less. 0 disables retries. Defaults to 3.
        """
        if retries < 0:
            raise ValueError("retries must be 0 or more")
        self.retries = retries
        # Load API key from environment if not provided
        self.api_key = api_key or os.getenv("TANGO_API_KEY")
        self.base_url = (base_url or os.getenv("TANGO_BASE_URL") or _DEFAULT_BASE_URL).rstrip("/")

        # Build headers
        headers = {}
        if self.api_key:
            headers["X-API-KEY"] = self.api_key
        if user_agent:
            headers["User-Agent"] = user_agent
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
    ) -> dict[str, Any]:
        """Make an API request"""
        url = urljoin(f"{self.base_url}/", endpoint.lstrip("/"))
        response = self._send(method, url, params=_encode_query(params), json=json_data)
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
        """Make a GET request"""
        return self._request("GET", endpoint, params=params)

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
        return self._request("POST", endpoint, json_data=body)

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
        return self._request("PATCH", endpoint, json_data=body)

    def _delete(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Make a DELETE request"""
        return self._request("DELETE", endpoint, params=params)

    # ============================================================================
    # Shape Parsing Utilities
    # ============================================================================

    @staticmethod
    def _apply_shaping(
        params: dict[str, Any], shape: str | None, flat: bool, flat_lists: bool, joiner: str
    ) -> None:
        """Add the shaping params to a request. `flat`, `flat_lists`, and `joiner` only mean something with a shape, so they go out only with one."""
        if not shape:
            return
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

    def _parse_date(self, date_string: str | None) -> date | None:
        """Parse date string to date object"""
        if not date_string:
            return None
        try:
            # Handle various date formats
            if "T" in date_string:
                return datetime.fromisoformat(date_string.replace("Z", "+00:00")).date()
            else:
                return datetime.strptime(date_string, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return None

    def _parse_datetime(self, datetime_string: str | None) -> datetime | None:
        """Parse datetime string to datetime object"""
        if not datetime_string:
            return None
        try:
            return datetime.fromisoformat(datetime_string.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return None

    def _parse_decimal(self, value: Any) -> Decimal | None:
        """Parse numeric value to Decimal"""
        if value is None:
            return None
        try:
            return Decimal(str(value))
        except (ValueError, TypeError, Exception):
            # Catch InvalidOperation and other decimal exceptions
            return None

    def _parse_agency(self, data: dict[str, Any]) -> Agency | None:
        """Parse agency data (for endpoints without shape support)

        Returns an Agency object.
        Handles both standard agency fields and office fields (office_code/office_name).
        """
        if not data:
            return None
        try:
            department = None
            if data.get("department"):
                dept_data = data["department"]
                if isinstance(dept_data, dict):
                    from .models import Department

                    department = Department(
                        name=dept_data.get("name", ""), code=str(dept_data.get("code", ""))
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
        self, page: int = 1, limit: int = 25, search: str | None = None
    ) -> PaginatedResponse:
        """List all agencies"""
        params: dict[str, Any] = {"page": page, "limit": limit}
        if search:
            params["search"] = search
        data = self._get("/api/agencies/", params)
        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=[
                ag
                for ag in (self._parse_agency(agency) for agency in data["results"])
                if ag is not None
            ],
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
            shape: Response shape, e.g. `"code,name,department(name,cgac,website)"`. Omitted, the API applies its own default and the result is an `Agency`; given, the result is the dict the API sent, so no shaped field is dropped
            flat: If True, flatten nested objects in the shaped response; the result is unflattened back into a nested dict
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True

        Returns:
            Agency object, or the shaped dict when `shape` is given
        """
        params: dict[str, Any] = {}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/agencies/{code}/", params)
        if shape:
            return self._unflatten_response(data, joiner=joiner) if flat else data
        agency = self._parse_agency(data)
        if agency is None:
            raise TangoNotFoundError(f"Agency '{code}' not found", 404)
        return agency

    def list_offices(
        self,
        page: int = 1,
        limit: int = 25,
        search: str | None = None,
        *,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List offices (`/api/offices/`).

        `shape`, `flat`, `flat_lists`, and `joiner` shape the rows, which come back as the dicts the API sent; omit `shape` for the API's default.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        if search is not None:
            params["search"] = search
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get("/api/offices/", params)
        return PaginatedResponse(
            count=data.get("count", 0),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=data.get("results", []),
            meta=data.get("meta"),
        )

    iterate_offices = _iterator(list_offices, "page")

    def get_office(self, code: str) -> dict[str, Any]:
        """Get a single office by code (`/api/offices/{code}/`)."""
        return self._get(f"/api/offices/{code}/")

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
        search: str | None = None,
        type: str | list[str] | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List organizations (`/api/organizations/`).

        `type` takes one organization type (`"DEPARTMENT"`, `"AGENCY"`, `"MAJOR COMMAND"`, `"SUB COMMAND"`, or `"OFFICE"`) or a list of them, sent as repeated `type` keys. The API ignores a value it doesn't recognize, so `"AGENCY|OFFICE"` matches nothing.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        if shape is None:
            shape = ShapeConfig.ORGANIZATIONS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        if cgac is not None:
            params["cgac"] = cgac
        if include_inactive is not None:
            params["include_inactive"] = include_inactive
        if level is not None:
            params["level"] = level
        if parent is not None:
            params["parent"] = parent
        if search is not None:
            params["search"] = search
        if type is not None:
            params["type"] = _RepeatedParam([type] if isinstance(type, str) else type)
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
        if shape is None:
            shape = ShapeConfig.ORGANIZATIONS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/organizations/{fh_key}/", params)
        return self._parse_response_with_shape(
            data, shape, Organization, flat, flat_lists, joiner=joiner
        )

    # Contract endpoints
    def list_contracts(
        self,
        cursor: str | None = None,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        filters: SearchFilters | dict[str, Any] | None = None,
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        award_type: str | None = None,
        awarding_agency: str | None = None,
        commercial_item_acquisition_procedures: str | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | None = None,
        obligated_gte: str | None = None,
        obligated_lte: str | None = None,
        ordering: str | None = None,
        piid: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        solicitation_identifier: str | None = None,
        keyword: str | None = None,
        naics_code: str | None = None,
        psc_code: str | None = None,
        recipient_name: str | None = None,
        recipient_uei: str | None = None,
        set_aside_type: str | None = None,
        sort: str | None = None,
        order: str | None = None,
        *,
        exact: bool = False,
        key: str | None = None,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List contracts with optional filtering

        Args:
            cursor: Cursor token for pagination (from previous response.cursor).
                   If not provided, starts from the beginning.
            limit: Results per page (max 100)
            shape: Response shape string (defaults to minimal shape).
                   Use None to disable shaping, ShapeConfig.CONTRACTS_MINIMAL for minimal,
                   or provide custom shape string
            flat: If True, flatten nested objects in shaped response using dot notation
            flat_lists: If True, flatten arrays using indexed keys (e.g., items.0.field)
            joiner: Separator for flattened keys when `flat` is True
            filters: Optional SearchFilters object or dict for backward compatibility.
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
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        # /api/contracts/ is cursor-only (KeysetPagination). When no cursor is
        # supplied, send neither page nor cursor — the API returns the first
        # page by default. (Previously sent page=1, which the endpoint ignores.)

        # Handle legacy filters parameter (backward compatibility)
        filter_dict: dict[str, Any] = {}
        if filters is not None:
            if hasattr(filters, "to_dict"):
                filter_dict = filters.to_dict()
            else:
                filter_dict = dict(filters)

            if limit == 25 and "limit" in filter_dict:
                params["limit"] = filter_dict.pop("limit", 25)

        if shape is None:
            shape = ShapeConfig.CONTRACTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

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
            ("awarding_agency", awarding_agency),
            ("commercial_item_acquisition_procedures", commercial_item_acquisition_procedures),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", funding_agency),
            ("obligated_gte", obligated_gte),
            ("obligated_lte", obligated_lte),
            ("ordering", ordering),
            ("piid", piid),
            ("pop_end_date_gte", pop_end_date_gte),
            ("pop_end_date_lte", pop_end_date_lte),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("solicitation_identifier", solicitation_identifier),
            ("keyword", keyword),
            ("naics_code", naics_code),
            ("psc_code", psc_code),
            ("recipient_name", recipient_name),
            ("recipient_uei", recipient_uei),
            ("set_aside_type", set_aside_type),
            ("key", key),
        ):
            if val is not None:
                filter_params[name] = val

        # Merge: explicit params take precedence over legacy filter_dict. `sort` and `order` are not API params: they become `ordering` below.
        excluded = {"shape", "flat", "flat_lists", "cursor", "page", "limit", "sort", "order"}
        for k, v in filter_dict.items():
            if k not in excluded and k not in filter_params and v is not None:
                filter_params[k] = v

        # Handle sort + order → ordering conversion
        sort_field = sort or filter_dict.get("sort")
        sort_order = order or filter_dict.get("order")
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
        if shape is None:
            shape = ShapeConfig.CONTRACTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/contracts/{key}/", params)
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
        ordering: str | None = None,
        *,
        joiner: str = ".",
        award_key: str | None = None,
        awarding_agency: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | None = None,
        prime_uei: str | None = None,
        recipient: str | None = None,
        sub_uei: str | None = None,
    ) -> PaginatedResponse:
        """List subawards under a contract (`/api/contracts/{key}/subawards/`).

        Filters: `award_key`, `awarding_agency`, `fiscal_year`, `fiscal_year_gte`, `fiscal_year_lte`, `funding_agency`, `prime_uei`, `recipient`, and `sub_uei`, as on `list_subawards()`.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        if shape is None:
            shape = ShapeConfig.SUBAWARDS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        if ordering:
            params["ordering"] = ordering
        for name, val in (
            ("award_key", award_key),
            ("awarding_agency", awarding_agency),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", funding_agency),
            ("prime_uei", prime_uei),
            ("recipient", recipient),
            ("sub_uei", sub_uei),
        ):
            if val is not None:
                params[name] = val
        data = self._get(f"/api/contracts/{key}/subawards/", params)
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
        cursor: str | None = None,
        ordering: str | None = None,
        *,
        page: int | None = None,
    ) -> PaginatedResponse:
        """List transactions under a contract (`/api/contracts/{key}/transactions/`).

        Args:
            key: Contract key
            limit: Results per page (max 500)
            cursor: Deprecated and ignored: transactions page by number, so pass `page` instead
            ordering: Deprecated and ignored: transactions come in the API's own order
            page: Page number, starting at 1; omitted, the API returns page 1
        """
        _warn_ignored_transaction_params(
            "get_contract_transactions", cursor=cursor, ordering=ordering
        )
        params: dict[str, Any] = {"limit": limit}
        if page is not None:
            params["page"] = page
        data = self._get(f"/api/contracts/{key}/transactions/", params)
        return PaginatedResponse(
            count=int(data.get("count") or len(data.get("results") or [])),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=data.get("results") or [],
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
        awarding_agency: str | None = None,
        commercial_item_acquisition_procedures: str | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | None = None,
        idv_type: str | None = None,
        last_date_to_order_gte: str | None = None,
        last_date_to_order_lte: str | None = None,
        naics: str | None = None,
        ordering: str | None = None,
        piid: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | None = None,
        recipient: str | None = None,
        search: str | None = None,
        set_aside: str | None = None,
        solicitation_identifier: str | None = None,
        uei: str | None = None,
        *,
        exact: bool = False,
        key: str | None = None,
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

        if shape is None:
            shape = ShapeConfig.IDVS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("awarding_agency", awarding_agency),
            ("commercial_item_acquisition_procedures", commercial_item_acquisition_procedures),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", funding_agency),
            ("idv_type", idv_type),
            ("last_date_to_order_gte", last_date_to_order_gte),
            ("last_date_to_order_lte", last_date_to_order_lte),
            ("naics", naics),
            ("ordering", ordering),
            ("piid", piid),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", psc),
            ("recipient", recipient),
            ("search", search),
            ("set_aside", set_aside),
            ("solicitation_identifier", solicitation_identifier),
            ("uei", uei),
            ("key", key),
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
            page_metadata=data.get("page_metadata"),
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
        if shape is None:
            shape = ShapeConfig.IDVS_COMPREHENSIVE
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/idvs/{key}/", params)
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
        awarding_agency: str | None = None,
        commercial_item_acquisition_procedures: str | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | None = None,
        award_key: str | None = None,
        naics: str | None = None,
        obligated_gte: str | None = None,
        obligated_lte: str | None = None,
        ordering: str | None = None,
        piid: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | None = None,
        recipient: str | None = None,
        search: str | None = None,
        set_aside: str | None = None,
        solicitation_identifier: str | None = None,
        uei: str | None = None,
        **kwargs: Any,
    ) -> PaginatedResponse:
        """
        List child awards (contracts) under an IDV (`/api/idvs/{key}/awards/`).

        This endpoint behaves like `/api/contracts/`, but scoped to a specific IDV.

        Every filter the route reads is a keyword-only argument under its API name, except `award_key`, which filters child awards by their own key and goes out as `key`. `filters` and extra keyword arguments still pass through, mapped like `list_contracts()`; the named arguments win on a clash.
        """
        # Reuse list_contracts mapping and behavior by calling the endpoint directly.
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor

        if shape is None:
            shape = ShapeConfig.CONTRACTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        filter_dict: dict[str, Any] = {}
        if filters is not None:
            filter_dict = filters.to_dict() if hasattr(filters, "to_dict") else filters
        filter_params = {**filter_dict, **kwargs}
        for param in {"shape", "flat", "flat_lists", "joiner", "limit", "cursor"}:
            filter_params.pop(param, None)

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

        api_params: dict[str, Any] = {}
        for k, v in filter_params.items():
            if v is None:
                continue
            api_params[api_param_mapping.get(k, k)] = v
        params.update(api_params)
        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("award_type", award_type),
            ("awarding_agency", awarding_agency),
            ("commercial_item_acquisition_procedures", commercial_item_acquisition_procedures),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", funding_agency),
            ("key", award_key),
            ("naics", naics),
            ("obligated_gte", obligated_gte),
            ("obligated_lte", obligated_lte),
            ("ordering", ordering),
            ("piid", piid),
            ("pop_end_date_gte", pop_end_date_gte),
            ("pop_end_date_lte", pop_end_date_lte),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", psc),
            ("recipient", recipient),
            ("search", search),
            ("set_aside", set_aside),
            ("solicitation_identifier", solicitation_identifier),
            ("uei", uei),
        ):
            if val is not None:
                params[name] = val

        data = self._get(f"/api/idvs/{key}/awards/", params)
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
            page_metadata=data.get("page_metadata"),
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
        awarding_agency: str | None = None,
        commercial_item_acquisition_procedures: str | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | None = None,
        idv_type: str | None = None,
        idv_key: str | None = None,
        last_date_to_order_gte: str | None = None,
        last_date_to_order_lte: str | None = None,
        naics: str | None = None,
        ordering: str | None = None,
        piid: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | None = None,
        recipient: str | None = None,
        search: str | None = None,
        set_aside: str | None = None,
        uei: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List child IDVs under an IDV (`/api/idvs/{key}/idvs/`).

        Every filter the route reads is a keyword-only argument under its API name, except `idv_key`, which filters child IDVs by their own key and goes out as `key`. Extra keyword arguments still pass through as query params; the named arguments win on a clash.
        """
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor

        if shape is None:
            shape = ShapeConfig.IDVS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        params.update({k: v for k, v in filters.items() if v is not None})
        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("awarding_agency", awarding_agency),
            ("commercial_item_acquisition_procedures", commercial_item_acquisition_procedures),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", funding_agency),
            ("idv_type", idv_type),
            ("key", idv_key),
            ("last_date_to_order_gte", last_date_to_order_gte),
            ("last_date_to_order_lte", last_date_to_order_lte),
            ("naics", naics),
            ("ordering", ordering),
            ("piid", piid),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", psc),
            ("recipient", recipient),
            ("search", search),
            ("set_aside", set_aside),
            ("uei", uei),
        ):
            if val is not None:
                params[name] = val

        data = self._get(f"/api/idvs/{key}/idvs/", params)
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
            page_metadata=data.get("page_metadata"),
            meta=data.get("meta"),
        )

    iterate_idv_child_idvs = _iterator(list_idv_child_idvs, "cursor")

    def list_idv_transactions(
        self, key: str, limit: int = 100, cursor: str | None = None, *, page: int | None = None
    ) -> PaginatedResponse:
        """List transactions for an IDV (`/api/idvs/{key}/transactions/`).

        Args:
            key: IDV key
            limit: Results per page (max 500)
            cursor: Deprecated and ignored: transactions page by number, so pass `page` instead
            page: Page number, starting at 1; omitted, the API returns page 1
        """
        _warn_ignored_transaction_params("list_idv_transactions", cursor=cursor)
        params: dict[str, Any] = {"limit": limit}
        if page is not None:
            params["page"] = page
        data = self._get(f"/api/idvs/{key}/transactions/", params)
        return PaginatedResponse(
            count=int(data.get("count") or len(data.get("results") or [])),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=data.get("results") or [],
            cursor=data.get("cursor"),
            page_metadata=data.get("page_metadata"),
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
        awarding_agency: str | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | None = None,
        ordering: str | None = None,
        piid: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | None = None,
        recipient: str | None = None,
        search: str | None = None,
        uei: str | None = None,
        *,
        key: str | None = None,
    ) -> PaginatedResponse:
        """List OTAs (Other Transaction Agreements) (`/api/otas/`). Keyset pagination."""
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        if shape is None:
            shape = ShapeConfig.OTAS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("awarding_agency", awarding_agency),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", funding_agency),
            ("ordering", ordering),
            ("piid", piid),
            ("pop_end_date_gte", pop_end_date_gte),
            ("pop_end_date_lte", pop_end_date_lte),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", psc),
            ("recipient", recipient),
            ("search", search),
            ("uei", uei),
            ("key", key),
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
            page_metadata=data.get("page_metadata"),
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
        if shape is None:
            shape = ShapeConfig.OTAS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/otas/{key}/", params)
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
        awarding_agency: str | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | None = None,
        ordering: str | None = None,
        piid: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | None = None,
        recipient: str | None = None,
        search: str | None = None,
        uei: str | None = None,
        *,
        key: str | None = None,
    ) -> PaginatedResponse:
        """List OTIDVs (Other Transaction IDVs) (`/api/otidvs/`). Keyset pagination."""
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        if shape is None:
            shape = ShapeConfig.OTIDVS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("awarding_agency", awarding_agency),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", funding_agency),
            ("ordering", ordering),
            ("piid", piid),
            ("pop_end_date_gte", pop_end_date_gte),
            ("pop_end_date_lte", pop_end_date_lte),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", psc),
            ("recipient", recipient),
            ("search", search),
            ("uei", uei),
            ("key", key),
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
            page_metadata=data.get("page_metadata"),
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
        if shape is None:
            shape = ShapeConfig.OTIDVS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/otidvs/{key}/", params)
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
        ordering: str | None = None,
        *,
        award_date: str | None = None,
        award_date_gte: str | None = None,
        award_date_lte: str | None = None,
        awarding_agency: str | None = None,
        expiring_gte: str | None = None,
        expiring_lte: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | None = None,
        award_key: str | None = None,
        piid: str | None = None,
        pop_end_date_gte: str | None = None,
        pop_end_date_lte: str | None = None,
        pop_start_date_gte: str | None = None,
        pop_start_date_lte: str | None = None,
        psc: str | None = None,
        recipient: str | None = None,
        search: str | None = None,
        uei: str | None = None,
    ) -> PaginatedResponse:
        """List child awards under an OTIDV (`/api/otidvs/{key}/awards/`).

        Args:
            key: The OTIDV key.
            limit: Results per page (max 100).
            cursor: Cursor token for keyset pagination.
            shape: Response shape string (defaults to minimal contract shape).
            flat: If True, flatten nested objects using dot notation.
            flat_lists: If True, flatten arrays using indexed keys.
            joiner: Separator used when flattening.
            ordering: Server-side sort (prefix with '-' for descending).
            award_key: Child award key, sent as `key`; join several with `|`.

        The other keyword-only filters (`award_date`, `award_date_gte`, `award_date_lte`, `awarding_agency`, `expiring_gte`, `expiring_lte`, `fiscal_year`, `fiscal_year_gte`, `fiscal_year_lte`, `funding_agency`, `piid`, `pop_end_date_gte`, `pop_end_date_lte`, `pop_start_date_gte`, `pop_start_date_lte`, `psc`, `recipient`, `search`, and `uei`) match `list_otas()`.
        """
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        if shape is None:
            shape = ShapeConfig.CONTRACTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        if ordering:
            params["ordering"] = ordering
        for name, val in (
            ("award_date", award_date),
            ("award_date_gte", award_date_gte),
            ("award_date_lte", award_date_lte),
            ("awarding_agency", awarding_agency),
            ("expiring_gte", expiring_gte),
            ("expiring_lte", expiring_lte),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", funding_agency),
            ("key", award_key),
            ("piid", piid),
            ("pop_end_date_gte", pop_end_date_gte),
            ("pop_end_date_lte", pop_end_date_lte),
            ("pop_start_date_gte", pop_start_date_gte),
            ("pop_start_date_lte", pop_start_date_lte),
            ("psc", psc),
            ("recipient", recipient),
            ("search", search),
            ("uei", uei),
        ):
            if val is not None:
                params[name] = val
        data = self._get(f"/api/otidvs/{key}/awards/", params)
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
            page_metadata=data.get("page_metadata"),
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
        awarding_agency: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | None = None,
        ordering: str | None = None,
        prime_uei: str | None = None,
        recipient: str | None = None,
        sub_uei: str | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """List subawards (`/api/subawards/`)."""
        params: dict[str, Any] = {"page": page, "limit": limit}
        if shape is None:
            shape = ShapeConfig.SUBAWARDS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        for key, val in (
            ("award_key", award_key),
            ("awarding_agency", awarding_agency),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", funding_agency),
            ("ordering", ordering),
            ("prime_uei", prime_uei),
            ("recipient", recipient),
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
        if shape is None:
            shape = ShapeConfig.SUBAWARDS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/subawards/{key}/", params)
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
        filters: tuple[tuple[str, Any], ...],
    ) -> PaginatedResponse:
        """Shared body of the subgrant lists, which differ only in the route."""
        params: dict[str, Any] = {"page": page, "limit": limit}
        if shape is None:
            shape = ShapeConfig.SUBGRANTS_MINIMAL
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        for name, val in filters:
            if val is not None:
                params[name] = val
        data = self._get(path, params)
        results = [
            self._parse_response_with_shape(obj, shape, Subgrant, flat, flat_lists, joiner=joiner)
            if shape
            else obj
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
        key: str | None = None,
        prime_assistance_group: str | None = None,
        prime_uei: str | None = None,
        recipient: str | None = None,
        sub_uei: str | None = None,
        ordering: str | None = None,
    ) -> PaginatedResponse:
        """List subawards reported under financial-assistance prime awards (`/api/assistance/subgrants/`).

        The API returns 404 until subgrants are enabled for the deployment, and 400 for any query parameter it doesn't read.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to `ShapeConfig.SUBGRANTS_MINIMAL`)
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
            key: Subgrant report UUID; OR several with `|`
            prime_assistance_group: The prime's assistance table: `grant`, `loan`, `direct_payment`, or `other`; OR several with `|`
            prime_uei: Prime recipient UEI
            recipient: Search the subgrant recipient by name (at least 2 characters)
            sub_uei: Subgrant recipient UEI
            ordering: `last_modified_date` or `-last_modified_date`
        """
        filters: tuple[tuple[str, Any], ...] = (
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
        )
        return self._list_subgrants(
            "/api/assistance/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            filters=filters,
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
        subgrant_key: str | None = None,
        prime_assistance_group: str | None = None,
        prime_uei: str | None = None,
        recipient: str | None = None,
        sub_uei: str | None = None,
        ordering: str | None = None,
    ) -> PaginatedResponse:
        """List the subgrants under one grant or cooperative agreement (`/api/assistance/grants/{key}/subgrants/`).

        Args:
            key: The prime assistance award key; a retired key still resolves
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to `ShapeConfig.SUBGRANTS_MINIMAL`)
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
            subgrant_key: Subgrant report UUID; OR several with `|`, sent as `key`
            prime_assistance_group: The prime's assistance table: `grant`, `loan`, `direct_payment`, or `other`; OR several with `|`
            prime_uei: Prime recipient UEI
            recipient: Search the subgrant recipient by name (at least 2 characters)
            sub_uei: Subgrant recipient UEI
            ordering: `last_modified_date` or `-last_modified_date`
        """
        if not key:
            raise TangoValidationError("Award key is required")
        filters: tuple[tuple[str, Any], ...] = (
            ("assistance_listing", assistance_listing),
            ("award_key", award_key),
            ("fain", fain),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("include_retired", include_retired),
            ("key", subgrant_key),
            ("prime_assistance_group", prime_assistance_group),
            ("prime_uei", prime_uei),
            ("recipient", recipient),
            ("sub_uei", sub_uei),
            ("ordering", ordering),
        )
        return self._list_subgrants(
            f"/api/assistance/grants/{quote(key, safe='')}/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            filters=filters,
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
        subgrant_key: str | None = None,
        prime_assistance_group: str | None = None,
        prime_uei: str | None = None,
        recipient: str | None = None,
        sub_uei: str | None = None,
        ordering: str | None = None,
    ) -> PaginatedResponse:
        """List the subgrants under one loan (`/api/assistance/loans/{key}/subgrants/`).

        Args:
            key: The prime assistance award key; a retired key still resolves
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to `ShapeConfig.SUBGRANTS_MINIMAL`)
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
            subgrant_key: Subgrant report UUID; OR several with `|`, sent as `key`
            prime_assistance_group: The prime's assistance table: `grant`, `loan`, `direct_payment`, or `other`; OR several with `|`
            prime_uei: Prime recipient UEI
            recipient: Search the subgrant recipient by name (at least 2 characters)
            sub_uei: Subgrant recipient UEI
            ordering: `last_modified_date` or `-last_modified_date`
        """
        if not key:
            raise TangoValidationError("Award key is required")
        filters: tuple[tuple[str, Any], ...] = (
            ("assistance_listing", assistance_listing),
            ("award_key", award_key),
            ("fain", fain),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("include_retired", include_retired),
            ("key", subgrant_key),
            ("prime_assistance_group", prime_assistance_group),
            ("prime_uei", prime_uei),
            ("recipient", recipient),
            ("sub_uei", sub_uei),
            ("ordering", ordering),
        )
        return self._list_subgrants(
            f"/api/assistance/loans/{quote(key, safe='')}/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            filters=filters,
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
        subgrant_key: str | None = None,
        prime_assistance_group: str | None = None,
        prime_uei: str | None = None,
        recipient: str | None = None,
        sub_uei: str | None = None,
        ordering: str | None = None,
    ) -> PaginatedResponse:
        """List the subgrants under one direct payment (`/api/assistance/direct_payments/{key}/subgrants/`).

        Args:
            key: The prime assistance award key; a retired key still resolves
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to `ShapeConfig.SUBGRANTS_MINIMAL`)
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
            subgrant_key: Subgrant report UUID; OR several with `|`, sent as `key`
            prime_assistance_group: The prime's assistance table: `grant`, `loan`, `direct_payment`, or `other`; OR several with `|`
            prime_uei: Prime recipient UEI
            recipient: Search the subgrant recipient by name (at least 2 characters)
            sub_uei: Subgrant recipient UEI
            ordering: `last_modified_date` or `-last_modified_date`
        """
        if not key:
            raise TangoValidationError("Award key is required")
        filters: tuple[tuple[str, Any], ...] = (
            ("assistance_listing", assistance_listing),
            ("award_key", award_key),
            ("fain", fain),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("include_retired", include_retired),
            ("key", subgrant_key),
            ("prime_assistance_group", prime_assistance_group),
            ("prime_uei", prime_uei),
            ("recipient", recipient),
            ("sub_uei", sub_uei),
            ("ordering", ordering),
        )
        return self._list_subgrants(
            f"/api/assistance/direct_payments/{quote(key, safe='')}/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            filters=filters,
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
        subgrant_key: str | None = None,
        prime_assistance_group: str | None = None,
        prime_uei: str | None = None,
        recipient: str | None = None,
        sub_uei: str | None = None,
        ordering: str | None = None,
    ) -> PaginatedResponse:
        """List the subgrants under one other assistance award (`/api/assistance/other/{key}/subgrants/`).

        Args:
            key: The prime assistance award key; a retired key still resolves
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to `ShapeConfig.SUBGRANTS_MINIMAL`)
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
            subgrant_key: Subgrant report UUID; OR several with `|`, sent as `key`
            prime_assistance_group: The prime's assistance table: `grant`, `loan`, `direct_payment`, or `other`; OR several with `|`
            prime_uei: Prime recipient UEI
            recipient: Search the subgrant recipient by name (at least 2 characters)
            sub_uei: Subgrant recipient UEI
            ordering: `last_modified_date` or `-last_modified_date`
        """
        if not key:
            raise TangoValidationError("Award key is required")
        filters: tuple[tuple[str, Any], ...] = (
            ("assistance_listing", assistance_listing),
            ("award_key", award_key),
            ("fain", fain),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("include_retired", include_retired),
            ("key", subgrant_key),
            ("prime_assistance_group", prime_assistance_group),
            ("prime_uei", prime_uei),
            ("recipient", recipient),
            ("sub_uei", sub_uei),
            ("ordering", ordering),
        )
        return self._list_subgrants(
            f"/api/assistance/other/{quote(key, safe='')}/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            filters=filters,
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
        key: str | None = None,
        prime_assistance_group: str | None = None,
        prime_uei: str | None = None,
        recipient: str | None = None,
        sub_uei: str | None = None,
        ordering: str | None = None,
    ) -> PaginatedResponse:
        """List the subgrants an entity received (`/api/entities/{uei}/subgrants/`).

        Args:
            uei: The subgrant recipient UEI
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to `ShapeConfig.SUBGRANTS_MINIMAL`)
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
            key: Subgrant report UUID; OR several with `|`
            prime_assistance_group: The prime's assistance table: `grant`, `loan`, `direct_payment`, or `other`; OR several with `|`
            prime_uei: Prime recipient UEI
            recipient: Search the subgrant recipient by name (at least 2 characters)
            sub_uei: Subgrant recipient UEI
            ordering: `last_modified_date` or `-last_modified_date`
        """
        if not uei:
            raise TangoValidationError("UEI is required")
        filters: tuple[tuple[str, Any], ...] = (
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
        )
        return self._list_subgrants(
            f"/api/entities/{quote(uei, safe='')}/subgrants/",
            page=page,
            limit=limit,
            shape=shape,
            flat=flat,
            flat_lists=flat_lists,
            joiner=joiner,
            filters=filters,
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
            shape: Response shape string (defaults to `ShapeConfig.SUBGRANTS_MINIMAL`)
            flat: If True, flatten nested objects in the shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        if not key:
            raise TangoValidationError("Subgrant key is required")
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.SUBGRANTS_MINIMAL
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get(f"/api/assistance/subgrants/{quote(key, safe='')}/", params)
        if not shape:
            return data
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
        if shape is None:
            shape = ShapeConfig.ASSISTANCE_AWARDS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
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
        if shape is None:
            shape = ShapeConfig.ASSISTANCE_AWARDS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/assistance/{segment}/{quote(key, safe='')}/", params)
        return self._parse_response_with_shape(
            data, shape, AssistanceAward, flat, flat_lists, joiner=joiner
        )

    def _list_assistance_award_rows(
        self, segment: str, key: str, sub_route: str, *, page: int, limit: int
    ) -> PaginatedResponse[dict[str, Any]]:
        """An award's `/transactions/` or `/listings/` page, each row typed as an `AssistanceTransaction` or `AssistanceAwardListing`. The sub-routes take no shape; the field list decodes client-side and is never sent."""
        if not key:
            raise TangoValidationError("Award key is required")
        data = self._get(
            f"/api/assistance/{segment}/{quote(key, safe='')}/{sub_route}/",
            {"page": page, "limit": limit},
        )
        fields, model = _ASSISTANCE_ROW_MODELS[sub_route]
        results = [
            self._parse_response_with_shape(row, fields, model)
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
        key: str | None = None,
        fain: str | None = None,
        uri: str | None = None,
        uei: str | None = None,
        recipient: str | None = None,
        search: str | None = None,
        awarding_agency: str | None = None,
        funding_agency: str | None = None,
        cfda_number: str | None = None,
        assistance_type: str | None = None,
        record_type: str | None = None,
        business_funds_indicator: str | None = None,
        disaster_emergency_fund_code: str | None = None,
        funding_opportunity_number: str | None = None,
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
        pop_state: str | None = None,
        pop_country: str | None = None,
        pop_zip: str | None = None,
        obligated_gte: float | str | None = None,
        obligated_lte: float | str | None = None,
        ordering: str | None = None,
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
            shape: Response shape string (defaults to ``ShapeConfig.ASSISTANCE_AWARDS_MINIMAL``, the API's own default)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when ``flat`` is True
            key: Award key (exact). OR several with ``|``
            fain: Federal Award Identification Number (exact). OR several with ``|``
            uri: Unique Record Identifier, carried by aggregate records (exact). OR several with ``|``
            uei: Recipient UEI (exact). OR several with ``|``
            recipient: Recipient name or UEI. Each term matches the recipients closest to it by name; a term under three characters returns 400. OR several with ``|``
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
            key=key,
            fain=fain,
            uri=uri,
            uei=uei,
            recipient=recipient,
            search=search,
            awarding_agency=awarding_agency,
            funding_agency=funding_agency,
            cfda_number=cfda_number,
            assistance_type=assistance_type,
            record_type=record_type,
            business_funds_indicator=business_funds_indicator,
            disaster_emergency_fund_code=disaster_emergency_fund_code,
            funding_opportunity_number=funding_opportunity_number,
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
            pop_state=pop_state,
            pop_country=pop_country,
            pop_zip=pop_zip,
            obligated_gte=obligated_gte,
            obligated_lte=obligated_lte,
            ordering=ordering,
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
    ) -> PaginatedResponse[dict[str, Any]]:
        """List an award's transactions, latest first (`/api/assistance/grants/{key}/transactions/`).

        Page-number pagination, max ``limit`` 500. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceTransaction`, a dict with attribute access: amounts are `Decimal`, `transaction_date` a `date`, and `last_modified_date` and `initial_report_date` `datetime`s.
        """
        return self._list_assistance_award_rows(
            "grants", key, "transactions", page=page, limit=limit
        )

    iterate_assistance_grant_transactions = _iterator(list_assistance_grant_transactions, "page")

    def list_assistance_grant_listings(
        self, key: str, page: int = 1, limit: int = 10
    ) -> PaginatedResponse[dict[str, Any]]:
        """List an award's money by assistance listing (CFDA), primary listing first (`/api/assistance/grants/{key}/listings/`).

        Page-number pagination, max ``limit`` 100. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceAwardListing`, a dict with attribute access: amounts are `Decimal` and `first_action_date` and `last_action_date` `date`s.
        """
        return self._list_assistance_award_rows("grants", key, "listings", page=page, limit=limit)

    iterate_assistance_grant_listings = _iterator(list_assistance_grant_listings, "page")

    def list_assistance_loans(
        self,
        cursor: str | None = None,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        key: str | None = None,
        fain: str | None = None,
        uri: str | None = None,
        uei: str | None = None,
        recipient: str | None = None,
        search: str | None = None,
        awarding_agency: str | None = None,
        funding_agency: str | None = None,
        cfda_number: str | None = None,
        assistance_type: str | None = None,
        record_type: str | None = None,
        business_funds_indicator: str | None = None,
        disaster_emergency_fund_code: str | None = None,
        funding_opportunity_number: str | None = None,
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
        pop_state: str | None = None,
        pop_country: str | None = None,
        pop_zip: str | None = None,
        obligated_gte: float | str | None = None,
        obligated_lte: float | str | None = None,
        ordering: str | None = None,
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
            key=key,
            fain=fain,
            uri=uri,
            uei=uei,
            recipient=recipient,
            search=search,
            awarding_agency=awarding_agency,
            funding_agency=funding_agency,
            cfda_number=cfda_number,
            assistance_type=assistance_type,
            record_type=record_type,
            business_funds_indicator=business_funds_indicator,
            disaster_emergency_fund_code=disaster_emergency_fund_code,
            funding_opportunity_number=funding_opportunity_number,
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
            pop_state=pop_state,
            pop_country=pop_country,
            pop_zip=pop_zip,
            obligated_gte=obligated_gte,
            obligated_lte=obligated_lte,
            ordering=ordering,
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
    ) -> PaginatedResponse[dict[str, Any]]:
        """List an award's transactions, latest first (`/api/assistance/loans/{key}/transactions/`).

        Page-number pagination, max ``limit`` 500. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceTransaction`, a dict with attribute access: amounts are `Decimal`, `transaction_date` a `date`, and `last_modified_date` and `initial_report_date` `datetime`s.
        """
        return self._list_assistance_award_rows(
            "loans", key, "transactions", page=page, limit=limit
        )

    iterate_assistance_loan_transactions = _iterator(list_assistance_loan_transactions, "page")

    def list_assistance_loan_listings(
        self, key: str, page: int = 1, limit: int = 10
    ) -> PaginatedResponse[dict[str, Any]]:
        """List an award's money by assistance listing (CFDA), primary listing first (`/api/assistance/loans/{key}/listings/`).

        Page-number pagination, max ``limit`` 100. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceAwardListing`, a dict with attribute access: amounts are `Decimal` and `first_action_date` and `last_action_date` `date`s.
        """
        return self._list_assistance_award_rows("loans", key, "listings", page=page, limit=limit)

    iterate_assistance_loan_listings = _iterator(list_assistance_loan_listings, "page")

    def list_assistance_direct_payments(
        self,
        cursor: str | None = None,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        key: str | None = None,
        fain: str | None = None,
        uri: str | None = None,
        uei: str | None = None,
        recipient: str | None = None,
        search: str | None = None,
        awarding_agency: str | None = None,
        funding_agency: str | None = None,
        cfda_number: str | None = None,
        assistance_type: str | None = None,
        record_type: str | None = None,
        business_funds_indicator: str | None = None,
        disaster_emergency_fund_code: str | None = None,
        funding_opportunity_number: str | None = None,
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
        pop_state: str | None = None,
        pop_country: str | None = None,
        pop_zip: str | None = None,
        obligated_gte: float | str | None = None,
        obligated_lte: float | str | None = None,
        ordering: str | None = None,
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
            key=key,
            fain=fain,
            uri=uri,
            uei=uei,
            recipient=recipient,
            search=search,
            awarding_agency=awarding_agency,
            funding_agency=funding_agency,
            cfda_number=cfda_number,
            assistance_type=assistance_type,
            record_type=record_type,
            business_funds_indicator=business_funds_indicator,
            disaster_emergency_fund_code=disaster_emergency_fund_code,
            funding_opportunity_number=funding_opportunity_number,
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
            pop_state=pop_state,
            pop_country=pop_country,
            pop_zip=pop_zip,
            obligated_gte=obligated_gte,
            obligated_lte=obligated_lte,
            ordering=ordering,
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
    ) -> PaginatedResponse[dict[str, Any]]:
        """List an award's transactions, latest first (`/api/assistance/direct_payments/{key}/transactions/`).

        Page-number pagination, max ``limit`` 500. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceTransaction`, a dict with attribute access: amounts are `Decimal`, `transaction_date` a `date`, and `last_modified_date` and `initial_report_date` `datetime`s.
        """
        return self._list_assistance_award_rows(
            "direct_payments", key, "transactions", page=page, limit=limit
        )

    iterate_assistance_direct_payment_transactions = _iterator(
        list_assistance_direct_payment_transactions, "page"
    )

    def list_assistance_direct_payment_listings(
        self, key: str, page: int = 1, limit: int = 10
    ) -> PaginatedResponse[dict[str, Any]]:
        """List an award's money by assistance listing (CFDA), primary listing first (`/api/assistance/direct_payments/{key}/listings/`).

        Page-number pagination, max ``limit`` 100. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceAwardListing`, a dict with attribute access: amounts are `Decimal` and `first_action_date` and `last_action_date` `date`s.
        """
        return self._list_assistance_award_rows(
            "direct_payments", key, "listings", page=page, limit=limit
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
        key: str | None = None,
        fain: str | None = None,
        uri: str | None = None,
        uei: str | None = None,
        recipient: str | None = None,
        search: str | None = None,
        awarding_agency: str | None = None,
        funding_agency: str | None = None,
        cfda_number: str | None = None,
        assistance_type: str | None = None,
        record_type: str | None = None,
        business_funds_indicator: str | None = None,
        disaster_emergency_fund_code: str | None = None,
        funding_opportunity_number: str | None = None,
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
        pop_state: str | None = None,
        pop_country: str | None = None,
        pop_zip: str | None = None,
        obligated_gte: float | str | None = None,
        obligated_lte: float | str | None = None,
        ordering: str | None = None,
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
            key=key,
            fain=fain,
            uri=uri,
            uei=uei,
            recipient=recipient,
            search=search,
            awarding_agency=awarding_agency,
            funding_agency=funding_agency,
            cfda_number=cfda_number,
            assistance_type=assistance_type,
            record_type=record_type,
            business_funds_indicator=business_funds_indicator,
            disaster_emergency_fund_code=disaster_emergency_fund_code,
            funding_opportunity_number=funding_opportunity_number,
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
            pop_state=pop_state,
            pop_country=pop_country,
            pop_zip=pop_zip,
            obligated_gte=obligated_gte,
            obligated_lte=obligated_lte,
            ordering=ordering,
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
    ) -> PaginatedResponse[dict[str, Any]]:
        """List an award's transactions, latest first (`/api/assistance/other/{key}/transactions/`).

        Page-number pagination, max ``limit`` 500. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceTransaction`, a dict with attribute access: amounts are `Decimal`, `transaction_date` a `date`, and `last_modified_date` and `initial_report_date` `datetime`s.
        """
        return self._list_assistance_award_rows(
            "other", key, "transactions", page=page, limit=limit
        )

    iterate_assistance_other_transactions = _iterator(list_assistance_other_transactions, "page")

    def list_assistance_other_listings(
        self, key: str, page: int = 1, limit: int = 10
    ) -> PaginatedResponse[dict[str, Any]]:
        """List an award's money by assistance listing (CFDA), primary listing first (`/api/assistance/other/{key}/listings/`).

        Page-number pagination, max ``limit`` 100. Accepts a retired key; a key that names no award returns an empty page.
        Each row is an `AssistanceAwardListing`, a dict with attribute access: amounts are `Decimal` and `first_action_date` and `last_action_date` `date`s.
        """
        return self._list_assistance_award_rows("other", key, "listings", page=page, limit=limit)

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
        ordering: str | None = None,
        piid: str | None = None,
        schedule: str | None = None,
        search: str | None = None,
        sin: str | None = None,
        uei: str | None = None,
    ) -> PaginatedResponse:
        """List GSA eLibrary contracts (`/api/gsa_elibrary_contracts/`)."""
        params: dict[str, Any] = {"page": page, "limit": limit}
        if shape is None:
            shape = ShapeConfig.GSA_ELIBRARY_CONTRACTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        for k, val in (
            ("contract_number", contract_number),
            ("key", key),
            ("ordering", ordering),
            ("piid", piid),
            ("schedule", schedule),
            ("search", search),
            ("sin", sin),
            ("uei", uei),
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
        if shape is None:
            shape = ShapeConfig.GSA_ELIBRARY_CONTRACTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/gsa_elibrary_contracts/{uuid}/", params)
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
        search: str | None = None,
        agency_code: int | None = None,
        agency_name: str | None = None,
        type_of_investment: str | None = None,
        updated_time_after: str | date | datetime | None = None,
        updated_time_before: str | date | datetime | None = None,
        cio_rating: int | None = None,
        cio_rating_max: int | None = None,
        performance_risk: bool | None = None,
        previous_uii: str | None = None,
        agency: str | None = None,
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
        if shape is None:
            shape = ShapeConfig.ITDASHBOARD_INVESTMENTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        for k, val in (
            ("search", search),
            ("agency", agency),
            ("agency_code", agency_code),
            ("agency_name", agency_name),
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
        if shape is None:
            shape = ShapeConfig.ITDASHBOARD_INVESTMENTS_COMPREHENSIVE
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/itdashboard/{uii}/", params)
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
        vehicle_type: str | None = None,
        type_of_idc: str | None = None,
        contract_type: str | None = None,
        set_aside: str | None = None,
        who_can_use: str | None = None,
        naics_code: int | None = None,
        psc_code: str | None = None,
        program_acronym: str | None = None,
        agency: str | None = None,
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
        ordering: str | None = None,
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

        if shape is None:
            shape = ShapeConfig.VEHICLES_MINIMAL
        else:
            self._warn_deprecated_vehicle_shape(shape)
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for k, val in (
            ("search", search),
            ("vehicle_type", vehicle_type),
            ("type_of_idc", type_of_idc),
            ("contract_type", contract_type),
            ("set_aside", set_aside),
            ("who_can_use", who_can_use),
            ("naics_code", naics_code),
            ("psc_code", psc_code),
            ("program_acronym", program_acronym),
            ("agency", agency),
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
            ("ordering", ordering),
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

        if shape is None:
            shape = ShapeConfig.VEHICLES_COMPREHENSIVE
        else:
            self._warn_deprecated_vehicle_shape(shape)
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        # On vehicle detail, `search` filters expanded awardees when shaping includes `awardees(...)`.
        if search:
            params["search"] = search

        data = self._get(f"/api/vehicles/{uuid}/", params)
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

        if shape is None:
            shape = ShapeConfig.VEHICLE_AWARDEES_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        if search:
            params["search"] = search

        data = self._get(f"/api/vehicles/{uuid}/awardees/", params)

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
        ordering: str | None = None,
    ) -> PaginatedResponse:
        """List task orders under a Vehicle's IDVs (``/api/vehicles/{uuid}/orders/``).

        Args:
            ordering: Server-side sort. Allowed: ``award_date`` (default),
                ``obligated``, ``total_contract_value``. Prefix with ``-`` for
                descending.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        if shape is None:
            shape = ShapeConfig.VEHICLE_ORDERS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        if ordering:
            params["ordering"] = ordering

        data = self._get(f"/api/vehicles/{uuid}/orders/", params)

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
        """List business types.

        When ``shape`` is omitted the API applies its own default
        (``name,code``) and results are returned as :class:`BusinessType`
        instances. When ``shape`` is provided, raw dicts are returned so the
        caller can rely on the exact shape requested.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get("/api/business_types/", params)
        results: list[Any] = (
            list(data["results"]) if shape else [BusinessType(**btype) for btype in data["results"]]
        )
        return PaginatedResponse(
            count=data["count"],
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=results,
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
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get("/api/naics/", params)
        return PaginatedResponse(
            count=data.get("count", 0),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=data.get("results", []),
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
        search: str | None = None,
        cage_code: str | None = None,
        naics: str | None = None,
        name: str | None = None,
        psc: str | None = None,
        purpose_of_registration_code: str | None = None,
        socioeconomic: str | None = None,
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
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.ENTITIES_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("search", search),
            ("cage_code", cage_code),
            ("naics", naics),
            ("name", name),
            ("psc", psc),
            ("purpose_of_registration_code", purpose_of_registration_code),
            ("socioeconomic", socioeconomic),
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
            shape: Response shape string (defaults to comprehensive shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params = {}
        if shape is None:
            shape = ShapeConfig.ENTITIES_COMPREHENSIVE
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/entities/{key}/", params)
        return self._parse_response_with_shape(data, shape, Entity, flat, flat_lists, joiner=joiner)

    def get_entity_budget_flows(
        self,
        uei: str,
        page: int = 1,
        limit: int = 25,
        fiscal_year: int | None = None,
    ) -> PaginatedResponse[dict[str, Any]]:
        """Get budget flows for an entity (`/api/entities/{uei}/budget-flows/`).

        Standard page/limit pagination (default 25, max 100). Each result row
        is a hand-built dict from the backend (no shape system).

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
        data = self._get(f"/api/entities/{uei}/budget-flows/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=list(data.get("results") or []),
            meta=data.get("meta"),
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
        agency: str | None = None,
        award_date_after: str | None = None,
        award_date_before: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        modified_after: str | None = None,
        modified_before: str | None = None,
        naics_code: str | None = None,
        naics_starts_with: str | None = None,
        ordering: str | None = None,
        search: str | None = None,
        source_system: str | None = None,
        status: str | None = None,
        *,
        joiner: str = ".",
        id: str | None = None,
    ) -> PaginatedResponse:
        """
        List contract forecasts

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.FORECASTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("agency", agency),
            ("award_date_after", award_date_after),
            ("award_date_before", award_date_before),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("modified_after", modified_after),
            ("modified_before", modified_before),
            ("naics_code", naics_code),
            ("naics_starts_with", naics_starts_with),
            ("ordering", ordering),
            ("search", search),
            ("source_system", source_system),
            ("status", status),
            ("id", id),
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
        if shape is None:
            shape = ShapeConfig.FORECASTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/forecasts/{id}/", params)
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
        agency: str | None = None,
        first_notice_date_after: str | None = None,
        first_notice_date_before: str | None = None,
        last_notice_date_after: str | None = None,
        last_notice_date_before: str | None = None,
        naics: str | None = None,
        notice_type: str | None = None,
        ordering: str | None = None,
        place_of_performance: str | None = None,
        psc: str | None = None,
        response_deadline_after: str | None = None,
        response_deadline_before: str | None = None,
        search: str | None = None,
        set_aside: str | None = None,
        solicitation_number: str | None = None,
        *,
        awarded: bool | None = None,
        awardee_uei: str | None = None,
        exact: bool = False,
        domain: str | None = None,
        joiner: str = ".",
        opportunity_id: str | None = None,
    ) -> PaginatedResponse:
        """
        List contract opportunities/solicitations

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to minimal shape)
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
            domain: Which listing to search; the API defaults to ``"sam"`` and returns 400 for a value it doesn't accept

        Returns:
            A `PaginatedResponse` whose `results` hold one entry per row: a shaped opportunity for a row from the default SAM.gov listing, an `EbuyOpportunity` for a row from the eBuy listing (`domain` includes `"ebuy"`), and, when a combined listing returns SAM.gov rows, the plain dict the API sent, because the API doesn't apply `shape` to those. `upstream_warnings` lists the parts of a combined listing the API couldn't include in this page, such as `"ebuy: unavailable"`.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        if shape is None:
            shape = ShapeConfig.OPPORTUNITIES_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("active", active),
            ("agency", agency),
            ("awarded", awarded),
            ("awardee_uei", awardee_uei),
            ("domain", domain),
            ("first_notice_date_after", first_notice_date_after),
            ("first_notice_date_before", first_notice_date_before),
            ("last_notice_date_after", last_notice_date_after),
            ("last_notice_date_before", last_notice_date_before),
            ("naics", naics),
            ("notice_type", notice_type),
            ("opportunity_id", opportunity_id),
            ("ordering", ordering),
            ("place_of_performance", place_of_performance),
            ("psc", psc),
            ("response_deadline_after", response_deadline_after),
            ("response_deadline_before", response_deadline_before),
            ("search", search),
            ("set_aside", set_aside),
            ("solicitation_number", solicitation_number),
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
        if shape is None:
            shape = ShapeConfig.OPPORTUNITIES_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/opportunities/{opportunity_id}/", params)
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
        agency: str | None = None,
        naics: str | None = None,
        notice_type: str | None = None,
        posted_date_after: str | None = None,
        posted_date_before: str | None = None,
        psc: str | None = None,
        response_deadline_after: str | None = None,
        response_deadline_before: str | None = None,
        search: str | None = None,
        set_aside: str | None = None,
        solicitation_number: str | None = None,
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
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.NOTICES_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("active", active),
            ("agency", agency),
            ("naics", naics),
            ("notice_type", notice_type),
            ("posted_date_after", posted_date_after),
            ("posted_date_before", posted_date_before),
            ("psc", psc),
            ("response_deadline_after", response_deadline_after),
            ("response_deadline_before", response_deadline_before),
            ("search", search),
            ("set_aside", set_aside),
            ("solicitation_number", solicitation_number),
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
        if shape is None:
            shape = ShapeConfig.NOTICES_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/notices/{notice_id}/", params)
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
        source_system: str | None = None,
        outcome: str | None = None,
        case_type: str | None = None,
        agency: str | None = None,
        case_number: str | None = None,
        solicitation_number: str | None = None,
        protester: str | None = None,
        filed_date_after: str | None = None,
        filed_date_before: str | None = None,
        decision_date_after: str | None = None,
        decision_date_before: str | None = None,
        naics_code: str | None = None,
        search: str | None = None,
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
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.PROTESTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("source_system", source_system),
            ("outcome", outcome),
            ("case_type", case_type),
            ("agency", agency),
            ("case_number", case_number),
            ("solicitation_number", solicitation_number),
            ("protester", protester),
            ("filed_date_after", filed_date_after),
            ("filed_date_before", filed_date_before),
            ("decision_date_after", decision_date_after),
            ("decision_date_before", decision_date_before),
            ("naics_code", naics_code),
            ("search", search),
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
            shape: Response shape string (defaults to minimal shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.PROTESTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/protests/{case_id}/", params)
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
        board: str | None = None,
        docket: str | None = None,
        appellant: str | None = None,
        judge: str | None = None,
        decision_type: str | None = None,
        decision_date_after: str | None = None,
        decision_date_before: str | None = None,
        listed: bool | None = None,
        document_id: str | None = None,
        search: str | None = None,
        ordering: str | None = None,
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
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.CONTRACT_APPEALS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("board", board),
            ("docket", docket),
            ("appellant", appellant),
            ("judge", judge),
            ("decision_type", decision_type),
            ("decision_date_after", decision_date_after),
            ("decision_date_before", decision_date_before),
            ("listed", listed),
            ("document_id", document_id),
            ("search", search),
            ("ordering", ordering),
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
            shape: Response shape string (defaults to the comprehensive shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.CONTRACT_APPEALS_COMPREHENSIVE
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/contract_appeals/{appeal_id}/", params)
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
        document_number: str | None = None,
        type: str | None = None,
        agency: str | None = None,
        fr_agency: str | None = None,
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
        rin: str | None = None,
        executive_order_number: str | None = None,
        ordering: str | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List Federal Register documents.

        Rules, proposed rules, notices and presidential documents published in the Federal Register since 1994.

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.FEDERAL_REGISTER_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("search", search),
            ("document_number", document_number),
            ("type", type),
            ("agency", agency),
            ("fr_agency", fr_agency),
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
            ("rin", rin),
            ("executive_order_number", executive_order_number),
            ("ordering", ordering),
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
            shape: Response shape string (defaults to the comprehensive shape). Name ``full_text`` here to get the document's plain text, which can run to several MB
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.FEDERAL_REGISTER_COMPREHENSIVE
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/federal_register/{document_uuid}/", params)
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
        agency: str | None = None,
        component: str | None = None,
        published_date_after: str | None = None,
        published_date_before: str | None = None,
        award_date_after: str | None = None,
        award_date_before: str | None = None,
        amount_min: int | float | str | None = None,
        amount_max: int | float | str | None = None,
        piid: str | None = None,
        awardee: str | None = None,
        uei: str | None = None,
        action_type: str | None = None,
        announcement_type: str | None = None,
        civilian: bool | None = None,
        small_business: bool | None = None,
        is_modification: bool | None = None,
        is_multiple_award: bool | None = None,
        include_withdrawn: bool | None = None,
        ordering: str | None = None,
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
            shape: Response shape string (defaults to minimal shape, which leaves out ``text``)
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

        if shape is None:
            shape = ShapeConfig.AWARD_ANNOUNCEMENTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("search", search),
            ("source", source),
            ("agency", agency),
            ("component", component),
            ("published_date_after", published_date_after),
            ("published_date_before", published_date_before),
            ("award_date_after", award_date_after),
            ("award_date_before", award_date_before),
            ("amount_min", amount_min),
            ("amount_max", amount_max),
            ("piid", piid),
            ("awardee", awardee),
            ("uei", uei),
            ("action_type", action_type),
            ("announcement_type", announcement_type),
            ("civilian", civilian),
            ("small_business", small_business),
            ("is_modification", is_modification),
            ("is_multiple_award", is_multiple_award),
            ("include_withdrawn", include_withdrawn),
            ("ordering", ordering),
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
            shape: Response shape string (defaults to the comprehensive shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.AWARD_ANNOUNCEMENTS_COMPREHENSIVE
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/news/award_announcements/{announcement_uuid}/", params)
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
        search: str | None = None,
        rfq_id: str | None = None,
        reference_number: str | None = None,
        request_type: str | None = None,
        status: str | None = None,
        sin: str | None = None,
        schedule: str | None = None,
        buyer_agency: str | None = None,
        agency: str | None = None,
        contract_number: str | None = None,
        issue_date_after: str | None = None,
        issue_date_before: str | None = None,
        close_date_after: str | None = None,
        close_date_before: str | None = None,
        ordering: str | None = None,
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
            shape: Response shape string (defaults to minimal shape)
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
            contract_number: Narrow to requests posted under one of your own linked contracts. A contract not linked to your account returns an empty page, not an error
            issue_date_after: Issued on or after (YYYY-MM-DD)
            issue_date_before: Issued on or before (YYYY-MM-DD)
            close_date_after: Closes on or after (YYYY-MM-DD)
            close_date_before: Closes on or before (YYYY-MM-DD)
            ordering: Sort field — ``issue_date`` (the default, as ``-issue_date``), ``close_date``, ``last_seen`` or ``modified``. Prefix ``-`` for descending
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        if shape is None:
            shape = ShapeConfig.EBUY_REQUESTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("search", search),
            ("rfq_id", rfq_id),
            ("reference_number", reference_number),
            ("request_type", request_type),
            ("status", status),
            ("sin", sin),
            ("schedule", schedule),
            ("buyer_agency", buyer_agency),
            ("agency", agency),
            ("contract_number", contract_number),
            ("issue_date_after", issue_date_after),
            ("issue_date_before", issue_date_before),
            ("close_date_after", close_date_after),
            ("close_date_before", close_date_before),
            ("ordering", ordering),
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
            shape: Response shape string (defaults to the comprehensive shape: every field plus the ``organization`` and ``attachments`` expands)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.EBUY_REQUESTS_COMPREHENSIVE
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/ebuy/requests/{quote(rfq_id, safe='')}/", params)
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
        endpoint = (
            f"/api/ebuy/requests/{quote(rfq_id, safe='')}/attachments/{int(doc_seq_num)}/download/"
        )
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
        nsn: str | None = None,
        part_number: str | None = None,
        solicitation: str | None = None,
        purchase_request: str | None = None,
        organization: str | None = None,
        status_code: str | None = None,
        set_aside: str | None = None,
        open: bool | None = None,
        quantity_min: int | None = None,
        quantity_max: int | None = None,
        issue_date_after: str | None = None,
        issue_date_before: str | None = None,
        return_by_date_after: str | None = None,
        return_by_date_before: str | None = None,
        search: str | None = None,
        ordering: str | None = None,
        fsc: str | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List DLA DIBBS request-for-quote solicitations.

        API reference: https://tango.makegov.com/docs/api-reference/dibbs.md

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to minimal shape)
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
        """
        params: dict[str, Any] = {"page": page, "limit": limit}

        if shape is None:
            shape = ShapeConfig.DIBBS_RFQS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("nsn", nsn),
            ("part_number", part_number),
            ("fsc", fsc),
            ("solicitation", solicitation),
            ("purchase_request", purchase_request),
            ("organization", organization),
            ("status_code", status_code),
            ("set_aside", set_aside),
            ("open", open),
            ("quantity_min", quantity_min),
            ("quantity_max", quantity_max),
            ("issue_date_after", issue_date_after),
            ("issue_date_before", issue_date_before),
            ("return_by_date_after", return_by_date_after),
            ("return_by_date_before", return_by_date_before),
            ("search", search),
            ("ordering", ordering),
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

        Args:
            uuid: RFQ UUID
            shape: Response shape string (defaults to minimal shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.DIBBS_RFQS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/dibbs/rfqs/{uuid}/", params)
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
        nsn: str | None = None,
        part_number: str | None = None,
        solicitation: str | None = None,
        organization: str | None = None,
        buyer_code: str | None = None,
        open: bool | None = None,
        issued_date_after: str | None = None,
        issued_date_before: str | None = None,
        closes_date_after: str | None = None,
        closes_date_before: str | None = None,
        search: str | None = None,
        ordering: str | None = None,
        fsc: str | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List DLA DIBBS request-for-proposal solicitations.

        API reference: https://tango.makegov.com/docs/api-reference/dibbs.md

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.DIBBS_RFPS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("nsn", nsn),
            ("part_number", part_number),
            ("fsc", fsc),
            ("solicitation", solicitation),
            ("organization", organization),
            ("buyer_code", buyer_code),
            ("open", open),
            ("issued_date_after", issued_date_after),
            ("issued_date_before", issued_date_before),
            ("closes_date_after", closes_date_after),
            ("closes_date_before", closes_date_before),
            ("search", search),
            ("ordering", ordering),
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
            shape: Response shape string (defaults to minimal shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.DIBBS_RFPS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/dibbs/rfps/{uuid}/", params)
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
        award_number: str | None = None,
        delivery_order_number: str | None = None,
        solicitation: str | None = None,
        purchase_request: str | None = None,
        nsn: str | None = None,
        part_number: str | None = None,
        awardee_cage: str | None = None,
        entity: str | None = None,
        organization: str | None = None,
        total_contract_price_min: float | None = None,
        total_contract_price_max: float | None = None,
        award_date_after: str | None = None,
        award_date_before: str | None = None,
        posted_date_after: str | None = None,
        posted_date_before: str | None = None,
        search: str | None = None,
        ordering: str | None = None,
        fsc: str | None = None,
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
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.DIBBS_AWARDS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("award_number", award_number),
            ("delivery_order_number", delivery_order_number),
            ("solicitation", solicitation),
            ("purchase_request", purchase_request),
            ("nsn", nsn),
            ("part_number", part_number),
            ("fsc", fsc),
            ("awardee_cage", awardee_cage),
            ("entity", entity),
            ("organization", organization),
            ("total_contract_price_min", total_contract_price_min),
            ("total_contract_price_max", total_contract_price_max),
            ("award_date_after", award_date_after),
            ("award_date_before", award_date_before),
            ("posted_date_after", posted_date_after),
            ("posted_date_before", posted_date_before),
            ("search", search),
            ("ordering", ordering),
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
            shape: Response shape string (defaults to minimal shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.DIBBS_AWARDS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/dibbs/awards/{uuid}/", params)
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
        uei: str | None = None,
        entity_uei: str | None = None,
        cage_code: str | None = None,
        npi: str | None = None,
        classification_type: str | None = None,
        exclusion_type: str | None = None,
        exclusion_program: str | None = None,
        excluding_agency_code: str | None = None,
        excluding_agency_name: str | None = None,
        active: bool | None = None,
        delisted: bool | None = None,
        activate_date_after: str | None = None,
        activate_date_before: str | None = None,
        termination_date_after: str | None = None,
        termination_date_before: str | None = None,
        update_date_after: str | None = None,
        update_date_before: str | None = None,
        search: str | None = None,
        ordering: str | None = None,
        agency: str | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List SAM.gov exclusion (debarment) records.

        API reference: https://tango.makegov.com/docs/api-reference/exclusions.md

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.EXCLUSIONS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("uei", uei),
            ("entity_uei", entity_uei),
            ("cage_code", cage_code),
            ("npi", npi),
            ("classification_type", classification_type),
            ("exclusion_type", exclusion_type),
            ("exclusion_program", exclusion_program),
            ("agency", agency),
            ("excluding_agency_code", excluding_agency_code),
            ("excluding_agency_name", excluding_agency_name),
            ("active", active),
            ("delisted", delisted),
            ("activate_date_after", activate_date_after),
            ("activate_date_before", activate_date_before),
            ("termination_date_after", termination_date_after),
            ("termination_date_before", termination_date_before),
            ("update_date_after", update_date_after),
            ("update_date_before", update_date_before),
            ("search", search),
            ("ordering", ordering),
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
            shape: Response shape string (defaults to minimal shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.EXCLUSIONS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/exclusions/{exclusion_key}/", params)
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
        agency: str | None = None,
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
        ordering: str | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List SBIR/STTR topics.

        API reference: https://tango.makegov.com/docs/api-reference/sbir.md

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.SBIR_TOPICS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("topic_number", topic_number),
            ("solicitation_number", solicitation_number),
            ("cycle_name", cycle_name),
            ("agency", agency),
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
            ("ordering", ordering),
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
            shape: Response shape string (defaults to minimal shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.SBIR_TOPICS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/sbir/topics/{topic_id}/", params)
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
        ordering: str | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List DoD DSIP SBIR/STTR solicitations.

        API reference: https://tango.makegov.com/docs/api-reference/sbir.md

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.SBIR_SOLICITATIONS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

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
            ("ordering", ordering),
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
            shape: Response shape string (defaults to minimal shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.SBIR_SOLICITATIONS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/sbir/solicitations/{solicitation_id}/", params)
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
        state: str | None = None,
        jurisdiction: str | None = None,
        status: str | None = None,
        active: bool | None = None,
        agency: str | None = None,
        solicitation_number: str | None = None,
        solicitation_type: str | None = None,
        has_documents: bool | None = None,
        revision_kind: str | None = None,
        naics: str | None = None,
        nigp: str | None = None,
        unspsc: str | None = None,
        category: str | None = None,
        category_code: str | None = None,
        posted_after: str | None = None,
        posted_before: str | None = None,
        response_deadline_after: str | None = None,
        response_deadline_before: str | None = None,
        first_seen_after: str | None = None,
        first_seen_before: str | None = None,
        change_seen_after: str | None = None,
        modified_after: str | None = None,
        modified_before: str | None = None,
        platform: str | None = None,
        native_id: str | None = None,
        external_id: str | None = None,
        search: str | None = None,
        ordering: str | None = None,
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
            shape: Response shape string (defaults to minimal shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
            verbose: If True, sends `verbose=true`, which widens the API's own default shape with `description` and `contact(*)`. It changes nothing unless `shape=""` hands the shape to the API
            state: Two-letter state or territory code. Multi-value: ``TX|OK``
            jurisdiction: Level of government — ``state``, ``local``,
                ``education``, or ``unknown`` for aggregator rows that cannot
                tell state from local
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
            solicitation_type: ``rfp``, ``ifb``, ``rfq``, ``rfi``, ``itb``,
                ``sole_source``, ``grant`` or ``other``. ``null`` (the portal
                states no type) is a distinct answer from ``other``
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

        if shape is None:
            shape = ShapeConfig.SLED_OPPORTUNITIES_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("state", state),
            ("jurisdiction", jurisdiction),
            ("status", status),
            ("active", active),
            ("agency", agency),
            ("solicitation_number", solicitation_number),
            ("solicitation_type", solicitation_type),
            ("has_documents", has_documents),
            ("revision_kind", revision_kind),
            ("naics", naics),
            ("nigp", nigp),
            ("unspsc", unspsc),
            ("category", category),
            ("category_code", category_code),
            ("posted_after", posted_after),
            ("posted_before", posted_before),
            ("response_deadline_after", response_deadline_after),
            ("response_deadline_before", response_deadline_before),
            ("first_seen_after", first_seen_after),
            ("first_seen_before", first_seen_before),
            ("change_seen_after", change_seen_after),
            ("modified_after", modified_after),
            ("modified_before", modified_before),
            ("platform", platform),
            ("native_id", native_id),
            ("external_id", external_id),
            ("search", search),
            ("ordering", ordering),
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
            shape: Response shape string (defaults to the comprehensive shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.SLED_OPPORTUNITIES_COMPREHENSIVE
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/sled/opportunities/{opportunity_id}/", params)
        return self._parse_response_with_shape(
            data, shape, SledOpportunity, flat, flat_lists, joiner=joiner
        )

    def list_sled_opportunity_revisions(
        self,
        opportunity_id: str,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        kind: str | None = None,
        source_declared: bool | None = None,
        observed_after: str | None = None,
        observed_before: str | None = None,
    ) -> PaginatedResponse:
        """
        List one SLED solicitation's observed revision history.

        API reference: https://tango.makegov.com/docs/api-reference/sled.md

        ``observed_at`` is the scrape that saw the change, not the date the agency
        made it: no state portal emits amendment notices, so resolution is that
        state's crawl cadence and history starts when Tango began reading the
        jurisdiction rather than when the solicitation was posted.

        Unlike the ``revisions(*)`` expand on the solicitation, this route serves
        ``enrichment`` rows — Tango's own detail fetch filling in coverage rather
        than an agency amendment. Pass ``kind="enrichment"`` to see only those.

        Each row carries every field the API sends: `observed_at`, `sequence`, `kind`, `changed_fields`, `changes`, and `source_declared`. `changes`, the per-field before and after, is `None` when the caller's plan doesn't include it.

        Args:
            opportunity_id: Solicitation UUID
            page: Page number
            limit: Results per page (max 100)
            shape: Deprecated and ignored: the route is not shaped
            flat: Deprecated and ignored: the route is not shaped
            flat_lists: Deprecated and ignored: the route is not shaped
            kind: Revision kind, plus ``enrichment``. Multi-value: use ``|``
            source_declared: Whether the portal's own amendment marker moved at
                this emission. True on about 5% of revisions; everything else is
                Tango inferring the change from the diff
            observed_after: Observed on or after (YYYY-MM-DD)
            observed_before: Observed on or before (YYYY-MM-DD)
        """
        for name, value in (("shape", shape), ("flat", flat), ("flat_lists", flat_lists)):
            if value:
                warnings.warn(
                    f"`{name}` on list_sled_opportunity_revisions() is deprecated and ignored: the revisions endpoint is not shaped.",
                    DeprecationWarning,
                    stacklevel=2,
                )
        params: dict[str, Any] = {"page": page, "limit": limit}

        for key, val in (
            ("kind", kind),
            ("source_declared", source_declared),
            ("observed_after", observed_after),
            ("observed_before", observed_before),
        ):
            if val is not None:
                params[key] = val

        data = self._get(f"/api/sled/opportunities/{opportunity_id}/revisions/", params)

        results = [
            self._parse_response_with_shape(item, _SLED_REVISION_FIELDS, SledOpportunityRevision)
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

    iterate_sled_opportunity_revisions = _iterator(list_sled_opportunity_revisions, "page")

    def get_sled_coverage(self) -> dict[str, Any]:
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
        return self._get("/api/sled/opportunities/coverage/", {})

    def list_sled_forecasts(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        state: str | None = None,
        agency: str | None = None,
        procurement_category: str | None = None,
        procurement_method: str | None = None,
        contract_number: str | None = None,
        incumbent_name: str | None = None,
        advertisement_after: str | None = None,
        advertisement_before: str | None = None,
        first_seen_after: str | None = None,
        first_seen_before: str | None = None,
        modified_after: str | None = None,
        modified_before: str | None = None,
        search: str | None = None,
        ordering: str | None = None,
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
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.SLED_FORECASTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("state", state),
            ("agency", agency),
            ("procurement_category", procurement_category),
            ("procurement_method", procurement_method),
            ("contract_number", contract_number),
            ("incumbent_name", incumbent_name),
            ("advertisement_after", advertisement_after),
            ("advertisement_before", advertisement_before),
            ("first_seen_after", first_seen_after),
            ("first_seen_before", first_seen_before),
            ("modified_after", modified_after),
            ("modified_before", modified_before),
            ("search", search),
            ("ordering", ordering),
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
            shape: Response shape string (defaults to the comprehensive shape)
            flat: If True, flatten nested objects in shaped response
            flat_lists: If True, flatten arrays using indexed keys
            joiner: Separator for flattened keys when `flat` is True
        """
        params: dict[str, Any] = {}
        if shape is None:
            shape = ShapeConfig.SLED_FORECASTS_COMPREHENSIVE
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        data = self._get(f"/api/sled/forecasts/{forecast_id}/", params)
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
        account_category_in: str | list[str] | None = None,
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
        ordering: str | None = None,
        agency: str | None = None,
        *,
        joiner: str = ".",
        agency_code_in: str | list[str] | None = None,
        bea_category_in: str | list[str] | None = None,
        bureau_name_icontains: str | None = None,
        bureau_name_in: str | list[str] | None = None,
        federal_account_symbol_in: str | list[str] | None = None,
        fiscal_year_in: str | list[int] | None = None,
        subfunction_code_in: str | list[str] | None = None,
    ) -> PaginatedResponse:
        """List budget accounts (`/api/budget/accounts/`).

        One row per ``(federal_account_symbol, fiscal_year)`` covering the full
        budget lifecycle, pre-computed ratios + trends, the
        contract/assistance/unlinked breakdown, and request-vs-actual spend.

        Args:
            page: Page number.
            limit: Results per page (max 100).
            shape: Response shape string (defaults to minimal shape).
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
            account_category_in: Account categories to match any of, as a list or a comma-separated string, e.g. ``"budgetary,credit_financing"``.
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
        if shape is None:
            shape = ShapeConfig.BUDGET_ACCOUNTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        scalar_filters: tuple[tuple[str, Any], ...] = (
            ("federal_account_symbol", federal_account_symbol),
            ("fiscal_year", fiscal_year),
            ("fiscal_year__gte", fiscal_year_gte),
            ("fiscal_year__lte", fiscal_year_lte),
            ("agency", agency),
            ("agency_code", agency_code),
            ("bureau_name", bureau_name),
            ("account_title__icontains", account_title),
            ("bea_category", bea_category),
            ("on_off_budget", on_off_budget),
            ("subfunction_code", subfunction_code),
            ("account_category", account_category),
            ("account_category__in", account_category_in),
            ("agency_code__in", agency_code_in),
            ("bea_category__in", bea_category_in),
            ("bureau_name__icontains", bureau_name_icontains),
            ("bureau_name__in", bureau_name_in),
            ("federal_account_symbol__in", federal_account_symbol_in),
            ("fiscal_year__in", fiscal_year_in),
            ("subfunction_code__in", subfunction_code_in),
            ("data_through_period", data_through_period),
            ("data_through_period__gte", data_through_period_gte),
            ("data_through_period__lte", data_through_period_lte),
            ("data_through_period__isnull", data_through_period_isnull),
            ("search", search),
            ("ordering", ordering),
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
        if shape is None:
            shape = ShapeConfig.BUDGET_ACCOUNTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/budget/accounts/{id}/", params)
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
    ) -> PaginatedResponse:
        """Get quarterly TAS-grain flow for a budget account.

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
        data = self._get(f"/api/budget/accounts/{id}/quarters/", params)
        return PaginatedResponse(
            count=int(data.get("count") or len(data.get("results") or [])),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=data.get("results") or [],
            meta=data.get("meta"),
        )

    iterate_budget_account_quarters = _iterator(get_budget_account_quarters, "page")

    def get_budget_account_recipients(
        self,
        id: str | int,
        funding_organization_id: str | None = None,
        limit: int = 25,
        *,
        page: int | None = None,
    ) -> PaginatedResponse:
        """Get funding-office x recipient contract-flow detail for a budget account.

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
        data = self._get(f"/api/budget/accounts/{id}/recipients/", params)
        return PaginatedResponse(
            count=int(data.get("count") or len(data.get("results") or [])),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=data.get("results") or [],
            meta=data.get("meta"),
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
        agency: str | None = None,
        applicant_types: str | None = None,
        cfda_number: str | None = None,
        funding_categories: str | None = None,
        funding_instruments: str | None = None,
        grant_id: str | None = None,
        opportunity_number: str | None = None,
        ordering: str | None = None,
        posted_date_after: str | None = None,
        posted_date_before: str | None = None,
        response_date_after: str | None = None,
        response_date_before: str | None = None,
        search: str | None = None,
        status: str | None = None,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse:
        """
        List grants

        Args:
            page: Page number
            limit: Results per page (max 100)
            shape: Response shape string (defaults to minimal shape)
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

        if shape is None:
            shape = ShapeConfig.GRANTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"

        for key, val in (
            ("agency", agency),
            ("applicant_types", applicant_types),
            ("cfda_number", cfda_number),
            ("funding_categories", funding_categories),
            ("funding_instruments", funding_instruments),
            ("grant_id", grant_id),
            ("opportunity_number", opportunity_number),
            ("ordering", ordering),
            ("posted_date_after", posted_date_after),
            ("posted_date_before", posted_date_before),
            ("response_date_after", response_date_after),
            ("response_date_before", response_date_before),
            ("search", search),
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
        if shape is None:
            shape = ShapeConfig.GRANTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get(f"/api/grants/{grant_id}/", params)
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

    def get_webhook_endpoint(self, endpoint_id: str) -> WebhookEndpoint:
        """Get a webhook endpoint by id (UUID)."""
        if not endpoint_id:
            raise TangoValidationError("Webhook endpoint_id is required")
        data = self._get(f"/api/webhooks/endpoints/{endpoint_id}/")
        return WebhookEndpoint(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            callback_url=str(data.get("callback_url", "")),
            secret=str(data.get("secret")) if data.get("secret") is not None else None,
            is_active=bool(data.get("is_active", False)),
            created_at=str(data.get("created_at", "")),
            updated_at=str(data.get("updated_at", "")),
        )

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
            WebhookEndpoint(
                id=str(item.get("id", "")),
                name=str(item.get("name", "")),
                callback_url=str(item.get("callback_url", "")),
                secret=str(item.get("secret")) if item.get("secret") is not None else None,
                is_active=bool(item.get("is_active", False)),
                created_at=str(item.get("created_at", "")),
                updated_at=str(item.get("updated_at", "")),
            )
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
            The server generates ``secret``. A user may have multiple
            endpoints (unique on ``(user, name)``).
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
        return WebhookEndpoint(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            callback_url=str(data.get("callback_url", "")),
            secret=str(data.get("secret")) if data.get("secret") is not None else None,
            is_active=bool(data.get("is_active", False)),
            created_at=str(data.get("created_at", "")),
            updated_at=str(data.get("updated_at", "")),
        )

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

        data = self._patch(f"/api/webhooks/endpoints/{endpoint_id}/", body)
        return WebhookEndpoint(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            callback_url=str(data.get("callback_url", "")),
            secret=str(data.get("secret")) if data.get("secret") is not None else None,
            is_active=bool(data.get("is_active", False)),
            created_at=str(data.get("created_at", "")),
            updated_at=str(data.get("updated_at", "")),
        )

    def delete_webhook_endpoint(self, endpoint_id: str) -> None:
        """Delete a webhook endpoint."""
        if not endpoint_id:
            raise TangoValidationError("Webhook endpoint_id is required")
        self._delete(f"/api/webhooks/endpoints/{endpoint_id}/")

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
            response_body=str(data.get("response_body"))
            if data.get("response_body") is not None
            else None,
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
        return self._get("/api/webhooks/endpoints/sample-payload/", params)  # type: ignore[return-value]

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
            created_at=str(data.get("created_at", "")),
            last_checked_at=(
                str(data["last_checked_at"]) if data.get("last_checked_at") is not None else None
            ),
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
        data = self._get(f"/api/webhooks/alerts/{alert_id}/")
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
            frequency: ``realtime`` | ``daily`` | ``custom``.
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

        data = self._patch(f"/api/webhooks/alerts/{alert_id}/", body)
        return self._parse_webhook_alert(data)

    def delete_webhook_alert(self, alert_id: str) -> None:
        """Delete a webhook alert (filter subscription)."""
        if not alert_id:
            raise TangoValidationError("Webhook alert_id is required")
        self._delete(f"/api/webhooks/alerts/{alert_id}/")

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
    ) -> PaginatedResponse[dict[str, Any]]:
        """List departments (`/api/departments/`).

        `shape`, `flat`, `flat_lists`, and `joiner` shape the rows, which come back as the dicts the API sent; omit `shape` for the API's default.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        data = self._get("/api/departments/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=list(data.get("results") or []),
            meta=data.get("meta"),
        )

    iterate_departments = _iterator(list_departments, "page")

    def get_department(self, code: str) -> dict[str, Any]:
        """Get a department by code (`/api/departments/{code}/`)."""
        if not code:
            raise TangoValidationError("Department code is required")
        return self._get(f"/api/departments/{code}/")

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
    ) -> PaginatedResponse[dict[str, Any]]:
        """List Product Service Codes (`/api/psc/`).

        Args:
            has_awards: When True, return only codes with contract award history.
        """
        params: dict[str, Any] = {"page": page, "limit": limit}
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        if has_awards is not None:
            params["has_awards"] = "true" if has_awards else "false"
        data = self._get("/api/psc/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=list(data.get("results") or []),
            meta=data.get("meta"),
        )

    iterate_psc = _iterator(list_psc, "page")

    def get_psc(
        self,
        code: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> dict[str, Any]:
        """Get a Product Service Code by code (`/api/psc/{code}/`)."""
        if not code:
            raise TangoValidationError("PSC code is required")
        params: dict[str, Any] = {}
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        return self._get(f"/api/psc/{code}/", params)

    def get_psc_metrics(
        self,
        code: str,
        months: int,
        period_grouping: str,
        group_by: MetricsGroupBy | list[MetricsGroupBy] | None = None,
        fiscal_year: bool = False,
        rolling: bool = False,
    ) -> dict[str, Any]:
        """Get rolling PSC metrics (`/api/psc/{code}/metrics/{months}/{period_grouping}/`).

        Args:
            code: PSC code.
            months: Window size in months (e.g. 6, 12, 24, 36).
            period_grouping: ``"month"``, ``"quarter"``, or ``"year"`` (the
                values the API accepts on the path segment).
            group_by: Split each period by the funding ``"agency"`` (an L2 short code such as ``"2100"``) or ``"department"`` (the CGAC code as an int, e.g. ``97`` for DoD), or both.
            fiscal_year: Bucket by federal fiscal year (October-September) instead of calendar periods.
            rolling: Add rolling averages. The API skips them, with a ``warning``, when ``group_by`` is set.
        """
        if not code:
            raise TangoValidationError("PSC code is required")
        return self._get(
            f"/api/psc/{code}/metrics/{months}/{period_grouping}/",
            self._metrics_params(group_by, fiscal_year, rolling),
        )

    @staticmethod
    def _metrics_params(
        group_by: MetricsGroupBy | list[MetricsGroupBy] | None,
        fiscal_year: bool,
        rolling: bool,
    ) -> dict[str, Any]:
        """Query params shared by the entity, NAICS and PSC metrics endpoints."""
        params: dict[str, Any] = {}
        if group_by:
            params["group_by"] = group_by if isinstance(group_by, str) else ",".join(group_by)
        if fiscal_year:
            params["fiscal_year"] = "true"
        if rolling:
            params["rolling"] = "true"
        return params

    def get_naics(
        self,
        code: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> dict[str, Any]:
        """Get a NAICS code by code (`/api/naics/{code}/`)."""
        if not code:
            raise TangoValidationError("NAICS code is required")
        params: dict[str, Any] = {}
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        return self._get(f"/api/naics/{code}/", params)

    def get_naics_metrics(
        self,
        code: str,
        months: int,
        period_grouping: str,
        group_by: MetricsGroupBy | list[MetricsGroupBy] | None = None,
        fiscal_year: bool = False,
        rolling: bool = False,
    ) -> dict[str, Any]:
        """Get rolling NAICS metrics (`/api/naics/{code}/metrics/{months}/{period_grouping}/`).

        Takes the same ``group_by``, ``fiscal_year`` and ``rolling`` options as :meth:`get_psc_metrics`.
        """
        if not code:
            raise TangoValidationError("NAICS code is required")
        return self._get(
            f"/api/naics/{code}/metrics/{months}/{period_grouping}/",
            self._metrics_params(group_by, fiscal_year, rolling),
        )

    def get_business_type(
        self,
        code: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> dict[str, Any]:
        """Get a business type by code (`/api/business_types/{code}/`)."""
        if not code:
            raise TangoValidationError("Business type code is required")
        params: dict[str, Any] = {}
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        return self._get(f"/api/business_types/{code}/", params)

    def list_assistance_listings(
        self,
        page: int = 1,
        limit: int = 25,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> PaginatedResponse[dict[str, Any]]:
        """List Assistance Listings (CFDA programs) (`/api/assistance_listings/`)."""
        params: dict[str, Any] = {"page": page, "limit": limit}
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get("/api/assistance_listings/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=list(data.get("results") or []),
            meta=data.get("meta"),
        )

    iterate_assistance_listings = _iterator(list_assistance_listings, "page")

    def get_assistance_listing(
        self,
        number: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> dict[str, Any]:
        """Get an Assistance Listing by CFDA number (`/api/assistance_listings/{number}/`)."""
        if not number:
            raise TangoValidationError("Assistance listing number is required")
        params: dict[str, Any] = {}
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        return self._get(f"/api/assistance_listings/{number}/", params)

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
    ) -> PaginatedResponse[dict[str, Any]]:
        """List GSA MAS SINs (`/api/mas_sins/`)."""
        params: dict[str, Any] = {"page": page, "limit": limit}
        if search is not None:
            params["search"] = search
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        data = self._get("/api/mas_sins/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=list(data.get("results") or []),
            meta=data.get("meta"),
        )

    iterate_mas_sins = _iterator(list_mas_sins, "page")

    def get_mas_sin(
        self,
        sin: str,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        *,
        joiner: str = ".",
    ) -> dict[str, Any]:
        """Get a MAS SIN by code (`/api/mas_sins/{sin}/`)."""
        if not sin:
            raise TangoValidationError("MAS SIN is required")
        params: dict[str, Any] = {}
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        return self._get(f"/api/mas_sins/{sin}/", params)

    # ============================================================================
    # Entity sub-resources
    # ============================================================================

    def _entity_subresource_contracts(
        self,
        uei: str,
        endpoint_segment: str,
        model: type,
        *,
        limit: int = 25,
        cursor: str | None = None,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        **filters: Any,
    ) -> PaginatedResponse:
        """Shared helper for /api/entities/{uei}/{contracts,idvs,otas,otidvs}/."""
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        if shape is None:
            # Conservative minimal default — caller can override per-call.
            shape = "key,piid,award_date,recipient(display_name)"
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        for k, v in filters.items():
            if v is not None:
                params[k] = v
        data = self._get(f"/api/entities/{uei}/{endpoint_segment}/", params)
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
            page_metadata=data.get("page_metadata"),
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
        ordering: str | None = None,
        search: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List contracts awarded to an entity (`/api/entities/{uei}/contracts/`).

        Supports the same filter set as /api/contracts/ scoped to the recipient.
        """
        if not uei:
            raise TangoValidationError("UEI is required")
        if shape is None:
            shape = ShapeConfig.CONTRACTS_MINIMAL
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
            ordering=ordering,
            search=search,
            **filters,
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
        ordering: str | None = None,
        search: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List IDVs held by an entity (`/api/entities/{uei}/idvs/`)."""
        if not uei:
            raise TangoValidationError("UEI is required")
        if shape is None:
            shape = ShapeConfig.IDVS_MINIMAL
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
            ordering=ordering,
            search=search,
            **filters,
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
        ordering: str | None = None,
        search: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List OTAs held by an entity (`/api/entities/{uei}/otas/`)."""
        if not uei:
            raise TangoValidationError("UEI is required")
        if shape is None:
            shape = ShapeConfig.OTAS_MINIMAL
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
            ordering=ordering,
            search=search,
            **filters,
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
        ordering: str | None = None,
        search: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List OTIDVs held by an entity (`/api/entities/{uei}/otidvs/`)."""
        if not uei:
            raise TangoValidationError("UEI is required")
        if shape is None:
            shape = ShapeConfig.OTIDVS_MINIMAL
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
            ordering=ordering,
            search=search,
            **filters,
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
        ordering: str | None = None,
        *,
        joiner: str = ".",
        award_key: str | None = None,
        awarding_agency: str | None = None,
        fiscal_year: int | None = None,
        fiscal_year_gte: int | None = None,
        fiscal_year_lte: int | None = None,
        funding_agency: str | None = None,
        prime_uei: str | None = None,
        recipient: str | None = None,
        sub_uei: str | None = None,
        **filters: Any,
    ) -> PaginatedResponse:
        """List subawards for an entity (`/api/entities/{uei}/subawards/`).

        Filters: `award_key`, `awarding_agency`, `fiscal_year`, `fiscal_year_gte`, `fiscal_year_lte`, `funding_agency`, `prime_uei`, `recipient`, and `sub_uei`, as on `list_subawards()`.
        """
        if not uei:
            raise TangoValidationError("UEI is required")
        params: dict[str, Any] = {"page": page, "limit": limit}
        if shape is None:
            shape = ShapeConfig.SUBAWARDS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner and joiner != _DEFAULT_JOINER:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        if ordering:
            params["ordering"] = ordering
        for name, val in (
            ("award_key", award_key),
            ("awarding_agency", awarding_agency),
            ("fiscal_year", fiscal_year),
            ("fiscal_year_gte", fiscal_year_gte),
            ("fiscal_year_lte", fiscal_year_lte),
            ("funding_agency", funding_agency),
            ("prime_uei", prime_uei),
            ("recipient", recipient),
            ("sub_uei", sub_uei),
        ):
            if val is not None:
                params[name] = val
        for k, v in filters.items():
            if v is not None:
                params[k] = v
        data = self._get(f"/api/entities/{uei}/subawards/", params)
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
        ordering: str | None = None,
        search: str | None = None,
        *,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        **filters: Any,
    ) -> PaginatedResponse[dict[str, Any]]:
        """List GSA-eLibrary Labor Categories (LCATs) for an entity (`/api/entities/{uei}/lcats/`).

        `shape`, `flat`, `flat_lists`, and `joiner` shape the rows, which come back as the dicts the API sent; omit `shape` for the API's default.
        """
        if not uei:
            raise TangoValidationError("UEI is required")
        params: dict[str, Any] = {"page": page, "limit": limit}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        if ordering:
            params["ordering"] = ordering
        if search is not None:
            params["search"] = search
        for k, v in filters.items():
            if v is not None:
                params[k] = v
        data = self._get(f"/api/entities/{uei}/lcats/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=list(data.get("results") or []),
            meta=data.get("meta"),
        )

    iterate_entity_lcats = _iterator(list_entity_lcats, "page")

    def get_entity_metrics(
        self,
        uei: str,
        months: int,
        period_grouping: str,
        group_by: MetricsGroupBy | list[MetricsGroupBy] | None = None,
        fiscal_year: bool = False,
        rolling: bool = False,
    ) -> dict[str, Any]:
        """Get rolling metrics for an entity
        (`/api/entities/{uei}/metrics/{months}/{period_grouping}/`).

        Takes the same ``group_by``, ``fiscal_year`` and ``rolling`` options as :meth:`get_psc_metrics`.
        """
        if not uei:
            raise TangoValidationError("UEI is required")
        return self._get(
            f"/api/entities/{uei}/metrics/{months}/{period_grouping}/",
            self._metrics_params(group_by, fiscal_year, rolling),
        )

    # ============================================================================
    # IDV sub-resources
    # ============================================================================

    def list_idv_lcats(
        self,
        key: str,
        page: int = 1,
        limit: int = 25,
        ordering: str | None = None,
        search: str | None = None,
        *,
        shape: str | None = None,
        flat: bool = False,
        flat_lists: bool = False,
        joiner: str = ".",
        **filters: Any,
    ) -> PaginatedResponse[dict[str, Any]]:
        """List Labor Categories under an IDV (`/api/idvs/{key}/lcats/`).

        `shape`, `flat`, `flat_lists`, and `joiner` shape the rows, which come back as the dicts the API sent; omit `shape` for the API's default.
        """
        if not key:
            raise TangoValidationError("IDV key is required")
        params: dict[str, Any] = {"page": page, "limit": limit}
        self._apply_shaping(params, shape, flat, flat_lists, joiner)
        if ordering:
            params["ordering"] = ordering
        if search is not None:
            params["search"] = search
        for k, v in filters.items():
            if v is not None:
                params[k] = v
        data = self._get(f"/api/idvs/{key}/lcats/", params)
        return PaginatedResponse(
            count=int(data.get("count", 0)),
            next=data.get("next"),
            count_type=data.get(_COUNT_TYPE_KEY),
            previous=data.get("previous"),
            results=list(data.get("results") or []),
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
        **filters: Any,
    ) -> PaginatedResponse:
        if not code:
            raise TangoValidationError("Agency code is required")
        if which not in ("awarding", "funding"):
            raise TangoValidationError("Agency contracts which= must be 'awarding' or 'funding'")
        params: dict[str, Any] = {"limit": limit}
        if cursor:
            params["cursor"] = cursor
        if shape is None:
            shape = ShapeConfig.CONTRACTS_MINIMAL
        if shape:
            params["shape"] = shape
            if flat:
                params["flat"] = "true"
                if joiner:
                    params["joiner"] = joiner
            if flat_lists:
                params["flat_lists"] = "true"
        if ordering:
            params["ordering"] = ordering
        if search is not None:
            params["search"] = search
        for k, v in filters.items():
            if v is not None:
                params[k] = v
        data = self._get(f"/api/agencies/{code}/contracts/{which}/", params)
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
            page_metadata=data.get("page_metadata"),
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
        ordering: str | None = None,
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
            ordering=ordering,
            search=search,
            **filters,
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
        ordering: str | None = None,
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
            ordering=ordering,
            search=search,
            **filters,
        )

    iterate_agency_funding_contracts = _iterator(list_agency_funding_contracts, "cursor")

    # ============================================================================
    # Opportunity attachment search & misc
    # ============================================================================

    def search_opportunity_attachments(
        self,
        q: str,
        top_k: int | None = None,
        include_extracted_text: bool | None = None,
    ) -> dict[str, Any]:
        """Deprecated: the API retired attachment search (`/api/opportunities/attachment-search/`), which now answers 404; this method goes away in the next major version.

        Sends only `q`; `top_k` and `include_extracted_text` are ignored, since the route reads neither.
        """
        warnings.warn(
            "search_opportunity_attachments() is deprecated: the API retired attachment search and answers 404. It will be removed in the next major version.",
            DeprecationWarning,
            stacklevel=2,
        )
        if not q:
            raise TangoValidationError("search_opportunity_attachments(): q is required")
        return self._get("/api/opportunities/attachment-search/", {"q": q})

    def get_version(self) -> dict[str, Any]:
        """Get the Tango API version info (`/api/version/`)."""
        return self._get("/api/version/")

    def list_api_keys(self) -> list[dict[str, Any]]:
        """List the authenticated user's API keys (`/api/api-keys/`): one `{name, key, created, is_active}` dict per key. The endpoint returns a bare array, not a page."""
        return cast(list[dict[str, Any]], self._get("/api/api-keys/"))
