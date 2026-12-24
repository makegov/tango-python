#!/usr/bin/env python3
"""Generate tango/shapes/generated_overlay.py — the reverse shape-coverage overlay.

check_shape_coverage.py detects fields/expands Tango's shape trees expose that the
hand-curated tango/shapes/explicit_schemas.py does not capture. This generates the
schema additions that close every such gap, and SchemaRegistry merges the result
over the base so the SDK's typed shape API accepts everything the API returns.

Inputs (both vendored — regenerates with no network/API key):
  contracts/filter_shape_contract.json   Tango's shape trees (names + nesting), and the
                                          response field types they publish (`field_types`, expand `many`).
  contracts/observed_shape_types.json    per-path types/list-ness, derived from the
                                          pinned prod observations by scripts/derive_shape_types.py.

Reads the curated base directly from explicit_schemas.EXPLICIT_SCHEMAS — never
through SchemaRegistry, which auto-merges this overlay (that would feed the
generator its own output).

Type resolution per field: the contract's published type -> live-API observation -> structural equivalence (vehicles.awardees mirror idvs, .orders mirror contracts) -> name heuristic.
The SDK's own conventions still beat a contract scalar type (see contract_scalar), and an observed object or list beats it too.
A contract type of `unknown`, or none (an older contract), falls through to the rest; CONTRACT_TYPES maps the contract's vocabulary to the SDK's types.
An expand is a list when the contract says `many: true`, one object on `false`, and falls through to the observation on `null`.
{code,description} expands point at the shared "CodeDescription" schema; freeform
("*") expands stay plain dicts. Identical nested shapes are interned to one schema.

Run: uv run python scripts/generate_shape_overlay.py            # writes the module
     uv run python scripts/generate_shape_overlay.py --report   # print gaps, write nothing
     uv run python scripts/generate_shape_overlay.py --check    # exit 1 if the module is stale
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACT = REPO_ROOT / "contracts" / "filter_shape_contract.json"
OBSERVED = REPO_ROOT / "contracts" / "observed_shape_types.json"
OUT = REPO_ROOT / "tango" / "shapes" / "generated_overlay.py"

sys.path.insert(0, str(REPO_ROOT))

import json  # noqa: E402

sys.path.insert(0, str(REPO_ROOT / "scripts"))
from check_shape_coverage import RESOURCE_TO_MODEL  # noqa: E402
from derive_shape_types import FLAG_PATHS, UNOBSERVED, canonical, is_code, is_money  # noqa: E402

from tango.shapes.explicit_schemas import EXPLICIT_SCHEMAS  # noqa: E402

contract: dict = {}
observed: dict = {}

DATE_NAMES = {"start_date", "end_date", "award_date"}


def base_schema(ref):
    if ref is None:
        return None
    name = ref if isinstance(ref, str) else getattr(ref, "__name__", str(ref))
    return EXPLICIT_SCHEMAS.get(name) or None


def heuristic(name: str) -> tuple[str, bool]:
    n = name.lower()
    if n.endswith("_date") or n in DATE_NAMES:
        return "date", False
    if n.endswith(("_datetime", "_at", "_timestamp")) or n in {"created", "modified"}:
        return "datetime", False
    if n.endswith(("_amount", "_value", "_price", "_obligations", "_ceiling", "_cost", "_fee")):
        return "Decimal", False
    if n.startswith(("is_", "has_")):
        return "bool", False
    if n.endswith(("_count", "_rank")) or n.startswith("number_of_"):
        return "int", False
    return "str", False


# The contract's scalar response types -> the SDK type that decodes them.
# `number` reads as Decimal like every other amount; uuid and time values stay strings.
CONTRACT_TYPES = {
    "string": "str",
    "integer": "int",
    "number": "Decimal",
    "decimal": "Decimal",
    "boolean": "bool",
    "date": "date",
    "datetime": "datetime",
    "time": "str",
    "uuid": "str",
}
# Types that say only that the value is JSON with undescribed keys; an observation refines them.
CONTRACT_OPAQUE = {"object", "json"}


def observed_paths(res: str) -> dict:
    return observed.get(res, {}).get("paths", {})


def equiv_lookup(res: str, path: str, name: str):
    full = f"{path}.{name}" if path and path != "(root)" else name
    if res == "vehicles":
        if full.startswith("awardees.orders."):
            return observed_paths("contracts").get(full[len("awardees.orders.") :])
        if full.startswith("awardees."):
            return observed_paths("idvs").get(full[len("awardees.") :])
    return None


def resolve_scalar(res: str, path: str, name: str) -> tuple[str, bool, bool]:
    """The observed (or structurally equivalent) type and list-ness, else the name heuristic's; the last item says whether it was guessed from the name."""
    full = f"{path}.{name}" if path and path != "(root)" else name
    for d in (observed_paths(res).get(full), equiv_lookup(res, path, name)):
        if d and d.get("kind") == "scalar":
            # Only empty lists were observed: the list-ness is known, the element type falls back to the name.
            return d.get("type") or heuristic(name)[0], bool(d.get("is_list")), False
        # A field (not an expand) the API fills with an object, such as a contact or an address, or with a map keyed by data.
        if d and d.get("kind") in ("object", "code_object", "map"):
            return "dict", bool(d.get("is_list")), False
    return *heuristic(name), True


def observed_node(res: str, full: str) -> dict | None:
    """A shape-tree node for an object field the type map knows the keys of, so it gets a schema like an expand; None when it knows none."""
    paths = observed_paths(res)
    if (paths.get(full) or {}).get("kind") not in ("object", "code_object"):
        return None
    children = sorted({p[len(full) + 1 :].split(".")[0] for p in paths if p.startswith(full + ".")})
    if not children:
        return None
    node: dict = {"fields": [], "expands": {}}
    for child in children:
        sub = observed_node(res, f"{full}.{child}")
        if sub is None:
            node["fields"].append(child)
        else:
            node["expands"][child] = sub
    return node


def field_entry(res: str, path: str, name: str, published: dict | None = None) -> dict:
    """A plain field's schema entry: the contract's published type when it names one, else its observed or guessed scalar type, or a nested schema when the type map knows the object's keys."""
    t = (published or {}).get("type")
    if t in CONTRACT_TYPES:
        return contract_scalar(res, path, name, t)
    if t == "array" and (published or {}).get("items") in CONTRACT_TYPES:
        return entry(CONTRACT_TYPES[published["items"]], True, True)
    fallback = observed_entry(res, path, name)
    full = f"{path}.{name}" if path and path != "(root)" else name
    seen = observed_paths(res).get(full) or equiv_lookup(res, path, name)
    if t in CONTRACT_OPAQUE and not seen:
        return entry("dict", True, False)
    if t == "array":
        if (published or {}).get("items") in CONTRACT_OPAQUE and not seen:
            return entry("dict", True, True)
        return {**fallback, "is_list": True}
    return fallback


def contract_scalar(res: str, path: str, name: str, t: str) -> dict:
    """A contract scalar type, unless an observed object or list, or one of the type map's own conventions, says otherwise.

    The conventions are derive_shape_types.py's: `Y`/`N` flags are `bool`, codes `str`, money `Decimal`.
    A contract string keeps the type its observed values decode to.
    An UNOBSERVED override reads the same model field the contract does, so the contract replaces it.
    """
    full = f"{path}.{name}" if path and path != "(root)" else name
    key = canonical(res, full)
    seen = observed_paths(res).get(full) or equiv_lookup(res, path, name)
    if key in UNOBSERVED:
        seen = None
    if seen and (seen.get("kind") != "scalar" or seen.get("is_list")):
        return observed_entry(res, path, name)
    decoded = (seen or {}).get("type")
    if key in FLAG_PATHS:
        typ = "bool"
    elif t == "string":
        typ = decoded or ("Decimal" if is_money(name) else "str")
    elif t in ("integer", "number", "decimal") and (decoded == "str" or is_code(name)):
        typ = "str"
    elif t in ("integer", "number", "decimal") and (decoded == "Decimal" or is_money(name)):
        typ = "Decimal"
    else:
        typ = CONTRACT_TYPES[t]
    return entry(typ, True, False)


def observed_entry(res: str, path: str, name: str) -> dict:
    full = f"{path}.{name}" if path and path != "(root)" else name
    node = observed_node(res, full)
    if node is not None:
        return expand_entry(res, path, name, node)
    t, lst, guessed = resolve_scalar(res, path, name)
    return entry(t, True, lst, guessed=guessed)


def is_code_object(node: dict, res: str, path: str, name: str) -> bool:
    if set(node.get("fields", []) or []) == {"code", "description"} and not (
        node.get("expands") or {}
    ):
        return True
    full = f"{path}.{name}" if path and path != "(root)" else name
    d = observed_paths(res).get(full) or equiv_lookup(res, path, name)
    return bool(d and d.get("kind") == "code_object")


def node_is_list(res: str, path: str, name: str, node: dict | None = None) -> bool:
    if isinstance((node or {}).get("many"), bool):
        return node["many"]
    full = f"{path}.{name}" if path and path != "(root)" else name
    d = observed_paths(res).get(full) or equiv_lookup(res, path, name)
    return bool(d and d.get("is_list"))


def is_wildcard(node: dict) -> bool:
    return "*" in (node.get("fields", []) or [])


nested_schemas: dict[str, dict] = {}
_by_signature: dict[tuple, str] = {}


def _sig(schema: dict) -> tuple:
    return tuple(sorted((k, (v["type"], v["is_list"], v.get("nested"))) for k, v in schema.items()))


def _title(name: str) -> str:
    return "".join(w.title() for w in name.split("_"))


def intern_nested(preferred: str, schema: dict) -> str:
    sig = _sig(schema)
    if sig in _by_signature:
        return _by_signature[sig]
    # SchemaRegistry merges a generated schema into any curated one of the same name, so a name the base already uses would retype that model's fields.
    name, i = preferred, 2
    while name in nested_schemas or name in EXPLICIT_SCHEMAS:
        name, i = f"{preferred}{i}", i + 1
    nested_schemas[name] = schema
    _by_signature[sig] = name
    return name


def entry(
    t: str, is_optional: bool, is_list: bool, nested: str | None = None, guessed: bool = False
) -> dict:
    """A schema entry; `guessed` marks a type only the name heuristic chose, which any grounded type for the same field outranks."""
    return {
        "type": t,
        "is_optional": is_optional,
        "is_list": is_list,
        "nested": nested,
        "guessed": guessed,
    }


def outranks(new: dict, cur: dict | None) -> bool:
    """Whether `new` should replace `cur` for the same field: a guess never replaces a published or observed type, whichever tree is walked first; otherwise the later entry decides."""
    return cur is None or not new.get("guessed") or bool(cur.get("guessed"))


def build_nested(res: str, path: str, name: str, node: dict) -> str:
    npath = f"{path}.{name}" if path and path != "(root)" else name
    schema: dict[str, dict] = {}
    published = node.get("field_types") or {}
    for f in node.get("fields", []) or []:
        if f == "*":
            continue
        schema[f] = field_entry(res, npath, f, published.get(f))
    for cname, cnode in (node.get("expands") or {}).items():
        schema[cname] = expand_entry(res, npath, cname, cnode)
    return intern_nested(_title(name), schema)


def expand_entry(res: str, path: str, ename: str, enode: dict) -> dict:
    is_list = node_is_list(res, path, ename, enode)
    if is_wildcard(enode):
        return entry("dict", True, is_list)
    if is_code_object(enode, res, path, ename):
        return entry("dict", True, is_list, nested="CodeDescription")
    return entry("dict", True, is_list, nested=build_nested(res, path, ename, enode))


overlay: dict[str, dict[str, dict]] = {}
report_rows: list[str] = []


def put(container: str, name: str, e: dict) -> None:
    """Record an overlay entry, unioning nested schemas when two resources reach the same container.

    A model can be reached from its own resource and as another resource's expand (`opportunities` vs `vehicles.opportunity`), and those trees can expose different sub-fields.
    Overwriting let a narrower embed hide fields the resource itself serves; the union only adds the missing ones.
    For a field both trees define, a published or observed type beats a name-heuristic guess regardless of walk order, since a tree that publishes `unknown` for a field says nothing about it; between two of the same standing the later entry decides.
    """
    cur = overlay.setdefault(container, {}).get(name)
    nested = {cur.get("nested") if cur else None, e.get("nested")}
    if cur and None not in nested and "CodeDescription" not in nested and len(nested) == 2:
        merged = dict(nested_schemas[cur["nested"]])
        for field, fe in nested_schemas[e["nested"]].items():
            if outranks(fe, merged.get(field)):
                merged[field] = fe
        e = {**e, "nested": intern_nested(re.sub(r"\d+$", "", e["nested"]), merged)}
    elif not outranks(e, cur):
        return
    overlay[container][name] = e


def walk(res: str, path: str, node: dict, schema, container: str) -> None:
    if schema is None:
        return
    fields = node.get("fields", []) or []
    published = node.get("field_types") or {}
    if "*" not in fields:
        for f in fields:
            if f != "*" and f not in schema:
                e = field_entry(res, path, f, published.get(f))
                put(container, f, e)
                report_rows.append(
                    f"{res}:{path or '(root)'}.{f}  ->  {e['nested'] or e['type']}{'[]' if e['is_list'] else ''}"
                )
    for ename, enode in (node.get("expands") or {}).items():
        fs = schema.get(ename)
        child_path = f"{path}.{ename}" if path and path != "(root)" else ename
        nested_name = getattr(fs, "nested_model", None) if fs is not None else None
        child_schema = base_schema(nested_name) if nested_name else None
        if fs is None or child_schema is None:
            if is_wildcard(enode) and fs is not None:
                continue
            put(container, ename, expand_entry(res, path, ename, enode))
            report_rows.append(f"{res}:{path or '(root)'}.{ename}  ->  expand")
        else:
            walk(res, child_path, enode, child_schema, container=nested_name)


def build(contract_data: dict, observed_data: dict) -> None:
    """Fill the overlay from a contract and a type map, replacing any earlier build."""
    global contract, observed
    contract, observed = contract_data, observed_data
    for state in (nested_schemas, _by_signature, overlay, report_rows):
        state.clear()
    for rkey, r in contract["resources"].items():
        shape = (r.get("runtime") or {}).get("shape")
        if not shape:
            continue
        model_name = RESOURCE_TO_MODEL.get(rkey)
        schema = base_schema(model_name)
        if schema is None:
            published = shape.get("field_types") or {}
            s: dict[str, dict] = {}
            for f in shape.get("fields", []) or []:
                if f == "*":
                    continue
                s[f] = field_entry(rkey, "", f, published.get(f))
            for cname, cnode in (shape.get("expands") or {}).items():
                s[cname] = expand_entry(rkey, "", cname, cnode)
            if model_name:
                for name, e in s.items():
                    put(model_name, name, e)
            continue
        walk(rkey, "", shape, schema, container=model_name)


def render_field(name: str, e: dict) -> str:
    args = [
        f'name="{name}"',
        f"type={e['type']}",
        f"is_optional={e['is_optional']}",
        f"is_list={e['is_list']}",
    ]
    if e.get("nested"):
        args.append(f'nested_model="{e["nested"]}"')
    return f'"{name}": FieldSchema({", ".join(args)}),'


def referenced_nested() -> set[str]:
    """The generated nested schemas some overlay field reaches; one built for a resource no model maps is never read."""
    reached: set[str] = set()
    pending = [e.get("nested") for fields in overlay.values() for e in fields.values()]
    while pending:
        ref = pending.pop()
        if ref in nested_schemas and ref not in reached:
            reached.add(ref)
            pending += [e.get("nested") for e in nested_schemas[ref].values()]
    return reached


def emit() -> str:
    used = referenced_nested()
    lines = [
        '"""GENERATED by scripts/generate_shape_overlay.py — do not edit by hand.',
        "",
        "Reverse shape-coverage overlay: the fields and expands Tango's shape trees",
        "expose that the hand-curated explicit_schemas.py did not capture. SchemaRegistry",
        "merges this over the base schemas so the SDK's typed shape API accepts everything",
        "the API returns. Regenerate after refreshing the vendored contract or observations.",
        '"""',
        "from __future__ import annotations",
        "",
        "from datetime import date, datetime  # noqa: F401",
        "from decimal import Decimal  # noqa: F401",
        "",
        "from tango.shapes.schema import FieldSchema",
        "",
    ]
    var = {ref: re.sub(r"(?<!^)(?=[A-Z])", "_", ref).upper() + "_SCHEMA" for ref in used}
    for ref in sorted(used):
        lines.append(f"{var[ref]}: dict[str, FieldSchema] = {{")
        for n in sorted(nested_schemas[ref]):
            lines.append("    " + render_field(n, nested_schemas[ref][n]))
        lines += ["}", ""]
    lines.append("GENERATED_NESTED: dict[str, dict[str, FieldSchema]] = {")
    for ref in sorted(used):
        lines.append(f'    "{ref}": {var[ref]},')
    lines += ["}", ""]
    lines.append("# container model-name -> additional field schemas (merged over base)")
    lines.append("GENERATED_OVERLAY: dict[str, dict[str, FieldSchema]] = {")
    for model in sorted(overlay):
        lines.append(f'    "{model}": {{')
        for n in sorted(overlay[model]):
            lines.append("        " + render_field(n, overlay[model][n]))
        lines.append("    },")
    lines += ["}", ""]
    return "\n".join(lines) + "\n"


def render() -> str:
    """The module as committed: the emitted source, ruff-fixed and formatted under the repo's config."""
    source = emit()
    for command in (["ruff", "check", "--fix", "--quiet"], ["ruff", "format"]):
        source = subprocess.run(
            ["uv", "run", *command, "--stdin-filename", str(OUT), "-"],
            cwd=REPO_ROOT,
            input=source,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    return source


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate the reverse shape-coverage overlay.")
    ap.add_argument(
        "--report", action="store_true", help="Print the gaps that would be closed; write nothing."
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 when the committed module differs from what the inputs generate.",
    )
    args = ap.parse_args()

    build(json.loads(CONTRACT.read_text()), json.loads(OBSERVED.read_text()))
    n_fields = sum(len(v) for v in overlay.values())
    n_nested = len(referenced_nested())
    if args.report:
        for row in sorted(report_rows):
            print(row)
        print(
            f"\n{n_fields} additions across {len(overlay)} containers, {n_nested} nested schemas."
        )
        return 0

    rendered = render()
    if args.check:
        if OUT.read_text() != rendered:
            print(
                f"{OUT.relative_to(REPO_ROOT)} is stale; regenerate with: uv run python scripts/generate_shape_overlay.py"
            )
            return 1
        print(f"{OUT.relative_to(REPO_ROOT)} is current.")
        return 0

    OUT.write_text(rendered)
    print(
        f"wrote {OUT.relative_to(REPO_ROOT)}: {n_fields} fields across {len(overlay)} containers, {n_nested} nested schemas."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
