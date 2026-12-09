"""Tests for `TangoClient`'s HTTP layer: client options, request encoding, and how transport failures surface."""

from unittest.mock import Mock, patch

import httpx
import pytest

from tango import TangoClient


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
