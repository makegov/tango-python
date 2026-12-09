"""Tests for `TangoClient`'s HTTP layer: client options, request encoding, and how transport failures surface."""

from unittest.mock import Mock, patch

import httpx
import pytest

from tango import TangoAPIError, TangoClient, TangoTimeoutError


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


class TestListEncoding:
    @pytest.mark.parametrize(
        ("params", "query"),
        [
            ({"set_aside": ["SBA", "8A"]}, "set_aside=SBA%7C8A"),
            ({"set_aside": ("SBA",)}, "set_aside=SBA"),
            ({"fiscal_year__in": [2024, 2025]}, "fiscal_year__in=2024%2C2025"),
            ({"group_by": ["agency", "department"]}, "group_by=agency%2Cdepartment"),
            ({"ordering": ["-award_date", "piid"]}, "ordering=-award_date%2Cpiid"),
            ({"set_aside": "SBA|8A"}, "set_aside=SBA%7C8A"),
            ({"search": "a,b"}, "search=a%2Cb"),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_lists_join_the_way_the_api_reads_them(self, mock_request, params, query):
        mock_request.return_value = _ok()

        TangoClient(api_key="k")._get("/api/contracts/", params)

        kwargs = mock_request.call_args.kwargs
        assert httpx.Request("GET", kwargs["url"], params=kwargs["params"]).url.query == (
            query.encode()
        )

    @patch("tango.client.httpx.Client.request")
    def test_a_list_reaches_the_wire_through_a_typed_filter(self, mock_request):
        mock_request.return_value = _ok()

        TangoClient(api_key="k").list_idvs(shape="", naics=["541511", "541512"])

        assert mock_request.call_args.kwargs["params"]["naics"] == "541511|541512"
