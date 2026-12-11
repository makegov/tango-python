"""Tests for the per-route filters each list method sends under the API's own names."""

from unittest.mock import Mock, patch

import httpx
import pytest

from tango import TangoClient


def _mock(mock_request):
    response = Mock()
    response.is_success = True
    response.status_code = 200
    response.headers = httpx.Headers({})
    response.json.return_value = {"count": 0, "next": None, "previous": None, "results": []}
    response.content = b"{}"
    mock_request.return_value = response


def _sent(mock_request, method, *args, **kwargs):
    _mock(mock_request)
    getattr(TangoClient(api_key="k"), method)(*args, shape="", **kwargs)
    return mock_request.call_args.kwargs["params"]


SUBAWARD_FILTERS = {
    "award_key": "CONT_AWD_1",
    "awarding_agency": "4700",
    "fiscal_year": 2025,
    "fiscal_year_gte": 2020,
    "fiscal_year_lte": 2025,
    "funding_agency": "097",
    "prime_uei": "PRIME123UEI1",
    "recipient": "acme",
    "sub_uei": "SUB1234UEI12",
}


class TestIdentifierFilters:
    @pytest.mark.parametrize(
        ("method", "kwargs"),
        [
            ("list_contracts", {"key": "CONT_AWD_1|CONT_AWD_2"}),
            ("list_idvs", {"key": "CONT_IDV_1"}),
            ("list_otas", {"key": "OTA_1"}),
            ("list_otidvs", {"key": "OTIDV_1"}),
            ("list_forecasts", {"id": "123|456"}),
            ("list_opportunities", {"opportunity_id": "id1|id2"}),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_sent_under_the_api_name(self, mock_request, method, kwargs):
        params = _sent(mock_request, method, **kwargs)

        assert {k: params[k] for k in kwargs} == kwargs


class TestSubawardSubRouteFilters:
    @pytest.mark.parametrize(
        ("method", "parent", "route"),
        [
            ("get_contract_subawards", "CONT_AWD_1", "/api/contracts/CONT_AWD_1/subawards/"),
            ("list_entity_subawards", "UEI123", "/api/entities/UEI123/subawards/"),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_every_subaward_filter_goes_out(self, mock_request, method, parent, route):
        params = _sent(
            mock_request, method, parent, ordering="-last_modified_date", **SUBAWARD_FILTERS
        )

        assert mock_request.call_args.kwargs["url"].endswith(route)
        assert params == {
            "page": 1,
            "limit": 25,
            "ordering": "-last_modified_date",
            **SUBAWARD_FILTERS,
        }


class TestBudgetAccountInFilters:
    @patch("tango.client.httpx.Client.request")
    def test_in_filters_go_out_comma_joined(self, mock_request):
        params = _sent(
            mock_request,
            "list_budget_accounts",
            agency_code_in=["012", "097"],
            bea_category_in="mandatory,discretionary",
            bureau_name_icontains="forest",
            bureau_name_in=["Forest Service", "Farm Service Agency"],
            federal_account_symbol_in=["012-1106", "012-1115"],
            fiscal_year_in=[2024, 2025],
            subfunction_code_in=["302"],
            account_category_in=["budgetary", "credit_financing"],
        )

        assert {k: v for k, v in params.items() if "__" in k} == {
            "agency_code__in": "012,097",
            "bea_category__in": "mandatory,discretionary",
            "bureau_name__icontains": "forest",
            "bureau_name__in": "Forest Service,Farm Service Agency",
            "federal_account_symbol__in": "012-1106,012-1115",
            "fiscal_year__in": "2024,2025",
            "subfunction_code__in": "302",
            "account_category__in": "budgetary,credit_financing",
        }


AWARD_FILTERS = {
    "award_date": "2025-01-15",
    "award_date_gte": "2025-01-01",
    "award_date_lte": "2025-12-31",
    "awarding_agency": "4700",
    "expiring_gte": "2026-01-01",
    "expiring_lte": "2026-12-31",
    "fiscal_year": 2025,
    "fiscal_year_gte": 2024,
    "fiscal_year_lte": 2026,
    "funding_agency": "097",
    "piid": "47QTCA25D0001",
    "pop_start_date_gte": "2025-02-01",
    "pop_start_date_lte": "2025-03-01",
    "psc": "D302",
    "recipient": "acme",
    "search": "cloud",
    "uei": "ABCDEF123456",
}


class TestAwardSubRouteFilters:
    @patch("tango.client.httpx.Client.request")
    def test_idv_awards_send_every_filter_under_the_api_name(self, mock_request):
        extra = {
            "award_type": "C",
            "commercial_item_acquisition_procedures": "A|E",
            "naics": "541511",
            "obligated_gte": "1000",
            "obligated_lte": "50000",
            "ordering": "-award_date",
            "pop_end_date_gte": "2026-01-01",
            "pop_end_date_lte": "2026-06-30",
            "set_aside": "SBA",
            "solicitation_identifier": "SOL-1",
        }

        params = _sent(
            mock_request,
            "list_idv_awards",
            "IDV_1",
            award_key="CONT_AWD_9",
            **AWARD_FILTERS,
            **extra,
        )

        assert mock_request.call_args.kwargs["url"].endswith("/api/idvs/IDV_1/awards/")
        assert params == {"limit": 25, "key": "CONT_AWD_9", **AWARD_FILTERS, **extra}

    @patch("tango.client.httpx.Client.request")
    def test_idv_awards_named_filters_win_over_the_passthrough(self, mock_request):
        params = _sent(
            mock_request,
            "list_idv_awards",
            "IDV_1",
            filters={"naics_code": "111111", "keyword": "legacy"},
            naics="541511",
        )

        assert params["naics"] == "541511"
        assert params["search"] == "legacy"

    @patch("tango.client.httpx.Client.request")
    def test_child_idvs_send_every_filter_under_the_api_name(self, mock_request):
        extra = {
            "commercial_item_acquisition_procedures": "A",
            "idv_type": "B",
            "last_date_to_order_gte": "2027-01-01",
            "last_date_to_order_lte": "2028-01-01",
            "naics": "541511",
            "ordering": "-obligated",
            "set_aside": "8A",
        }

        params = _sent(
            mock_request, "list_idv_child_idvs", "IDV_1", idv_key="IDV_2", **AWARD_FILTERS, **extra
        )

        assert mock_request.call_args.kwargs["url"].endswith("/api/idvs/IDV_1/idvs/")
        assert params == {"limit": 25, "key": "IDV_2", **AWARD_FILTERS, **extra}

    @patch("tango.client.httpx.Client.request")
    def test_otidv_awards_send_every_filter_under_the_api_name(self, mock_request):
        extra = {"pop_end_date_gte": "2026-01-01", "pop_end_date_lte": "2026-06-30"}

        params = _sent(
            mock_request,
            "list_otidv_awards",
            "OTIDV_1",
            award_key="OTA_9",
            ordering="award_date",
            **AWARD_FILTERS,
            **extra,
        )

        assert mock_request.call_args.kwargs["url"].endswith("/api/otidvs/OTIDV_1/awards/")
        assert params == {
            "limit": 25,
            "ordering": "award_date",
            "key": "OTA_9",
            **AWARD_FILTERS,
            **extra,
        }


class TestSledOpportunitiesVerbose:
    @patch("tango.client.httpx.Client.request")
    def test_verbose_goes_out_only_when_asked(self, mock_request):
        default = _sent(mock_request, "list_sled_opportunities")
        verbose = _sent(mock_request, "list_sled_opportunities", verbose=True)

        assert "verbose" not in default
        assert verbose["verbose"] == "true"
