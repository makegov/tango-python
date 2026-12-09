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
