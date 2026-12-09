#!/usr/bin/env python3
"""Sample the live Tango API to derive ground-truth shape types.

The vendored contract gives shape field NAMES + nesting but no types or list-ness.
This samples real records per resource — requesting the full shape from the
contract tree — and observes the actual JSON to derive, per dotted shape path:
py_type (str/int/Decimal/date/datetime/bool), is_list, is_optional, and whether a
node is a {code,description} code-object or a nested object.

Writes contracts/observed_shape_types.json, the vendored input to
scripts/generate_shape_overlay.py. Maintainer-run (needs TANGO_API_KEY, like
scripts/refresh_contract.py); regenerating the overlay itself needs no key.

Requests split per top-level expand (short URLs, isolates 400s) and prune
unknown-field paths on 400 then retry.

A scalar's type carries `checked: true` when this classifier wrote it. Older entries typed
any short digit string as a number, so they stay unchecked until a probe sees the path again.

--from-samples DIR observes recorded responses instead: `<resource>__list_*.json`
pages and `<resource>__detail_*.json` records, the resource's `/` written as `-`.
Each path they show replaces its observation and every other path is kept, so a
partial recording corrects what it covers. It needs no key and makes no request.

Run: TANGO_API_KEY=... uv run python scripts/probe_shape_types.py
     uv run python scripts/probe_shape_types.py --from-samples path/to/recordings
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACT = REPO_ROOT / "contracts" / "filter_shape_contract.json"
OUT = REPO_ROOT / "contracts" / "observed_shape_types.json"
SAMPLE = 40

try:
    from dotenv import load_dotenv

    load_dotenv(REPO_ROOT / ".env")
except ImportError:
    pass

BASE = os.getenv("TANGO_BASE_URL", "https://tango.makegov.com")

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
# ISO 8601's basic form; the API sends a few dates as `19980701`.
BASIC_DATE_RE = re.compile(r"^\d{8}$")


def build_shape(node: dict) -> str:
    parts = [f for f in (node.get("fields") or []) if f != "*"]
    for name, child in (node.get("expands") or {}).items():
        sub = build_shape(child)
        parts.append(f"{name}({sub})" if sub else name)
    return ",".join(parts)


def scalar_kind(v):
    """The SDK type a JSON scalar decodes to. A string stays `str` unless it is an ISO date or datetime: digit strings like `"057"` are codes, not numbers."""
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "Decimal"
    if isinstance(v, str):
        if DATE_RE.match(v) or (BASIC_DATE_RE.match(v) and _is_date(v)):
            return "date"
        if DT_RE.match(v):
            return "datetime"
        return "str"
    return None


def _is_date(v):
    try:
        date.fromisoformat(v)
    except ValueError:
        return False
    return True


def observe(value, node, path, obs):
    rec = obs.setdefault(path, {"kinds": set(), "list": False, "nonnull": False, "dictkeys": set()})
    if value is None:
        return
    rec["nonnull"] = True
    if isinstance(value, list):
        rec["list"] = True
        for item in value:
            observe(item, node, path, obs)
        return
    if isinstance(value, dict):
        rec["dictkeys"].update(value.keys())
        node = node or {}
        # A freeform object (a `*` expand or a dict-valued field) carries its source's own keys, which are data, not shape paths; a code object's two keys are shape.
        freeform = not node.get("expands") and not [f for f in node.get("fields") or [] if f != "*"]
        if freeform and set(value) != {"code", "description"}:
            return
        expands = node.get("expands") or {}
        for k, v in value.items():
            observe(v, expands.get(k, {}), f"{path}.{k}" if path else k, obs)
        return
    k = scalar_kind(value)
    if k:
        rec["kinds"].add(k)


def fetch(res_path, shape, headers, prune_rounds=4):
    params = {"shape": shape, "limit": SAMPLE}
    for _ in range(prune_rounds):
        r = httpx.get(f"{BASE}/api/{res_path}/", headers=headers, params=params, timeout=60)
        if r.status_code == 200:
            d = r.json()
            return d.get("results", d if isinstance(d, list) else [])
        if r.status_code == 400:
            try:
                issues = r.json().get("issues", [])
            except Exception:
                return []
            bad = {i.get("path") for i in issues if i.get("path")}
            if not bad:
                return []
            for b in bad:
                leaf = b.split(".")[-1]
                shape = re.sub(rf"(?<![\w]){re.escape(leaf)}(\([^)]*\))?", "", shape)
            params["shape"] = re.sub(r",{2,}", ",", shape).strip(",")
            continue
        return []
    return []


# Kinds that can share a path and the type that holds them all: an integral amount arrives as an int beside floats, a date-only value beside datetimes.
COMPATIBLE = {
    frozenset({"int", "Decimal"}): "Decimal",
    frozenset({"date", "datetime"}): "datetime",
}


def scalar_type(path, kinds):
    if len(kinds) <= 1:
        return next(iter(kinds), "str")
    joined = COMPATIBLE.get(frozenset(kinds))
    if joined is None:
        raise SystemExit(f"error: {path} arrives as {sorted(kinds)}; type it by hand")
    return joined


def derive(path, rec):
    if rec["dictkeys"] == {"code", "description"}:
        return {"kind": "code_object", "is_list": rec["list"]}
    if rec["list"] and not rec["dictkeys"] and not rec["kinds"]:
        # Only empty lists came back: the path is a list, but nothing says of what.
        return {"kind": "scalar", "is_list": True, "is_optional": True}
    if rec["dictkeys"]:
        return {"kind": "object", "is_list": rec["list"], "is_optional": not rec["nonnull"]}
    return {
        "kind": "scalar",
        "type": scalar_type(path, rec["kinds"]),
        "is_list": rec["list"],
        "is_optional": True,
        "checked": True,
    }


def recorded_rows(samples: Path, res: str) -> list:
    """The rows a recording holds for `res`, skipping error bodies, which have no `results` and none of a record's keys."""
    rows: list = []
    for path in sorted(samples.glob(f"{res.replace('/', '-')}__*.json")):
        data = json.loads(path.read_text())
        variant = path.stem.split("__", 1)[1]
        if variant.startswith("list") and isinstance(data, dict) and "results" in data:
            rows += data["results"]
        elif variant.startswith("detail") and isinstance(data, dict):
            if (
                not set(data) <= {"detail", "error", "code", "issues"}
                and "cloudflare_error" not in data
            ):
                rows.append(data)
    return rows


# Sub-routes serve their parent resource's rows, so what they record types the parent's paths too.
SAME_ROWS = {
    "agencies_contracts_awarding": "contracts",
    "agencies_contracts_funding": "contracts",
    "entities_contracts": "contracts",
    "idvs_awards": "contracts",
    "otidvs_awards": "contracts",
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
# A vehicle's awardees are IDV rows and their orders contract rows, as generate_shape_overlay.py assumes.
NESTED_ROWS = {"vehicles": (("awardees", "idvs"), ("orders", "contracts"))}


def _rows_by_resource(samples: Path, resources: list[str]) -> dict[str, list]:
    rows = {res: recorded_rows(samples, res) for res in resources}
    for res, parent in SAME_ROWS.items():
        rows.setdefault(parent, []).extend(rows.get(res, []))
    for res, chain in NESTED_ROWS.items():
        level = rows.get(res, [])
        for key, target in chain:
            level = [
                child
                for row in level
                for child in (row.get(key) or [])
                if isinstance(row, dict) and isinstance(child, dict)
            ]
            rows.setdefault(target, []).extend(level)
    return rows


def from_samples(samples: Path) -> int:
    contract = json.loads(CONTRACT.read_text())
    out = json.loads(OUT.read_text()) if OUT.exists() else {}
    all_rows = _rows_by_resource(samples, list(contract["resources"]))
    for res, r in contract["resources"].items():
        shape_tree = (r.get("runtime") or {}).get("shape")
        rows = all_rows.get(res, []) if shape_tree else []
        if not rows:
            continue
        obs: dict = {}
        for rec in rows:
            observe(rec, shape_tree, "", obs)
        entry = out.setdefault(res, {"records_seen": 0, "paths": {}})
        # A path seen only as null says nothing; one seen only as empty lists says it is a list, and keeps any element type already observed.
        seen = {}
        for p, v in obs.items():
            if not p or not (v["kinds"] or v["dictkeys"] or v["list"]):
                continue
            derived = derive(f"{res}:{p}", v)
            known = entry["paths"].get(p, {})
            if "type" not in derived and derived["kind"] == "scalar" and known.get("type"):
                derived = {**known, "is_list": True}
            seen[p] = derived
        entry["records_seen"] += len(rows)
        entry["paths"] = {**entry["paths"], **seen}
        print(f"{res:38} rows={len(rows):4} paths={len(seen)}", file=sys.stderr)
    OUT.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    print(f"\nwrote {OUT}", file=sys.stderr)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Derive per-path shape types from API responses.")
    ap.add_argument(
        "--from-samples", type=Path, help="Observe recorded responses in this directory."
    )
    args = ap.parse_args()
    if args.from_samples:
        return from_samples(args.from_samples)

    key = os.getenv("TANGO_API_KEY")
    if not key:
        print("error: TANGO_API_KEY not set", file=sys.stderr)
        return 2
    headers = {"X-API-KEY": key}
    contract = json.loads(CONTRACT.read_text())
    out = {}
    for res, r in contract["resources"].items():
        shape_tree = (r.get("runtime") or {}).get("shape")
        if not shape_tree:
            continue
        obs: dict = {}
        root_fields = [f for f in (shape_tree.get("fields") or []) if f != "*"]
        chunks = [{"fields": root_fields, "expands": {}}] if root_fields else []
        for name, child in (shape_tree.get("expands") or {}).items():
            chunks.append({"fields": root_fields[:1], "expands": {name: child}})
        got = 0
        for ch in chunks:
            shape = build_shape(ch)
            if not shape:
                continue
            recs = fetch(res, shape, headers)
            got += len(recs)
            for rec in recs:
                observe(rec, shape_tree, "", obs)
            time.sleep(0.15)
        out[res] = {
            "records_seen": got,
            "paths": {p: derive(f"{res}:{p}", v) for p, v in obs.items() if p},
        }
        print(f"{res:22} records={got:4} paths={len(out[res]['paths'])}", file=sys.stderr)
    OUT.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    print(f"\nwrote {OUT}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
