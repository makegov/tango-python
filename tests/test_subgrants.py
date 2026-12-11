"""Tests for the subgrant endpoints (`/api/assistance/subgrants/` and its per-award and per-entity lists)."""

import inspect
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import pytest

from tango import ShapeConfig, Subgrant, TangoClient
from tango.exceptions import TangoValidationError
from tango.shapes.parser import ShapeParser

CONTRACT_PATH = Path(__file__).resolve().parents[1] / "contracts" / "filter_shape_contract.json"

# (method, parent arg, route, name of the report-key filter)
LISTS = [
    ("list_subgrants", None, "/api/assistance/subgrants/", "key"),
    (
        "list_assistance_grant_subgrants",
        "ASST_NON_1",
        "/api/assistance/grants/ASST_NON_1/subgrants/",
        "subgrant_key",
    ),
    (
        "list_assistance_loan_subgrants",
        "ASST_NON_1",
        "/api/assistance/loans/ASST_NON_1/subgrants/",
        "subgrant_key",
    ),
    (
        "list_assistance_direct_payment_subgrants",
        "ASST_NON_1",
        "/api/assistance/direct_payments/ASST_NON_1/subgrants/",
        "subgrant_key",
    ),
    (
        "list_assistance_other_subgrants",
        "ASST_NON_1",
        "/api/assistance/other/ASST_NON_1/subgrants/",
        "subgrant_key",
    ),
    ("list_entity_subgrants", "UEI123456789", "/api/entities/UEI123456789/subgrants/", "key"),
]

CONTRACT = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))

# The contract publishes one per-award subgrant entry; the four per-award routes share its viewset.
CONTRACT_ENTRY = {
    "list_subgrants": "assistance/subgrants",
    "list_assistance_grant_subgrants": "assistance_direct_payments_subgrants",
    "list_assistance_loan_subgrants": "assistance_direct_payments_subgrants",
    "list_assistance_direct_payment_subgrants": "assistance_direct_payments_subgrants",
    "list_assistance_other_subgrants": "assistance_direct_payments_subgrants",
    "list_entity_subgrants": "entities_subgrants",
}

SAMPLE = {
    "str | None": "W911NF2510001",
    "str | collections.abc.Sequence[str] | None": "grant|loan",
    "int | None": 2025,
    "bool | None": True,
}

FILTERS = {
    "assistance_listing": "12.300",
    "award_key": "ASST_NON_2",
    "fain": "W911NF2510001",
    "fiscal_year": 2025,
    "fiscal_year_gte": 2023,
    "fiscal_year_lte": 2025,
    "include_retired": True,
    "prime_assistance_group": "grant|loan",
    "prime_uei": "PRIME1234567",
    "recipient": "acme",
    "sub_uei": "SUBUEI123456",
    "ordering": "-last_modified_date",
}

ROW = {
    "key": "6f1c2c1e-5d0b-4a52-9c1c-2f6d8b4c9a10",
    "award_key": "ASST_NON_2",
    "fain": "W911NF2510001",
    "amount_suspect": False,
    "retired_at": "2026-03-01T12:00:00Z",
    "prime_recipient": {"uei": "PRIME1234567", "display_name": "State University"},
    "subgrant_recipient": {"uei": "SUBUEI123456", "display_name": "Acme Labs", "duns": None},
    "subgrant_details": {
        "action_date": "2025-06-30T00:00:00Z",
        "amount": 125000.5,
        "fiscal_year": 2025,
        "number": "SUB-7",
        "type": "sub-grant",
        "description": "Field trials",
    },
}


SUBGRANT_TREE = CONTRACT["resources"]["assistance/subgrants"]["runtime"]["shape"]

# One realistic value per field in the contract's subgrant shape tree.
FULL_ROW = {
    "key": "6f1c2c1e-5d0b-4a52-9c1c-2f6d8b4c9a10",
    "award_key": "ASST_NON_W911NF2510001_9700",
    "fain": "W911NF2510001",
    "amount_suspect": False,
    "assistance_listings": "12.300: Basic and Applied Scientific Research",
    "prime_assistance_group": "grant",
    "prime_awardee_uei": "PRIME1234567",
    "prime_recipient_id": "4a3b2c1d-0e9f-5a8b-9c7d-6e5f4a3b2c1d",
    "recipient_uei": "SUBUEI123456",
    "recipient_id": "9d8c7b6a-5f4e-5d3c-8b2a-1f0e9d8c7b6a",
    "recipient_parent_uei": "PARENT123456",
    "recipient_parent_id": "1a2b3c4d-5e6f-5a7b-8c9d-0e1f2a3b4c5d",
    "place_of_performance_id": "7e6d5c4b-3a29-5180-9f8e-7d6c5b4a3928",
    "pop_cd_original": "MD-08",
    "pop_cd_current": "MD-08",
    "retired_at": "2026-03-01T12:00:00Z",
    "usaspending_permalink": "https://www.usaspending.gov/award/ASST_NON_W911NF2510001_9700",
    "prime_recipient": {"uei": "PRIME1234567", "display_name": "State University"},
    "subgrant_recipient": {"uei": "SUBUEI123456", "display_name": "Acme Labs", "duns": "080123456"},
    "subgrant_details": {
        "action_date": "2025-06-30T00:00:00Z",
        "amount": 125000.5,
        "description": "Field trials of soil sensors",
        "fiscal_year": 2025,
        "number": "SUB-7",
        "type": "sub-grant",
    },
    "fsrs_details": {
        "id": "FSRS-88231",
        "last_modified_date": "2025-07-02T14:05:00Z",
        "month": 6,
        "year": 2025,
    },
    "highly_compensated_officers": [{"name": "JANE DOE", "amount": 245000.0}],
    "place_of_performance": {
        "city": "BETHESDA",
        "state": "MD",
        "zip": "20814",
        "country_code": "USA",
    },
    "awarding_office": {
        "agency_code": "2100",
        "agency_name": "DEPT OF THE ARMY",
        "department_code": "097",
        "department_name": "DEPT OF DEFENSE",
        "office_code": "W911NF",
        "office_name": "W6QK ACC-APG RTP",
    },
    "funding_office": {
        "agency_code": "2100",
        "agency_name": "DEPT OF THE ARMY",
        "department_code": "097",
        "department_name": "DEPT OF DEFENSE",
        "office_code": "W911NF",
        "office_name": "W6QK ACC-APG RTP",
    },
}


def _mock(mock_request, payload=None):
    response = Mock()
    response.is_success = True
    response.status_code = 200
    response.headers = httpx.Headers({})
    response.json.return_value = (
        payload if payload is not None else {"count": 0, "next": None, "results": []}
    )
    response.content = b"{}"
    mock_request.return_value = response


def _call(method, parent, *args, **kwargs):
    client = TangoClient(api_key="k")
    leading = (parent,) if parent else ()
    return getattr(client, method)(*leading, *args, **kwargs)


class TestSubgrantLists:
    @pytest.mark.parametrize(("method", "parent", "route", "key_arg"), LISTS)
    @patch("tango.client.httpx.Client.request")
    def test_default_request(self, mock_request, method, parent, route, key_arg):
        _mock(mock_request)

        _call(method, parent)

        assert mock_request.call_args.kwargs["url"].endswith(route)
        assert mock_request.call_args.kwargs["params"] == {
            "page": 1,
            "limit": 25,
            "shape": ShapeConfig.SUBGRANTS_MINIMAL,
        }

    @pytest.mark.parametrize(("method", "parent", "route", "key_arg"), LISTS)
    @patch("tango.client.httpx.Client.request")
    def test_every_filter_goes_out_under_the_api_name(
        self, mock_request, method, parent, route, key_arg
    ):
        _mock(mock_request)

        _call(method, parent, page=2, limit=50, shape="key", **FILTERS, **{key_arg: "k1|k2"})

        assert mock_request.call_args.kwargs["params"] == {
            "page": 2,
            "limit": 50,
            "shape": "key",
            "key": "k1|k2",
            **FILTERS,
        }

    @pytest.mark.parametrize(("method", "parent", "route", "key_arg"), LISTS)
    @patch("tango.client.httpx.Client.request")
    def test_each_named_filter_is_a_param_the_route_reads(
        self, mock_request, method, parent, route, key_arg
    ):
        _mock(mock_request)
        named = [
            param
            for param in inspect.signature(getattr(TangoClient, method)).parameters.values()
            if param.kind is param.KEYWORD_ONLY
        ]

        _call(method, parent, **{param.name: SAMPLE[str(param.annotation)] for param in named})

        runtime = CONTRACT["resources"][CONTRACT_ENTRY[method]]["runtime"]
        read = set(runtime["filter_params"])
        if runtime["ordering_fields"] or runtime["ordering_aliases"]:
            read.add("ordering")
        sent = set(mock_request.call_args.kwargs["params"]) - {"page", "limit", "shape"}
        assert sent == read

    @pytest.mark.parametrize(("method", "parent", "route", "key_arg"), LISTS)
    @patch("tango.client.httpx.Client.request")
    def test_rows_parse_against_the_subgrant_schema(
        self, mock_request, method, parent, route, key_arg
    ):
        _mock(mock_request, {"count": 1, "next": None, "results": [ROW]})

        row = _call(
            method,
            parent,
            shape="key,retired_at,amount_suspect,subgrant_recipient(uei,duns),subgrant_details(action_date,amount)",
        ).results[0]

        assert row["retired_at"] == datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
        assert row["amount_suspect"] is False
        assert row["subgrant_recipient"]["duns"] is None
        assert row["subgrant_details"]["amount"] == Decimal("125000.5")
        assert row["subgrant_details"]["action_date"] == datetime(2025, 6, 30, tzinfo=UTC)

    @patch("tango.client.httpx.Client.request")
    def test_an_empty_shape_returns_the_rows_as_sent(self, mock_request):
        _mock(mock_request, {"count": 1, "next": None, "results": [ROW]})

        rows = TangoClient(api_key="k").list_subgrants(shape="").results

        assert mock_request.call_args.kwargs["params"] == {"page": 1, "limit": 25}
        assert rows == [ROW]

    @pytest.mark.parametrize("method", [m for m, parent, _, _ in LISTS if parent])
    def test_a_missing_parent_key_raises_before_any_request(self, method):
        with pytest.raises(TangoValidationError):
            getattr(TangoClient(api_key="k"), method)("")

    @patch("tango.client.httpx.Client.request")
    def test_iterators_follow_next(self, mock_request):
        first, last = Mock(), Mock()
        for response, payload in (
            (
                first,
                {
                    "count": 2,
                    "next": "https://t/api/assistance/subgrants/?page=2",
                    "results": [ROW],
                },
            ),
            (last, {"count": 2, "next": None, "results": [ROW]}),
        ):
            response.is_success = True
            response.status_code = 200
            response.headers = httpx.Headers({})
            response.json.return_value = payload
            response.content = b"{}"
        mock_request.side_effect = [first, last]

        rows = list(TangoClient(api_key="k").iterate_subgrants(fain="W911NF2510001"))

        assert len(rows) == 2
        assert [c.kwargs["params"]["page"] for c in mock_request.call_args_list] == [1, 2]
        assert all(
            c.kwargs["params"]["fain"] == "W911NF2510001" for c in mock_request.call_args_list
        )

    @pytest.mark.parametrize("method", [m for m, _, _, _ in LISTS])
    def test_each_list_has_an_iterator(self, method):
        assert callable(getattr(TangoClient, "iterate_" + method.removeprefix("list_")))


class TestSubgrantDecode:
    def test_the_fixture_covers_the_contract_shape_tree(self):
        leaves = set(SUBGRANT_TREE["fields"])
        assert set(FULL_ROW) == leaves | set(SUBGRANT_TREE["expands"])
        for name, node in SUBGRANT_TREE["expands"].items():
            value = FULL_ROW[name]
            row = value[0] if isinstance(value, list) else value
            assert set(row) == set(node["fields"]), name

    @patch("tango.client.httpx.Client.request")
    def test_every_field_decodes_to_its_type(self, mock_request):
        _mock(mock_request, FULL_ROW)
        shape = ",".join(
            [*SUBGRANT_TREE["fields"]]
            + [
                f"{name}({','.join(node['fields'])})"
                for name, node in SUBGRANT_TREE["expands"].items()
            ]
        )

        subgrant = TangoClient(api_key="k").get_subgrant(FULL_ROW["key"], shape=shape)

        assert subgrant["retired_at"] == datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
        assert subgrant["amount_suspect"] is False
        assert subgrant["subgrant_details"]["amount"] == Decimal("125000.5")
        assert subgrant["subgrant_details"]["fiscal_year"] == 2025
        assert subgrant["subgrant_details"]["action_date"] == datetime(2025, 6, 30, tzinfo=UTC)
        assert subgrant["fsrs_details"]["last_modified_date"] == datetime(
            2025, 7, 2, 14, 5, tzinfo=UTC
        )
        assert subgrant["highly_compensated_officers"][0]["amount"] == Decimal("245000.0")
        assert subgrant["subgrant_recipient"]["duns"] == "080123456"
        assert subgrant["awarding_office"]["department_code"] == "097"
        assert subgrant["place_of_performance"]["zip"] == "20814"


class TestGetSubgrant:
    @patch("tango.client.httpx.Client.request")
    def test_path_default_shape_and_parse(self, mock_request):
        _mock(mock_request, ROW)

        subgrant = TangoClient(api_key="k").get_subgrant(ROW["key"])

        assert mock_request.call_args.kwargs["url"].endswith(
            f"/api/assistance/subgrants/{ROW['key']}/"
        )
        assert mock_request.call_args.kwargs["params"] == {"shape": ShapeConfig.SUBGRANTS_MINIMAL}
        assert subgrant["award_key"] == "ASST_NON_2"
        assert subgrant["subgrant_recipient"]["display_name"] == "Acme Labs"

    @patch("tango.client.httpx.Client.request")
    def test_flat_with_a_custom_joiner(self, mock_request):
        _mock(mock_request, {"key": "k", "prime_recipient__uei": "PRIME1234567"})

        subgrant = TangoClient(api_key="k").get_subgrant(
            "k", shape="key,prime_recipient(uei)", flat=True, joiner="__"
        )

        assert mock_request.call_args.kwargs["params"] == {
            "shape": "key,prime_recipient(uei)",
            "flat": "true",
            "joiner": "__",
        }
        assert subgrant["prime_recipient"]["uei"] == "PRIME1234567"

    def test_a_missing_key_raises(self):
        with pytest.raises(TangoValidationError):
            TangoClient(api_key="k").get_subgrant("")


class TestSubgrantSchema:
    def test_default_shape_is_the_subaward_twin(self):
        assert ShapeConfig.SUBGRANTS_MINIMAL == (
            "award_key,prime_recipient(uei,display_name),subgrant_recipient(uei,display_name)"
        )

    def test_every_field_the_api_shapes_validates(self):
        contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
        tree = contract["resources"]["assistance/subgrants"]["runtime"]["shape"]
        shape = ",".join(
            tree["fields"]
            + [f"{name}({','.join(node['fields'])})" for name, node in tree["expands"].items()]
        )
        parser = ShapeParser(cache_enabled=True)

        parser.validate(parser.parse(shape), Subgrant)
        parser.validate(parser.parse(ShapeConfig.SUBGRANTS_MINIMAL), Subgrant)
