"""Tests for the `iterate_*` methods, which page through a list by following each response's `next`."""

import inspect
import typing
from unittest.mock import Mock, patch

import httpx
import pytest

from tango import PaginatedResponse, SearchFilters, TangoClient
from tango.exceptions import TangoValidationError


def _paged_lists():
    """Every `list_*`/`get_*` method that returns a `PaginatedResponse`, with the param it pages by."""
    found = []
    for name, method in inspect.getmembers(TangoClient, inspect.isfunction):
        if not name.startswith(("list_", "get_")):
            continue
        signature = inspect.signature(method)
        returned = signature.return_annotation
        base = typing.get_origin(returned) or returned
        if isinstance(base, type) and issubclass(base, PaginatedResponse):
            found.append((name, "cursor" if "cursor" in signature.parameters else "page"))
    return found


PAGED_LISTS = _paged_lists()


def _page(results, next_url=None):
    response = Mock()
    response.is_success = True
    response.status_code = 200
    response.headers = httpx.Headers({})
    response.json.return_value = {
        "count": 99,
        "next": next_url,
        "previous": None,
        "results": results,
    }
    response.content = b"{}"
    return response


def _sent_params(mock_request):
    return [call.kwargs["params"] for call in mock_request.call_args_list]


class TestIteratorSurface:
    def test_the_client_has_the_paged_lists_it_should(self):
        names = {name for name, _ in PAGED_LISTS}

        assert len(PAGED_LISTS) >= 77
        assert {"list_contracts", "list_webhook_alerts", "list_subgrants"} <= names

    @pytest.mark.parametrize(("list_method", "paging"), PAGED_LISTS)
    def test_every_paged_list_has_an_iterator_with_its_arguments(self, list_method, paging):
        iterator = "iterate_" + list_method.removeprefix("list_").removeprefix("get_")
        iterate = getattr(TangoClient, iterator)
        listed = inspect.signature(getattr(TangoClient, list_method))

        assert list(inspect.signature(iterate).parameters) == list(listed.parameters)
        assert paging in listed.parameters
        assert iterate.__name__ == iterator

    def test_no_iterator_lacks_a_paged_list(self):
        iterators = {name for name in dir(TangoClient) if name.startswith("iterate_")}
        expected = {
            "iterate_" + name.removeprefix("list_").removeprefix("get_") for name, _ in PAGED_LISTS
        }

        assert iterators == expected


class TestPageIterators:
    @patch("tango.client.httpx.Client.request")
    def test_follows_next_by_page_number_and_keeps_the_callers_args(self, mock_request):
        mock_request.side_effect = [
            _page(
                [{"code": "1"}], "https://tango.makegov.com/api/agencies/?limit=2&page=2&search=def"
            ),
            _page(
                [{"code": "2"}], "https://tango.makegov.com/api/agencies/?limit=2&page=3&search=def"
            ),
            _page([{"code": "3"}]),
        ]

        rows = list(TangoClient(api_key="k").iterate_agencies(limit=2, search="def"))

        assert [row.code for row in rows] == ["1", "2", "3"]
        assert _sent_params(mock_request) == [
            {"page": 1, "limit": 2, "search": "def"},
            {"page": 2, "limit": 2, "search": "def"},
            {"page": 3, "limit": 2, "search": "def"},
        ]

    @patch("tango.client.httpx.Client.request")
    def test_starts_from_the_callers_page(self, mock_request):
        mock_request.side_effect = [
            _page([{"code": "5"}], "https://tango.makegov.com/api/departments/?page=6"),
            _page([{"code": "6"}]),
        ]

        rows = list(TangoClient(api_key="k").iterate_departments(5))

        assert [row["code"] for row in rows] == ["5", "6"]
        assert [p["page"] for p in _sent_params(mock_request)] == [5, 6]

    @patch("tango.client.httpx.Client.request")
    def test_a_keyword_only_page_route_pages_too(self, mock_request):
        mock_request.side_effect = [
            _page(
                [{"tas": "a"}], "https://tango.makegov.com/api/budget/accounts/7/quarters/?page=2"
            ),
            _page([{"tas": "b"}]),
        ]

        rows = list(TangoClient(api_key="k").iterate_budget_account_quarters(7, tas="012"))

        assert [row["tas"] for row in rows] == ["a", "b"]
        assert _sent_params(mock_request) == [
            {"limit": 25, "tas": "012"},
            {"limit": 25, "page": 2, "tas": "012"},
        ]

    @patch("tango.client.httpx.Client.request")
    def test_webhook_alerts_page_with_page_size(self, mock_request):
        alert = {"alert_id": "a-1", "name": "n", "query_type": "contract", "filters": {}}
        mock_request.side_effect = [
            _page([alert], "https://tango.makegov.com/api/webhooks/alerts/?page=2&page_size=1"),
            _page([alert]),
        ]

        rows = list(TangoClient(api_key="k").iterate_webhook_alerts(page_size=1))

        assert len(rows) == 2
        assert _sent_params(mock_request) == [
            {"page": 1, "page_size": 1},
            {"page": 2, "page_size": 1},
        ]

    @patch("tango.client.httpx.Client.request")
    def test_stops_when_next_carries_no_page(self, mock_request):
        mock_request.side_effect = [
            _page([{"code": "1"}], "https://tango.makegov.com/api/agencies/")
        ]

        assert len(list(TangoClient(api_key="k").iterate_agencies())) == 1
        assert mock_request.call_count == 1

    @patch("tango.client.httpx.Client.request")
    def test_stops_when_next_repeats_a_page(self, mock_request):
        looping = "https://tango.makegov.com/api/agencies/?page=2"
        mock_request.side_effect = [
            _page([{"code": "1"}], looping),
            _page([{"code": "2"}], looping),
        ]

        assert len(list(TangoClient(api_key="k").iterate_agencies())) == 2
        assert mock_request.call_count == 2

    @patch("tango.client.httpx.Client.request")
    def test_is_lazy(self, mock_request):
        mock_request.side_effect = [
            _page([{"code": "1"}, {"code": "2"}], "https://tango.makegov.com/api/agencies/?page=2"),
        ]

        first = next(TangoClient(api_key="k").iterate_agencies())

        assert first.code == "1"
        assert mock_request.call_count == 1


class TestCursorIterators:
    @patch("tango.client.httpx.Client.request")
    def test_follows_the_cursor_in_next_and_never_sends_page(self, mock_request):
        mock_request.side_effect = [
            _page(
                [{"key": "A"}],
                "https://tango.makegov.com/api/contracts/?cursor=WyJhIl0&limit=1&awarding_agency=4700",
            ),
            _page([{"key": "B"}]),
        ]

        rows = list(
            TangoClient(api_key="k").iterate_contracts(limit=1, shape="key", awarding_agency="4700")
        )

        assert [row["key"] for row in rows] == ["A", "B"]
        assert _sent_params(mock_request) == [
            {"limit": 1, "shape": "key", "awarding_agency": "4700"},
            {"limit": 1, "cursor": "WyJhIl0", "shape": "key", "awarding_agency": "4700"},
        ]

    @patch("tango.client.httpx.Client.request")
    def test_a_passthrough_filter_survives_every_page(self, mock_request):
        mock_request.side_effect = [
            _page([{"key": "A"}], "https://tango.makegov.com/api/idvs/IDV_1/awards/?cursor=c2"),
            _page([{"key": "B"}]),
        ]

        list(
            TangoClient(api_key="k").iterate_idv_awards(
                "IDV_1", shape="key", keyword="cloud", naics="541511"
            )
        )

        assert [p.get("search") for p in _sent_params(mock_request)] == ["cloud", "cloud"]
        assert [p.get("cursor") for p in _sent_params(mock_request)] == [None, "c2"]
        assert all("page" not in p for p in _sent_params(mock_request))

    @patch("tango.client.httpx.Client.request")
    def test_starts_from_the_callers_cursor(self, mock_request):
        mock_request.side_effect = [
            _page([{"key": "C"}], "https://tango.makegov.com/api/contracts/?cursor=WyJkIl0"),
            _page([{"key": "D"}]),
        ]

        rows = list(TangoClient(api_key="k").iterate_contracts(cursor="WyJjIl0", shape="key"))

        assert [row["key"] for row in rows] == ["C", "D"]
        assert [p.get("cursor") for p in _sent_params(mock_request)] == ["WyJjIl0", "WyJkIl0"]


class TestPassthroughCantSteerPaging:
    @pytest.mark.parametrize(
        ("iterator", "args", "kwargs"),
        [
            ("iterate_contracts", (), {"filters": {"cursor": "WyJhIl0"}}),
            ("iterate_contracts", (), {"filters": {"page": 2}}),
            ("iterate_idv_awards", ("IDV_1",), {"filters": {"cursor": "WyJhIl0"}}),
            ("iterate_idv_awards", ("IDV_1",), {"filters": {"limit": 5}}),
            ("iterate_entity_contracts", ("UEI123456789",), {"page": 2}),
            ("iterate_agency_funding_contracts", ("4700",), {"page": 2}),
            ("iterate_idv_child_idvs", ("IDV_1",), {"page": 2}),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_a_paging_param_in_the_passthrough_is_refused(
        self, mock_request, iterator, args, kwargs
    ):
        mock_request.return_value = _page([{"key": "A"}], "https://tango.makegov.com/x/?cursor=c2")

        with pytest.raises(TangoValidationError, match="can't take `(page|cursor|limit)`"):
            next(getattr(TangoClient(api_key="k"), iterator)(*args, **kwargs))

        mock_request.assert_not_called()

    @pytest.mark.parametrize("key", ["shape", "flat", "flat_lists", "joiner"])
    @patch("tango.client.httpx.Client.request")
    def test_a_shaping_param_in_the_passthrough_is_refused(self, mock_request, key):
        with pytest.raises(TangoValidationError, match=f"use its `{key}` argument"):
            TangoClient(api_key="k").list_contracts(filters={key: "x"})

        mock_request.assert_not_called()

    @patch("tango.client.httpx.Client.request")
    def test_a_filters_limit_sets_the_page_size_unless_limit_is_passed(self, mock_request):
        mock_request.return_value = _page([])
        client = TangoClient(api_key="k")

        client.list_contracts(filters=SearchFilters(limit=5))
        sent = mock_request.call_args.kwargs["params"]["limit"]

        assert sent == 5
        with pytest.raises(TangoValidationError, match="got limit=10 and a `filters` limit of 5"):
            client.list_contracts(limit=10, filters=SearchFilters(limit=5))
