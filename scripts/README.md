# Development Scripts

This directory contains utility scripts used during development and maintenance of the tango-python library.

## Scripts

### Schema and API Tools

- **`fetch_api_schema.py`** - Fetches the OpenAPI schema from the Tango API and saves it locally
- **`generate_schemas_from_api.py`** - Generates schema definitions from the API reference (outputs to stdout)

### Testing and Validation

- **`test_production.py`** - Runs production API smoke tests against the live API
- **`pr_review.py`** - Runs configurable validation checks for PR review (linting, type checking, tests, conformance)
- **`check_filter_shape_conformance.py`** - Validates SDK filter and shape conformance (see [Filter and shape conformance](#filter-and-shape-conformance))
- **`check_shape_coverage.py`** - Reverse shape-coverage gate: fails when Tango's shape trees expose a field/expand the SDK schema doesn't capture and it isn't in `contracts/shape_coverage_baseline.json`. Offline against the vendored contract (no API key; runs on forks)
- **`generate_shape_overlay.py`** - Regenerates `tango/shapes/generated_overlay.py` (the schema additions that close the coverage gaps) from the vendored contract + `contracts/observed_shape_types.json`. No API key needed; `--report` prints the gaps without writing, and `--check` (run in CI) fails when the committed module is stale. A generated nested schema never takes a curated model's name, which would retype that model's fields
- **`derive_shape_types.py`** - Derives `contracts/observed_shape_types.json`, the overlay's type map, from `contracts/observed_types.json`: the JSON types prod sends at every path, recorded across the SDKs and pinned with its example values stripped. One rule per concept gives each path its type (codes `str`, counts `int`, amounts `Decimal`, `Y`/`N` flags `bool`), and `--check` (run in CI) fails when the map is stale; `--pin FILE` pins a new record. No API key and no request

### Overlay field types

The overlay generator types each field from the first source that knows it: the response type the contract publishes for the field (`field_types` on each shape node), then `contracts/observed_shape_types.json`, then the structural equivalences, then the field's name. A contract type of `unknown`, or a contract that publishes no types, falls through to the next source. An expand is a list when the contract says `many: true` and one object when it says `false`; `many: null` or no `many` falls through to the observation.

The contract describes the wire, but the SDK's own conventions, the rules `derive_shape_types.py` types the observations by, still beat a contract scalar type:

- A `Y`/`N` flag (`FLAG_PATHS`) stays `bool` when the contract says `string`.
- A code stays `str` when the contract says `integer`, `number`, or `decimal`: its name is a code's, or prod was observed sending it as a string.
- Money stays `Decimal` when the contract says `string`, `integer`, or `number`: its name is money's, or its observed values decode to `Decimal`.
- A field the contract types `string` keeps the type its observed values decode to, such as `date`, `datetime`, `Decimal`, or `bool`.
- A field observed as an object or a list keeps the observed shape when the contract names a scalar.

Everywhere else the contract wins: over the name heuristic, over observed values for its non-string types, and over the `UNOBSERVED` model-field overrides, which read the same model fields the contract does.

| Contract type | SDK type |
| --- | --- |
| `string`, `uuid`, `time` | `str` |
| `integer` | `int` |
| `number`, `decimal` | `Decimal` |
| `boolean` | `bool` |
| `date` | `date` |
| `datetime` | `datetime` |
| `array` | a list of its `items` type; when `items` is `object` or `json`, a list of the type the observation gives, or of `dict` when nothing was observed; when `items` is `unknown`, a list of the type the next source gives |
| `object`, `json` | the type the observation gives, which can be a nested schema; `dict` when nothing was observed |
| `unknown` | the type the next source gives |

Every overlay field stays optional, whatever the contract's `nullable` says.

## Usage

These scripts are primarily for maintainers and are not part of the public API.

### Production API Testing

Run smoke tests against the production API:

```bash
# Requires TANGO_API_KEY environment variable
uv run python scripts/test_production.py
```

This runs fast smoke tests (~30-60 seconds) that validate core SDK functionality against the live production API.

### PR Review Validation

Run validation checks for PR review. **Automatically detects PR context** from GitHub Actions, GitHub CLI, or git branch.

```bash
# Auto-detect PR and run validation (default: production mode)
uv run python scripts/pr_review.py

# Review a specific PR number
uv run python scripts/pr_review.py --pr-number 123

# Smoke tests only
uv run python scripts/pr_review.py --mode smoke

# Quick validation (linting + type checking, no tests)
uv run python scripts/pr_review.py --mode quick

# Full validation (all checks including all tests)
uv run python scripts/pr_review.py --mode full

# Check only changed files (auto-enabled when PR is detected)
uv run python scripts/pr_review.py --mode production --changed-files-only
```

**Validation Modes:**
- `smoke` - Production API smoke tests only
- `quick` - Linting + type checking (no tests)
- `full` - All checks (linting + type checking + filter/shape conformance + all tests)
- `production` - Linting + type checking + filter/shape conformance + production API smoke tests (default)

Both `full` and `production` run the [filter and shape conformance](#filter-and-shape-conformance) check against the vendored contract (`contracts/filter_shape_contract.json`, overridable via `TANGO_CONTRACT_MANIFEST`). If the contract is missing, that step is skipped with a warning.

**PR Detection:**
The script automatically detects PR information from:
- GitHub Actions environment variables (`GITHUB_EVENT_PATH`, `GITHUB_PR_NUMBER`)
- GitHub CLI (`gh pr view` - requires `gh auth login`)
- Current git branch

When a PR is detected, the script displays PR information and automatically:
- Detects the base branch from the PR
- Checks only changed files
- Shows PR URL in summary

### Filter and shape conformance

The SDK is validated against the canonical API contract — vendored at
`contracts/filter_shape_contract.json` and refreshed with
`scripts/refresh_contract.py` — for **filter conformance**, and against its own
schemas for **shape conformance**:

1. **Filter coverage** – Every list/get method exposes the filter parameters defined in the contract (explicit argument or `api_param_mapping`). Missing params are errors unless accepted in `contracts/conformance_baseline.json`, where each entry is tracked backlog (remove the entry in the same PR that adds the param). Methods that use `**kwargs` for filters are reported as warnings because their filter names cannot be verified.
2. **Staleness** – Every filter-like SDK argument resolves to a param the API actually accepts. A stale param silently no-ops for users, so this is always an error.
3. **Types** – With a `schema_version >= 2` contract, each SDK argument's annotation must be compatible with the contract value type (e.g. a `date` param must be `str`, a `boolean` must be `bool`).
4. **Shape conformance** – Every `ShapeConfig` constant (e.g. `CONTRACTS_MINIMAL`, `IDVS_MINIMAL`) parses correctly and only references fields that exist in the SDK’s explicit schemas for that model. Invalid or unknown fields in default shapes are reported as errors.
5. **Encoding** – Every typed filter argument encodes a list the way the API reads that param, per `contracts/or_filters.json`: joined with `|`, joined with commas (`ordering` always), or as repeated keys, and a param the API reads as one value takes no list. The list is pinned from the API's filter code (its `source` names the commit) and is refreshed by hand when the API's filters change. It also checks the methods in `ENCODING_ONLY_METHODS`, which serve a resource another method maps.

This script runs in CI on every push/PR (see [Lint workflow](.github/workflows/lint.yml)) against the vendored contract — no secrets or sibling checkout needed.

```bash
# Full check (filter + shape) against the vendored contract.
uv run python scripts/check_filter_shape_conformance.py

# Ready-to-paste typed parameter scaffolds for any missing filters
uv run python scripts/check_filter_shape_conformance.py --suggest

# List resources that have no matching SDK method (for implementation checklist)
uv run python scripts/check_filter_shape_conformance.py --list-unmapped

# Refresh the vendored contract (set TANGO_CONTRACT_CHECKOUT to a local checkout of the API source repo, or TANGO_CONTRACT_REPO to fetch it with gh)
uv run python scripts/refresh_contract.py
```

**Output:** JSON with `manifest`, `errors`, and `warnings`. Exit code 1 if there are any errors (missing or stale filters, type mismatches, invalid shapes, or missing SDK methods for manifest resources).

**Local runs:** The vendored contract makes the full check work out of the box. To check against a different contract (e.g. an unreleased API branch), pass `--manifest /path/to/filter_shape_contract.json` or set `TANGO_CONTRACT_MANIFEST` (honored by `pr_review.py`).

## Requirements

- `TANGO_API_KEY` environment variable (required for production API tests)
- All dependencies installed: `uv sync --all-extras`