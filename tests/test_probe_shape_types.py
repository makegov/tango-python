"""How the type probe derives the observed type map from recorded responses, and how the overlay generator names what it builds."""

import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

TREE = {
    "fields": ["key", "cage", "award_date", "obligated", "tags", "retired"],
    "expands": {
        "naics": {"fields": ["code", "description"], "expands": {}},
        "raw": {"fields": ["*"], "expands": {}},
    },
}


@pytest.fixture
def probe(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "probe_shape_types", REPO_ROOT / "scripts" / "probe_shape_types.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    contract = tmp_path / "contract.json"
    contract.write_text(
        json.dumps(
            {
                "resources": {
                    "widgets": {"runtime": {"shape": TREE}},
                    "gadgets_widgets": {"runtime": {"shape": TREE}},
                }
            }
        )
    )
    monkeypatch.setattr(module, "CONTRACT", contract)
    monkeypatch.setattr(module, "OUT", tmp_path / "observed.json")
    monkeypatch.setattr(module, "SAME_ROWS", {"gadgets_widgets": "widgets"})
    return module


def _record(directory: Path, name: str, rows: list) -> None:
    directory.mkdir(exist_ok=True)
    (directory / f"{name}__list_full.json").write_text(json.dumps({"results": rows}))


def _row(**overrides):
    return {
        "key": "W-1",
        "cage": "12345",
        "award_date": "19980701",
        "obligated": 10,
        "tags": [],
        "retired": None,
        "naics": {"code": 541511, "description": "Custom Computer Programming"},
        "raw": {"Point Of Contact Name": "x"},
        **overrides,
    }


def test_json_types_decide_and_a_digit_string_stays_a_string(probe, tmp_path):
    _record(tmp_path / "rec", "widgets", [_row(), _row(obligated=10.5, award_date="2001-05-01")])

    probe.from_samples(tmp_path / "rec")

    paths = json.loads(probe.OUT.read_text())["widgets"]["paths"]
    assert paths["cage"]["type"] == "str"
    assert paths["award_date"]["type"] == "date"
    assert paths["obligated"]["type"] == "Decimal"
    assert paths["naics"]["kind"] == "code_object"
    assert paths["naics.code"] == {
        "checked": True,
        "is_list": False,
        "is_optional": True,
        "kind": "scalar",
        "type": "int",
    }
    assert paths["tags"] == {"is_list": True, "is_optional": True, "kind": "scalar"}
    assert "retired" not in paths
    assert not [path for path in paths if path.startswith("raw.")]


def test_an_existing_type_survives_a_recording_that_does_not_show_it(probe, tmp_path):
    probe.OUT.write_text(
        json.dumps(
            {
                "widgets": {
                    "records_seen": 40,
                    "paths": {
                        "tags": {"is_list": True, "kind": "scalar", "type": "str"},
                        "legacy": {"is_list": False, "kind": "scalar", "type": "int"},
                    },
                }
            }
        )
    )
    _record(tmp_path / "rec", "widgets", [_row()])

    probe.from_samples(tmp_path / "rec")

    paths = json.loads(probe.OUT.read_text())["widgets"]["paths"]
    assert paths["tags"]["type"] == "str"
    assert paths["legacy"] == {"is_list": False, "kind": "scalar", "type": "int"}


def test_a_sub_route_types_its_parents_paths(probe, tmp_path):
    _record(tmp_path / "rec", "gadgets_widgets", [_row(key=None, cage="1ABC2")])

    probe.from_samples(tmp_path / "rec")

    assert json.loads(probe.OUT.read_text())["widgets"]["paths"]["cage"]["type"] == "str"


def test_a_path_that_arrives_as_two_json_types_stops_the_probe(probe, tmp_path):
    _record(tmp_path / "rec", "widgets", [_row(), _row(obligated="ten")])

    with pytest.raises(SystemExit, match="widgets:obligated arrives as"):
        probe.from_samples(tmp_path / "rec")


def test_no_generated_schema_takes_a_curated_models_name():
    from tango.shapes.explicit_schemas import EXPLICIT_SCHEMAS
    from tango.shapes.generated_overlay import GENERATED_NESTED

    assert len(GENERATED_NESTED) > 40
    assert set(GENERATED_NESTED).isdisjoint(EXPLICIT_SCHEMAS)
