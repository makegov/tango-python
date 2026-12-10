"""The reference-data routes return typed records when no shape goes out, and the API's dicts when one does."""

from datetime import date
from decimal import Decimal
from typing import Any
from unittest.mock import Mock, patch

import pytest

from tango import (
    PSC,
    AssistanceListing,
    BusinessType,
    Department,
    Lcat,
    MasSin,
    Naics,
    Office,
    TangoClient,
)
from tango.models import Agency
from tango.shapes import ShapedModel

DEPARTMENT = {
    "code": 97,
    "name": "DEPT OF DEFENSE",
    "abbreviation": "DOD",
    "cgac": None,
    "description": "",
    "congressional_justification": "https://comptroller.defense.gov/",
    "website": "https://www.defense.gov/",
}
ROWS: dict[str, dict[str, Any]] = {
    "naics": {
        "code": 541511,
        "description": "Custom Computer Programming Services",
        "size_standards": {"employee_limit": None, "revenue_limit": 34000000},
    },
    "psc": {
        "code": "D302",
        "parent": "D3",
        "category": "Service",
        "level_1_category_code": 7,
        "current": {"name": "IT SYSTEMS DEVELOPMENT", "start_date": "2011-10-01"},
    },
    "business_types": {"code": "A6", "name": "SBA Certified 8(a) Program Participant"},
    "departments": DEPARTMENT,
    "offices": {
        "code": "47QTCA",
        "name": "GSA FAS",
        "agency": {"code": "4732", "name": "FEDERAL ACQUISITION SERVICE"},
        "department": DEPARTMENT,
    },
    "mas_sins": {
        "sin": "54151S",
        "title": "Information Technology Professional Services",
        "naics_codes": ["541511", "541512"],
        "expiration_date": "2030-09-30",
        "olm": True,
    },
    "assistance_listings": {
        "number": "10.001",
        "title": "Agricultural Research",
        "published_date": "2003-01-01",
    },
    "lcats": {
        "uuid": "b1d3",
        "labor_category": "Program Manager",
        "current_price": 182.35,
        "min_years_experience": 10,
        "contract_start": "2021-03-01",
        "business_size": {"code": "S", "description": "Small"},
        "idv": {"key": "CONT_IDV_47QTCA21D001", "piid": "47QTCA21D001", "award_date": "2021-03-01"},
        "recipient": {"uei": "ABCDEFGHJK12", "display_name": "ACME"},
    },
}
LISTS = [
    ("list_naics", (), "naics", Naics),
    ("list_psc", (), "psc", PSC),
    ("list_business_types", (), "business_types", BusinessType),
    ("list_departments", (), "departments", Department),
    ("list_offices", (), "offices", Office),
    ("list_mas_sins", (), "mas_sins", MasSin),
    ("list_assistance_listings", (), "assistance_listings", AssistanceListing),
    ("list_entity_lcats", ("ABCDEFGHJK12",), "lcats", Lcat),
    ("list_idv_lcats", ("CONT_IDV_1",), "lcats", Lcat),
]
GETS = [
    ("get_naics", "541511", "naics", Naics),
    ("get_psc", "D302", "psc", PSC),
    ("get_business_type", "A6", "business_types", BusinessType),
    ("get_department", "097", "departments", Department),
    ("get_office", "47QTCA", "offices", Office),
    ("get_mas_sin", "54151S", "mas_sins", MasSin),
    ("get_assistance_listing", "10.001", "assistance_listings", AssistanceListing),
]


def _respond(mock_request: Mock, payload: Any) -> None:
    response = Mock()
    response.is_success = True
    response.status_code = 200
    response.json.return_value = payload
    response.content = b"{}"
    response.headers = {}
    mock_request.return_value = response


def _page(row: dict[str, Any]) -> dict[str, Any]:
    return {"count": 1, "next": None, "previous": None, "results": [row]}


@patch("tango.client.httpx.Client.request")
class TestReferenceRecords:
    @pytest.mark.parametrize(("method", "args", "row", "record"), LISTS)
    def test_list_rows_are_records_with_every_key_sent(
        self, mock_request, method, args, row, record
    ):
        sent = {**ROWS[row], "unlisted": "kept"}
        _respond(mock_request, _page(sent))

        result = getattr(TangoClient(api_key="k"), method)(*args).results[0]

        assert isinstance(result, record)
        assert result["unlisted"] == "kept"

    @pytest.mark.parametrize(("method", "code", "row", "record"), GETS)
    def test_get_returns_a_record(self, mock_request, method, code, row, record):
        _respond(mock_request, ROWS[row])

        assert isinstance(getattr(TangoClient(api_key="k"), method)(code), record)

    @pytest.mark.parametrize(("method", "code", "row", "record"), GETS)
    def test_a_shape_returns_the_dict_sent(self, mock_request, method, code, row, record):
        _respond(mock_request, ROWS[row])

        result = getattr(TangoClient(api_key="k"), method)(code, shape="code")

        assert type(result) is dict
        assert result == ROWS[row]

    def test_fields_decode_to_their_types(self, mock_request):
        client = TangoClient(api_key="k")
        _respond(mock_request, ROWS["naics"])
        naics = client.get_naics("541511")
        _respond(mock_request, ROWS["mas_sins"])
        sin = client.get_mas_sin("54151S")
        _respond(mock_request, _page(ROWS["lcats"]))
        lcat = client.list_entity_lcats("ABCDEFGHJK12").results[0]

        assert naics.code == "541511"
        assert naics.size_standards.revenue_limit == Decimal("34000000")
        assert sin.expiration_date == date(2030, 9, 30)
        assert lcat.current_price == Decimal("182.35")
        assert lcat.contract_start == date(2021, 3, 1)
        assert lcat.idv.award_date == date(2021, 3, 1)
        assert lcat.business_size.code == "S"

    def test_a_flat_default_is_unflattened_before_it_decodes(self, mock_request):
        _respond(mock_request, _page({"code": "541511", "size_standards.revenue_limit": 34000000}))

        row = TangoClient(api_key="k").list_naics(flat=True).results[0]

        assert row.size_standards.revenue_limit == Decimal("34000000")

    def test_a_department_carries_all_seven_fields(self, mock_request):
        _respond(mock_request, DEPARTMENT)

        department = TangoClient(api_key="k").get_department("097")

        assert department.code == "97"
        assert department.abbreviation == "DOD"
        assert department.website == "https://www.defense.gov/"
        assert department.congressional_justification == "https://comptroller.defense.gov/"

    def test_an_agencys_department_is_the_same_record(self, mock_request):
        _respond(mock_request, {"code": "9700", "name": "DOD", "department": DEPARTMENT})

        agency = TangoClient(api_key="k").get_agency("9700")

        assert isinstance(agency, Agency)
        assert isinstance(agency.department, Department)
        assert agency.department.code == "97"
        assert agency.department.website == "https://www.defense.gov/"

    def test_an_offices_department_decodes_as_a_record(self, mock_request):
        _respond(mock_request, ROWS["offices"])

        office = TangoClient(api_key="k").get_office("47QTCA")

        assert isinstance(office.department, ShapedModel)
        assert office.department.code == "97"
        assert office.agency.name == "FEDERAL ACQUISITION SERVICE"
