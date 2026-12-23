#!/usr/bin/env python3
"""Derive contracts/observed_shape_types.json, the overlay's type map, from the pinned prod observations.

contracts/observed_types.json is the cross-SDK record of the JSON type prod sends at every path of every resource, pinned byte for byte as the four SDKs share it, with no example values.
Each path's SDK type comes from that record by one rule per concept, so a concept has one type wherever it appears:

- codes and identifiers (`code`, `*_code`, NAICS, `*_number`, ...) are `str`, even where prod sends an integer;
- counts, ranks, years, and indexes are `int`, even where prod sends a digit string;
- money and ratios are `Decimal`, whether prod sends a number or a numeric string;
- `Y`/`N` flags (FLAG_PATHS, whose values the pinned record doesn't carry) are `bool`;
- dates are `date` and datetimes `datetime`; a path sending both is `datetime`;
- an object sent as JSON text is an object, and a map keyed by data (`<map>.*`) or an upstream record (UPSTREAM_PATHS) is a map, unless the contract names the map's fields, which then take the wildcard's type.

A path no row filled or sent takes its type from the API's model field where UNOBSERVED names it, and is otherwise left out, so the overlay types it from its name.
A sub-route's or nested copy's path takes the type of the path it copies, from every copy's rows together.

Run: uv run python scripts/derive_shape_types.py                      # rewrite the type map
     uv run python scripts/derive_shape_types.py --check              # exit 1 when it is stale
     uv run python scripts/derive_shape_types.py --pin observed-types.pinned.json   # pin a new record, then rewrite
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACT = REPO_ROOT / "contracts" / "filter_shape_contract.json"
PINNED = REPO_ROOT / "contracts" / "observed_types.json"
OUT = REPO_ROOT / "contracts" / "observed_shape_types.json"

# Sub-routes serve their parent resource's rows.
SAME_ROWS = {
    "agencies_contracts_awarding": "contracts",
    "agencies_contracts_funding": "contracts",
    "entities_contracts": "contracts",
    "idvs_awards": "contracts",
    "otidvs_awards": "otas",
    "vehicles_orders": "contracts",
    "entities_idvs": "idvs",
    "idvs_idvs": "idvs",
    "entities_otas": "otas",
    "entities_otidvs": "otidvs",
    "contracts_subawards": "subawards",
    "entities_subawards": "subawards",
    "entities_subgrants": "assistance/subgrants",
    "assistance_direct_payments_subgrants": "assistance/subgrants",
}
# Rows nested in another resource's, as (prefix, resource, prefix there): an IDV's awards and a vehicle's awardees' orders are contract rows, its awardees IDV rows, and its opportunity an opportunity row; every award type's transactions, and both transaction sub-routes, are contract transaction rows.
NESTED_ROWS = {
    "idvs": (
        ("awards[].", "contracts", ""),
        ("transactions[].", "contracts", "transactions[]."),
    ),
    "vehicles": (
        ("awardees[].orders[].", "contracts", ""),
        ("awardees[].", "idvs", ""),
        ("opportunity.", "opportunities", ""),
    ),
    "otas": (("transactions[].", "contracts", "transactions[]."),),
    "otidvs": (("transactions[].", "contracts", "transactions[]."),),
    "contracts_transactions": (("", "contracts", "transactions[]."),),
    "idvs_transactions": (("", "contracts", "transactions[]."),),
    "sled-opportunities_revisions": (("", "sled/opportunities", "revisions[]."),),
}

# Upstream records passed through as their source sent them, which stay maps; a map keyed by data the record already collapses to `<map>.*`.
UPSTREAM_PATHS = {
    ("grants", "forecast"),
    ("grants", "opportunity_history"),
    ("grants", "synopsis"),
}

# Leaves prod fills with only `Y` or `N`, checked against every sampled row; the pinned record keeps no values to show it.
FLAG_PATHS = {
    ("contracts", "government_furnished_property"),
    ("contracts", "local_area_set_aside"),
    ("contracts", "purchase_card_as_payment_method"),
    ("contracts", "simplified_procedures_for_certain_commercial_items"),
    ("idvs", "government_furnished_property"),
    ("idvs", "local_area_set_aside"),
    ("idvs", "simplified_procedures_for_certain_commercial_items"),
    ("vehicles", "competition_details.simplified_procedures_for_certain_commercial_items"),
    ("otas", "consortia"),
    ("otidvs", "consortia"),
    ("dibbs/rfqs", "set_aside"),
}

# Paths no sampled row filled or sent, typed from the API's model field where the overlay's name rule would type them otherwise.
UNOBSERVED = {
    ("budget/accounts", "unlinked_obligated"): "Decimal",  # FloatField, an amount
    ("contracts", "dod_transaction_number"): "str",  # SmallIntegerField, but an identifier
    ("entities", "g2x_employee_count"): "str",  # CharField, a size band
    ("exclusions", "more_locations"): "object",  # JSONField
    ("gsa_elibrary_contracts", "active"): "bool",  # computed boolean
    ("gsa_elibrary_contracts", "listed"): "bool",  # BooleanField
    ("gsa_elibrary_contracts", "delisted_on"): "date",  # DateField
    ("gsa_elibrary_contracts", "current_option_period_end_date"): "date",  # DateField
    ("idvs", "gsa_elibrary.active"): "bool",  # computed boolean
    ("idvs", "gsa_elibrary.listed"): "bool",  # BooleanField
    ("idvs", "gsa_elibrary.delisted_on"): "date",  # DateField
    ("idvs", "gsa_elibrary.current_option_period_end_date"): "date",  # DateField
    ("idvs", "gsa_elibrary.source_data"): "object",  # JSONField, left out of `gsa_elibrary(*)`
    ("notices", "deadline_suspect"): "bool",  # BooleanField
    ("opportunities", "deadline_suspect"): "bool",  # BooleanField
    ("organizations", "end_date"): "datetime",  # DateTimeField
    ("sbir/solicitations", "documents.n_chars"): "int",  # IntegerField
    ("sbir/solicitations", "documents.n_pages"): "int",  # IntegerField
    ("sbir/topics", "solicitation.out_of_cycle"): "bool",  # BooleanField
    ("vehicles", "opportunity.deadline_suspect"): "bool",  # BooleanField
}

# The stored transaction snapshot a bare `transactions` leaf sends, beyond the five fields the expand names: the API's model column types where it has one, else the concept prod's snapshot rows show (dates `YYYY-MM-DD`, `last_modified_date` a naive datetime, `Y`/`N` flags).
SNAPSHOT_FIELDS = {
    "transaction_number": "str",
    "created_by": "str",
    "created_date": "date",
    "last_modified_by": "str",
    "last_modified_date": "datetime",
    "current_completion_date": "date",
    "ultimate_completion_date": "date",
    "last_date_to_order": "date",
    "base_and_all_options_value": "Decimal",
    "base_and_exercised_options_value": "Decimal",
    "total_estimated_order_value": "Decimal",
    "non_governmental_dollars": "Decimal",
    "undefinitized_action": "str",
    "contingency_humanitarian_or_peacekeeping_operation": "str",
    "purchase_card_as_payment_method": "bool",
    "domestic_or_foreign_entity": "str",
    "approved_by": "str",
    "approval_date": "date",
    "status": "str",
    "closed_status": "bool",
    "closed_by": "str",
    "closed_date": "date",
}
UNOBSERVED |= {("contracts", f"transactions.{key}"): kind for key, kind in SNAPSHOT_FIELDS.items()}

_CODE = re.compile(
    r"(^|_)(code|codes|naics|psc|uei|cage|cgac)$|_number$|^top_naics$|identifier$|^department_id$"
)
_MONEY = re.compile(
    r"(amount|value|price|ceiling|floor|funding|obligated|obligations|outlayed|cost|dollars|"
    r"_ba|percent_difference|_pct|_share|_ratio|_rate|_cagr|_hhi|^revenue_limit)(_capped)?$"
)
_COUNT = re.compile(r"^(index|year|month|quarter|sequence)$|_count$|^number_of_|_rank$|_year$")


def canonical(resource: str, path: str) -> tuple[str, str]:
    """The resource and path a sub-route's or nested copy's path copies, so every copy of a concept takes one type; paths keep their `[]` list markers."""
    if resource in SAME_ROWS:
        return canonical(SAME_ROWS[resource], path)
    for prefix, target, under in NESTED_ROWS.get(resource, ()):
        if path.startswith(prefix) and path != prefix.rstrip("."):
            return canonical(target, under + path[len(prefix) :])
    return resource, path


def is_code(leaf: str) -> bool:
    return bool(_CODE.search(leaf)) and not leaf.startswith("number_of")


def is_money(leaf: str) -> bool:
    return bool(_MONEY.search(leaf))


def is_count(leaf: str) -> bool:
    return bool(_COUNT.search(leaf))


def _kinds(entry: dict[str, Any]) -> set[str]:
    kind = entry.get("string_kind")
    if kind is None:
        return set()
    return set(kind) if isinstance(kind, list) else {kind}


def scalar_type(resource: str, path: str, entry: dict[str, Any]) -> str:
    """The SDK type of a scalar path, by the concept its name and JSON values show."""
    leaf = path.rsplit(".", 1)[-1]
    types = set(entry["types"]) - {"null"}
    kinds = _kinds(entry)
    if types == {"boolean"}:
        return "bool"
    if types <= {"integer", "number"}:
        if is_code(leaf):
            return "str"
        return "Decimal" if "number" in types or is_money(leaf) else "int"
    if types <= {"string", "integer"} and "integer" in types:
        if is_code(leaf):
            return "str"
        raise SystemExit(f"error: {resource}:{path} arrives as {sorted(types)}; add a rule")
    if types == {"string"}:
        if (resource, path) in FLAG_PATHS:
            return "bool"
        if kinds and kinds <= {"date", "compact_date"}:
            return "date"
        if kinds and kinds <= {"date", "datetime"}:
            return "datetime"
        if kinds and kinds <= {"decimal", "digits"} and is_money(leaf):
            return "Decimal"
        if kinds == {"digits"} and is_count(leaf):
            return "int"
        return "str"
    raise SystemExit(f"error: {resource}:{path} arrives as {sorted(types)}; add a rule")


def _merge(into: dict[str, Any], entry: dict[str, Any]) -> None:
    """Union two observations of one path: the JSON types and string kinds each sent, and the non-null count."""
    into["types"] = sorted(set(into["types"]) | set(entry["types"]))
    into["non_null"] = into["non_null"] + entry["non_null"]
    kinds = _kinds(into) | _kinds(entry)
    if kinds:
        into["string_kind"] = sorted(kinds) if len(kinds) > 1 else next(iter(kinds))


def observations(pinned: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """Each resource's own paths, and under each concept's canonical resource and path, the union of every copy's observations."""
    resources: dict[str, dict[str, dict[str, Any]]] = {}
    for res, paths in pinned["resources"].items():
        for path, entry in paths.items():
            for target, target_path in {(res, path), canonical(res, path)}:
                dest = resources.setdefault(target, {})
                if target_path in dest:
                    _merge(dest[target_path], entry)
                else:
                    dest[target_path] = dict(entry)
    return resources


def freeform_prefixes(tree: dict[str, Any] | None, prefix: str = "") -> list[str]:
    """The paths of a shape tree's freeform objects (`name(*)` with nothing named under it), whose keys are their source's data rather than shape fields."""
    found = []
    for name, child in ((tree or {}).get("expands") or {}).items():
        if not child.get("expands") and set(child.get("fields") or []) <= {"*"}:
            found.append(f"{prefix}{name}")
        else:
            found += freeform_prefixes(child, f"{prefix}{name}.")
    return found


def named_fields(tree: dict[str, Any] | None, prefix: str = "") -> dict[str, list[str]]:
    """The fields the shape tree names under each of its expands, by path."""
    found: dict[str, list[str]] = {}
    for name, child in ((tree or {}).get("expands") or {}).items():
        fields = [f for f in child.get("fields") or [] if f != "*"]
        if fields:
            found[f"{prefix}{name}"] = fields
        found.update(named_fields(child, f"{prefix}{name}."))
    return found


def derive_resource(
    resource: str,
    paths: dict[str, dict[str, Any]],
    folded: dict[str, dict[str, dict[str, Any]]],
    freeform: list[str],
    named: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Each of a resource's paths typed from the folded observation of the concept it copies."""

    def seen(raw_path: str) -> dict[str, Any] | None:
        target, target_path = canonical(resource, raw_path)
        return folded.get(target, {}).get(target_path)

    maps = [
        raw.replace("[]", "")
        for raw in paths
        if f"{raw}.*" in paths or _bare(canonical(resource, raw)) in UPSTREAM_PATHS
    ]
    out: dict[str, Any] = {}
    for raw, own in paths.items():
        if raw.endswith("[]"):
            continue
        if any(raw.replace("[]", "").startswith(f"{f}.") for f in [*freeform, *maps]):
            continue
        path = raw.replace("[]", "")
        key = _bare(canonical(resource, raw))
        if path in maps and f"{raw}.*" in paths and (named or {}).get(path):
            # The contract fixes this object's fields; the record collapsed it only because their names look like data, so each named field takes the wildcard's type.
            out[path] = {"is_list": "array" in own["types"], "kind": "object"}
            wildcard = paths[f"{raw}.*"]
            for field in (named or {})[path]:
                out[f"{path}.{field}"] = {
                    "is_list": False,
                    "kind": "scalar",
                    "type": scalar_type(resource, f"{path}.{field}", wildcard),
                }
            continue
        if path in maps:
            out[path] = {"is_list": "array" in own["types"], "kind": "map"}
            continue
        entry = seen(raw) or own
        is_list = "array" in entry["types"]
        element = seen(f"{raw}[]") if is_list else entry
        if element is None or element["non_null"] == 0:
            known = UNOBSERVED.get(key)
            if known == "object":
                out[path] = {"is_list": is_list, "kind": "object"}
            elif known:
                out[path] = {"is_list": is_list, "kind": "scalar", "type": known}
            elif is_list:
                out[path] = {"is_list": True, "kind": "scalar"}
            continue
        types = set(element["types"]) - {"null"}
        if "object" in types or "json_object" in _kinds(element):
            children = {p[len(raw) + 1 :] for p in paths if p.startswith(raw + ".")}
            children |= {p[len(raw) + 3 :] for p in paths if p.startswith(raw + "[].")}
            kind = "code_object" if children == {"code", "description"} else "object"
            out[path] = {"is_list": is_list, "kind": kind}
            continue
        out[path] = {
            "is_list": is_list,
            "kind": "scalar",
            "type": scalar_type(*key, element),
        }
    for (target, path), known in UNOBSERVED.items():
        if target == resource and path not in out:
            kind = "object" if known == "object" else "scalar"
            out[path] = {
                "is_list": False,
                "kind": kind,
                **({"type": known} if kind == "scalar" else {}),
            }
    return dict(sorted(out.items()))


def derive(pinned: dict[str, Any], contract: dict[str, Any]) -> dict[str, Any]:
    trees = {res: (r.get("runtime") or {}).get("shape") for res, r in contract["resources"].items()}
    folded = observations(pinned)
    return {
        res: {
            "paths": derive_resource(
                res, paths, folded, freeform_prefixes(trees.get(res)), named_fields(trees.get(res))
            )
        }
        for res, paths in sorted(pinned["resources"].items())
    }


def _bare(key: tuple[str, str]) -> tuple[str, str]:
    """A canonical key without its list markers, as the rule tables write paths."""
    return key[0], key[1].replace("[]", "")


def example_paths(record: dict[str, Any]) -> list[str]:
    """The paths that carry example values, which the pinned record must not: it holds types, never prod data."""
    return [
        f"{res}:{path}"
        for res, paths in record["resources"].items()
        for path, entry in paths.items()
        if "examples" in entry
    ]


def render(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument(
        "--pin", type=Path, help="Pin this observation record as is; it must carry no examples."
    )
    ap.add_argument("--check", action="store_true", help="Exit 1 when the type map is stale.")
    args = ap.parse_args()

    if args.pin:
        source = args.pin.read_bytes()
        carrying = example_paths(json.loads(source))
        if carrying:
            print(
                f"error: {args.pin} carries example values, at {carrying[0]} and {len(carrying) - 1} more"
            )
            return 1
        PINNED.write_bytes(source)
    pinned = json.loads(PINNED.read_text())
    rendered = render(derive(pinned, json.loads(CONTRACT.read_text())))
    if args.check:
        stale = []
        if example_paths(pinned):
            stale.append(
                f"{PINNED.relative_to(REPO_ROOT)} carries example values; re-pin a record without them"
            )
        if not OUT.exists() or OUT.read_text() != rendered:
            stale.append(
                f"{OUT.relative_to(REPO_ROOT)} is stale; regenerate with: uv run python scripts/derive_shape_types.py"
            )
        print("\n".join(stale) or f"{OUT.relative_to(REPO_ROOT)} is current.")
        return 1 if stale else 0
    OUT.write_text(rendered)
    print(f"wrote {OUT.relative_to(REPO_ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
