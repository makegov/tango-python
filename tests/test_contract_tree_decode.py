"""Every typed model decodes rows built from the contract's shape tree in each JSON form prod sends, to the one type the type map gives that path."""

import importlib.util
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from tango import TangoClient
from tango import models as tango_models
from tango.shapes import ShapedModel
from tango.shapes.schema import SchemaRegistry

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads((REPO_ROOT / "contracts" / "filter_shape_contract.json").read_text())
TYPE_MAP = json.loads((REPO_ROOT / "contracts" / "observed_shape_types.json").read_text())

_spec = importlib.util.spec_from_file_location(
    "derive_shape_types", REPO_ROOT / "scripts" / "derive_shape_types.py"
)
derive = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(derive)
OBSERVED = derive.observations(json.loads(derive.PINNED.read_text()))

# Resources whose rows the SDK decodes against a model schema by shape.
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
    "otidvs_awards": "OTA",
    "protests": "Protest",
    "sbir/solicitations": "SbirSolicitation",
    "sbir/topics": "SbirTopic",
    "sled/forecasts": "SledForecast",
    "sled/opportunities": "SledOpportunity",
    "subawards": "Subaward",
    "vehicles": "Vehicle",
}

# One synthetic value per JSON form the record names; a string's form is its kind, read by the type the path decodes to.
_STRING = {
    "date": "2026-03-15",
    "compact_date": "20260315",
    "decimal": "1250.50",
    "digits": "0571",
}
_OTHER = {"bool": "Y", "datetime": "2025-11-04T09:49:05.248+00", "str": "A1"}


def _forms(entry: dict[str, Any], target: str | None) -> list[Any]:
    types = [t for t in entry["types"] if t not in ("null", "array", "object")]
    kinds = entry.get("string_kind") or []
    kinds = [kinds] if isinstance(kinds, str) else kinds
    zones = {"aware": ["+00:00", "-0500"], "naive": [""], "mixed": ["+00:00", "-0500", ""]}[
        entry.get("datetime_tz", "aware")
    ]
    if entry.get("hours_only_offset"):
        zones = [*zones, "+00"]
    out: list[Any] = []
    for json_type in types:
        if json_type == "integer":
            out.append(7)
        elif json_type == "number":
            out.append(1250.5)
        elif json_type == "boolean":
            out.append(True)
        else:
            for kind in kinds:
                if kind == "datetime":
                    out += [f"2026-03-15T12:30:00{zone}" for zone in zones]
                elif kind == "other":
                    out.append(_OTHER.get(target or "str", "A1"))
                else:
                    out.append(_STRING[kind])
    return out


def _leaf_forms(resource: str, raw: str) -> list[Any]:
    """Each value a leaf can take: its scalar forms, or an object for a freeform or code-object path."""
    paths = OBSERVED[resource]
    entry = paths.get(raw)
    if entry is None and "." in raw:
        # A field the contract names inside a map the record collapsed takes the wildcard's forms.
        entry = paths.get(raw.rsplit(".", 1)[0] + ".*")
    if entry is None or entry["non_null"] == 0:
        return [None]
    element = paths.get(f"{raw}[]") if "array" in entry["types"] else entry
    if element is None or element["non_null"] == 0:
        return [[]]
    path = raw.replace("[]", "")
    mapped = TYPE_MAP[resource]["paths"].get(path, {})
    forms: list[Any] = _forms(element, mapped.get("type"))
    if "object" in element["types"]:
        if mapped.get("kind") == "code_object":
            forms.append({"code": "A1", "description": "Alpha"})
        else:
            forms.append({"key": "value"})
    if "array" in entry["types"]:
        return [[form] for form in forms]
    return forms


def _known_object(resource: str, path: str) -> dict[str, Any] | None:
    """A tree of the keys the type map knows for an object field, or None for a scalar, map, or code object."""
    paths = TYPE_MAP[resource]["paths"]
    if paths.get(path, {}).get("kind") != "object":
        return None
    keys = sorted({p[len(path) + 1 :].split(".")[0] for p in paths if p.startswith(path + ".")})
    if not keys:
        return None
    node: dict[str, Any] = {"fields": [], "expands": {}}
    for key in keys:
        sub = _known_object(resource, f"{path}.{key}")
        if sub is None:
            node["fields"].append(key)
        else:
            node["expands"][key] = sub
    return node


def _rows(resource: str, node: dict[str, Any], prefix: str = "") -> list[dict[str, Any]]:
    """Rows covering every form of every path: row `i` takes each path's `i`-th form, wrapping around."""
    expands = dict(node.get("expands") or {})
    columns: dict[str, list[Any]] = {}
    for name in node.get("fields") or []:
        if name == "*" or name in expands:
            continue
        known = _known_object(resource, (prefix + name).replace("[]", ""))
        if known is None:
            columns[name] = _leaf_forms(resource, prefix + name)
        else:
            expands[name] = known
    for name, child in expands.items():
        raw = prefix + name
        entry = OBSERVED[resource].get(raw)
        if not child.get("expands") and set(child.get("fields") or []) <= {"*"}:
            columns[name] = _leaf_forms(resource, raw)
        elif entry is None or entry["non_null"] == 0:
            columns[name] = [None]
        elif "array" in entry["types"]:
            columns[name] = [[row] for row in _rows(resource, child, f"{raw}[].")]
        else:
            columns[name] = _rows(resource, child, f"{raw}.")
            if "string" in entry["types"]:
                # The same object sent as JSON text, as a vehicle's `agency_details` offices arrive.
                columns[name] += [json.dumps(row) for row in columns[name]]
    width = max(len(forms) for forms in columns.values())
    return [{name: forms[i % len(forms)] for name, forms in columns.items()} for i in range(width)]


def _full_shape(tree: dict[str, Any]) -> str:
    expands = tree.get("expands") or {}
    fields = [f for f in tree.get("fields") or [] if f != "*" and f not in expands]
    return ",".join(fields + [f"{name}(*)" for name in expands])


HOLDS = {
    "str": lambda v: isinstance(v, str),
    "int": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "bool": lambda v: isinstance(v, bool),
    "Decimal": lambda v: isinstance(v, Decimal),
    "date": lambda v: isinstance(v, date) and not isinstance(v, datetime),
    "datetime": lambda v: isinstance(v, datetime) and v.tzinfo is not None,
}


def _mismatches(resource: str, decoded: Any, path: str = "") -> list[str]:
    """Each decoded leaf whose value doesn't hold the type the type map gives its path."""
    found = []
    for key, value in decoded.items():
        where = f"{path}{key}"
        mapped = TYPE_MAP[resource]["paths"].get(where)
        if value is None or mapped is None:
            continue
        items = value if mapped["is_list"] and isinstance(value, list) else [value]
        for item in items:
            if isinstance(item, ShapedModel):
                found += _mismatches(resource, item, f"{where}.")
            elif mapped.get("type") and mapped["kind"] == "scalar":
                if not HOLDS[mapped["type"]](item):
                    found.append(f"{where}: {mapped['type']} expected, decoded {item!r}")
    return found


def test_the_decode_set_covers_every_resource_the_record_observed():
    assert set(DECODED) <= set(OBSERVED)
    assert len(DECODED) == 33
    assert {"contracts", "vehicles", "budget/accounts"} <= set(DECODED)


@pytest.mark.parametrize(("resource", "model"), sorted(DECODED.items()))
def test_every_json_form_decodes_to_the_paths_one_type(resource, model):
    client = TangoClient(api_key="k")
    tree = CONTRACT["resources"][resource]["runtime"]["shape"]
    rows = _rows(resource, tree)

    found = []
    for row in rows:
        decoded = client._parse_response_with_shape(
            row, _full_shape(tree), getattr(tango_models, model)
        )
        assert set(decoded) >= set(row)
        found += _mismatches(resource, decoded)

    assert found == []


def test_the_rows_send_each_form_of_a_mixed_path():
    tree = CONTRACT["resources"]["contracts"]["runtime"]["shape"]
    rows = _rows("contracts", tree)
    entity_rows = _rows("entities", CONTRACT["resources"]["entities"]["runtime"]["shape"])

    assert {row["naics_code"] for row in rows} == {7}
    assert {row["price_evaluation_percent_difference"] for row in rows} == {"1250.50", "0571"}
    assert {row["entity_start_date"] for row in entity_rows} == {"2026-03-15", "20260315"}


def _schema_field(registry: SchemaRegistry, model: str, path: str) -> Any:
    schema = registry.get_schema(model)
    field = None
    for i, name in enumerate(path.split(".")):
        field = schema.get(name) if schema else None
        if field is None or (i < path.count(".") and not field.nested_model):
            return None
        schema = registry.get_schema(field.nested_model) if field.nested_model else None
    return field


@pytest.mark.parametrize(("resource", "model"), sorted(DECODED.items()))
def test_each_typed_schema_field_takes_the_type_map_type(resource, model):
    registry = SchemaRegistry()
    found = []
    checked = 0
    for path, mapped in TYPE_MAP[resource]["paths"].items():
        field = _schema_field(registry, model, path)
        if field is None or (mapped["kind"] == "scalar" and "type" not in mapped):
            continue
        checked += 1
        declared = "nested" if field.nested_model else field.type.__name__
        if mapped["kind"] == "scalar":
            matches = declared == mapped["type"]
        elif mapped["kind"] == "map":
            matches = declared == "dict"
        else:
            matches = declared in ("nested", "dict")
        if not matches or field.is_list != mapped["is_list"]:
            found.append(f"{path}: {declared} list={field.is_list}, type map {mapped}")

    assert checked >= 3
    assert found == []


def test_the_schema_check_reaches_the_curated_and_generated_fields():
    registry = SchemaRegistry()

    assert _schema_field(registry, "Contract", "naics.code").type is str
    assert _schema_field(registry, "Vehicle", "awardees.orders.naics_code").type is str
    assert _schema_field(registry, "Contract", "government_furnished_property").type is bool


# Routes whose rows decode as these models with every key the API sent: those the API doesn't shape, and the reference lists when no shape goes out; the record observed their rows directly.
UNSHAPED = {
    "assistance_listings": "AssistanceListing",
    "departments": "Department",
    "entities_lcats": "Lcat",
    "idvs_lcats": "Lcat",
    "mas_sins": "MasSin",
    "naics": "Naics",
    "offices": "Office",
    "psc": "PSC",
    "contracts_transactions": "AwardTransaction",
    "idvs_transactions": "AwardTransaction",
    "budget-accounts_quarters": "BudgetAccountQuarter",
    "budget-accounts_recipients": "BudgetAccountRecipient",
    "entities_budget_flows": "EntityBudgetFlow",
    "entities_metrics": "MetricsRow",
    "naics_metrics": "MetricsRow",
    "psc_metrics": "MetricsRow",
    "sled-opportunities_revisions": "SledOpportunityRevision",
    "assistance-grants_transactions": "AssistanceTransaction",
    "assistance-loans_listings": "AssistanceAwardListing",
}


def _tree(resource: str) -> dict[str, Any]:
    """A shape tree of the paths the record observed for a route with none in the contract."""
    root: dict[str, Any] = {}
    for raw in OBSERVED[resource]:
        node = root
        for name in raw.replace("[]", "").split("."):
            node = node.setdefault(name, {})

    def convert(node: dict[str, Any]) -> dict[str, Any]:
        return {
            "fields": [name for name, child in node.items() if not child],
            "expands": {name: convert(child) for name, child in node.items() if child},
        }

    return convert(root)


@pytest.mark.parametrize(("resource", "model"), sorted(UNSHAPED.items()))
def test_every_json_form_of_an_unshaped_row_decodes_to_the_paths_one_type(resource, model):
    factory = TangoClient(api_key="k")._model_factory
    row_type = getattr(tango_models, model)

    found = []
    for row in _rows(resource, _tree(resource)):
        decoded = factory.create_unshaped_instance(row, row_type, row_type)
        assert isinstance(decoded, row_type)
        found += _mismatches(resource, decoded)

    assert found == []


@pytest.mark.parametrize(("resource", "model"), sorted(UNSHAPED.items()))
def test_each_unshaped_row_field_takes_the_type_map_type(resource, model):
    test_each_typed_schema_field_takes_the_type_map_type(resource, model)


def test_each_schema_field_prod_sends_null_is_optional():
    registry = SchemaRegistry()
    found = []
    checked = 0
    for resource, model in sorted({**DECODED, **UNSHAPED}.items()):
        for raw, entry in OBSERVED[resource].items():
            if raw.endswith("[]") or "null" not in entry["types"]:
                continue
            field = _schema_field(registry, model, raw.replace("[]", ""))
            if field is None:
                continue
            checked += 1
            if not field.is_optional:
                found.append(f"{resource}:{raw} ({model})")

    assert checked >= 100
    assert found == []
