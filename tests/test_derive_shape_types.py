"""How the type map derives from the pinned prod observations, and how the overlay generator names what it builds."""

import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

TREE = {
    "fields": ["key", "cage", "obligated", "fiscal_year", "naics_code", "posted", "flag"],
    "expands": {
        "naics": {"fields": ["code", "description"], "expands": {}},
        "raw": {"fields": ["*"], "expands": {}},
    },
}


def _entry(*types: str, non_null: int = 3, **extra: object) -> dict:
    return {"types": list(types), "non_null": non_null, "rows": 3, **extra}


OBSERVED = {
    "key": _entry("string", string_kind="other"),
    "cage": _entry("string", string_kind=["digits", "other"]),
    "obligated": _entry("integer", "number"),
    "fiscal_year": _entry("integer"),
    "naics_code": _entry("integer"),
    "award_amount": _entry("string", "null", string_kind=["decimal", "digits"]),
    "posted": _entry("string", string_kind=["date", "datetime"], datetime_tz="naive"),
    "start": _entry("string", string_kind=["compact_date", "date"]),
    "flag": _entry("string", string_kind="other"),
    "tags": _entry("array"),
    "tags[]": _entry("string", non_null=0),
    "retired": _entry("null", non_null=0),
    "naics": _entry("object"),
    "naics.code": _entry("integer"),
    "naics.description": _entry("string", string_kind="other"),
    "raw": _entry("object"),
    "raw.Point Of Contact Name": _entry("string", string_kind="other"),
}


@pytest.fixture
def derive(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "derive_shape_types", REPO_ROOT / "scripts" / "derive_shape_types.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "SAME_ROWS", {"gadgets_widgets": "widgets"})
    monkeypatch.setattr(module, "FLAG_PATHS", {("widgets", "flag")})
    return module


def _paths(derive, resources: dict) -> dict:
    contract = {"resources": {"widgets": {"runtime": {"shape": TREE}}}}
    return derive.derive({"resources": resources}, contract)["widgets"]["paths"]


def test_each_concept_takes_its_one_type(derive):
    paths = _paths(derive, {"widgets": OBSERVED})

    assert {path: entry.get("type") for path, entry in paths.items()} == {
        "key": "str",
        "cage": "str",
        "obligated": "Decimal",
        "fiscal_year": "int",
        "naics_code": "str",
        "award_amount": "Decimal",
        "posted": "datetime",
        "start": "date",
        "flag": "bool",
        "tags": None,
        "naics": None,
        "naics.code": "str",
        "naics.description": "str",
        "raw": None,
    }
    assert paths["naics"]["kind"] == "code_object"
    assert paths["tags"] == {"is_list": True, "kind": "scalar"}


def test_a_sub_routes_rows_type_its_parents_paths(derive):
    paths = _paths(
        derive,
        {
            "widgets": {"cage": _entry("string", string_kind="digits")},
            "gadgets_widgets": {"cage": _entry("string", string_kind="other")},
        },
    )

    assert paths["cage"]["type"] == "str"


def test_a_json_type_no_rule_covers_stops_the_derivation(derive):
    with pytest.raises(SystemExit, match="widgets:obligated arrives as"):
        _paths(derive, {"widgets": {"obligated": _entry("integer", "string")}})


def test_pinning_refuses_a_record_carrying_examples(derive, tmp_path, monkeypatch, capsys):
    source = tmp_path / "observed-types.json"
    source.write_text(
        json.dumps({"resources": {"widgets": {"key": {**OBSERVED["key"], "examples": ["W-1"]}}}})
    )
    monkeypatch.setattr(derive, "PINNED", tmp_path / "pinned.json")
    monkeypatch.setattr("sys.argv", ["derive_shape_types.py", "--pin", str(source)])

    assert derive.main() == 1
    assert "widgets:key" in capsys.readouterr().out
    assert not (tmp_path / "pinned.json").exists()


def test_a_count_sent_as_a_digit_string_is_an_int_and_a_code_stays_a_string(derive):
    paths = _paths(
        derive,
        {
            "widgets": {
                "index": _entry("string", string_kind="digits"),
                "naics_code": _entry("string", string_kind="digits"),
            }
        },
    )

    assert (paths["index"]["type"], paths["naics_code"]["type"]) == ("int", "str")


def test_a_map_keyed_by_data_keeps_no_key_paths(derive):
    paths = _paths(
        derive,
        {
            "widgets": {
                "funding": _entry("object"),
                "funding.*": _entry("number"),
            }
        },
    )

    assert paths == {"funding": {"is_list": False, "kind": "map"}}


def test_a_collapsed_map_whose_fields_the_contract_names_keeps_them(derive):
    tree = {
        "fields": [],
        "expands": {"funding": {"fields": ["fy2024_contribution"], "expands": {}}},
    }

    paths = derive.derive(
        {"resources": {"widgets": {"funding": _entry("object"), "funding.*": _entry("number")}}},
        {"resources": {"widgets": {"runtime": {"shape": tree}}}},
    )["widgets"]["paths"]

    assert paths == {
        "funding": {"is_list": False, "kind": "object"},
        "funding.fy2024_contribution": {"is_list": False, "kind": "scalar", "type": "Decimal"},
    }


def test_an_upstream_record_stays_a_map(derive, monkeypatch):
    monkeypatch.setattr(derive, "UPSTREAM_PATHS", {("widgets", "synopsis")})

    paths = _paths(
        derive,
        {
            "widgets": {
                "synopsis": _entry("object"),
                "synopsis.agencyCode": _entry("string", string_kind="other"),
            }
        },
    )

    assert paths == {"synopsis": {"is_list": False, "kind": "map"}}


def test_an_object_sent_as_json_text_is_an_object(derive):
    paths = _paths(
        derive,
        {
            "widgets": {
                "office": _entry("string", "null", string_kind="json_object"),
                "office.department_code": _entry("integer", "null"),
            }
        },
    )

    assert paths["office"] == {"is_list": False, "kind": "object"}
    assert paths["office.department_code"]["type"] == "str"


def test_a_nested_copy_takes_the_type_of_the_path_it_copies(derive, monkeypatch):
    monkeypatch.setattr(derive, "NESTED_ROWS", {"gizmos": (("parts[].", "widgets", ""),)})

    paths = derive.derive(
        {
            "resources": {
                "widgets": {"cage": _entry("string", string_kind="digits")},
                "gizmos": {
                    "parts": _entry("array"),
                    "parts[]": _entry("object"),
                    "parts[].cage": _entry("integer"),
                },
            }
        },
        {"resources": {}},
    )

    assert paths["gizmos"]["paths"]["parts.cage"]["type"] == "str"
    assert paths["widgets"]["paths"]["cage"]["type"] == "str"


def test_a_path_no_row_sent_takes_its_model_fields_type(derive, monkeypatch):
    monkeypatch.setattr(derive, "UNOBSERVED", {("widgets", "source_data"): "object"})

    paths = _paths(derive, {"widgets": {"key": OBSERVED["key"]}})

    assert paths["source_data"] == {"is_list": False, "kind": "object"}


def test_the_committed_type_map_is_what_the_pinned_record_derives():
    spec = importlib.util.spec_from_file_location(
        "derive_shape_types", REPO_ROOT / "scripts" / "derive_shape_types.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    pinned = json.loads(module.PINNED.read_text())

    assert not [
        path
        for paths in pinned["resources"].values()
        for path, entry in paths.items()
        if "examples" in entry
    ]
    assert len(pinned["resources"]) >= 70
    assert module.OUT.read_text() == module.render(
        module.derive(pinned, json.loads(module.CONTRACT.read_text()))
    )


def test_no_generated_schema_takes_a_curated_models_name():
    from tango.shapes.explicit_schemas import EXPLICIT_SCHEMAS
    from tango.shapes.generated_overlay import GENERATED_NESTED

    assert len(GENERATED_NESTED) > 40
    assert set(GENERATED_NESTED).isdisjoint(EXPLICIT_SCHEMAS)
