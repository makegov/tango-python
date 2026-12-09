"""Every typed model decodes a row built from the contract's shape tree, with each path's JSON type from the observed type map."""

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from tango import TangoClient
from tango import models as tango_models
from tango.shapes import ShapedModel

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads((REPO_ROOT / "contracts" / "filter_shape_contract.json").read_text())
OBSERVED = json.loads((REPO_ROOT / "contracts" / "observed_shape_types.json").read_text())

# Resources whose rows the SDK decodes against a model schema; the reference lists hand back the API's dicts.
DECODED = {
    "assistance/direct_payments": "AssistanceAward",
    "assistance/grants": "AssistanceAward",
    "assistance/loans": "AssistanceAward",
    "assistance/other": "AssistanceAward",
    "assistance/subgrants": "Subgrant",
    "budget/accounts": "BudgetAccount",
    "contract_appeals": "ContractAppeal",
    "contracts": "Contract",
    "dibbs/awards": "DibbsAward",
    "dibbs/rfps": "DibbsRfp",
    "dibbs/rfqs": "DibbsRfq",
    "entities": "Entity",
    "exclusions": "Exclusion",
    "federal_register": "FederalRegisterDocument",
    "forecasts": "Forecast",
    "grants": "Grant",
    "gsa_elibrary_contracts": "GsaElibraryContract",
    "idvs": "IDV",
    "itdashboard": "ITDashboardInvestment",
    "news/award_announcements": "AwardAnnouncement",
    "notices": "Notice",
    "opportunities": "Opportunity",
    "organizations": "Organization",
    "otas": "OTA",
    "otidvs": "OTIDV",
    "protests": "Protest",
    "sbir/solicitations": "SbirSolicitation",
    "sbir/topics": "SbirTopic",
    "sled/forecasts": "SledForecast",
    "sled/opportunities": "SledOpportunity",
    "subawards": "Subaward",
    "vehicles": "Vehicle",
}

SCALARS: dict[str, Any] = {
    "str": "A1",
    "int": 7,
    "Decimal": 1250.5,
    "bool": True,
    "date": "2026-03-15",
    "datetime": "2026-03-15T12:30:00Z",
    "dict": {"key": "value"},
}


def _wrap(value: Any, observed: dict[str, Any]) -> Any:
    return [value] if observed.get("is_list") else value


def _leaf(resource: str, path: str) -> Any:
    paths = OBSERVED[resource]["paths"]
    observed = paths.get(path)
    if observed is None:
        return None
    if observed["kind"] == "code_object":
        code = paths.get(f"{path}.code", {})
        if not code.get("checked"):
            return None
        return _wrap({"code": SCALARS[code["type"]], "description": "Alpha"}, observed)
    if observed["kind"] == "object":
        return _wrap({"key": "value"}, observed)
    if "type" not in observed:
        return []
    # An unchecked type may be a digit string the old probe read as a number, so the path stays unsent.
    if not observed.get("checked"):
        return None
    return _wrap(SCALARS[observed["type"]], observed)


def _row(resource: str, node: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    expands = node.get("expands") or {}
    row = {
        name: _leaf(resource, prefix + name)
        for name in node.get("fields") or []
        if name != "*" and name not in expands
    }
    for name, child in expands.items():
        observed = OBSERVED[resource]["paths"].get(prefix + name)
        if not child.get("expands") and set(child.get("fields") or []) <= {"*"}:
            row[name] = _leaf(resource, prefix + name)
        elif observed is not None:
            # The contract makes it an object; the type map says only whether it is a list.
            row[name] = _wrap(_row(resource, child, f"{prefix}{name}."), observed)
        else:
            row[name] = None
    return row


def _full_shape(tree: dict[str, Any]) -> str:
    expands = tree.get("expands") or {}
    fields = [f for f in tree.get("fields") or [] if f != "*" and f not in expands]
    return ",".join(fields + [f"{name}(*)" for name in expands])


def _holds(type_name: str, decoded: Any) -> bool:
    return {
        "str": lambda v: isinstance(v, str),
        "int": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "bool": lambda v: isinstance(v, bool),
        "float": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
        "Decimal": lambda v: isinstance(v, Decimal),
        "date": lambda v: isinstance(v, date) and not isinstance(v, datetime),
        "datetime": lambda v: isinstance(v, datetime),
        "dict": lambda v: isinstance(v, dict),
    }[type_name](decoded)


# The schema types that can hold each JSON value the builder sends: an integral amount arrives as an int.
HOLDS_JSON = {
    "A1": {"str"},
    7: {"int", "Decimal", "float"},
    1250.5: {"Decimal", "float"},
    True: {"bool"},
    "2026-03-15": {"date"},
    "2026-03-15T12:30:00Z": {"datetime"},
}


def _mismatches(row: dict, decoded: dict, schema: dict, registry: Any, path: str = "") -> list:
    found = []
    for key, value in row.items():
        where = f"{path}{key}"
        field = schema.get(key)
        if field is None:
            found.append(f"{where}: not in the schema")
            continue
        if value is None or value == []:
            continue
        items = list(zip(value, decoded[key], strict=True)) if field.is_list else [(value, decoded[key])]
        if field.is_list != isinstance(value, list):
            found.append(f"{where}: schema is_list={field.is_list}, row sends {type(value).__name__}")
            continue
        for raw, out in items:
            if field.nested_model:
                if not isinstance(out, ShapedModel):
                    found.append(f"{where}: not decoded as {field.nested_model}")
                    continue
                nested = registry.get_schema(field.nested_model)
                found += _mismatches(raw, out, nested, registry, f"{where}.")
            elif isinstance(raw, dict):
                if field.type is not dict:
                    found.append(f"{where}: schema {field.type.__name__}, row sends an object")
            elif field.type.__name__ not in HOLDS_JSON[raw]:
                found.append(f"{where}: schema {field.type.__name__}, row sends {raw!r}")
            elif not _holds(field.type.__name__, out):
                found.append(f"{where}: schema {field.type.__name__}, decoded {out!r}")
    return found


def test_the_decode_set_covers_every_resource_the_type_map_observed():
    observed_models = {r for r in OBSERVED if r in DECODED}

    assert len(observed_models) == len(DECODED) == 32
    assert {"contracts", "vehicles", "budget/accounts"} <= observed_models


@pytest.mark.parametrize(("resource", "model"), sorted(DECODED.items()))
def test_a_contract_tree_row_decodes_every_key_to_its_type(resource, model):
    client = TangoClient(api_key="k")
    tree = CONTRACT["resources"][resource]["runtime"]["shape"]
    row = _row(resource, tree)

    decoded = client._parse_response_with_shape(row, _full_shape(tree), getattr(tango_models, model))

    registry = client._model_factory.schema_registry
    assert set(decoded) >= set(row)
    assert _mismatches(row, decoded, registry.get_schema(getattr(tango_models, model)), registry) == []
