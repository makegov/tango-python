#!/usr/bin/env python3
"""
Refresh the vendored API filter/shape contract.

The SDK conformance check (scripts/check_filter_shape_conformance.py) runs
against a vendored copy of the canonical contract at
contracts/filter_shape_contract.json. This script updates that copy from the
API source repo: a local checkout named by `TANGO_CONTRACT_CHECKOUT`, otherwise
the GitHub API for the `owner/name` slug in `TANGO_CONTRACT_REPO` (requires `gh`
authenticated with access to that repo).

Usage:
    TANGO_CONTRACT_CHECKOUT=/path/to/checkout uv run python scripts/refresh_contract.py
    TANGO_CONTRACT_REPO=owner/name uv run python scripts/refresh_contract.py
    uv run python scripts/refresh_contract.py --source /path/to/filter_shape_contract.json
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
VENDORED_PATH = REPO_ROOT / "contracts" / "filter_shape_contract.json"
CONTRACT_RELPATH = "contracts/filter_shape_contract.json"
CHECKOUT_ENV = "TANGO_CONTRACT_CHECKOUT"
REPO_ENV = "TANGO_CONTRACT_REPO"

# The upstream contract carries server internals; vendor only what the SDK consumes.
DROPPED_TOP_LEVEL_KEYS = ("policy", "unmapped_resources")
DROPPED_META_KEYS = ("generated_from",)
DROPPED_RESOURCE_KEYS = ("docs_file", "docs_params", "swagger_has_key")


def project_public(manifest: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the upstream contract with server-side internals removed."""
    projected = json.loads(json.dumps(manifest))
    for key in DROPPED_TOP_LEVEL_KEYS:
        projected.pop(key, None)
    for key in DROPPED_META_KEYS:
        (projected.get("meta") or {}).pop(key, None)
    for resource in (projected.get("resources") or {}).values():
        for key in DROPPED_RESOURCE_KEYS:
            resource.pop(key, None)
        runtime = resource.get("runtime") or {}
        runtime.pop("viewset", None)
        (runtime.get("pagination") or {}).pop("class", None)
        for detail in (runtime.get("filter_params_detail") or {}).values():
            if isinstance(detail, dict):
                detail.pop("filter_class", None)
    return projected


def render(manifest: dict[str, Any]) -> str:
    return json.dumps(project_public(manifest), indent=2, sort_keys=True) + "\n"


def fetch_from_github(repo: str) -> str:
    result = subprocess.run(
        [
            "gh",
            "api",
            "-H",
            "Accept: application/vnd.github.raw",
            f"/repos/{repo}/contents/{CONTRACT_RELPATH}",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh vendored API contract")
    parser.add_argument(
        "--source",
        help=(
            "Path to a filter_shape_contract.json to vendor. Defaults to the "
            f"checkout in ${CHECKOUT_ENV}, falling back to the GitHub API for ${REPO_ENV}."
        ),
    )
    args = parser.parse_args()

    if args.source:
        source = Path(args.source)
        if not source.exists():
            print(f"Source not found: {source}", file=sys.stderr)
            return 2
        content = source.read_text(encoding="utf-8")
        origin = str(source)
    elif os.environ.get(CHECKOUT_ENV):
        source = Path(os.environ[CHECKOUT_ENV]) / CONTRACT_RELPATH
        if not source.exists():
            print(f"{CHECKOUT_ENV} is set but {source} does not exist", file=sys.stderr)
            return 2
        content = source.read_text(encoding="utf-8")
        origin = str(source)
    elif os.environ.get(REPO_ENV):
        repo = os.environ[REPO_ENV]
        try:
            content = fetch_from_github(repo)
            origin = f"gh api /repos/{repo}/contents/{CONTRACT_RELPATH}"
        except (OSError, subprocess.CalledProcessError) as exc:
            print(f"GitHub fetch from {REPO_ENV} failed: {exc}", file=sys.stderr)
            return 2
    else:
        print(
            f"No contract source: pass --source, set {CHECKOUT_ENV} to a local checkout of the "
            f"API source repo, or set {REPO_ENV} to its owner/name slug.",
            file=sys.stderr,
        )
        return 2

    manifest = json.loads(content)
    meta = manifest.get("meta", {})
    content = render(manifest)
    changed = not VENDORED_PATH.exists() or VENDORED_PATH.read_text(encoding="utf-8") != content
    VENDORED_PATH.parent.mkdir(parents=True, exist_ok=True)
    VENDORED_PATH.write_text(content, encoding="utf-8")

    print(
        json.dumps(
            {
                "vendored": str(VENDORED_PATH.relative_to(REPO_ROOT)),
                "source": origin,
                "schema_version": meta.get("schema_version", 1),
                "resources": len(manifest.get("resources", {})),
                "changed": changed,
            },
            indent=2,
        )
    )
    if changed:
        print(
            "Contract changed — run `uv run python scripts/check_filter_shape_conformance.py` "
            "and commit the updated contract with any SDK changes.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
