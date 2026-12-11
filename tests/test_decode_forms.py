"""Each scalar parser takes every form prod sends for its concept and rejects anything else."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from unittest.mock import Mock, patch

import pytest

from tango import AssistanceTransaction, AwardTransaction, TangoClient
from tango.exceptions import ModelInstantiationError
from tango.models import Vehicle
from tango.shapes.factory import (
    parse_bool,
    parse_date,
    parse_datetime,
    parse_decimal,
    parse_int,
    parse_json_object,
    parse_str,
)


@pytest.mark.parametrize(
    ("parser", "value", "expected"),
    [
        (parse_str, "0571", "0571"),
        (parse_str, 541511, "541511"),
        (parse_int, 12, 12),
        (parse_int, "2026", 2026),
        (parse_bool, True, True),
        (parse_bool, "Y", True),
        (parse_bool, "n", False),
        (parse_bool, "TRUE", True),
        (parse_bool, "false", False),
        (parse_decimal, 1250.5, Decimal("1250.5")),
        (parse_decimal, 400000, Decimal("400000")),
        (parse_decimal, "0", Decimal("0")),
        (parse_decimal, "0.00", Decimal("0.00")),
        (parse_decimal, "", None),
        (parse_date, "2001-05-01", date(2001, 5, 1)),
        (parse_date, "19980701", date(1998, 7, 1)),
        (
            parse_datetime,
            "2026-12-09T11:58:28+00:00",
            datetime(2026, 12, 9, 11, 58, 28, tzinfo=UTC),
        ),
        (
            parse_datetime,
            "2026-12-09T11:54:06.828000",
            datetime(2026, 12, 9, 11, 54, 6, 828000, tzinfo=UTC),
        ),
        (
            parse_datetime,
            "2025-11-04T09:49:05.248+00",
            datetime(2025, 11, 4, 9, 49, 5, 248000, tzinfo=UTC),
        ),
        (parse_datetime, "2026-12-09T11:58:28Z", datetime(2026, 12, 9, 11, 58, 28, tzinfo=UTC)),
        (
            parse_datetime,
            "2026-12-09T06:58:28-0500",
            datetime(2026, 12, 9, 11, 58, 28, tzinfo=UTC),
        ),
    ],
)
def test_each_form_prod_sends_parses_to_the_one_type(parser, value, expected):
    parsed = parser(value)

    assert parsed == expected
    assert type(parsed) is type(expected)


@pytest.mark.parametrize(
    ("parser", "value"),
    [
        (parse_str, 1.5),
        (parse_str, True),
        (parse_int, "12.5"),
        (parse_int, False),
        (parse_bool, "E"),
        (parse_bool, 1),
        (parse_decimal, "$1,250,000.00"),
        (parse_decimal, "NaN"),
        (parse_decimal, True),
        (parse_date, "15/01/2024"),
        (parse_datetime, "Dec 01, 2026 12:00:00 AM EST"),
    ],
)
def test_a_form_outside_the_concept_raises(parser, value):
    with pytest.raises(ValueError, match="expected"):
        parser(value)


def test_json_text_holding_an_object_parses_and_other_text_stays():
    assert parse_json_object('{"office_code": "CL000"}') == {"office_code": "CL000"}
    assert parse_json_object("SBA") == "SBA"
    assert parse_json_object("{not json") == "{not json"


def test_a_vehicles_offices_sent_as_json_text_decode_like_objects():
    office = {
        "agency_code": None,
        "agency_name": None,
        "office_code": "CL000",
        "office_name": None,
        "department_code": "047",
        "department_name": None,
    }
    row = {
        "uuid": "V-1",
        "agency_details": {"awarding_office": json.dumps(office), "funding_office": None},
    }

    decoded = TangoClient(api_key="k")._parse_response_with_shape(
        row, "uuid,agency_details(*)", Vehicle
    )

    assert decoded["agency_details"]["awarding_office"]["office_code"] == "CL000"
    assert decoded["agency_details"]["awarding_office"]["department_code"] == "047"


def test_a_list_field_sent_a_scalar_raises_naming_it():
    from tango.models import Entity

    with pytest.raises(ModelInstantiationError, match="naics_small_codes"):
        TangoClient(api_key="k")._parse_response_with_shape(
            {"uei": "U1", "naics_small_codes": "541511"}, "uei,naics_small_codes", Entity
        )


def _respond(payload):
    response = Mock()
    response.is_success = True
    response.status_code = 200
    response.json.return_value = payload
    response.content = b"{}"
    response.headers = {}
    return response


SNAPSHOT_ROW = {
    "action_type": None,
    "modification_number": "0",
    "transaction_date": "2009-03-16",
    "transaction_number": "0",
    "created_by": "contracting.officer",
    "created_date": "2009-03-16",
    "last_modified_by": "contracting.officer",
    "last_modified_date": "2009-03-17 09:14:02",
    "current_completion_date": "2009-09-30",
    "ultimate_completion_date": "2009-09-30",
    "last_date_to_order": None,
    "obligated": 12500.5,
    "base_and_all_options_value": 12500.5,
    "base_and_exercised_options_value": 12500.5,
    "total_estimated_order_value": None,
    "non_governmental_dollars": None,
    "undefinitized_action": "X",
    "contingency_humanitarian_or_peacekeeping_operation": "X",
    "purchase_card_as_payment_method": "N",
    "description": "PURCHASE ORDER",
    "domestic_or_foreign_entity": None,
    "approved_by": "contracting.officer",
    "approval_date": "2009-03-16",
    "status": "F",
    "closed_status": "Y",
    "closed_by": "closeout.specialist",
    "closed_date": "2011-02-01",
}


def test_an_idvs_child_awards_send_their_transaction_snapshots_typed():
    payload = {
        "count": 1,
        "next": None,
        "previous": None,
        "results": [
            {
                "key": "IDV-1",
                "awards": [{"key": "CONT-1", "transactions": [SNAPSHOT_ROW]}],
            }
        ],
    }
    with patch("tango.client.httpx.Client.request", return_value=_respond(payload)):
        page = TangoClient(api_key="k").list_idvs(shape="key,awards(key,transactions)")

    [transaction] = page.results[0]["awards"][0]["transactions"]
    assert set(transaction) == set(SNAPSHOT_ROW)
    assert transaction.get_type_name() == f"{AwardTransaction.__name__}Shaped"
    assert transaction["obligated"] == Decimal("12500.5")
    assert transaction["created_date"] == date(2009, 3, 16)
    assert transaction["last_modified_date"] == datetime(2009, 3, 17, 9, 14, 2, tzinfo=UTC)
    assert transaction["purchase_card_as_payment_method"] is False
    assert transaction["closed_status"] is True
    assert transaction["transaction_number"] == "0"


def test_an_assistance_awards_bare_transactions_leaf_decodes_its_integer_fiscal_year():
    row = {
        "key": "ASST_NON_1",
        "transactions": [
            {
                "key": "ASST_TX_1",
                "modification_number": None,
                "transaction_date": "2026-10-15",
                "action_type": "A",
                "obligated": 250000.0,
                "action_date_fiscal_year": 2027,
                "last_modified_date": "2026-10-16T08:00:00Z",
            }
        ],
    }
    payload = {"count": 1, "next": None, "previous": None, "results": [row]}
    with patch("tango.client.httpx.Client.request", return_value=_respond(payload)):
        page = TangoClient(api_key="k").list_assistance_grants(shape="key,transactions")

    [transaction] = page.results[0]["transactions"]
    assert transaction.get_type_name() == f"{AssistanceTransaction.__name__}Shaped"
    assert transaction["action_date_fiscal_year"] == 2027
    assert transaction["obligated"] == Decimal("250000.0")
