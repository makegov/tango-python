"""Tests for the shaping params (`shape`, `flat`, `flat_lists`, `joiner`) every shaped route takes."""

from unittest.mock import Mock, patch

import httpx
import pytest

from tango import ShapeConfig, TangoClient
from tango.exceptions import TangoValidationError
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
    ("list_agencies", (), "code,name"),
    ("list_offices", (), "office_code,office_name"),
    ("get_office", ("4732FA",), "code,name"),
    ("list_departments", (), "code,name"),
    ("get_department", ("047",), "code,name"),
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

    @pytest.mark.parametrize("joiner", ["_", "", "x", "_1", "date"])
    @pytest.mark.parametrize(("method", "args", "shape"), JOINER_ROUTES)
    @patch("tango.client.httpx.Client.request")
    def test_a_joiner_that_can_sit_inside_a_field_name_is_refused(
        self, mock_request, method, args, shape, joiner
    ):
        _mock(mock_request, method)

        with pytest.raises(TangoValidationError, match="can occur inside a field name"):
            _call(method, args, shape, flat=True, joiner=joiner)

        mock_request.assert_not_called()

    @pytest.mark.parametrize(("method", "args", "shape"), JOINER_ROUTES)
    @patch("tango.client.httpx.Client.request")
    def test_a_custom_joiner_without_flat_is_refused(self, mock_request, method, args, shape):
        with pytest.raises(TangoValidationError, match="only applies with flat=True"):
            _call(method, args, shape, joiner="__")

        mock_request.assert_not_called()

    @pytest.mark.parametrize("joiner", ["/", "::", "__", "-_-"])
    @patch("tango.client.httpx.Client.request")
    def test_a_joiner_no_field_name_holds_unflattens_the_row(self, mock_request, joiner):
        _mock(mock_request, "list_contracts")
        mock_request.return_value.json.return_value = {
            **LIST_PAGE,
            "results": [{"award_date": "2026-01-02", f"recipient{joiner}uei": "ABC123DEF456"}],
        }

        rows = TangoClient(api_key="k").list_contracts(shape="", flat=True, joiner=joiner).results

        assert rows == [{"award_date": "2026-01-02", "recipient": {"uei": "ABC123DEF456"}}]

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
            ("list_agencies", (), "/api/agencies/"),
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

    @pytest.mark.parametrize(
        ("method", "route"),
        [("get_office", "/api/offices/4732FA/"), ("get_department", "/api/departments/4732FA/")],
    )
    @patch("tango.client.httpx.Client.request")
    def test_detail_shape_params_go_out_and_the_dict_comes_back_as_sent(
        self, mock_request, method, route
    ):
        _mock(mock_request, method)
        body = {"code": "4732FA", "agency.name": "Federal Acquisition Service"}
        mock_request.return_value.json.return_value = body
        client = TangoClient(api_key="k")

        getattr(client, method)("4732FA")
        default = mock_request.call_args.kwargs["params"]
        result = getattr(client, method)("4732FA", shape="code,agency(name)", flat=True)

        assert mock_request.call_args.kwargs["url"].endswith(route)
        assert default == {}
        assert mock_request.call_args.kwargs["params"] == {
            "shape": "code,agency(name)",
            "flat": "true",
        }
        assert result == body

    @patch("tango.client.httpx.Client.request")
    def test_list_agencies_rows_are_agencies_without_a_shape(self, mock_request):
        _mock(mock_request, "list_agencies")
        mock_request.return_value.json.return_value = {
            **LIST_PAGE,
            "count": 1,
            "results": [{"code": "4700", "name": "General Services Administration"}],
        }

        rows = TangoClient(api_key="k").list_agencies().results

        assert isinstance(rows[0], Agency)
        assert rows[0].code == "4700"

    @patch("tango.client.httpx.Client.request")
    def test_list_agencies_rows_are_unflattened_dicts_with_a_shape(self, mock_request):
        _mock(mock_request, "list_agencies")
        mock_request.return_value.json.return_value = {
            **LIST_PAGE,
            "count": 1,
            "results": [{"code": "4700", "department.name": "General Services Administration"}],
        }

        rows = TangoClient(api_key="k").list_agencies(shape="code,department(name)", flat=True)

        assert rows.results == [
            {"code": "4700", "department": {"name": "General Services Administration"}}
        ]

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
    def test_get_agency_unflattens_a_flat_payload_without_a_shape(self, mock_request):
        _mock(mock_request, "get_agency")
        mock_request.return_value.json.return_value = {
            "code": "4700",
            "name": "General Services Administration",
            "department__name": "General Services Administration",
            "department__code": 47,
        }

        agency = TangoClient(api_key="k").get_agency("4700", flat=True, joiner="__")

        assert mock_request.call_args.kwargs["params"] == {"flat": "true", "joiner": "__"}
        assert isinstance(agency, Agency)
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

    @patch("tango.client.httpx.Client.request")
    def test_get_agency_returns_the_api_default_dict_with_an_empty_shape(self, mock_request):
        _mock(mock_request, "get_agency")
        body = {"code": "4700", "name": "General Services Administration", "abbreviation": "GSA"}
        mock_request.return_value.json.return_value = body

        agency = TangoClient(api_key="k").get_agency("4700", shape="")

        assert mock_request.call_args.kwargs["params"] == {}
        assert agency == body

    @patch("tango.client.httpx.Client.request")
    def test_business_types_are_dicts_with_an_empty_shape(self, mock_request):
        _mock(mock_request, "list_business_types")
        row = {"name": "Woman Owned Small Business", "code": "A2"}
        mock_request.return_value.json.return_value = {**LIST_PAGE, "count": 1, "results": [row]}

        page = TangoClient(api_key="k").list_business_types(shape="")

        assert page.results == [row]


_OMITTED = object()

MODE_ROUTES = [
    ("list_contracts", (), ShapeConfig.CONTRACTS_MINIMAL),
    ("get_contract", ("CONT_AWD_1",), ShapeConfig.CONTRACTS_MINIMAL),
]

MODE_CASES = [
    pytest.param(_OMITTED, _OMITTED, "preset", id="unset-mode-no-shape"),
    pytest.param("minimal", _OMITTED, "preset", id="minimal-no-shape"),
    pytest.param("api_default", _OMITTED, None, id="api-default-no-shape"),
    pytest.param("minimal", "key,piid", "key,piid", id="minimal-explicit-shape"),
    pytest.param("api_default", "key,piid", "key,piid", id="api-default-explicit-shape"),
    pytest.param("minimal", "", None, id="minimal-explicit-api-default"),
    pytest.param("api_default", "", None, id="api-default-explicit-api-default"),
]

WIDE_ROW = {"key": "CONT_AWD_1", "piid": "P1", "obligated": "12.50", "not_in_any_preset": True}


def _client(mode):
    if mode is _OMITTED:
        return TangoClient(api_key="k")
    return TangoClient(api_key="k", default_shape_mode=mode)


class TestDefaultShapeMode:
    def test_the_mode_defaults_to_minimal(self):
        assert TangoClient(api_key="k").default_shape_mode == "minimal"

    def test_an_unknown_mode_is_refused(self):
        with pytest.raises(ValueError, match="default_shape_mode"):
            TangoClient(api_key="k", default_shape_mode="everything")

    @pytest.mark.parametrize(("method", "args", "preset"), MODE_ROUTES)
    @pytest.mark.parametrize(("mode", "shape", "expected"), MODE_CASES)
    @patch("tango.client.httpx.Client.request")
    def test_the_sent_shape_follows_the_mode_unless_the_call_names_one(
        self, mock_request, mode, shape, expected, method, args, preset
    ):
        _mock(mock_request, method)
        kwargs = {} if shape is _OMITTED else {"shape": shape}

        getattr(_client(mode), method)(*args, **kwargs)

        sent = mock_request.call_args.kwargs["params"] or {}
        assert sent.get("shape") == (preset if expected == "preset" else expected)

    @pytest.mark.parametrize(
        ("mode", "shape"),
        [
            pytest.param("api_default", _OMITTED, id="api-default-no-shape"),
            pytest.param("minimal", "", id="minimal-explicit-api-default"),
        ],
    )
    @patch("tango.client.httpx.Client.request")
    def test_the_api_default_payload_comes_back_whole(self, mock_request, mode, shape):
        kwargs = {} if shape is _OMITTED else {"shape": shape}
        client = _client(mode)
        _mock(mock_request, "list_contracts")
        mock_request.return_value.json.return_value = {
            "count": 1,
            "next": None,
            "results": [dict(WIDE_ROW)],
        }
        rows = client.list_contracts(**kwargs).results
        mock_request.return_value.json.return_value = dict(WIDE_ROW)
        detail = client.get_contract("CONT_AWD_1", **kwargs)

        assert rows == [WIDE_ROW]
        assert detail == WIDE_ROW

    @patch("tango.client.httpx.Client.request")
    def test_an_iterator_follows_the_mode(self, mock_request):
        _mock(mock_request, "list_contracts")
        mock_request.return_value.json.return_value = {
            "count": 1,
            "next": None,
            "results": [dict(WIDE_ROW)],
        }

        rows = list(_client("api_default").iterate_contracts())

        assert "shape" not in mock_request.call_args.kwargs["params"]
        assert rows == [WIDE_ROW]


NO_SHAPE_CASES = [
    pytest.param("api_default", _OMITTED, id="api-default-no-shape"),
    pytest.param("minimal", "", id="minimal-explicit-api-default"),
]

FLAT_ROUTES = [
    ("list_contracts", ()),
    ("get_contract", ("CONT_AWD_1",)),
    ("list_assistance_grants", ()),
]


class TestFlatWithoutAShape:
    @pytest.mark.parametrize(("method", "args"), FLAT_ROUTES)
    @pytest.mark.parametrize(("mode", "shape"), NO_SHAPE_CASES)
    @patch("tango.client.httpx.Client.request")
    def test_flat_and_a_custom_joiner_go_out(self, mock_request, mode, shape, method, args):
        _mock(mock_request, method)
        kwargs = {} if shape is _OMITTED else {"shape": shape}

        getattr(_client(mode), method)(*args, flat=True, joiner="__", **kwargs)

        params = mock_request.call_args.kwargs["params"]
        assert "shape" not in params
        assert params["flat"] == "true"
        assert params["joiner"] == "__"
        assert "flat_lists" not in params

    @pytest.mark.parametrize(("method", "args"), FLAT_ROUTES)
    @pytest.mark.parametrize(("mode", "shape"), NO_SHAPE_CASES)
    @patch("tango.client.httpx.Client.request")
    def test_flat_lists_goes_out(self, mock_request, mode, shape, method, args):
        _mock(mock_request, method)
        kwargs = {} if shape is _OMITTED else {"shape": shape}

        getattr(_client(mode), method)(*args, flat_lists=True, **kwargs)

        params = mock_request.call_args.kwargs["params"]
        assert "shape" not in params
        assert params["flat_lists"] == "true"
        assert "flat" not in params
        assert "joiner" not in params

    @pytest.mark.parametrize(("mode", "shape"), NO_SHAPE_CASES)
    @patch("tango.client.httpx.Client.request")
    def test_a_flat_default_payload_comes_back_nested(self, mock_request, mode, shape):
        kwargs = {} if shape is _OMITTED else {"shape": shape}
        flat_row = {"key": "CONT_AWD_1", "recipient__display_name": "Acme", "recipient__uei": "U1"}
        nested_row = {"key": "CONT_AWD_1", "recipient": {"display_name": "Acme", "uei": "U1"}}
        client = _client(mode)
        _mock(mock_request, "list_contracts")
        mock_request.return_value.json.return_value = {
            "count": 1,
            "next": None,
            "results": [dict(flat_row)],
        }
        rows = client.list_contracts(flat=True, joiner="__", **kwargs).results
        mock_request.return_value.json.return_value = dict(flat_row)
        detail = client.get_contract("CONT_AWD_1", flat=True, joiner="__", **kwargs)

        assert rows == [nested_row]
        assert detail == nested_row
