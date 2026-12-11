"""Objects the API serves inside a row decode to typed records, so their keys read as attributes."""

from decimal import Decimal
from typing import Any
from unittest.mock import Mock, patch

from tango import TangoClient


def _respond(mock_request: Mock, row: dict[str, Any]) -> None:
    response = Mock()
    response.is_success = True
    response.status_code = 200
    response.json.return_value = {"count": 1, "next": None, "previous": None, "results": [row]}
    response.content = b"{}"
    response.headers = {}
    mock_request.return_value = response


def _code(code: str) -> dict[str, str]:
    return {"code": code, "description": f"code {code}"}


@patch("tango.client.httpx.Client.request")
class TestTypedObjects:
    def test_otidv_awards_decode_as_otas(self, mock_request):
        _respond(
            mock_request,
            {
                "key": "OTA_1",
                "consortia": "Y",
                "non_governmental_dollars": "1250.50",
                "type_of_ot_agreement": _code("1"),
            },
        )

        row = (
            TangoClient(api_key="k")
            .list_otidv_awards(
                "OTIDV_1",
                shape="key,consortia,non_governmental_dollars,type_of_ot_agreement(code,description)",
            )
            .results[0]
        )

        assert row.consortia is True
        assert row.non_governmental_dollars == Decimal("1250.50")
        assert row.type_of_ot_agreement.code == "1"

    def test_award_competition_and_mandate_codes_are_records(self, mock_request):
        _respond(
            mock_request,
            {
                "key": "CONT_1",
                "competition": {
                    "contract_type": _code("J"),
                    "extent_competed": _code("A"),
                    "number_of_offers_received": None,
                },
                "legislative_mandates": {
                    "clinger_cohen_act_planning": _code("N"),
                    "labor_standards": _code("X"),
                    "employment_eligibility_verification": None,
                },
            },
        )

        row = (
            TangoClient(api_key="k")
            .list_contracts(
                shape="key,competition(contract_type,extent_competed,number_of_offers_received),"
                "legislative_mandates(clinger_cohen_act_planning,labor_standards,employment_eligibility_verification)"
            )
            .results[0]
        )

        assert row.competition.contract_type.code == "J"
        assert row.competition.extent_competed.description == "code A"
        assert row.legislative_mandates.clinger_cohen_act_planning.code == "N"
        assert row.legislative_mandates.labor_standards.code == "X"

    def test_vehicle_codes_are_records(self, mock_request):
        _respond(
            mock_request,
            {
                "uuid": "v1",
                "who_can_use": _code("M"),
                "vehicle_type": _code("IDIQ"),
                "type_of_idc": None,
            },
        )

        row = (
            TangoClient(api_key="k")
            .list_vehicles(shape="uuid,who_can_use,vehicle_type,type_of_idc")
            .results[0]
        )

        assert row.who_can_use.code == "M"
        assert row.vehicle_type.description == "code IDIQ"
        assert row.type_of_idc is None

    def test_federal_register_agencies_are_records(self, mock_request):
        _respond(
            mock_request,
            {
                "document_number": "2026-01234",
                "agencies": [
                    {
                        "id": 268,
                        "name": "Justice Department",
                        "slug": "justice-department",
                        "parent_id": None,
                    },
                    {"raw_name": "OFFICE OF THE SECRETARY"},
                ],
            },
        )

        row = (
            TangoClient(api_key="k")
            .list_federal_register_documents(shape="document_number,agencies")
            .results[0]
        )

        assert row.agencies[0].id == 268
        assert row.agencies[0].slug == "justice-department"
        assert row.agencies[1].raw_name == "OFFICE OF THE SECRETARY"

    def test_forecast_primary_contact_is_a_record(self, mock_request):
        _respond(
            mock_request,
            {
                "id": 7,
                "primary_contact": {"name": "Pat Doe", "email": "pat@example.gov", "phone": None},
            },
        )

        row = TangoClient(api_key="k").list_forecasts(shape="id,primary_contact").results[0]

        assert row.primary_contact.name == "Pat Doe"
        assert row.primary_contact.email == "pat@example.gov"

    def test_assistance_recipient_owner_and_business_types_are_records(self, mock_request):
        _respond(
            mock_request,
            {
                "key": "ASST_1",
                "recipient": {
                    "highest_owner": {"uei": "OWNER123UEI1", "legal_business_name": "PARENT CO"},
                    "business_types": [_code("A")],
                },
            },
        )

        row = (
            TangoClient(api_key="k")
            .list_assistance_grants(shape="key,recipient(highest_owner,business_types)")
            .results[0]
        )

        assert row.recipient.highest_owner.uei == "OWNER123UEI1"
        assert row.recipient.business_types[0].code == "A"

    def test_exclusion_addresses_and_references_are_records(self, mock_request):
        _respond(
            mock_request,
            {
                "uei": "EXCL123UEI12",
                "primary_address": {
                    "city": "Arlington",
                    "stateOrProvinceCode": "VA",
                    "zipCode": "22201",
                },
                "secondary_address": None,
                "references": {"exclusionName": "ACME HOLDINGS", "type": "Affiliate"},
            },
        )

        row = (
            TangoClient(api_key="k")
            .list_exclusions(shape="uei,primary_address,secondary_address,references")
            .results[0]
        )

        assert row.primary_address.stateOrProvinceCode == "VA"
        assert row.primary_address.zipCode == "22201"
        assert row.references.exclusionName == "ACME HOLDINGS"
        assert row.secondary_address is None
