"""Each scalar parser takes every form prod sends for its concept and rejects anything else."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from tango import TangoClient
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
