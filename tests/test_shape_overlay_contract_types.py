"""How the overlay generator types a field from the response types the contract publishes, and falls back when it publishes none."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

# Trimmed from the ebuy/requests and dibbs/rfqs shape trees of a contract that publishes response types, with a few types varied to reach each case.
EBUY = {
    "fields": ["contains_cui", "title"],
    "field_types": {
        "contains_cui": {"type": "boolean"},
        "title": {"type": "string", "nullable": True},
    },
    "expands": {},
}
DIBBS_RFQS = {
    "fields": ["quantity", "return_by_date", "solicitation"],
    "field_types": {
        "quantity": {"type": "integer", "nullable": True},
        "return_by_date": {"type": "unknown"},
        "solicitation": {"type": "string", "nullable": False},
    },
    "expands": {
        "approved_sources": {
            "fields": ["cage_code", "part_number"],
            "field_types": {
                "cage_code": {"type": "string", "nullable": False},
                "part_number": {"type": "string", "nullable": False},
            },
            "expands": {},
            "many": True,
        },
        "details": {
            "fields": ["clause_codes", "delivery_days", "excerpt", "packaging"],
            "field_types": {
                "clause_codes": {"type": "array", "items": "string", "nullable": True},
                "delivery_days": {"type": "integer", "nullable": True},
                "excerpt": {"type": "array", "items": "unknown"},
                "packaging": {"type": "json", "nullable": True},
            },
            "expands": {},
            "many": False,
        },
        "organization": {
            "fields": ["office_code", "organization_id"],
            "field_types": {
                "office_code": {"type": "unknown"},
                "organization_id": {"type": "unknown"},
            },
            "expands": {},
            "many": None,
        },
    },
}
OBSERVED = {
    "dibbs/rfqs": {
        "paths": {
            "approved_sources": {"kind": "object", "is_list": False},
            "organization": {"kind": "object", "is_list": True},
            "organization.organization_id": {"kind": "scalar", "type": "int", "is_list": False},
            "details.excerpt": {"kind": "scalar", "type": "str", "is_list": False},
        }
    }
}


def _contract(**shapes: dict) -> dict:
    return {"resources": {key: {"runtime": {"shape": shape}} for key, shape in shapes.items()}}


def _without_types(node: dict) -> dict:
    node = {k: v for k, v in node.items() if k not in ("field_types", "many")}
    node["expands"] = {name: _without_types(child) for name, child in node["expands"].items()}
    return node


def _all_unknown(node: dict) -> dict:
    node = copy.deepcopy(node)
    node["field_types"] = {name: {"type": "unknown"} for name in node["field_types"]}
    for name, child in node["expands"].items():
        node["expands"][name] = {**_all_unknown(child), "many": None}
    return node


@pytest.fixture(scope="module")
def gen():
    spec = importlib.util.spec_from_file_location(
        "generate_shape_overlay", REPO_ROOT / "scripts" / "generate_shape_overlay.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _build(gen, ebuy: dict, dibbs: dict) -> dict:
    gen.build(_contract(**{"ebuy/requests": ebuy, "dibbs/rfqs": dibbs}), OBSERVED)
    overlay = gen.overlay
    rfq = overlay["DibbsRfq"]
    return {
        "contains_cui": overlay["EbuyRequest"]["contains_cui"],
        "quantity": rfq["quantity"],
        "return_by_date": rfq["return_by_date"],
        "approved_sources": rfq["approved_sources"],
        "details": rfq["details"],
        "organization": rfq["organization"],
        **{f"details.{k}": v for k, v in gen.nested_schemas[rfq["details"]["nested"]].items()},
        **{
            f"organization.{k}": v
            for k, v in gen.nested_schemas[rfq["organization"]["nested"]].items()
        },
    }


def _types(built: dict) -> dict:
    return {name: (e["type"], e["is_list"]) for name, e in built.items()}


def test_a_published_type_wins_over_the_name_heuristic(gen):
    built = _types(_build(gen, EBUY, DIBBS_RFQS))

    assert built["contains_cui"] == ("bool", False)
    assert built["quantity"] == ("int", False)
    assert built["details.delivery_days"] == ("int", False)


def test_an_unknown_type_falls_back_to_the_observation_then_the_name(gen):
    built = _types(_build(gen, EBUY, DIBBS_RFQS))

    assert built["organization.organization_id"] == ("int", False)
    assert built["organization.office_code"] == ("str", False)
    assert built["return_by_date"] == ("date", False)


def test_an_array_lists_its_published_item_type_or_the_fallback_one(gen):
    built = _types(_build(gen, EBUY, DIBBS_RFQS))

    assert built["details.clause_codes"] == ("str", True)
    assert built["details.excerpt"] == ("str", True)


def test_opaque_json_no_observation_describes_is_a_dict(gen):
    built = _types(_build(gen, EBUY, DIBBS_RFQS))

    assert built["details.packaging"] == ("dict", False)


@pytest.mark.parametrize("items", ["object", "json"])
def test_an_opaque_array_no_observation_describes_is_a_list_of_dict(gen, items):
    gen.build({"resources": {}}, OBSERVED)

    e = gen.field_entry("dibbs/rfqs", "details", "line_items", {"type": "array", "items": items})

    assert (e["type"], e["is_list"]) == ("dict", True)


def test_expand_cardinality_follows_many_and_falls_back_on_null(gen):
    built = _build(gen, EBUY, DIBBS_RFQS)

    assert built["approved_sources"]["is_list"] is True
    assert built["details"]["is_list"] is False
    assert built["organization"]["is_list"] is True


def test_a_contract_without_published_types_resolves_as_before(gen):
    built = _types(_build(gen, _without_types(EBUY), _without_types(DIBBS_RFQS)))

    assert built["contains_cui"] == ("str", False)
    assert built["quantity"] == ("str", False)
    assert built["approved_sources"] == ("dict", False)
    assert built["details.clause_codes"] == ("str", False)
    assert built["details.packaging"] == ("str", False)
    assert built["organization"] == ("dict", True)
    assert built == _types(_build(gen, _all_unknown(EBUY), _all_unknown(DIBBS_RFQS)))


CONVENTION_OBSERVED = {
    "dibbs/rfqs": {
        "paths": {
            "fh_key": {"kind": "scalar", "type": "str", "is_list": False},
            "fee_range_lower_value": {"kind": "scalar", "type": "Decimal", "is_list": False},
            "posted": {"kind": "scalar", "type": "date", "is_list": False},
            "last_seen": {"kind": "scalar", "type": "datetime", "is_list": False},
            "status": {"kind": "scalar", "type": "str", "is_list": False},
            "tags": {"kind": "scalar", "type": "str", "is_list": True},
            "opportunity": {"kind": "object", "is_list": False},
            "opportunity.title": {"kind": "scalar", "type": "str", "is_list": False},
        }
    },
    "entities": {
        "paths": {"g2x_employee_count": {"kind": "scalar", "type": "str", "is_list": False}}
    },
}


@pytest.fixture
def typed(gen):
    gen.build({"resources": {}}, CONVENTION_OBSERVED)

    def field(name: str, contract_type: str, res: str = "dibbs/rfqs") -> tuple[str, bool]:
        e = gen.field_entry(res, "", name, {"type": contract_type})
        return e["nested"] or e["type"], e["is_list"]

    return field


def test_a_y_n_flag_stays_bool_over_a_contract_string(typed):
    assert typed("set_aside", "string") == ("bool", False)


@pytest.mark.parametrize(
    ("name", "contract_type"), [("naics_code", "integer"), ("fh_key", "integer")]
)
def test_a_code_stays_str_over_a_contract_number(typed, name, contract_type):
    assert typed(name, contract_type) == ("str", False)


@pytest.mark.parametrize(
    ("name", "contract_type"), [("award_amount", "string"), ("fee_range_lower_value", "integer")]
)
def test_money_stays_decimal_over_a_contract_string_or_integer(typed, name, contract_type):
    assert typed(name, contract_type) == ("Decimal", False)


def test_a_contract_string_keeps_the_type_its_values_decode_to(typed):
    assert typed("posted", "string") == ("date", False)
    assert typed("last_seen", "string") == ("datetime", False)


def test_an_observed_object_or_list_beats_a_contract_scalar(typed):
    nested, is_list = typed("opportunity", "uuid")
    assert nested.startswith("Opportunity") and is_list is False
    assert typed("tags", "string") == ("str", True)


def test_the_contract_beats_observations_and_overrides_outside_the_conventions(typed):
    assert typed("status", "boolean") == ("bool", False)
    assert typed("g2x_employee_count", "integer", res="entities") == ("int", False)


def test_the_vendored_overlay_agrees_with_every_concrete_published_type(gen, monkeypatch):
    published_entries: dict[int, dict] = {}
    expected: dict[tuple[str, str], set[tuple[str, bool]]] = {}
    field_entry, put = gen.field_entry, gen.put

    def recording_field_entry(res, path, name, published=None):
        e = field_entry(res, path, name, published)
        t = (published or {}).get("type")
        if t in gen.CONTRACT_TYPES or (
            t == "array" and published.get("items") in gen.CONTRACT_TYPES
        ):
            published_entries[id(e)] = e
        return e

    def recording_put(container, name, e):
        if id(e) in published_entries:
            expected.setdefault((container, name), set()).add((e["type"], e["is_list"]))
        put(container, name, e)

    monkeypatch.setattr(gen, "field_entry", recording_field_entry)
    monkeypatch.setattr(gen, "put", recording_put)
    gen.build(json.loads(gen.CONTRACT.read_text()), json.loads(gen.OBSERVED.read_text()))

    assert len(expected) > 100
    assert ("EbuyRequest", "contains_cui") in expected
    actual = {
        (container, name): (
            gen.overlay[container][name]["type"],
            gen.overlay[container][name]["is_list"],
        )
        for container, name in expected
    }
    assert {key: types for key, types in expected.items() if types != {actual[key]}} == {}
