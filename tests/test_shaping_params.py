"""Tests for the shaping params (`shape`, `flat`, `flat_lists`, `joiner`) every shaped route takes."""

from unittest.mock import Mock, patch

import httpx
import pytest

from tango import TangoClient
from tango.models import Agency

LIST_PAGE = {"count": 0, "next": None, "previous": None, "results": []}

# (method, positional args, shape to pass: None keeps the method's own default shape)
JOINER_ROUTES = [
    ("list_contracts", (), None),
    ("list_entities", (), None),
    ("get_entity", ("UEI123",), None),
    ("list_forecasts", (), None),
    ("list_opportunities", (), None),
    ("list_notices", (), None),
    ("list_grants", (), None),
    ("list_organizations", (), None),
    ("get_organization", ("FH1",), None),
    ("list_protests", (), None),
    ("get_protest", ("P1",), None),
    ("list_subawards", (), None),
    ("get_contract_subawards", ("CONT_AWD_1",), None),
    ("list_entity_subawards", ("UEI123",), None),
    ("list_budget_accounts", (), None),
    ("list_contract_appeals", (), None),
    ("get_contract_appeal", ("A1",), None),
    ("list_federal_register_documents", (), None),
    ("get_federal_register_document", ("D1",), None),
    ("list_award_announcements", (), None),
    ("get_award_announcement", ("N1",), None),
    ("list_ebuy_requests", (), None),
    ("get_ebuy_request", ("RFQ1",), None),
    ("list_dibbs_rfqs", (), None),
    ("get_dibbs_rfq", ("Q1",), None),
    ("list_dibbs_rfps", (), None),
    ("get_dibbs_rfp", ("R1",), None),
    ("list_dibbs_awards", (), None),
    ("get_dibbs_award", ("W1",), None),
    ("list_exclusions", (), None),
    ("get_exclusion", ("E1",), None),
    ("list_sbir_topics", (), None),
    ("get_sbir_topic", ("T1",), None),
    ("list_sbir_solicitations", (), None),
    ("get_sbir_solicitation", ("S1",), None),
    ("list_sled_opportunities", (), None),
    ("get_sled_opportunity", ("O1",), None),
    ("list_sled_forecasts", (), None),
    ("get_sled_forecast", ("F1",), None),
    ("list_assistance_listings", (), "number,title"),
    ("get_assistance_listing", ("10.001",), "number,title"),
    ("list_business_types", (), "name,code"),
    ("get_business_type", ("A6",), "name,code"),
    ("list_mas_sins", (), "sin,description"),
    ("get_mas_sin", ("54151S",), "sin,description"),
    ("list_naics", (), "code,description"),
    ("get_naics", ("541511",), "code,description"),
    ("list_psc", (), "code,description"),
    ("get_psc", ("D302",), "code,description"),
    ("get_agency", ("4700",), "code,name,department(name)"),
    ("list_offices", (), "office_code,office_name"),
    ("list_departments", (), "code,name"),
    ("list_entity_lcats", ("UEI123",), "uuid,labor_category"),
    ("list_idv_lcats", ("IDV1",), "uuid,labor_category"),
    ("get_contract", ("CONT_AWD_1",), None),
    ("list_idvs", (), None),
    ("get_idv", ("IDV1",), None),
    ("list_idv_awards", ("IDV1",), None),
    ("list_idv_child_idvs", ("IDV1",), None),
    ("list_otas", (), None),
    ("get_ota", ("OTA1",), None),
    ("list_otidvs", (), None),
    ("get_otidv", ("OTIDV1",), None),
    ("list_otidv_awards", ("OTIDV1",), None),
    ("get_subaward", ("SUB1",), None),
    ("list_assistance_grants", (), None),
    ("get_assistance_grant", ("ASST1",), None),
    ("list_gsa_elibrary_contracts", (), None),
    ("get_gsa_elibrary_contract", ("G1",), None),
    ("list_itdashboard_investments", (), None),
    ("get_itdashboard_investment", ("UII1",), None),
    ("list_vehicles", (), None),
    ("get_vehicle", ("V1",), None),
    ("list_vehicle_awardees", ("V1",), None),
    ("list_vehicle_orders", ("V1",), None),
    ("get_forecast", ("F1",), None),
    ("get_opportunity", ("O1",), None),
    ("get_notice", ("N1",), None),
    ("get_budget_account", ("B1",), None),
    ("get_grant", ("GR1",), None),
    ("list_entity_contracts", ("UEI123",), None),
    ("list_agency_awarding_contracts", ("4700",), None),
]


def _mock(mock_request, method):
    response = Mock()
    response.is_success = True
    response.status_code = 200
    response.headers = httpx.Headers({})
    response.json.return_value = dict(LIST_PAGE) if method.startswith("list_") else {}
    response.content = b"{}"
    mock_request.return_value = response


def _call(method, args, shape, **kwargs):
    if shape is not None:
        kwargs["shape"] = shape
    return getattr(TangoClient(api_key="k"), method)(*args, **kwargs)


class TestJoiner:
    @pytest.mark.parametrize(("method", "args", "shape"), JOINER_ROUTES)
    @patch("tango.client.httpx.Client.request")
    def test_a_custom_joiner_goes_out_with_flat(self, mock_request, method, args, shape):
        _mock(mock_request, method)

        _call(method, args, shape, flat=True, joiner="__")

        params = mock_request.call_args.kwargs["params"]
        assert params["flat"] == "true"
        assert params["joiner"] == "__"

    @pytest.mark.parametrize(("method", "args", "shape"), JOINER_ROUTES)
    @patch("tango.client.httpx.Client.request")
    def test_the_default_joiner_leaves_the_request_unchanged(
        self, mock_request, method, args, shape
    ):
        _mock(mock_request, method)

        _call(method, args, shape, flat=True)

        params = mock_request.call_args.kwargs["params"]
        assert params["flat"] == "true"
        assert "joiner" not in params

    @patch("tango.client.httpx.Client.request")
    def test_a_shaped_row_unflattens_on_the_callers_joiner(self, mock_request):
        response = Mock()
        response.is_success = True
        response.headers = httpx.Headers({})
        response.json.return_value = {
            "count": 1,
            "next": None,
            "results": [{"case_number": "B-1", "organization__office_name": "GSA FAS"}],
        }
        response.content = b"{}"
        mock_request.return_value = response

        rows = (
            TangoClient(api_key="k")
            .list_protests(shape="case_number,organization(office_name)", flat=True, joiner="__")
            .results
        )

        assert rows[0]["organization"]["office_name"] == "GSA FAS"


class TestShapingOnUnshapedMethods:
    @pytest.mark.parametrize(
        ("method", "args", "route"),
        [
            ("list_offices", (), "/api/offices/"),
            ("list_departments", (), "/api/departments/"),
            ("list_entity_lcats", ("UEI123",), "/api/entities/UEI123/lcats/"),
            ("list_idv_lcats", ("IDV1",), "/api/idvs/IDV1/lcats/"),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_shape_params_go_out_and_are_omitted_by_default(
        self, mock_request, method, args, route
    ):
        _mock(mock_request, method)
        client = TangoClient(api_key="k")

        getattr(client, method)(*args)
        default = mock_request.call_args.kwargs["params"]
        getattr(client, method)(*args, shape="a,b(c)", flat=True, flat_lists=True)

        assert mock_request.call_args.kwargs["url"].endswith(route)
        assert default == {"page": 1, "limit": 25}
        assert mock_request.call_args.kwargs["params"] == {
            "page": 1,
            "limit": 25,
            "shape": "a,b(c)",
            "flat": "true",
            "flat_lists": "true",
        }

    @patch("tango.client.httpx.Client.request")
    def test_get_agency_returns_an_agency_without_a_shape(self, mock_request):
        _mock(mock_request, "get_agency")
        mock_request.return_value.json.return_value = {
            "code": "4700",
            "name": "General Services Administration",
            "abbreviation": "GSA",
            "department": {"name": "General Services Administration", "code": 47},
        }

        agency = TangoClient(api_key="k").get_agency("4700")

        assert mock_request.call_args.kwargs["params"] == {}
        assert isinstance(agency, Agency)
        assert agency.abbreviation == "GSA"
        assert agency.department is not None and agency.department.code == "47"

    @patch("tango.client.httpx.Client.request")
    def test_get_agency_returns_the_shaped_dict_with_a_shape(self, mock_request):
        _mock(mock_request, "get_agency")
        mock_request.return_value.json.return_value = {
            "code": "4700",
            "department.name": "General Services Administration",
            "department.website": "https://www.gsa.gov",
        }

        agency = TangoClient(api_key="k").get_agency(
            "4700", shape="code,department(name,website)", flat=True
        )

        assert mock_request.call_args.kwargs["params"] == {
            "shape": "code,department(name,website)",
            "flat": "true",
        }
        assert agency == {
            "code": "4700",
            "department": {
                "name": "General Services Administration",
                "website": "https://www.gsa.gov",
            },
        }
