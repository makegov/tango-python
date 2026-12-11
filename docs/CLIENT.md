# Client Configuration

`TangoClient` is the entry point for every API call. This guide covers the constructor, the rate-limit and response-inspection properties, and how the client handles authentication and transport.

For per-method signatures, see [`API_REFERENCE.md`](API_REFERENCE.md). For error handling, see [`ERRORS.md`](ERRORS.md). For shaping responses, see [`SHAPES.md`](SHAPES.md).

## Constructor

```python
from tango import TangoClient

client = TangoClient(
    api_key="your-api-key",           # or set TANGO_API_KEY env var
    base_url="https://tango.makegov.com",  # or set TANGO_BASE_URL env var
    user_agent="my-app/1.0",          # optional custom User-Agent
    extra_headers={"X-Custom": "val"},  # optional additional headers
    timeout=30.0,                     # seconds per request (keyword-only)
    retries=3,                        # GET retries; 0 disables (keyword-only)
    default_shape_mode="minimal",     # or "api_default" (keyword-only)
)
```

| Parameter | Type | Default | Description |
|---|---|---|---|
| `api_key` | `str \| None` | `None` | API key. Falls back to `TANGO_API_KEY` environment variable. |
| `base_url` | `str \| None` | `None` | Base URL for the Tango API. Falls back to the `TANGO_BASE_URL` environment variable, then `"https://tango.makegov.com"`. |
| `user_agent` | `str \| None` | `None` | User-Agent header to send in place of the default, `tango-python/<version>`. |
| `extra_headers` | `dict[str, str] \| None` | `None` | Additional HTTP headers sent with every request. |
| `timeout` | `float \| httpx.Timeout` | `30.0` | Keyword-only. Seconds to wait on each request, or an `httpx.Timeout` for separate connect, read, write, and pool limits. |
| `retries` | `int` | `3` | Keyword-only. How many times to retry a GET; `0` disables retries. See [Retry Semantics](#retry-semantics). |
| `default_shape_mode` | `"minimal" \| "api_default"` | `"minimal"` | Keyword-only. What a shaped call sends when it passes no `shape`: the route's `ShapeConfig` preset, or no shape so the API applies its own default. See [Default shapes](SHAPES.md#default-shapes). |

The client uses [httpx](https://www.python-httpx.org/) under the hood. The API key is sent as an `X-API-KEY` header on every request.

## List parameters

A named filter the API reads several values from is typed `str | Sequence[str]`: pass the string the API reads, or a list or tuple the method encodes for that filter. You never pick the encoding of a named filter.

| Parameter | A list is sent as | Example |
|---|---|---|
| A filter the API ORs (`naics`, `set_aside`, agency filters, keys, and the like) | Pipe-separated | `set_aside_type=["SBA", "8A"]` sends `set_aside=SBA\|8A` |
| Budget `*_in` filters, metrics `group_by`, `list_opportunities(domain=...)`, and `ordering` | Comma-separated | `ordering=["-award_date", "piid"]` sends `ordering=-award_date,piid` |
| `list_organizations(type=...)` | Repeated keys | `type=["AGENCY", "OFFICE"]` sends `type=AGENCY&type=OFFICE` |

A string always goes out exactly as you pass it, and a filter typed `str` alone, such as a date, takes no list.

### Passthrough filters

The methods that pass extra keyword arguments (or a `filters` dict) through as query params take a string, integer, float, or bool. A bool goes out as `true` or `false`, and a number as its plain decimal string (`1e-07` sends `0.0000001`); a NaN or infinity raises `TangoValidationError`. To send several values, say how the API reads them:

```python
from tango import CommaJoined, PipeJoined, RepeatedKey

client.list_entity_contracts("ABC123DEF456", psc=PipeJoined("D302", "R425"))  # psc=D302|R425
```

`PipeJoined` sends `a|b`, `CommaJoined` sends `a,b`, and `RepeatedKey` sends `key=a&key=b`. A plain list raises `TangoValidationError`, as does a paging or shaping param (`page`, `cursor`, `limit`, `shape`, `flat`, `flat_lists`, `joiner`): pass those as the method's own arguments.

## Properties

### `rate_limit_info`

Returns rate limit information from the most recent API response.

```python
resp = client.list_contracts(limit=5)
info = client.rate_limit_info

if info:
    print(f"Remaining: {info.remaining}/{info.limit}")
    print(f"Resets in: {info.reset}s")
    print(f"Daily remaining: {info.daily_remaining}/{info.daily_limit}")
```

The `RateLimitInfo` object exposes:

| Field | Type | Description |
|---|---|---|
| `limit` | `int \| None` | Request limit for the current window |
| `remaining` | `int \| None` | Requests remaining in the current window |
| `reset` | `int \| None` | Seconds until the window resets |
| `daily_limit` | `int \| None` | Daily request limit |
| `daily_remaining` | `int \| None` | Daily requests remaining |
| `daily_reset` | `int \| None` | Seconds until the daily limit resets |
| `burst_limit` | `int \| None` | Burst request limit |
| `burst_remaining` | `int \| None` | Burst requests remaining |
| `burst_reset` | `int \| None` | Seconds until the burst limit resets |

### `last_response_headers`

Returns the full HTTP headers from the most recent API response, as an `httpx.Headers` object.

```python
resp = client.list_contracts(limit=5)
headers = client.last_response_headers
print(headers["content-type"])
```

## Retry Semantics

The client retries a GET up to `retries` times (3 by default) when it:

- times out, can't connect, or loses the connection mid-response;
- gets a 408 or any 5xx; or
- gets a 429 whose wait (`wait_in_seconds` in the body, else `Retry-After`) is 10 seconds or less.

Between attempts it waits 0.25 s, then 0.5 s, then 1 s, doubling up to a 10-second cap. A `Retry-After` of 10 seconds or less replaces the backoff for that attempt, and a short 429 waits exactly what the server asked.

It never retries a POST, PATCH, or DELETE, a 4xx other than 408 and 429, or a 429 whose wait is longer than 10 seconds or unknown: that raises [`TangoRateLimitError`](ERRORS.md#tangoratelimiterror-429) at once, with the full wait on `wait_in_seconds`. Pass `retries=0` to turn retries off.

See the [Rate Limits guide](https://docs.makegov.com/guides/patterns/rate-limits/) for strategies past the client's own retries.
