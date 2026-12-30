"""Tests for `TangoClient`'s HTTP layer: client options, request encoding, and how transport failures surface."""

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from unittest.mock import Mock, patch

import httpx
import pytest

from tango import (
    CommaJoined,
    PipeJoined,
    RepeatedKey,
    TangoAPIError,
    TangoClient,
    TangoRateLimitError,
    TangoTimeoutError,
    TangoValidationError,
)


def _ok(payload=None):
    response = Mock()
    response.is_success = True
    response.status_code = 200
    response.headers = httpx.Headers({})
    response.json.return_value = (
        payload if payload is not None else {"count": 0, "next": None, "results": []}
    )
    response.content = b"{}"
    return response


class TestTimeout:
    def test_defaults_to_thirty_seconds(self):
        assert TangoClient(api_key="k").client.timeout == httpx.Timeout(30.0)

    @pytest.mark.parametrize("timeout", [5, 2.5, httpx.Timeout(10.0, connect=3.0)])
    def test_passes_the_callers_timeout_to_httpx(self, timeout):
        expected = timeout if isinstance(timeout, httpx.Timeout) else httpx.Timeout(timeout)

        assert TangoClient(api_key="k", timeout=timeout).client.timeout == expected


class TestLimit:
    @pytest.mark.parametrize(
        ("method", "args"),
        [
            ("list_agencies", ()),
            ("list_contracts", ()),
            ("list_entities", ()),
            ("get_contract_transactions", ("CONT_AWD_1",)),
            ("list_assistance_grant_listings", ("ASST_NON_1",)),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_limit_goes_out_unclamped(self, mock_request, method, args):
        mock_request.return_value = _ok()

        getattr(TangoClient(api_key="k"), method)(*args, limit=5000)

        assert mock_request.call_args.kwargs["params"]["limit"] == 5000


class TestPathValues:
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("get_entity", "/api/entities/{}/"),
            ("get_contract_transactions", "/api/contracts/{}/transactions/"),
            ("list_entity_contracts", "/api/entities/{}/contracts/"),
            ("get_ebuy_request", "/api/ebuy/requests/{}/"),
            ("delete_webhook_alert", "/api/webhooks/alerts/{}/"),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_an_id_stays_one_path_segment(self, mock_request, method, path):
        mock_request.return_value = _ok()
        call = getattr(TangoClient(api_key="k", base_url="https://api.test"), method)

        call("A B?#%")
        for value in ("KEY/transactions", "..", ""):
            with pytest.raises(TangoValidationError):
                call(value)

        mock_request.assert_called_once()
        sent = mock_request.call_args.kwargs["url"]
        assert sent == "https://api.test" + path.format("A%20B%3F%23%25")


class TestResponseBody:
    @patch("tango.client.httpx.Client.request")
    def test_an_array_where_an_object_belongs_raises(self, mock_request):
        mock_request.return_value = _ok([{"key": "CONT_AWD_1"}])

        with pytest.raises(TangoAPIError, match="Expected a JSON object from the API, got list"):
            TangoClient(api_key="k").get_contract("CONT_AWD_1")

    @patch("tango.client.httpx.Client.request")
    def test_api_keys_reject_an_object_body(self, mock_request):
        mock_request.return_value = _ok({"detail": "not a list"})

        with pytest.raises(TangoAPIError, match="Expected a JSON array from /api/api-keys/"):
            TangoClient(api_key="k").list_api_keys()


class TestTransportErrors:
    @pytest.mark.parametrize(
        "error",
        [httpx.ReadTimeout("read timed out"), httpx.ConnectTimeout("connect timed out")],
    )
    @patch("tango.client.httpx.Client.request")
    def test_a_timeout_raises_tango_timeout_error(self, mock_request, error):
        mock_request.side_effect = error

        with pytest.raises(TangoTimeoutError) as exc_info:
            TangoClient(api_key="k").list_agencies()

        assert exc_info.value.status_code is None
        assert "timed out" in str(exc_info.value)

    @patch("tango.client.httpx.Client.request")
    def test_a_refused_connection_stays_a_plain_api_error(self, mock_request):
        mock_request.side_effect = httpx.ConnectError("Connection refused")

        with pytest.raises(TangoAPIError) as exc_info:
            TangoClient(api_key="k").list_agencies()

        assert type(exc_info.value) is TangoAPIError
        assert exc_info.value.status_code is None

    @patch("tango.client.httpx.Client.request")
    def test_the_attachment_download_maps_timeouts_too(self, mock_request):
        mock_request.side_effect = httpx.ReadTimeout("read timed out")

        with pytest.raises(TangoTimeoutError):
            TangoClient(api_key="k").get_ebuy_attachment_url("RFQ1", 1)


class TestBaseUrl:
    def test_reads_tango_base_url_when_none_is_passed(self, monkeypatch):
        monkeypatch.setenv("TANGO_BASE_URL", "https://staging.example.com/")

        assert TangoClient(api_key="k").base_url == "https://staging.example.com"

    def test_an_explicit_base_url_wins_over_the_environment(self, monkeypatch):
        monkeypatch.setenv("TANGO_BASE_URL", "https://staging.example.com")

        assert TangoClient(api_key="k", base_url="https://other.example.com").base_url == (
            "https://other.example.com"
        )

    def test_defaults_to_production(self, monkeypatch):
        monkeypatch.delenv("TANGO_BASE_URL", raising=False)

        assert TangoClient(api_key="k").base_url == "https://tango.makegov.com"

    @patch("tango.client.httpx.Client.request")
    def test_requests_go_to_the_environment_host(self, mock_request, monkeypatch):
        monkeypatch.setenv("TANGO_BASE_URL", "https://staging.example.com")
        mock_request.return_value = _ok()

        TangoClient(api_key="k").list_agencies()

        assert mock_request.call_args.kwargs["url"] == "https://staging.example.com/api/agencies/"


def _query(mock_request) -> str:
    kwargs = mock_request.call_args.kwargs
    return httpx.Request("GET", kwargs["url"], params=kwargs["params"]).url.query.decode()


class TestListEncoding:
    @pytest.mark.parametrize(
        ("method", "args", "kwargs", "query"),
        [
            ("list_idvs", (), {"naics": ["541511", "541512"]}, "naics=541511%7C541512"),
            ("list_contracts", (), {"set_aside_type": ["SBA", "8A"]}, "set_aside=SBA%7C8A"),
            ("list_contracts", (), {"set_aside_type": "SBA|8A"}, "set_aside=SBA%7C8A"),
            ("list_contracts", (), {"set_aside_type": ("SBA", "8A")}, "set_aside=SBA%7C8A"),
            (
                "list_contracts",
                (),
                {"ordering": ["-award_date", "piid"]},
                "ordering=-award_date%2Cpiid",
            ),
            (
                "list_budget_accounts",
                (),
                {"fiscal_year_in": [2024, 2025]},
                "fiscal_year__in=2024%2C2025",
            ),
            (
                "get_psc_metrics",
                ("D302", 12, "month"),
                {"group_by": ["agency", "department"]},
                "group_by=agency%2Cdepartment",
            ),
            ("list_organizations", (), {"type": ["AGENCY", "OFFICE"]}, "type=AGENCY&type=OFFICE"),
            ("list_organizations", (), {"type": ("AGENCY", "OFFICE")}, "type=AGENCY&type=OFFICE"),
            (
                "list_sled_opportunity_revisions",
                ("O1",),
                {"kind": ["deadline_change", "enrichment"]},
                "kind=deadline_change%7Cenrichment",
            ),
            ("list_subgrants", (), {"key": ["k1", "k2"]}, "key=k1%7Ck2"),
            (
                "list_subgrants",
                (),
                {"prime_assistance_group": ("grant", "loan")},
                "prime_assistance_group=grant%7Cloan",
            ),
            ("list_subgrants", (), {"recipient": ["ACME", "Initech"]}, "recipient=ACME%7CInitech"),
            (
                "list_assistance_grants",
                (),
                {"recipient": ["ACME", "Initech"]},
                "recipient=ACME%7CInitech",
            ),
            ("list_opportunities", (), {"domain": ["sam", "ebuy"]}, "domain=sam%2Cebuy"),
            ("list_organizations", (), {"search": ["navy", "army"]}, "search=navy%7Carmy"),
            (
                "list_gsa_elibrary_contracts",
                (),
                {"sin": ["54151S", "518210C"]},
                "sin=54151S%7C518210C",
            ),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_a_typed_filter_encodes_a_list_the_way_the_api_reads_it(
        self, mock_request, method, args, kwargs, query
    ):
        mock_request.return_value = _ok()

        getattr(TangoClient(api_key="k"), method)(*args, **kwargs)

        assert query in _query(mock_request)

    @pytest.mark.parametrize("value", [[], (), ["541511", 7.5], {"541511"}, b"541511"])
    @patch("tango.client.httpx.Client.request")
    def test_a_typed_filter_refuses_what_it_cant_join(self, mock_request, value):
        with pytest.raises(TangoValidationError, match="Expected"):
            TangoClient(api_key="k").list_idvs(naics=value)

        mock_request.assert_not_called()

    @patch("tango.client.httpx.Client.request")
    def test_the_transport_sends_params_as_given(self, mock_request):
        mock_request.return_value = _ok()

        TangoClient(api_key="k")._get("/api/contracts/", {"search": "a,b", "set_aside": "SBA|8A"})

        assert mock_request.call_args.kwargs["params"] == {"search": "a,b", "set_aside": "SBA|8A"}


class TestPassthroughValues:
    @pytest.mark.parametrize(
        ("value", "query"),
        [
            (PipeJoined("D302", "R425"), "psc=D302%7CR425"),
            (CommaJoined("D302", "R425"), "psc=D302%2CR425"),
            (RepeatedKey("D302", "R425"), "psc=D302&psc=R425"),
            ("D302", "psc=D302"),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_a_wrapper_says_how_a_list_goes_out(self, mock_request, value, query):
        mock_request.return_value = _ok()

        TangoClient(api_key="k").list_entity_contracts("UEI123456789", shape="", psc=value)

        assert query in _query(mock_request)

    @pytest.mark.parametrize("value", [["D302", "R425"], ("D302",), {"D302"}, {"code": "D302"}])
    @patch("tango.client.httpx.Client.request")
    def test_a_plain_list_is_refused(self, mock_request, value):
        with pytest.raises(TangoValidationError, match="PipeJoined, CommaJoined, or RepeatedKey"):
            TangoClient(api_key="k").list_entity_contracts("UEI123456789", psc=value)

        mock_request.assert_not_called()

    @pytest.mark.parametrize(
        ("value", "wire"),
        [
            (True, "true"),
            (False, "false"),
            (2024, "2024"),
            (2.5, "2.5"),
            (1e20, "100000000000000000000"),
            (1e-07, "0.0000001"),
            ("D302", "D302"),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_a_scalar_goes_out_as_its_wire_string(self, mock_request, value, wire):
        mock_request.return_value = _ok()

        TangoClient(api_key="k").list_entity_contracts("UEI123456789", shape="", flag=value)

        assert mock_request.call_args.kwargs["params"]["flag"] == wire
        assert f"flag={wire}" in _query(mock_request)

    @patch("tango.client.httpx.Client.request")
    def test_a_filters_dict_bool_goes_out_lowercase(self, mock_request):
        mock_request.return_value = _ok()

        TangoClient(api_key="k").list_contracts(shape="", filters={"exclude_retired": False})

        assert "exclude_retired=false" in _query(mock_request)

    @patch("tango.client.httpx.Client.request")
    def test_a_typed_bool_goes_out_lowercase(self, mock_request):
        mock_request.return_value = _ok()

        TangoClient(api_key="k").list_sled_opportunity_revisions("O1", source_declared=True)

        assert "source_declared=true" in _query(mock_request)

    @pytest.mark.parametrize("value", [float("nan"), float("inf")])
    @patch("tango.client.httpx.Client.request")
    def test_a_non_finite_number_is_refused(self, mock_request, value):
        with pytest.raises(TangoValidationError, match="not a finite number"):
            TangoClient(api_key="k").list_entity_contracts("UEI123456789", amount=value)

        mock_request.assert_not_called()

    def test_a_wrapper_needs_strings(self):
        with pytest.raises(TypeError, match="one or more strings"):
            PipeJoined()
        with pytest.raises(TypeError, match="one or more strings"):
            CommaJoined("2024", 2025)


def _status(status, body=None, headers=None):
    response = Mock()
    response.is_success = 200 <= status < 300
    response.status_code = status
    response.headers = httpx.Headers(headers or {})
    response.json.return_value = body or {}
    response.content = b"{}" if body else b""
    return response


class TestRetries:
    @patch("tango.client.httpx.Client.request")
    def test_a_get_retries_a_5xx_with_exponential_backoff(self, mock_request, retry_sleep):
        mock_request.side_effect = [_status(503), _status(502), _ok({"count": 1, "results": []})]

        TangoClient(api_key="k").list_agencies()

        assert mock_request.call_count == 3
        assert [c.args[0] for c in retry_sleep.call_args_list] == [0.25, 0.5]

    @patch("tango.client.httpx.Client.request")
    def test_gives_up_after_three_retries(self, mock_request, retry_sleep):
        mock_request.return_value = _status(500)

        with pytest.raises(TangoAPIError) as exc_info:
            TangoClient(api_key="k").list_agencies()

        assert exc_info.value.status_code == 500
        assert mock_request.call_count == 4
        assert [c.args[0] for c in retry_sleep.call_args_list] == [0.25, 0.5, 1.0]

    @patch("tango.client.httpx.Client.request")
    def test_backoff_is_capped_at_ten_seconds(self, mock_request, retry_sleep):
        mock_request.return_value = _status(500)

        with pytest.raises(TangoAPIError):
            TangoClient(api_key="k", retries=8).list_agencies()

        assert [c.args[0] for c in retry_sleep.call_args_list] == [
            0.25,
            0.5,
            1.0,
            2.0,
            4.0,
            8.0,
            10.0,
            10.0,
        ]

    @pytest.mark.parametrize("status", [408, 504])
    @patch("tango.client.httpx.Client.request")
    def test_honors_a_short_retry_after(self, mock_request, retry_sleep, status):
        mock_request.side_effect = [_status(status, headers={"Retry-After": "2"}), _ok()]

        TangoClient(api_key="k").list_agencies()

        assert mock_request.call_count == 2
        retry_sleep.assert_called_once_with(2.0)

    @patch("tango.client.httpx.Client.request")
    def test_a_long_retry_after_on_a_5xx_falls_back_to_backoff(self, mock_request, retry_sleep):
        mock_request.side_effect = [_status(503, headers={"Retry-After": "120"}), _ok()]

        TangoClient(api_key="k").list_agencies()

        retry_sleep.assert_called_once_with(0.25)

    @pytest.mark.parametrize(
        ("body", "headers", "wait"),
        [
            ({"detail": "Rate limit exceeded for burst.", "wait_in_seconds": 3}, {}, 3.0),
            ({}, {"Retry-After": "7"}, 7.0),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_retries_a_429_whose_wait_is_short(
        self, mock_request, retry_sleep, body, headers, wait
    ):
        mock_request.side_effect = [_status(429, body, headers), _ok()]

        TangoClient(api_key="k").list_agencies()

        assert mock_request.call_count == 2
        retry_sleep.assert_called_once_with(wait)

    @pytest.mark.parametrize(
        ("body", "headers"),
        [
            ({"detail": "Rate limit exceeded for daily.", "wait_in_seconds": 3600}, {}),
            ({}, {"Retry-After": "11"}),
            ({}, {}),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_raises_a_429_at_once_when_the_wait_is_long_or_unknown(
        self, mock_request, retry_sleep, body, headers
    ):
        mock_request.return_value = _status(429, body, headers)

        with pytest.raises(TangoRateLimitError) as exc_info:
            TangoClient(api_key="k").list_agencies()

        assert mock_request.call_count == 1
        assert exc_info.value.wait_in_seconds == body.get("wait_in_seconds")
        retry_sleep.assert_not_called()

    @pytest.mark.parametrize(
        "error",
        [
            httpx.ConnectError("refused"),
            httpx.ReadTimeout("slow"),
            httpx.RemoteProtocolError("dropped"),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_retries_a_get_after_a_transport_failure(self, mock_request, retry_sleep, error):
        mock_request.side_effect = [error, _ok()]

        TangoClient(api_key="k").list_agencies()

        assert mock_request.call_count == 2
        retry_sleep.assert_called_once_with(0.25)

    @patch("tango.client.httpx.Client.request")
    def test_a_timeout_that_outlasts_the_retries_raises_tango_timeout_error(
        self, mock_request, retry_sleep
    ):
        mock_request.side_effect = httpx.ReadTimeout("slow")

        with pytest.raises(TangoTimeoutError):
            TangoClient(api_key="k").list_agencies()

        assert mock_request.call_count == 4

    @patch("tango.client.httpx.Client.request")
    def test_an_error_raised_before_sending_is_not_retried(self, mock_request, retry_sleep):
        mock_request.side_effect = httpx.UnsupportedProtocol("no scheme")

        with pytest.raises(TangoAPIError):
            TangoClient(api_key="k").list_agencies()

        assert mock_request.call_count == 1
        retry_sleep.assert_not_called()

    @pytest.mark.parametrize(
        ("call", "method"),
        [
            (lambda c: c.create_webhook_endpoint("https://example.com/hook", name="ci"), "POST"),
            (lambda c: c.update_webhook_alert("a-1", name="renamed"), "PATCH"),
            (lambda c: c.delete_webhook_endpoint("e-1"), "DELETE"),
            (lambda c: c.rotate_webhook_endpoint_secret("e-1"), "POST"),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_writes_are_never_retried(self, mock_request, retry_sleep, call, method):
        mock_request.return_value = _status(503)

        with pytest.raises(TangoAPIError):
            call(TangoClient(api_key="k"))

        assert mock_request.call_count == 1
        assert mock_request.call_args.kwargs["method"] == method
        retry_sleep.assert_not_called()

    @patch("tango.client.httpx.Client.request")
    def test_a_write_transport_failure_is_not_retried(self, mock_request, retry_sleep):
        mock_request.side_effect = httpx.ConnectError("refused")

        with pytest.raises(TangoAPIError):
            TangoClient(api_key="k").create_webhook_endpoint("https://example.com/h", name="ci")

        assert mock_request.call_count == 1

    @pytest.mark.parametrize("status", [400, 401, 403, 404])
    @patch("tango.client.httpx.Client.request")
    def test_client_errors_are_not_retried(self, mock_request, retry_sleep, status):
        mock_request.return_value = _status(status)

        with pytest.raises(TangoAPIError):
            TangoClient(api_key="k").list_agencies()

        assert mock_request.call_count == 1

    @patch("tango.client.httpx.Client.request")
    def test_zero_retries_disables_them(self, mock_request, retry_sleep):
        mock_request.return_value = _status(503)

        with pytest.raises(TangoAPIError):
            TangoClient(api_key="k", retries=0).list_agencies()

        assert mock_request.call_count == 1
        retry_sleep.assert_not_called()

    def test_negative_retries_are_rejected(self):
        with pytest.raises(ValueError, match="retries"):
            TangoClient(api_key="k", retries=-1)

    @patch("tango.client.httpx.Client.request")
    def test_the_attachment_download_retries_too(self, mock_request, retry_sleep):
        redirect = _status(302, headers={"Location": "https://files.example.com/a.pdf"})
        redirect.is_redirect = True
        mock_request.side_effect = [_status(503), redirect]

        url = TangoClient(api_key="k").get_ebuy_attachment_url("RFQ1", 1)

        assert url == "https://files.example.com/a.pdf"
        assert mock_request.call_count == 2

    @patch("tango.client.httpx.Client.request")
    def test_honors_a_retry_after_http_date(self, mock_request, retry_sleep):
        soon = format_datetime(datetime.now(UTC) + timedelta(seconds=5), usegmt=True)
        mock_request.side_effect = [_status(503, headers={"Retry-After": soon}), _ok()]

        TangoClient(api_key="k").list_agencies()

        assert 3.0 <= retry_sleep.call_args.args[0] <= 5.0

    @pytest.mark.parametrize("retry_after", ["soon", ""])
    @patch("tango.client.httpx.Client.request")
    def test_an_unusable_retry_after_falls_back_to_backoff(
        self, mock_request, retry_sleep, retry_after
    ):
        mock_request.side_effect = [_status(503, headers={"Retry-After": retry_after}), _ok()]

        TangoClient(api_key="k").list_agencies()

        retry_sleep.assert_called_once_with(0.25)
