# API Reference

Complete reference for all Tango Python SDK methods and functionality.

## Table of Contents

- [Client Initialization](#client-initialization)
- [Agencies](#agencies)
- [Offices](#offices)
- [Organizations](#organizations)
- [Contracts](#contracts)
- [IDVs](#idvs)
- [OTAs](#otas)
- [OTIDVs](#otidvs)
- [Subawards](#subawards)
- [Vehicles](#vehicles)
- [Entities](#entities)
- [Forecasts](#forecasts)
- [Opportunities](#opportunities)
- [Notices](#notices)
- [State and Local (SLED)](#state-and-local-sled)
- [Grants](#grants)
- [Financial Assistance Awards](#financial-assistance-awards)
- [Subgrants](#subgrants)
- [GSA eLibrary Contracts](#gsa-elibrary-contracts)
- [Protests](#protests)
- [Contract Appeals](#contract-appeals)
- [Federal Register](#federal-register)
- [Award Announcements](#award-announcements)
- [GSA eBuy](#gsa-ebuy)
- [DLA DIBBS](#dla-dibbs)
- [Budget](#budget)
- [Business Types](#business-types)
- [NAICS](#naics)
- [Webhooks](#webhooks)
- [Response Objects](#response-objects)
- [ShapeConfig (predefined shapes)](#shapeconfig-predefined-shapes)
- [Error Handling](#error-handling)

## Client Initialization

### TangoClient

Initialize the Tango API client.

```python
from tango import TangoClient

# With API key
client = TangoClient(api_key="your-api-key")

# From environment variable (TANGO_API_KEY)
client = TangoClient()

# Custom base URL (for testing or different environments)
client = TangoClient(api_key="your-api-key", base_url="https://custom.api.url")
```

**Parameters:**
- `api_key` (str, optional): Your Tango API key. If not provided, will load from `TANGO_API_KEY` environment variable.
- `base_url` (str, optional): Base URL for the API. If not provided, reads the `TANGO_BASE_URL` environment variable, then defaults to `https://tango.makegov.com`.
- `timeout` (float | httpx.Timeout, keyword-only): Seconds to wait on each request. Defaults to 30.
- `retries` (int, keyword-only): How many times to retry a GET after a timeout, a connection error, a 408, a 5xx, or a 429 whose wait is 10 seconds or less. Writes are never retried; `0` disables retries. Defaults to 3. See [Retry Semantics](CLIENT.md#retry-semantics).
- `default_shape_mode` (`"minimal"` | `"api_default"`, keyword-only): What a shaped call sends when it passes no `shape`. Defaults to `"minimal"`. See [Default shapes](#default-shapes).

A named filter typed `str | Sequence[str]` also takes a list or tuple, and a passthrough value takes `PipeJoined`, `CommaJoined`, or `RepeatedKey`; see [List parameters](CLIENT.md#list-parameters) for how each is encoded.

### Default shapes

Every shaped `list_*`, `get_*`, and `iterate_*` method picks a shape when the call passes none, from the client's `default_shape_mode`:

- `"minimal"` (the default): the route's `ShapeConfig` preset, listed under [ShapeConfig](#shapeconfig-predefined-shapes) (`CONTRACTS_MINIMAL` for `list_contracts()`, for example). It's a small field set the SDK validates against its schemas, and rows come back typed.
- `"api_default"`: no shape, so the API applies its own default fields; rows come back as the plain dicts the API sent.

```python
from tango import DEFAULT_SHAPE_MODES, TangoClient

client = TangoClient(default_shape_mode="api_default")  # one of DEFAULT_SHAPE_MODES
```

Per call, in either mode, `shape="..."` is sent as given and `shape=""` sends no shape, so the API's default applies. Any other mode raises `ValueError`. `DefaultShapeMode` is the `Literal` type for the setting.

---

## Agencies

Government agencies that award contracts and manage programs.

### list_agencies()

List all federal agencies.

```python
agencies = client.list_agencies(page=1, limit=25)
```

**Parameters:**
- `page` (int): Page number (default: 1)
- `limit` (int): Results per page (default: 25, max: 100)
- `search` (str, optional): Search term to filter agencies by name
- `shape` (str, keyword-only, optional): Response shape, e.g. `"code,name,department(name)"`. Omitted, the API applies its own default.
- `flat` / `flat_lists` / `joiner` (keyword-only): See [Shaping Guide](SHAPES.md).

**Returns:** [PaginatedResponse](#paginatedresponse) with `Agency` dataclass objects, or, when `shape` is given (`""` included), the dicts the API sent (unflattened when `flat=True`)

**Example:**
```python
agencies = client.list_agencies(limit=10)
print(f"Found {agencies.count} total agencies")

for agency in agencies.results:
    print(f"{agency.code}: {agency.name}")
```

### get_agency()

Get a specific agency by code.

```python
agency = client.get_agency("GSA")
```

**Parameters:**
- `code` (str): Agency identifier. Accepts CGAC ("097"), FPDS code ("4712"), short code ("GSA"), abbreviation, or canonical name. See [Federal agency hierarchy](https://docs.makegov.com/api-reference/concepts/federal-agency-hierarchy/) for code semantics.
- `shape` (str, keyword-only, optional): Response shape, e.g. `"code,name,department(name,cgac,website)"`. Omitted, the API applies its own default.
- `flat` / `flat_lists` / `joiner` (keyword-only): See [Shaping Guide](SHAPES.md).

**Returns:** `Agency` dataclass with agency details, or, when `shape` is given (`""` included), the shaped dict the API sent (unflattened when `flat=True`)

**Example:**
```python
gsa = client.get_agency("GSA")
print(f"Name: {gsa.name}")
print(f"Abbreviation: {gsa.abbreviation or 'N/A'}")
if gsa.department:
    print(f"Department: {gsa.department.name}")
```

**Agency Fields:**
- `code` - Agency code
- `name` - Full agency name
- `abbreviation` - Short name
- `department` - Parent department (if applicable)

---

## Offices

Federal agency offices.

### list_offices()

List offices with optional search.

```python
offices = client.list_offices(page=1, limit=25, search="acquisitions")
```

**Parameters:**
- `page` (int): Page number (default: 1)
- `limit` (int): Results per page (default: 25, max: 100)
- `search` (str, optional): Search term
- `shape` (str, keyword-only, optional): Response shape, e.g. `"office_code,office_name,agency(code,name)"`. Omitted, the API applies its own default.
- `flat` / `flat_lists` / `joiner` (keyword-only): See [Shaping Guide](SHAPES.md).

**Returns:** [PaginatedResponse](#paginatedresponse) of `Office` records, or, given any `shape` (`""` included), the dicts the API sent. An `Office` is a dict with typed attribute access that keeps every key the API sent; its `agency` and `department` are records too.

### get_office()

Get a specific office by code.

```python
office = client.get_office(code="4732XX")
```

**Parameters:**
- `code` (str): Office code
- `shape` (str, keyword-only, optional): Response shape, e.g. `"code,name,agency(code,name)"`. Omitted, the API applies its own default.
- `flat` / `flat_lists` / `joiner` (keyword-only): See [Shaping Guide](SHAPES.md).

**Returns:** An `Office` record, or, given any `shape` (`""` included), the dict the API sent

---

## Organizations

Federal organizations (hierarchical agency structure).

### list_organizations()

List organizations with filtering and shaping.

```python
organizations = client.list_organizations(
    page=1,
    limit=25,
    shape=ShapeConfig.ORGANIZATIONS_MINIMAL,
    # Filter parameters
    cgac=None,
    include_inactive=None,
    level=None,
    parent=None,
    search=None,
    type=None,
)
```

**Parameters:**
- `page` (int): Page number (default: 1)
- `limit` (int): Results per page (default: 25, max: 100)
- `shape` (str, optional): Response shape string
- `flat` (bool): Flatten nested objects (default: False)
- `flat_lists` (bool): Flatten arrays with indexed keys (default: False)

**Filter Parameters:**
- `cgac` - Filter by CGAC code
- `include_inactive` - Include inactive organizations
- `level` - Filter by organization level
- `parent` - Filter by parent organization
- `search` - Search term
- `type` - Filter by organization type (`DEPARTMENT`, `AGENCY`, `MAJOR COMMAND`, `SUB COMMAND`, or `OFFICE`); pass a list for several, sent as repeated `type` keys. The API ignores an unrecognized value, so `"AGENCY|OFFICE"` matches nothing.

**Returns:** [PaginatedResponse](#paginatedresponse) with organization dictionaries

### get_organization()

Get a specific organization by fh_key.

```python
org = client.get_organization(fh_key="ORG_KEY", shape=ShapeConfig.ORGANIZATIONS_MINIMAL)
```

**Parameters:**
- `fh_key` (str): Organization key
- `shape` (str, optional): Response shape string
- `flat` (bool): Flatten nested objects (default: False)
- `flat_lists` (bool): Flatten arrays with indexed keys (default: False)

**Returns:** Dictionary with organization details

---

## Contracts

Federal contract awards and procurement data.

### list_contracts()

Search and filter contracts with extensive options.

```python
contracts = client.list_contracts(
    cursor=None,  # keyset pagination token (not page number)
    limit=None,  # 25 unless `filters` sets it
    shape=None,
    flat=False,
    flat_lists=False,
    # Filter parameters (all optional)
    # Text search
    keyword=None,  # Mapped to 'search' API param
    # Date filters
    award_date_gte=None,
    award_date_lte=None,
    pop_start_date_gte=None,
    pop_start_date_lte=None,
    pop_end_date_gte=None,
    pop_end_date_lte=None,
    expiring_gte=None,
    expiring_lte=None,
    # Party filters
    awarding_agency=None,
    funding_agency=None,
    recipient_name=None,  # Mapped to 'recipient' API param
    recipient_uei=None,  # Mapped to 'uei' API param
    # Classification
    naics_code=None,  # Mapped to 'naics' API param
    psc_code=None,  # Mapped to 'psc' API param
    set_aside_type=None,  # Mapped to 'set_aside' API param
    commercial_item_acquisition_procedures=None,  # FPDS code A-E, e.g. "A|E"
    # Type filters
    fiscal_year=None,
    fiscal_year_gte=None,
    fiscal_year_lte=None,
    award_type=None,
    # Identifiers
    piid=None,
    solicitation_identifier=None,
    # Sorting
    sort=None,  # Combined with 'order' into 'ordering' API param
    order=None,  # 'asc' or 'desc'
)
```

**Common Parameters:**
- `cursor` (str, optional): Keyset pagination token from `response.next` (contracts use keyset pagination, not page numbers)
- `limit` (int, optional): Results per page; 25 unless a `filters` object or dict sets it, and passing both with different values raises `TangoValidationError`
- `filters` (`SearchFilters` or dict, optional): The legacy form of the named filters; a `cursor` or `page` in it raises, so pass `cursor=`
- `shape` (str): Fields to return (see [Shaping Guide](SHAPES.md))
- `flat` (bool): Flatten nested objects to dot-notation keys
- `flat_lists` (bool): Flatten arrays with indexed keys
- `exact` (bool, keyword-only): Ask for an exact `count` (see [Exact counts](#exact-counts))

**Filter Parameters:**

**Text Search:**
- `keyword` - Search contract descriptions (automatically mapped to API's 'search' parameter)

**Date Filters:**
- `award_date_gte` - Awarded on or after date (YYYY-MM-DD)
- `award_date_lte` - Awarded on or before date (YYYY-MM-DD)
- `pop_start_date_gte` - Period of performance start date ≥
- `pop_start_date_lte` - Period of performance start date ≤
- `pop_end_date_gte` - Period of performance end date ≥
- `pop_end_date_lte` - Period of performance end date ≤
- `expiring_gte` - Expiring on or after date
- `expiring_lte` - Expiring on or before date

**Party Filters:**
- `awarding_agency` - Agency code (e.g., "4700" for GSA)
- `funding_agency` - Funding agency code
- `recipient_name` - Vendor/recipient name (mapped to 'recipient' API param)
- `recipient_uei` - Vendor UEI (mapped to 'uei' API param). Several UEIs joined by `|` match awards to any of them, up to 500 (Tango API 5.11.0).

**Classification:**
- `naics_code` - NAICS industry code (mapped to 'naics' API param)
- `psc_code` - Product/Service code (mapped to 'psc' API param)
- `set_aside_type` - Set-aside type (mapped to 'set_aside' API param)
- `commercial_item_acquisition_procedures` - FPDS commercial item acquisition procedures code, case-insensitive: `A` (commercial products/services), `B` (products or services pursuant to FAR 12.102(f)), `C` (services pursuant to FAR 12.102(g)), `D` (commercial procedures not used) or `E` (DoD Section 803 Commercial Solutions Opening). Multi-value OR via `|`, e.g. `"A|E"`. An unknown or multi-character code matches nothing.

**Type Filters:**
- `fiscal_year` - Federal fiscal year (exact match)
- `fiscal_year_gte` - Fiscal year ≥
- `fiscal_year_lte` - Fiscal year ≤
- `award_type` - Award type code

**Identifiers:**
- `piid` - Procurement Instrument Identifier (exact match)
- `solicitation_identifier` - Solicitation ID
- `key` - Award key (keyword-only); OR several with `|`

**Sorting:**
- `sort` - Field to sort by (e.g., "award_date", "obligated")
- `order` - Sort order: "asc" or "desc" (default: "asc")

**Returns:** [PaginatedResponse](#paginatedresponse) with contract dictionaries

**Examples:**

```python
# Basic search
contracts = client.list_contracts(limit=10)

# Filter by agency
contracts = client.list_contracts(
    awarding_agency="4700",  # GSA agency code
    limit=50
)

# Text search
contracts = client.list_contracts(
    keyword="software development",
    limit=50
)

# Date range
contracts = client.list_contracts(
    award_date_gte="2023-01-01",
    award_date_lte="2023-12-31",
    limit=100
)

# Expiring contracts
contracts = client.list_contracts(
    expiring_gte="2025-01-01",
    expiring_lte="2025-12-31",
    limit=50
)

# Multiple filters
contracts = client.list_contracts(
    keyword="IT services",
    awarding_agency="4700",  # GSA
    fiscal_year=2024,
    naics_code="541511",
    limit=100
)

# With shaping for performance
contracts = client.list_contracts(
    shape="key,piid,recipient(display_name),total_contract_value,award_date",
    awarding_agency="4700",
    fiscal_year=2024,
    limit=100
)

# Sorting results
contracts = client.list_contracts(
    sort="award_date",
    order="desc",
    limit=100
)
```

**Common Contract Fields:**
- `key` - Unique identifier
- `piid` - Procurement Instrument Identifier
- `description` - Contract description
- `award_date` - Date awarded
- `fiscal_year` - Fiscal year
- `total_contract_value` - Total value
- `total_obligated` - Total obligated amount
- `recipient` - Vendor information (nested)
- `awarding_agency` - Awarding agency (nested)
- `funding_agency` - Funding agency (nested)
- `naics` - Industry classification (nested)
- `psc` - Product/service code (nested)
- `place_of_performance` - Location (nested)

**Obligations by fiscal year — `obligations_by_fiscal_year(fiscal_year, obligated)`** (Tango API 5.11.0):

```python
contracts = client.list_contracts(
    shape="key,piid,obligated,obligations_by_fiscal_year(fiscal_year,obligated)",
    piid="SOME_PIID",
)
for year in contracts.results[0]["obligations_by_fiscal_year"] or []:
    print(year["fiscal_year"], year["obligated"])  # int, Decimal
```

- Sums the award's transactions per federal fiscal year (October 1 starts the next fiscal year), oldest year first, each rounded to cents. A de-obligation nets against its own year, so a year can be zero or negative.
- Returned only when named: no default shape includes it.
- The same expand works on `list_otas()`, `list_idvs()`, `list_otidvs()` and the `get_*` methods. On IDVs and OTIDVs it is always `None`, because their transactions report a running lifetime total rather than each action's obligation.
- `None` on a contract or OTA with no dated transactions.

---

## OTAs

Other Transaction Agreements — non-FAR-based awards.

### list_otas()

List OTAs with keyset pagination, filtering, and shaping.

```python
otas = client.list_otas(
    limit=25,
    cursor=None,
    shape=ShapeConfig.OTAS_MINIMAL,
    # Filter parameters (all optional)
    award_date=None,
    award_date_gte=None,
    award_date_lte=None,
    awarding_agency=None,
    expiring_gte=None,
    expiring_lte=None,
    fiscal_year=None,
    fiscal_year_gte=None,
    fiscal_year_lte=None,
    funding_agency=None,
    ordering=None,
    piid=None,
    pop_end_date_gte=None,
    pop_end_date_lte=None,
    pop_start_date_gte=None,
    pop_start_date_lte=None,
    psc=None,
    recipient=None,
    search=None,
    uei=None,
)
```

**Notes:**
- Uses **keyset pagination** (`cursor` + `limit`) rather than page numbers.
- Filter parameters mirror those on `list_contracts`, except `commercial_item_acquisition_procedures`, which the API does not offer on OTAs or OTIDVs.
- `key` (keyword-only) filters by award key; OR several with `|`. `list_otidvs()` takes it too.

**Returns:** [PaginatedResponse](#paginatedresponse) with OTA dictionaries

### get_ota()

```python
ota = client.get_ota("OTA_KEY", shape=ShapeConfig.OTAS_MINIMAL)
```

---

## OTIDVs

Other Transaction IDVs — umbrella OT agreements that can have child awards.

### list_otidvs()

List OTIDVs with keyset pagination, filtering, and shaping.

```python
otidvs = client.list_otidvs(
    limit=25,
    cursor=None,
    shape=ShapeConfig.OTIDVS_MINIMAL,
    # Same filter parameters as list_otas()
)
```

**Notes:**
- Uses **keyset pagination** (`cursor` + `limit`) rather than page numbers.
- Filter parameters are identical to `list_otas()`.

**Returns:** [PaginatedResponse](#paginatedresponse) with OTIDV dictionaries

### get_otidv()

```python
otidv = client.get_otidv("OTIDV_KEY", shape=ShapeConfig.OTIDVS_MINIMAL)
```

### list_otidv_awards()

Lists child awards under an OTIDV, with keyset pagination.

```python
awards = client.list_otidv_awards("OTIDV_KEY", limit=25, fiscal_year_gte=2024, ordering="-award_date")
```

Takes the `list_otas()` filters as keyword-only arguments, plus `award_key`, which filters child awards by their own key and goes out as the API's `key`. The children are OTAs, so a shape takes `list_otas()`'s fields, such as `consortia` and `type_of_ot_agreement(code,description)`, and rows decode against the `OTA` schema.

---

## Subawards

Subcontract and subaward data under prime awards.

### list_subawards()

List subawards with filtering and shaping.

```python
subawards = client.list_subawards(
    page=1,
    limit=25,
    shape=ShapeConfig.SUBAWARDS_MINIMAL,
    # Filter parameters (all optional)
    award_key=None,
    awarding_agency=None,
    fiscal_year=None,
    fiscal_year_gte=None,
    fiscal_year_lte=None,
    funding_agency=None,
    prime_uei=None,
    recipient=None,
    sub_uei=None,
)
```

**Filter Parameters:**
- `award_key` - Filter by prime award key
- `awarding_agency` - Filter by awarding agency code
- `fiscal_year` - Exact fiscal year
- `fiscal_year_gte` / `fiscal_year_lte` - Fiscal year range
- `funding_agency` - Filter by funding agency code
- `prime_uei` - Filter by prime awardee UEI
- `recipient` - Search by subrecipient name
- `sub_uei` - Filter by subrecipient UEI

**Returns:** [PaginatedResponse](#paginatedresponse) with subaward dictionaries

---

## Vehicles

Vehicles provide a solicitation-centric way to discover groups of related IDVs and (optionally) expand into the underlying awards via shaping.

### list_vehicles()

List vehicles with optional vehicle-level full-text search and ordering.

```python
vehicles = client.list_vehicles(
    page=1,
    limit=25,
    search="GSA schedule",
    ordering="-vehicle_obligations",
    shape=ShapeConfig.VEHICLES_MINIMAL,
    flat=False,
    flat_lists=False,
)
```

**Parameters:**
- `page` (int): Page number (default: 1)
- `limit` (int): Results per page (default: 25, max: 100)
- `search` (str, optional): Vehicle-level search term
- `ordering` (str, optional): Server-side sort. Allowed: `vehicle_obligations`, `latest_award_date`. Prefix with `-` for descending.
- `shape` (str, optional): Shape string; omitted, the client's `default_shape_mode` picks it (`ShapeConfig.VEHICLES_MINIMAL` by default)
- `flat` (bool): Flatten nested objects in shaped response
- `flat_lists` (bool): Flatten arrays using indexed keys
- `joiner` (str): Joiner used when `flat=True` (default: `"."`)

**Returns:** [PaginatedResponse](#paginatedresponse) with vehicle dictionaries

### get_vehicle()

Get a single vehicle by UUID.

```python
vehicle = client.get_vehicle(
    uuid="00000000-0000-0000-0000-000000000001",
    shape=ShapeConfig.VEHICLES_COMPREHENSIVE,
)
```

**Notes:**
- On the vehicle detail endpoint, `search` filters **expanded awardees** when your `shape` includes `awardees(...)` (it does not filter the vehicle itself).

### list_vehicle_awardees()

List the IDV awardees for a vehicle.

```python
awardees = client.list_vehicle_awardees(
    uuid="00000000-0000-0000-0000-000000000001",
    shape=ShapeConfig.VEHICLE_AWARDEES_MINIMAL,
)
```

### list_vehicle_orders()

List task orders under a vehicle's IDVs (`/api/vehicles/{uuid}/orders/`). Optimized for fast pagination over large vehicles.

```python
orders = client.list_vehicle_orders(
    uuid="00000000-0000-0000-0000-000000000001",
    limit=25,
    ordering="-obligated",
    shape=ShapeConfig.VEHICLE_ORDERS_MINIMAL,
)
```

**Parameters:**
- `uuid` (str): Vehicle UUID
- `page` (int): Page number (default: 1)
- `limit` (int): Results per page (default: 25, max: 100)
- `ordering` (str, optional): Server-side sort. Allowed: `award_date` (default), `obligated`, `total_contract_value`. Prefix with `-` for descending.
- `shape` (str, optional): Shape string; omitted, the client's `default_shape_mode` picks it (`ShapeConfig.VEHICLE_ORDERS_MINIMAL` by default)
- `flat`, `flat_lists`, `joiner`: as on other vehicles methods

**Returns:** [PaginatedResponse](#paginatedresponse) with order (Contract) dictionaries

### Vehicle response fields

The post-cutover (May 2026) vehicle response includes these top-level fields, all addressable via the `shape` parameter:

| Field | Type | Notes |
| ----- | ---- | ----- |
| `uuid` | str | Stable identifier. |
| `solicitation_identifier` | str | Solicitation shared by underlying IDVs. |
| `is_synthetic_solicitation` | bool | `True` for GWAC orphans recovered via `ACRO:` prefix. |
| `agency_id` | str | From IDV award-key suffix. |
| `program_acronym` | str \| None | New post-cutover field. |
| `organization_id` | str \| None | Awarding organization. |
| `organization` | dict \| None | Live awarding-org snapshot `{organization_id, office_code, office_name, agency_code, agency_name, department_code, department_name}`. Selected as a leaf field (`shape=...,organization`); not currently sub-selectable. |
| `vehicle_type`, `who_can_use`, `type_of_idc`, `contract_type` | dict \| None | Returned as `{code, description}`. |
| `description` | str \| None | Common text across IDV descriptions. |
| `descriptions` | list[str] \| None | Distinct IDV descriptions. |
| `idv_count`, `order_count` | int \| None | Denormalized rollups. |
| `holder_count` | int \| None | Distinct companies holding one of the vehicle's IDVs. |
| `order_winner_count` | int \| None | Distinct companies that have won a task order under the vehicle. |
| `awardee_count` | int \| None | **Deprecated.** Same value as `order_winner_count`; use that instead. Removed at the next major API version. |
| `total_obligated`, `vehicle_obligations`, `vehicle_contracts_value` | Decimal \| None | Denormalized rollups. |
| `award_date`, `latest_award_date`, `last_date_to_order` | date \| None | |
| `solicitation_title`, `solicitation_description`, `solicitation_date`, `opportunity_id` | str / date / None | From SAM.gov via the linked Opportunity. |
| `naics_code`, `psc_code`, `set_aside`, `fiscal_year` | int / str / None | |

### Vehicle shape expansions

- `awardees(...)` — underlying IDV awards. Supports nested `orders(...)`.
- `metrics(*)` — bundled computed metrics: `avg_offers_received`, `award_concentration_hhi`, `order_concentration_hhi`, `competed_rate`, `using_agency_count`, `avg_order_value`, `max_order_value`, `top_recipient_share`, `recent_obligations_24mo`, `recent_orders_24mo`, `days_since_last_order`, `obligation_to_ceiling_ratio`. Defaults included in `ShapeConfig.VEHICLES_COMPREHENSIVE`.
- `organization` — live awarding-org snapshot (selected as a leaf field; not sub-selectable).

### Deprecated shape fields

The following fields and expansions are still served by the API (recomputed at request time from the underlying IDVs) but the API now returns a `Deprecation: true` response header for them. They will be removed in a future tango API release.

- `agency_details` (top-level field and `agency_details(*)` expansion)
- `competition_details` (top-level field and `competition_details(*)` expansion)
- `opportunity(*)` expansion (use the new top-level `solicitation_*` and `opportunity_id` fields instead)

If you pass any of these in `shape=...`, the SDK will emit a Python `DeprecationWarning`. The default shapes (`VEHICLES_MINIMAL`, `VEHICLES_COMPREHENSIVE`) no longer include them.

---

## IDVs

IDVs (indefinite delivery vehicles) are the parent “vehicle award” records that can have child awards/orders under them.

### list_idvs()

```python
idvs = client.list_idvs(
    limit=25,
    cursor=None,
    shape=ShapeConfig.IDVS_MINIMAL,
    awarding_agency="4700",
    commercial_item_acquisition_procedures="E",  # DoD Section 803 CSO
)
```

Notes:

- This endpoint uses **keyset pagination** (`cursor` + `limit`) rather than page numbers.
- `commercial_item_acquisition_procedures` takes the same FPDS codes `A`–`E` as on `list_contracts()`, with `|` for OR.
- `exact=True` (keyword-only) asks for an exact `count` (see [Exact counts](#exact-counts)).
- `key` (keyword-only) filters by IDV award key; OR several with `|`.

### get_idv()

```python
idv = client.get_idv("SOME_IDV_KEY", shape=ShapeConfig.IDVS_COMPREHENSIVE)
```

### list_idv_awards()

Lists child awards (contracts) under an IDV.

```python
awards = client.list_idv_awards("SOME_IDV_KEY", limit=25)
awards = client.list_idv_awards("SOME_IDV_KEY", awarding_agency="4700", obligated_gte="100000")
```

Every filter the route reads is a keyword-only argument under its API name, the same set as `list_contracts()`'s API params: `award_date`, `award_date_gte`, `award_date_lte`, `award_type`, `awarding_agency`, `commercial_item_acquisition_procedures`, `expiring_gte`, `expiring_lte`, `fiscal_year`, `fiscal_year_gte`, `fiscal_year_lte`, `funding_agency`, `naics`, `obligated_gte`, `obligated_lte`, `ordering`, `piid`, `pop_end_date_gte`, `pop_end_date_lte`, `pop_start_date_gte`, `pop_start_date_lte`, `psc`, `recipient`, `search`, `set_aside`, and `uei`. `award_key` filters child awards by their own key and goes out as `key`. The API is renaming `solicitation_identifier`, so it has no named argument yet; send it through `filters` or an extra keyword argument. `filters` and extra keyword arguments still pass through; a named argument wins on a clash. Pass `exact=True` for an exact `count` instead of the estimate a filtered list past 10,000 matches reports.

### list_idv_child_idvs()

Lists child IDVs under an IDV.

```python
children = client.list_idv_child_idvs("SOME_IDV_KEY", limit=25)
children = client.list_idv_child_idvs("SOME_IDV_KEY", idv_type="B", ordering="-obligated")
```

Takes `list_idvs()`'s filters as keyword-only arguments, except `idv_key`, which filters child IDVs by their own key and goes out as `key`, and `exact`, as on `list_idv_awards()`. Extra keyword arguments still pass through as query params.

### list_idv_transactions()

```python
tx = client.list_idv_transactions("SOME_IDV_KEY", limit=100)
tx_page_2 = client.list_idv_transactions("SOME_IDV_KEY", limit=100, page=2)
```

Transactions page by number, so pass `page`; `get_contract_transactions()` works the same way. Neither takes `cursor` or `ordering`, which the endpoints don't read. Each row is an `AwardTransaction`, a dict with typed attribute access: `transaction_date` is a `date`, `obligated` a `Decimal`, and `action_type` the action's `{code, description}`.

---

## Entities

Vendors, recipients, and organizations doing business with the government.

### list_entities()

List and search for entities (vendors/recipients).

```python
entities = client.list_entities(
    page=1,
    limit=25,
    shape=None,
    flat=False,
    flat_lists=False,
    # Filter parameters (all optional)
    search=None,
    cage_code=None,
    naics=None,
    name=None,
    psc=None,
    purpose_of_registration_code=None,
    socioeconomic=None,
    state=None,
    total_awards_obligated_gte=None,
    total_awards_obligated_lte=None,
    uei=None,
    zip_code=None,
)
```

**Parameters:**
- `page` (int): Page number
- `limit` (int): Results per page
- `shape` (str): Fields to return
- `flat` (bool): Flatten nested objects
- `flat_lists` (bool): Flatten arrays with indexed keys

**Filter Parameters:**
- `search` - Full-text search
- `cage_code` - Filter by CAGE code
- `naics` - Filter by NAICS code
- `name` - Filter by entity name
- `psc` - Filter by PSC code
- `purpose_of_registration_code` - Filter by registration purpose
- `socioeconomic` - Filter by socioeconomic status; takes SAM business-type codes (e.g. `OY` Black American Owned, `A6` SBA-certified 8(a), `A2` Woman Owned — see `GET /api/business_types/`), not set-aside codes; accepts pipe-separated values for OR semantics, e.g. `socioeconomic="OY|A2"`
- `state` - Filter by state
- `total_awards_obligated_gte` / `total_awards_obligated_lte` - Obligation amount range
- `uei` - Filter by UEI
- `zip_code` - Filter by ZIP code

**Returns:** [PaginatedResponse](#paginatedresponse) with entity dictionaries

**Example:**
```python
entities = client.list_entities(search="Booz Allen", limit=20)

for entity in entities.results:
    print(f"{entity['legal_business_name']}")
    print(f"UEI: {entity.get('uei', 'N/A')}")
    if entity.get('business_types'):
        print(f"Types: {', '.join(bt['code'] for bt in entity['business_types'])}")
```

### get_entity()

Get a specific entity by UEI or CAGE code.

```python
entity = client.get_entity(key="ZQGGHJH74DW7", shape=None)
```

**Parameters:**
- `key` (str): UEI or CAGE code
- `shape` (str, optional): Fields to return

**Returns:** Dictionary with entity details

**Example:**
```python
entity = client.get_entity("ZQGGHJH74DW7")
print(f"Name: {entity['legal_business_name']}")
print(f"UEI: {entity['uei']}")

if entity.get('physical_address'):
    addr = entity['physical_address']
    print(f"Location: {addr.get('city')}, {addr.get('state_code')}")
```

**Common Entity Fields:**
- `uei` - Unique Entity Identifier
- `cage_code` - CAGE code
- `legal_business_name` - Official business name
- `display_name` - Display name
- `dba_name` - Doing Business As name
- `business_types` - Array of business type codes
- `primary_naics` - Primary NAICS code
- `physical_address` - Physical address (nested)
- `mailing_address` - Mailing address (nested)
- `email_address` - Contact email
- `entity_url` - Website

---

## Forecasts

Contract forecast and planning information.

### list_forecasts()

List contract forecasts.

```python
forecasts = client.list_forecasts(
    page=1,
    limit=25,
    shape=None,
    flat=False,
    flat_lists=False,
    # Filter parameters (all optional)
    agency=None,
    award_date_after=None,
    award_date_before=None,
    fiscal_year=None,
    fiscal_year_gte=None,
    fiscal_year_lte=None,
    modified_after=None,
    modified_before=None,
    naics_code=None,
    naics_starts_with=None,
    search=None,
    source_system=None,
    status=None,
)
```

**Parameters:**
- `page` (int): Page number
- `limit` (int): Results per page
- `shape` (str): Fields to return
- `flat` (bool): Flatten nested objects
- `flat_lists` (bool): Flatten arrays with indexed keys

**Filter Parameters:**
- `agency` - Filter by agency code
- `award_date_after` / `award_date_before` - Expected award date range
- `fiscal_year` - Exact fiscal year
- `fiscal_year_gte` / `fiscal_year_lte` - Fiscal year range
- `modified_after` / `modified_before` - Last-modified date range
- `naics_code` - NAICS code (exact match)
- `naics_starts_with` - NAICS code prefix
- `search` - Full-text search
- `source_system` - Filter by source system
- `status` - Filter by status
- `id` - Forecast id (keyword-only); OR several with `|`

**Returns:** [PaginatedResponse](#paginatedresponse) with forecast dictionaries

**Example:**
```python
forecasts = client.list_forecasts(agency="GSA", fiscal_year=2025, limit=20)

for forecast in forecasts.results:
    print(f"{forecast['title']}")
    print(f"Anticipated: {forecast.get('anticipated_award_date', 'TBD')}")
    print(f"Fiscal Year: {forecast.get('fiscal_year', 'N/A')}")
```

**Common Forecast Fields:**
- `id` - Forecast identifier
- `title` - Forecast title
- `description` - Description
- `anticipated_award_date` - Expected award date
- `fiscal_year` - Fiscal year
- `naics_code` - Industry code
- `status` - Current status

---

## Opportunities

Active contract opportunities and solicitations.

### list_opportunities()

List contract opportunities/solicitations.

```python
opportunities = client.list_opportunities(
    page=1,
    limit=25,
    shape=None,
    flat=False,
    flat_lists=False,
    # Filter parameters (all optional)
    active=None,
    agency=None,
    awarded=None,
    awardee_uei=None,
    domain=None,
    first_notice_date_after=None,
    first_notice_date_before=None,
    last_notice_date_after=None,
    last_notice_date_before=None,
    naics=None,
    notice_type=None,
    place_of_performance=None,
    psc=None,
    response_deadline_after=None,
    response_deadline_before=None,
    search=None,
    set_aside=None,
    solicitation_number=None,
)
```

**Parameters:**
- `page` (int): Page number
- `limit` (int): Results per page
- `shape` (str): Fields to return
- `flat` (bool): Flatten nested objects
- `flat_lists` (bool): Flatten arrays with indexed keys
- `exact` (bool, keyword-only): Ask for an exact `count` (see [Exact counts](#exact-counts)). Requires Tango API 5.11.1

**Filter Parameters:**
- `active` - Filter by active status (bool)
- `agency` - Filter by agency code
- `awarded` - Whether the opportunity has an award, either posted on it or linked to it (bool). Requires Tango API 5.5.0
- `awardee_uei` - Awardee UEI, case-insensitive; OR several with `|`. Requires Tango API 5.5.0
- `domain` - Which listing to search (keyword-only); the API defaults to `"sam"` and returns 400 for a value it doesn't accept
- `first_notice_date_after` / `first_notice_date_before` - First notice date range
- `last_notice_date_after` / `last_notice_date_before` - Last notice date range
- `naics` - NAICS code
- `notice_type` - Filter by notice type
- `opportunity_id` - Opportunity id (keyword-only); OR several with `|`
- `place_of_performance` - Filter by place of performance
- `psc` - PSC code
- `response_deadline_after` / `response_deadline_before` - Response deadline range
- `search` - Full-text search
- `set_aside` - Set-aside type
- `solicitation_number` - Solicitation number (exact match)

**Returns:** [PaginatedResponse](#paginatedresponse) with one entry per row:

- A row from the default SAM.gov listing is an opportunity dictionary shaped by `shape`.
- A row from the eBuy listing (`domain` includes `"ebuy"`) is an `EbuyOpportunity`; see [Rows from the eBuy listing](#rows-from-the-ebuy-listing).
- When a combined listing (`domain="sam,ebuy"`) returns SAM.gov rows, the API doesn't apply `shape` to them, so each comes back as the plain dict the API sent, with `domain: "sam"` and every field the API included. A notice with no parent opportunity carries `notice_id` instead of `opportunity_id`. The SAM.gov rows come first and the eBuy rows follow.

The page's `upstream_warnings` lists the parts of a combined listing the API couldn't include in this page, such as `"ebuy: unavailable"`, and is `None` otherwise.

**Example:**
```python
opportunities = client.list_opportunities(agency="DOD", active=True, limit=20)

for opp in opportunities.results:
    print(f"{opp['title']}")
    print(f"Solicitation: {opp.get('solicitation_number', 'N/A')}")
    print(f"Deadline: {opp.get('response_deadline', 'Not specified')}")
    print(f"Active: {opp.get('active', False)}")
```

**Common Opportunity Fields:**
- `opportunity_id` - Unique identifier
- `title` - Opportunity title
- `solicitation_number` - Solicitation number
- `description` - Description
- `response_deadline` - Response deadline
- `active` - Is currently active
- `naics_code` - Industry code
- `psc_code` - Product/service code

**Document roles — `attachments(doc_role, doc_role_alt)`:**

On a **Pro plan or above**, each attachment can say what the document is for.
`doc_role` is one of `requirement`, `instructions`, `pricing`, `terms`, `reference` or `unknown`; `doc_role_alt` is a runner-up role, and is null on nearly every attachment.

```python
opp = client.get_opportunity(
    opportunity_id,
    shape="opportunity_id,title,attachments(name,url,doc_role,doc_role_alt)",
)
for attachment in opp["attachments"]:
    print(attachment["name"], attachment.get("doc_role"))
```

- **You have to name them.** `attachments(*)` does not include either field, and no default shape does.
- **The keys are absent, not null**, on an attachment Tango has not classified. Use `attachment.get("doc_role")`.
- A Free-plan request that names them gets the response without them, plus an entry in `meta.upgrade_hints`.
- There is no filter on document role.

**Award fields:**

Tango API 5.5.0 adds award information to opportunities.
None of it is in the SDK's default shape, so name the fields you want.

```python
opp = client.get_opportunity(
    opportunity_id,
    shape=(
        "opportunity_id,title,awarded,award_date,award_amount,awardee,awardee_uei,"
        "award_count,solicitation_opportunity_id,"
        "awards(opportunity_id,notice_id,award_number,award_date,award_amount,awardee,awardee_uei)"
    ),
)

awarded = client.list_opportunities(
    awardee_uei="ABCDEF123456",
    shape="opportunity_id,title,award_date,awardee",
)
```

- `award_date`, `award_amount`, `awardee` and `awardee_uei` are filled only where SAM.gov posted an award notice; elsewhere they are null. `award_amount` is the text SAM.gov published, not a number.
- SAM.gov often posts an award as its own opportunity. When that award notice references its solicitation, the award's `solicitation_opportunity_id` points back to the solicitation, and the solicitation's `awards(...)` lists up to ten of the most recent linked awards; `award_count` is the full count. An award notice that does not reference its solicitation is not linked.
- `awarded` is true when the opportunity has an award of its own or has linked awards.
- The `awarded` and `awardee_uei` filters search every opportunity, not just active ones, so pass `active=True` to narrow to open opportunities.
- Notices accept `award_date`, `award_amount`, `awardee` and `awardee_uei` in `shape` too.

**Attachment counts — `meta(attachments_count, files_count, links_count)`:**

Tango API 5.9.0 splits an opportunity's attachment count by attachment `type`.
A `file` is a document attached to the notice, and only files have extracted text; a `link` is a URL the notice lists.

```python
opp = client.get_opportunity(
    opportunity_id,
    shape="opportunity_id,title,meta(attachments_count,files_count,links_count)",
)
files = opp["meta"]["files_count"]
if files is None:
    print("not counted yet")
```

- `meta.files_count` counts the files and `meta.links_count` counts the links.
- `meta.attachments_count` still counts every attachment, links included. An attachment of any other type counts only there, so `files_count + links_count` need not equal it.
- **`None` means unknown, not zero.** Both new fields are null until the record has been counted.
- None of the three is in the SDK's default shape, so name the ones you want.
- The opportunity embedded in a vehicle accepts them too: `opportunity(meta(files_count,links_count))`.

#### Rows from the eBuy listing

`domain="ebuy"` needs eBuy access (a linked GSA Schedule contract): without it the API returns 403, and where eBuy isn't enabled it returns 400.

The API ignores `shape` for eBuy rows and sends the same fields on every one, so the SDK returns each as a `tango.EbuyOpportunity` dataclass. Every field but `domain` can be `None`, and a `posted_at` or `closes_at` that isn't an ISO 8601 timestamp raises `ModelInstantiationError` rather than reading as `None`.

| Field | Type | Notes |
|---|---|---|
| `domain` | `str` | Always `"ebuy"` |
| `request_id` | `str \| None` | |
| `request_type` | `str \| None` | |
| `title` | `str \| None` | |
| `description` | `str \| None` | |
| `set_aside_type` | `str \| None` | |
| `contract_type` | `str \| None` | |
| `award_method` | `str \| None` | |
| `reference_number` | `str \| None` | |
| `buyer_name` | `str \| None` | |
| `buyer_department` | `str \| None` | |
| `buyer_agency` | `str \| None` | |
| `posted_at` | `datetime \| None` | Parsed from the API's ISO 8601 timestamp |
| `closes_at` | `datetime \| None` | Parsed from the API's ISO 8601 timestamp |
| `extra` | `dict[str, Any]` | Any key the class doesn't name, so a field the API adds later is still readable |

Tell the row kinds apart with `isinstance`:

```python
from tango import EbuyOpportunity

for row in page.results:
    if isinstance(row, EbuyOpportunity):
        print(row.request_id, row.title, row.closes_at)
    else:
        print(row["title"])
```

`EbuyOpportunity.from_api(row)` builds one from a row dict you already hold.

---

## Notices

Contract award notices and modifications.

### list_notices()

List contract notices.

```python
notices = client.list_notices(
    page=1,
    limit=25,
    shape=None,
    flat=False,
    flat_lists=False,
    # Filter parameters (all optional)
    active=None,
    agency=None,
    naics=None,
    notice_type=None,
    posted_date_after=None,
    posted_date_before=None,
    psc=None,
    response_deadline_after=None,
    response_deadline_before=None,
    search=None,
    set_aside=None,
    solicitation_number=None,
)
```

**Parameters:**
- `page` (int): Page number
- `limit` (int): Results per page
- `shape` (str): Fields to return
- `flat` (bool): Flatten nested objects
- `flat_lists` (bool): Flatten arrays with indexed keys
- `exact` (bool, keyword-only): Ask for an exact `count` (see [Exact counts](#exact-counts)). Requires Tango API 5.11.1

**Filter Parameters:**
- `active` - Filter by active status (bool)
- `agency` - Filter by agency code
- `naics` - NAICS code
- `notice_type` - Filter by notice type
- `posted_date_after` / `posted_date_before` - Posted date range
- `psc` - PSC code
- `response_deadline_after` / `response_deadline_before` - Response deadline range
- `search` - Full-text search
- `set_aside` - Set-aside type
- `solicitation_number` - Solicitation number (exact match)

**Returns:** [PaginatedResponse](#paginatedresponse) with notice dictionaries

**Example:**
```python
notices = client.list_notices(agency="GSA", notice_type="Presolicitation", limit=20)

for notice in notices.results:
    print(f"{notice['title']}")
    print(f"Solicitation: {notice.get('solicitation_number', 'N/A')}")
    print(f"Posted: {notice.get('posted_date', 'N/A')}")
```

**Common Notice Fields:**
- `notice_id` - Notice identifier
- `title` - Notice title
- `solicitation_number` - Solicitation number
- `description` - Description
- `posted_date` - Date posted
- `naics_code` - Industry code

**Attachment counts — `attachment_count`, `file_count`, `link_count`:**

Tango API 5.9.0 splits a notice's attachment count by attachment `type`.
A `file` is a document attached to the notice, and only files have extracted text; a `link` is a URL the notice lists.

```python
notices = client.list_notices(
    agency="GSA",
    shape="notice_id,title,attachment_count,file_count,link_count",
)
```

- `file_count` counts the files and `link_count` counts the links.
- `attachment_count` still counts every attachment, links included. An attachment of any other type counts only there, so `file_count + link_count` need not equal it.
- **`None` means unknown, not zero.** Both new fields are null until the notice has been counted.
- The API returns all three when no `shape` is sent, but the SDK's default `NOTICES_MINIMAL` shape does not name them, so ask for them.

---

## Grants

Federal grant opportunities and assistance listings.

### list_grants()

List grant opportunities.

```python
grants = client.list_grants(
    page=1,
    limit=25,
    shape=None,
    flat=False,
    flat_lists=False,
    # Filter parameters (all optional)
    agency=None,
    applicant_types=None,
    cfda_number=None,
    funding_categories=None,
    funding_instruments=None,
    opportunity_number=None,
    posted_date_after=None,
    posted_date_before=None,
    response_date_after=None,
    response_date_before=None,
    search=None,
    status=None,
)
```

**Parameters:**
- `page` (int): Page number
- `limit` (int): Results per page (max 100)
- `shape` (str): Response shape string
- `flat` (bool): Flatten nested objects in shaped response
- `flat_lists` (bool): Flatten arrays using indexed keys

**Filter Parameters:**
- `agency` - Filter by agency code
- `applicant_types` - Filter by applicant type
- `cfda_number` - Filter by CFDA number
- `funding_categories` - Filter by funding category
- `funding_instruments` - Filter by funding instrument
- `opportunity_number` - Filter by opportunity number (exact match)
- `posted_date_after` / `posted_date_before` - Posted date range
- `response_date_after` / `response_date_before` - Response date range
- `search` - Full-text search
- `status` - Filter by status

**Returns:** [PaginatedResponse](#paginatedresponse) with grant dictionaries

**Example:**
```python
grants = client.list_grants(agency="HHS", status="F", limit=20)  # F = Forecasted, P = Posted

for grant in grants.results:
    print(f"{grant['title']}")
    print(f"Opportunity: {grant.get('opportunity_number', 'N/A')}")
    print(f"Status: {grant.get('status', {}).get('description', 'N/A')}")
```

**Common Grant Fields:**
- `grant_id` - Grant identifier
- `opportunity_number` - Opportunity number
- `title` - Grant title
- `status` - Status information (nested object with code and description)
- `agency_code` - Agency code
- `description` - Description
- `last_updated` - Last updated timestamp
- `cfda_numbers` - CFDA numbers (list of objects with number and title)
- `applicant_types` - Applicant types (list of objects with code and description)
- `funding_categories` - Funding categories (list of objects with code and description)
- `funding_instruments` - Funding instruments (list of objects with code and description)
- `category` - Category (object with code and description)
- `important_dates` - Important dates (list)
- `attachments` - Attachments (list of objects)

**Example with Expanded Fields:**
```python
# Get grants with expanded status and CFDA numbers
grants = client.list_grants(
    shape="grant_id,title,opportunity_number,status(*),cfda_numbers(number,title)",
    limit=10
)

for grant in grants.results:
    print(f"Grant: {grant['title']}")
    if grant.get('status'):
        print(f"Status: {grant['status'].get('description')}")
    if grant.get('cfda_numbers'):
        for cfda in grant['cfda_numbers']:
            print(f"CFDA: {cfda.get('number')} - {cfda.get('title')}")
```

---

## Financial Assistance Awards

Federal financial-assistance awards from USAspending, split across four endpoints by GSDM assistance type:

| Endpoint | Assistance types | Methods |
|----------|------------------|---------|
| `/api/assistance/grants/` | `F001` grant, `F002` cooperative agreement | `list_assistance_grants`, `get_assistance_grant`, `list_assistance_grant_transactions`, `list_assistance_grant_listings` |
| `/api/assistance/loans/` | `F003` direct loan, `F004` loan guarantee | `list_assistance_loans`, `get_assistance_loan`, `list_assistance_loan_transactions`, `list_assistance_loan_listings` |
| `/api/assistance/direct_payments/` | `F006`, `F007` direct payments | `list_assistance_direct_payments`, `get_assistance_direct_payment`, `list_assistance_direct_payment_transactions`, `list_assistance_direct_payment_listings` |
| `/api/assistance/other/` | `F005` insurance, `F008`-`F010` other | `list_assistance_other`, `get_assistance_other`, `list_assistance_other_transactions`, `list_assistance_other_listings` |

The four endpoints take the same filters and shapes, and return the same fields (`AssistanceAward`). An award lives under the endpoint of its latest action's assistance type. These are awards: Grants.gov funding opportunities are [`list_grants()`](#grants).

### list_assistance_grants() / list_assistance_loans() / list_assistance_direct_payments() / list_assistance_other()

List awards with filtering, shaping and cursor pagination.

```python
grants = client.list_assistance_grants(
    cursor=None,
    limit=25,
    shape=ShapeConfig.ASSISTANCE_AWARDS_MINIMAL,
    # Filter parameters (all optional)
    key=None,
    fain=None,
    uri=None,
    uei=None,
    recipient=None,
    search=None,
    awarding_agency=None,
    funding_agency=None,
    cfda_number=None,
    assistance_type=None,
    record_type=None,
    business_funds_indicator=None,
    disaster_emergency_fund_code=None,
    funding_opportunity_number=None,
    award_date=None,
    award_date_gte=None,
    award_date_lte=None,
    fiscal_year=None,
    fiscal_year_gte=None,
    fiscal_year_lte=None,
    pop_start_date_gte=None,
    pop_start_date_lte=None,
    pop_end_date_gte=None,
    pop_end_date_lte=None,
    pop_state=None,
    pop_country=None,
    pop_zip=None,
    obligated_gte=None,
    obligated_lte=None,
    ordering=None,
    exact=False,
)
```

**Filter Parameters:**
- `key` / `fain` / `uri` - Award key, Federal Award Identification Number, or Unique Record Identifier (aggregate records), exact; OR several with `|`
- `uei` - Recipient UEI, exact; OR several with `|`
- `recipient` - Recipient name or UEI. Each term matches the recipients closest to it by name; a term under three characters is a 400. OR several with `|`
- `search` - Full-text search over identifiers, recipient names, assistance listing titles and descriptions, web-search style (`broadband or fiber`, `housing -veterans`)
- `awarding_agency` / `funding_agency` - Agency code, name or abbreviation; OR several with `|`
- `cfda_number` - The award's primary assistance listing number, e.g. `"93.778"`; OR several with `|`. Other programs on the award are in its listings
- `assistance_type` - GSDM code `F001`-`F010`, case-insensitive; OR several with `|`
- `record_type` - `"1"` aggregate, `"2"` non-aggregate, `"3"` non-aggregate to an individual (PII-redacted); OR several with `|`
- `business_funds_indicator` - `"NON"` or `"REC"` (Recovery Act); OR several with `|`
- `disaster_emergency_fund_code` - DEFC, e.g. `"L"`, matched as a whole code; OR several with `|`
- `funding_opportunity_number` - The Grants.gov opportunity number the award was made under; OR several with `|`
- `award_date`, `award_date_gte`, `award_date_lte` - Award date, exact or range (`YYYY-MM-DD`)
- `fiscal_year`, `fiscal_year_gte`, `fiscal_year_lte` - Fiscal year, exact or range
- `pop_start_date_gte` / `pop_start_date_lte`, `pop_end_date_gte` / `pop_end_date_lte` - Period of performance start and current end date ranges
- `pop_state`, `pop_country` (ISO alpha-3), `pop_zip` (five digits) - Place of performance; OR several with `|`
- `obligated_gte` / `obligated_lte` - Obligated amount range (USD)
- `ordering` - `award_date`, `obligated` or `pragmatic_obligations`, `-` prefix for descending; defaults to `-award_date`
- `exact` - `True` for an exact `count`; past 10,000 matches a filtered list otherwise reports an estimate (`count_type == "approximate"`)

Any other parameter is rejected by the API with a 400.

**Returns:** [PaginatedResponse](#paginatedresponse) with award dictionaries; pass `response.cursor` back as `cursor` for the next page.

**Example:**
```python
grants = client.list_assistance_grants(
    cfda_number="93.778",
    fiscal_year=2026,
    ordering="-obligated",
    limit=10,
)

for award in grants.results:
    print(award["key"], award["obligated"], award["recipient"]["legal_business_name"])

if grants.cursor:
    more = client.list_assistance_grants(cfda_number="93.778", fiscal_year=2026, cursor=grants.cursor)
```

To compare dollars across the four endpoints, read `pragmatic_obligations`: the obligation for grants and payments, the subsidy cost for loans.

### get_assistance_grant() / get_assistance_loan() / get_assistance_direct_payment() / get_assistance_other()

Get one award by `key`.

```python
award = client.get_assistance_grant(
    "ASST_NON_693JF72640002_069",
    shape="key,title,summary,obligated,listings(*),obligations_by_fiscal_year(*)",
)
```

A retired key (one in an award's `former_award_keys`) returns the award that carries it now, with its current `key`. A key that names no award on that endpoint raises `TangoNotFoundError`.

### list_assistance_*_transactions() / list_assistance_*_listings()

An award's transactions (latest first) and its money by assistance listing (primary listing first): `list_assistance_grant_transactions`, `list_assistance_grant_listings`, and the same pair for `loan`, `direct_payment` and `other`.

```python
transactions = client.list_assistance_grant_transactions("ASST_NON_693JF72640002_069", page=1, limit=100)
listings = client.list_assistance_grant_listings("ASST_NON_693JF72640002_069")
```

These sub-routes take no shape and page by number (`page`, `limit`): transactions default to 100 per page (max 500), listings to 10 (max 100). A key that names no award returns an empty page rather than a 404.

Each transaction row is an `AssistanceTransaction` and each listing row an `AssistanceAwardListing`: dicts with typed attribute access that carry every key the API sends, including ones the SDK doesn't name yet, with the named fields typed like the award's own. Amounts are `Decimal`, `transaction_date`, `first_action_date`, and `last_action_date` are `date`s, and `last_modified_date` and `initial_report_date` are `datetime`s.

**Shape notes:**
- `recipient` is Tango's shared recipient record, shaped like an entity; it exists for recipients without a UEI too, and is `None` on aggregate and PII-redacted records (`record_type` `"1"` and `"3"`). `business_types` is a list of `{code, description}` in USAspending's recipient-type codes.
- `cfda_number` is always a plain field; `assistance_listing(number,title)` adds the program title.
- `transactions` works as a leaf (every key of every transaction) or an expansion (`transactions(key,obligated)`); for long histories, page through the transactions sub-route instead.

---

## Subgrants

Subawards reported under financial-assistance prime awards: the assistance counterpart of [Subawards](#subawards). The lists return 400 for any query parameter they don't read.

### list_subgrants()

```python
subgrants = client.list_subgrants(
    page=1,
    limit=25,
    shape=ShapeConfig.SUBGRANTS_MINIMAL,
    # Filter parameters (all optional, keyword-only)
    assistance_listing="12.300",
    fiscal_year_gte=2024,
    prime_assistance_group="grant|loan",
    ordering="-last_modified_date",
)
```

**Filter Parameters:**
- `assistance_listing` - Assistance listing (CFDA) number of the prime award, matched as a substring of its listings text, e.g. `"12.300"`
- `award_key` - Prime award key
- `fain` - Prime award FAIN (case-insensitive)
- `fiscal_year` - Exact fiscal year
- `fiscal_year_gte` / `fiscal_year_lte` - Fiscal year range
- `include_retired` - `True` to include reports USAspending has retired (they carry `retired_at`); hidden by default
- `key` - Subgrant report UUID; OR several with `|`
- `prime_assistance_group` - Which assistance resource holds the prime: `grant`, `loan`, `direct_payment`, or `other`; OR several with `|`
- `prime_uei` - Prime awardee UEI
- `recipient` - Search the subgrant recipient by name (at least 2 characters)
- `sub_uei` - Subgrant recipient UEI
- `ordering` - `last_modified_date` or `-last_modified_date`

**Returns:** [PaginatedResponse](#paginatedresponse) of `Subgrant` rows shaped by `shape`; `shape=""` returns the API's default shape as plain dicts.

### get_subgrant()

```python
subgrant = client.get_subgrant("6f1c2c1e-5d0b-4a52-9c1c-2f6d8b4c9a10", shape=ShapeConfig.SUBGRANTS_MINIMAL)
```

Takes the report UUID (`key` on a list row). A retired report is returned too, with `retired_at` set.

### list_assistance_*_subgrants() / list_entity_subgrants()

One prime award's subgrants: `list_assistance_grant_subgrants`, `list_assistance_loan_subgrants`, `list_assistance_direct_payment_subgrants`, and `list_assistance_other_subgrants`, each taking the award key (a retired key still resolves). `list_entity_subgrants` takes the subgrant recipient's UEI.

```python
subgrants = client.list_assistance_grant_subgrants("ASST_NON_693JF72640002_069", fiscal_year=2025)
received = client.list_entity_subgrants("ABCDEF123456")
```

They take the same filters as `list_subgrants()`. On the per-award lists the report-key filter is `subgrant_key`, sent as `key`, because `key` names the award.

**Shape notes:** `subgrant_details` carries `action_date` (a datetime), `amount`, `fiscal_year`, `number`, `type`, and `description`; `fsrs_details` carries `id`, `last_modified_date`, `year`, and `month`; `subgrant_recipient.duns` is always `None`. Every list has an `iterate_*` twin, such as `iterate_subgrants()`.

---

## GSA eLibrary Contracts

GSA Schedule contracts from the GSA eLibrary.

### list_gsa_elibrary_contracts()

List GSA eLibrary contracts with filtering and shaping. By default the list returns only active contracts: still listed on eLibrary, with a current option period ending today or later. Passing `active` or `delisted` replaces that default.

```python
contracts = client.list_gsa_elibrary_contracts(
    page=1,
    limit=25,
    shape=ShapeConfig.GSA_ELIBRARY_CONTRACTS_MINIMAL,
    # Filter parameters (all optional)
    contract_number=None,
    key=None,
    piid=None,
    schedule=None,
    search=None,
    sin=None,
    uei=None,
    active=None,
    delisted=None,
)
```

**Filter Parameters:**
- `contract_number` - Filter by contract number
- `key` - Filter by key
- `piid` - Filter by PIID
- `schedule` - Filter by GSA schedule
- `search` - Full-text search
- `sin` - Filter by SIN (Special Item Number)
- `uei` - Filter by UEI
- `active` - `True` for active contracts only, `False` for inactive ones only (keyword-only)
- `delisted` - `True` for contracts GSA no longer lists on eLibrary, `False` for listed ones, active or not (keyword-only)

**Status fields:** each contract carries `active`, `listed` (GSA still lists it on eLibrary), `delisted_on` (when GSA stopped listing it, or `None`), and `current_option_period_end_date`. They are in `GSA_ELIBRARY_CONTRACTS_MINIMAL`, available to `shape`, and appear wherever an eLibrary contract is embedded, such as an IDV's `gsa_elibrary`; embeds are not filtered.

**Returns:** [PaginatedResponse](#paginatedresponse) with GSA eLibrary contract dictionaries

### get_gsa_elibrary_contract()

Get a single GSA eLibrary contract by UUID, whatever its status.

```python
contract = client.get_gsa_elibrary_contract("UUID_HERE")
```

---

## Protests

Bid protest records from three venues: GAO, the U.S. Court of Federal Claims (COFC), and the SBA Office of Hearings and Appeals (SBA OHA).

### list_protests()

List bid protests with filtering and shaping.

```python
protests = client.list_protests(
    page=1,
    limit=25,
    shape=ShapeConfig.PROTESTS_MINIMAL,
    # Filter parameters (all optional)
    source_system=None,
    outcome=None,
    case_type=None,
    agency=None,
    case_number=None,
    solicitation_number=None,
    protester=None,
    filed_date_after=None,
    filed_date_before=None,
    decision_date_after=None,
    decision_date_before=None,
    naics_code=None,
    search=None,
)
```

**Filter Parameters:**
- `source_system` - Filter by source system: `"gao"`, `"cofc"`, or `"sba_oha"`
- `outcome` - Filter by outcome (e.g., `"Denied"`, `"Dismissed"`, `"Withdrawn"`, `"Sustained"`)
- `case_type` - Filter by case type
- `agency` - Filter by protested agency
- `case_number` - Filter by base case number, matched case-insensitively (e.g., `"b-423274"` for GAO, `"26-1391"` for COFC, `"SIZ-6100"` for SBA OHA)
- `solicitation_number` - Filter by solicitation number
- `protester` - Search by protester name
- `filed_date_after` / `filed_date_before` - Filed date range
- `decision_date_after` / `decision_date_before` - Decision date range
- `naics_code` - The NAICS code at issue in an SBA OHA size or NAICS appeal (e.g., `"541519"`). GAO and COFC protests carry no NAICS code, so this filter returns SBA OHA records only
- `search` - Full-text search

**Returns:** [PaginatedResponse](#paginatedresponse) with protest dictionaries

**Example:**
```python
protests = client.list_protests(
    source_system="gao",
    outcome="Sustained",
    filed_date_after="2024-01-01",
    shape="case_id,case_number,title,outcome,filed_date,dockets(docket_number,outcome)",
    limit=25,
)

for protest in protests.results:
    print(f"{protest['case_number']}: {protest['title']} — {protest['outcome']}")
```

### get_protest()

Get a single protest by case_id (UUID).

```python
protest = client.get_protest(
    "CASE_UUID",
    shape="case_id,case_number,title,source_system,outcome,filed_date,dockets(*)",
)
```

**Notes:**
- Use `shape=...,dockets(...)` to include nested docket records.
- **Reading `decision_text`, on the case or inside a docket, requires an Enterprise plan, and below that tier the key is absent rather than null** — read it with `.get()`, not `[...]`. Below Enterprise, `dockets(*)` and `dockets(decision_text)` return each docket without it.

---

## Contract Appeals

Contract Disputes Act appeal decisions from the Civilian Board of Contract Appeals (CBCA) and the Armed Services Board of Contract Appeals (ASBCA).

**These are not bid protests.** A protest challenges an award or a solicitation before performance; an appeal here challenges a contracting officer's final decision under an existing contract — a claim, a termination, a differing-site-conditions dispute. Protests live at [Protests](#protests) and share no identifiers with this resource.

One row is one decision as the board's own listing publishes it, so several fields describe the listing rather than the dispute. `listed` goes false once the board's newest listing stops carrying the decision; the row is kept, never dropped.

### list_contract_appeals()

List appeal decisions with filtering and shaping.

```python
appeals = client.list_contract_appeals(
    page=1,
    limit=25,
    shape=ShapeConfig.CONTRACT_APPEALS_MINIMAL,
    # Filter parameters (all optional)
    board=None,
    docket=None,
    appellant=None,
    judge=None,
    decision_type=None,
    decision_date_after=None,
    decision_date_before=None,
    listed=None,
    document_id=None,
    search=None,
    ordering=None,
)
```

**Filter Parameters:**
- `board` - `"cbca"` or `"asbca"`; OR both with `"cbca|asbca"`
- `docket` - Exact docket match, e.g. `"3288-R"`, `"59116"` or `"7092-C(6682, 6765, 6767)"`. A leading `CBCA` / `ASBCA` and `No.` / `Nos.` are ignored, so a docket can be pasted as it is cited. Commas are part of a docket, never a separator; OR several with `|`
- `appellant` - Case-insensitive substring match on the appellant's name (min 2 characters)
- `judge` - Case-insensitive exact match on the judge as the listing names them
- `decision_type` - CBCA only: `"Decision"`, `"Dismissal"`, `"Order"`, `"Full Board Order"`, or the listing's own text. ASBCA rows carry no type
- `decision_date_after` / `decision_date_before` - Decision date range (`YYYY-MM-DD`)
- `listed` - Whether the board's newest listing still carries the decision
- `document_id` - The board's own document id
- `search` - Ranked full-text search over the appellant and the full decision text (min 2 characters); wrap in double quotes for a phrase
- `ordering` - `decision_date` (the default, as `-decision_date`), `appellant`, `first_listed_at` or `rank`. `rank` requires a non-empty `search`

**Returns:** [PaginatedResponse](#paginatedresponse) with appeal-decision dictionaries

**Example:**
```python
appeals = client.list_contract_appeals(
    board="asbca",
    search="differing site conditions",
    decision_date_after="2025-01-01",
    ordering="rank",
    limit=25,
)

for appeal in appeals.results:
    dockets = ", ".join(appeal["docket_numbers"])
    print(f"{appeal['board'].upper()} {dockets}: {appeal['appellant']} ({appeal['decision_date']})")
```

### get_contract_appeal()

Get a single decision by `uuid`.

```python
appeal = client.get_contract_appeal(
    "DECISION_UUID",
    shape=ShapeConfig.CONTRACT_APPEALS_COMPREHENSIVE,
)
```

**Notes:**
- `docket_numbers` is a list — the dockets with the board prefix stripped (`3288-R`, `59116`), and a consolidated appeal carries several. `docket_raw` keeps the listing's own text, and `docket_source` says where the dockets came from.
- **Reading `decision_text` requires an Enterprise plan, and below that tier the key is absent rather than null** — read it with `.get()`, not `[...]`. Neither default shape names it: the body runs to roughly 100K characters, so asking for it on every row is rarely what you want.
- **Searching that text is free at every plan.** `search=` matches inside the decision body and returns no fragment of it, so buying the body does not change what you can find.

---

## Federal Register

Federal Register documents — rules, proposed rules, notices and presidential documents published since 1994.

A document is identified by `uuid`. `document_number` is not unique on its own: the Federal Register reused some numbers before 2016, so `document_number=` can return more than one document.

### list_federal_register_documents()

List documents with filtering and shaping.

```python
documents = client.list_federal_register_documents(
    page=1,
    limit=25,
    shape=ShapeConfig.FEDERAL_REGISTER_MINIMAL,
    # Filter parameters (all optional)
    search=None,
    document_number=None,
    type=None,
    agency=None,
    fr_agency=None,
    publication_date_after=None,
    publication_date_before=None,
    effective_on_after=None,
    effective_on_before=None,
    comments_close_on_after=None,
    comments_close_on_before=None,
    comments_open=None,
    cfr_title=None,
    cfr_part=None,
    significant=None,
    rin=None,
    executive_order_number=None,
    ordering=None,
)
```

**Filter Parameters:**
- `search` - Ranked full-text search over the title, abstract and action; wrap in double quotes for a phrase
- `document_number` - Exact FR document number, e.g. `"2016-31922"`; OR several with `|`
- `type` - `"Notice"`, `"Rule"`, `"Proposed Rule"`, `"Presidential Document"`, `"Correction"`, `"Sunshine Act Document"` or `"Uncategorized Document"` (case-insensitive); OR several with `|`. An unknown type is an error, not an empty page. Documents published before 2008 are mostly `Uncategorized Document`, so a type filter undercounts that era
- `agency` - A Tango agency name, abbreviation, code or organization key, e.g. `"EPA"`. Matches a document when any agency it lists falls within that organization, so a department includes its sub-agencies; OR several with `|`
- `fr_agency` - The Federal Register's own agency slug, e.g. `"environmental-protection-agency"`; OR several with `|`
- `publication_date_after` / `publication_date_before` - Publication date range (`YYYY-MM-DD`)
- `effective_on_after` / `effective_on_before` - Effective date range (`YYYY-MM-DD`)
- `comments_close_on_after` / `comments_close_on_before` - Comment-deadline range (`YYYY-MM-DD`)
- `comments_open` - `True` for documents whose comment period closes today or later, `False` for those already closed; documents with no comment deadline match neither
- `cfr_title` - A CFR title number, e.g. `"40"`
- `cfr_part` - A CFR part number, e.g. `"52"`. Requires `cfr_title`, and both must match the same CFR reference, so `cfr_title="40", cfr_part="52"` finds 40 CFR 52
- `significant` - Significant under Executive Order 12866
- `rin` - A Regulation Identifier Number, e.g. `"2060-AV16"`; OR several with `|`
- `executive_order_number` - Exact executive order number
- `ordering` - `publication_date` (the default, as `-publication_date`), `effective_on`, `comments_close_on`, `document_number` or `rank`. `rank` requires a non-empty `search`

**Returns:** [PaginatedResponse](#paginatedresponse) with document dictionaries

**Example:**
```python
documents = client.list_federal_register_documents(
    type="Proposed Rule",
    comments_open=True,
    agency="EPA",
    limit=25,
)

for doc in documents.results:
    print(f"{doc['document_number']} ({doc['publication_date']}): {doc['title']}")
    print(f"  comments close {doc['comments_close_on']}")
```

### get_federal_register_document()

Get a single document by `uuid`. To look one up by its document number, use `list_federal_register_documents(document_number=...)`.

```python
document = client.get_federal_register_document(
    "DOCUMENT_UUID",
    shape=ShapeConfig.FEDERAL_REGISTER_COMPREHENSIVE,
)
```

**Notes:**
- `agencies`, `cfr_references`, `dockets` and `topics` are the Federal Register's own structures, served as published. `agencies` carries Federal Register agency slugs, not Tango organization keys.
- `full_text`, the document's plain text, is available on this method only and only when named in `shape` (e.g. `shape="uuid,title,full_text"`). It can run to several MB, so neither default shape includes it.

---

## Award Announcements

Federal award announcements (Tango API 5.14.0), from two sources named on every row in `source`.

- `official_release` rows are the awards of $7.5 million or more in the Department of War's daily contracts release, with the text as published.
- `makegov_generated` rows cover new civilian IDVs of $25 million or more and every new OTA and OT IDV. MakeGov writes them from FPDS data with a language model, and they are not government text.

A generated announcement is dropped when an official release covers the same award.

### list_award_announcements()

List announcements with filtering and shaping.

```python
announcements = client.list_award_announcements(
    page=1,
    limit=25,
    shape=ShapeConfig.AWARD_ANNOUNCEMENTS_MINIMAL,
    # Filter parameters (all optional)
    search=None,
    source=None,
    agency=None,
    component=None,
    published_date_after=None,
    published_date_before=None,
    award_date_after=None,
    award_date_before=None,
    amount_min=None,
    amount_max=None,
    piid=None,
    awardee=None,
    uei=None,
    action_type=None,
    announcement_type=None,
    civilian=None,
    small_business=None,
    is_modification=None,
    is_multiple_award=None,
    include_withdrawn=None,
    ordering=None,
)
```

**Filter Parameters:**
- `search` - Full-text search over the title and text; a match in the title ranks above a match in the text. Wrap in double quotes for a phrase
- `source` - `"official_release"` or `"makegov_generated"`
- `agency` - A Tango agency name, abbreviation, code or organization key for the awarding organization, e.g. `"Navy"`; OR several with `|`
- `component` - DoD component as printed in the official release's section header, e.g. `"NAVY"`. Case-insensitive exact match; OR several with `|`. Generated announcements have no component
- `published_date_after` / `published_date_before` - Publication date range (`YYYY-MM-DD`)
- `award_date_after` / `award_date_before` - Award date range (`YYYY-MM-DD`)
- `amount_min` / `amount_max` - Amount range in US dollars
- `piid` - A contract number named in the announcement, e.g. `"N00019-25-C-0070"` or `"N0001925C0070"`. Dashes and case are ignored; OR several with `|`
- `awardee` - Case-insensitive substring of an awardee name, at least 3 characters
- `uei` - An exact awardee UEI. Official releases print no UEI, so this matches only where one was resolved
- `action_type` - Action type, e.g. `"new_award"`; OR several with `|`
- `announcement_type` - Announcement type; OR several with `|`
- `civilian` - Announces a civilian award
- `small_business` - `True` keeps announcements with at least one small-business awardee, `False` those whose awardees are stated not to be small. Generated announcements state neither, so they match neither
- `is_modification` - Announces a modification to an existing contract
- `is_multiple_award` - Names more than one awardee
- `include_withdrawn` - Include announcements DoD later withdrew, which are hidden by default
- `ordering` - `published_date`, `amount` or `rank`, with a leading `-` for descending. Defaults to `-published_date`, or to `-rank` under `search`. `rank` requires a non-empty `search`

**Returns:** [PaginatedResponse](#paginatedresponse) with announcement dictionaries

**Example:**
```python
announcements = client.list_award_announcements(
    source="official_release",
    agency="Navy",
    amount_min=100000000,
    ordering="-amount",
    limit=25,
)

for item in announcements.results:
    print(f"{item['published_date']} ${item['amount']:,}: {item['title']}")
```

### get_award_announcement()

Get a single announcement by `uuid`.

```python
announcement = client.get_award_announcement(
    "ANNOUNCEMENT_UUID",
    shape=ShapeConfig.AWARD_ANNOUNCEMENTS_COMPREHENSIVE,
)
```

**Notes:**
- A withdrawn announcement stays retrievable here, with `is_withdrawn` set, even though lists hide it by default.
- `text` is on the detail default but not the list default, because a release paragraph can run past 16,000 characters. Name it in `shape` to get it on a list.
- `awardees(...)` carries `name`, `uei`, `location` and `small_business`. `organization(...)` carries `organization_id`, `office_code`, `office_name`, `agency_code`, `agency_name`, `department_code` and `department_name`.
- `amount` is the announced dollar value, and `value_kind` says what kind of value it is, e.g. `ceiling` or `face_value`.

---

## State and Local (SLED)

State, local and education procurement — solicitations that never appear on SAM.gov because they were never federal. **Beta**: coverage is partial and grows one jurisdiction at a time.

This data does not join to the federal data. There is no UEI, no PIID, no agency-hierarchy key and no NAICS/PSC crosswalk; `organization(*)` here is three strings, not the federal 7-key office payload.

### list_sled_opportunities()

List SLED solicitations with filtering and shaping.

```python
solicitations = client.list_sled_opportunities(
    page=1,
    limit=25,
    shape=ShapeConfig.SLED_OPPORTUNITIES_MINIMAL,
    # Filter parameters (all optional)
    state=None,
    jurisdiction=None,
    status=None,
    active=None,
    agency=None,
    solicitation_number=None,
    solicitation_type=None,
    has_documents=None,
    revision_kind=None,
    naics=None,
    nigp=None,
    unspsc=None,
    category=None,
    category_code=None,
    posted_after=None,
    posted_before=None,
    response_deadline_after=None,
    response_deadline_before=None,
    first_seen_after=None,
    first_seen_before=None,
    change_seen_after=None,
    modified_after=None,
    modified_before=None,
    search=None,
    ordering=None,
)
```

**Two defaults worth knowing before your first call:**

- **Passing neither `status` nor `active` returns open solicitations only.** Only about a fifth of the corpus is open, and a portal drops a closed solicitation rather than restating it, so the API defaults the list to `status=open`. Pass an explicit `status` to page the whole corpus. `status="unknown"` (standing rosters, dateless RFIs) is hidden by that default — reach it with `status="open|unknown"`. `get_sled_opportunity()` returns the solicitation whatever its status.
- **`status` is Tango's answer, not the portal's.** It is derived from the portal's word, the deadline and the clock, and refreshed every fifteen minutes. The portal's own word is served as `source_status` and is frozen at last capture — most of what it calls open already has a passed deadline. Never filter liveness on it.

**Filter Parameters:**
- `state` - Two-letter state or territory code. Multi-value: `"TX|OK"`
- `jurisdiction` - `"state"`, `"local"`, `"education"`, or `"unknown"` for aggregator rows that cannot tell state from local
- `status` - `"open"`, `"closed"`, `"awarded"`, `"cancelled"`, `"unknown"`
- `active` - Sugar for federal-shaped callers: `True` is `status="open"`; `False` is its complement, so it includes `unknown`
- `agency` - Substring match on the buyer's published text (min 2 characters); no code resolution behind it
- `solicitation_number` - The number a human would quote; null on roughly a third of the corpus
- `solicitation_type` - `"rfp"`, `"ifb"`, `"rfq"`, `"rfi"`, `"itb"`, `"sole_source"`, `"grant"`, `"other"`. `"null"` (portal states no type) is a distinct answer from `"other"`
- `has_documents` - Whether the solicitation advertises at least one document
- `revision_kind` - Kind of the most recent substantive revision
- `naics` / `nigp` / `unspsc` / `category` - Exact match within one category scheme. **`naics` is thin on purpose**: scheme tagging is mid-migration, so only a small share of entries are tagged NAICS
- `category_code` - Match a code under ANY scheme, including the untagged pre-migration strings. The escape hatch when a scheme-specific filter returns less than expected
- `posted_after` / `posted_before` - Posted-date range
- `response_deadline_after` / `response_deadline_before` - Deadline range
- `first_seen_after` / `first_seen_before` - When Tango first observed it. The polling primitive
- `change_seen_after` - When Tango *observed* the last substantive change. A scrape date, not an amendment date
- `verbose` (bool, keyword-only) - Sends `verbose=true`, which widens the API's own list default with `description` and `contact(*)`. It only matters when no shape goes out, with `shape=""` or a client in `"api_default"` mode, which hand the shape to the API; otherwise the SDK's preset or your `shape` applies
- `modified_after` / `modified_before` - When the Tango row last changed
- `platform` / `native_id` / `external_id` - Support filters for reproducing a record with us. Not in any response shape and not stable values
- `search` - Ranked full-text search over title, agency, identifiers, category labels and description, widened by the solicitations whose *attachment text* matched (min 2 characters)
- `ordering` - `rank`, `response_deadline`, `posted_date`, `first_seen_at`, `last_seen_at`, `last_change_seen_at`, `modified`. `rank` requires a non-empty `search`

**Returns:** [PaginatedResponse](#paginatedresponse) with solicitation dictionaries

**Example:**
```python
# Open Texas solicitations closing this month, newest first
page = client.list_sled_opportunities(
    state="TX",
    response_deadline_before="2026-10-01",
    ordering="response_deadline",
    limit=25,
)

for row in page.results:
    print(f"{row['state']} {row.get('solicitation_number') or '—'}: {row['title']}")

# Full-text search puts the matching passage on each row that matched on its body
hits = client.list_sled_opportunities(
    search="environmental mitigation",
    shape="opportunity_id,title,state,snippet,response_deadline",
)
```

`snippet` is present only under `search=`, and only on rows that matched on their description — a title-or-agency match honestly carries none. Attachment matching contributes ids only: a caller learns *that* a document matched, never what it said.

### get_sled_opportunity()

Get a single solicitation by `opportunity_id`, whatever its status.

```python
row = client.get_sled_opportunity(
    "OPPORTUNITY_UUID",
    shape="opportunity_id,title,status,attachments(*),revisions(*)",
)
```

**Notes:**
- `meta.attachment_count` can be **lower** than `len(row["attachments"])`. Some portals auto-generate a cover sheet alongside the real documents; it is listed and flagged `is_generated_summary`, but excluded from the count and from `has_documents`. The count answers "does this hold its solicitation package"; the array answers "what files exist".
- `size_bytes` and `char_count` only mean something as a pair — 3 MB that yielded no characters is a scan awaiting OCR.
- `raw(*)` needs a Small plan or above, and is explicitly unstable: its shape varies by portal platform.
- `changes` inside `revisions(...)`, each revision's per-field before and after, needs a Small plan or above. Below Small the key is absent from every revision rather than null, and `meta.upgrade_hints` names `revisions.changes`; use `revision.get("changes")`. `changed_fields` names what moved at every plan.
- `delisted_at` is when a portal dropped the solicitation from its listing before its deadline, and is what `status_reason="delisted"` means. It is null when the solicitation was never delisted or has been seen again since.
- `meta.jurisdiction_declared` says whether the source stated the jurisdiction level itself. `False` means Tango classified it from the issuer's name, which is the common case on a state's central portal.

**Reading a document body — `attachments(extracted_text)`:**

```python
row = client.get_sled_opportunity(
    opportunity_id,
    shape="opportunity_id,attachments(name,size_bytes,extracted_text)",
)
```

Needs a **Small plan or above**, and Tango API 4.25.1 or later (`client.get_version()` reports what you are calling). Three rules:

- **You have to name it.** `attachments(*)` does not carry the body, and neither default shape names it — the API only resolves it for a caller who asked, so a default would make every detail fetch pay for a document nobody wanted to read.
- **The key is absent, not null**, whenever the text is not being served to you: below Small (where it is withheld and named in `meta.upgrade_hints`), on a contested document, or where the text cannot be resolved. Use `attachment.get("extracted_text")`.
- **A contested document never returns text**, at any plan — its stored bytes disagree with what the record advertised, so its text is not reliably that record's.

Searching document text and reading it are separate things. `search=` matches inside attachment text on **every plan** and returns no fragment of it; `extracted_text` is a per-record read on Small and above. Buying the body does not change search.

### list_sled_opportunity_revisions()

List one solicitation's observed revision history.

```python
revisions = client.list_sled_opportunity_revisions(
    "OPPORTUNITY_UUID",
    kind=None,
    source_declared=None,
    observed_after=None,
    observed_before=None,
)
```

**Notes:**
- `observed_at` is the scrape that saw the change, not the date the agency made it. No state portal emits amendment notices, so `kind` is Tango's inference from the diff on about 95% of revisions, resolution is that state's crawl cadence, and history starts when Tango began reading the jurisdiction.
- Unlike the `revisions(*)` expand, this route serves `enrichment` rows — Tango's own detail fetch filling in coverage rather than an agency amendment. Pass `kind="enrichment"` for only those.
- The route is not shaped: each row is a `SledOpportunityRevision` carrying `observed_at` (a UTC `datetime`), `sequence`, `kind`, `changed_fields`, `changes`, and `source_declared`, so the method takes no `shape`, `flat`, or `flat_lists`. `changes` (the per-field before and after) is `None` when your plan doesn't include it; `changed_fields` names what moved at every plan.
- `changes` is a `SledRevisionChanges` holding only the fields that moved. A text field, `due_date` and `posted_date` (each a `datetime`), and `category_codes` hold `from` and `to`, read as `changes["title"]["from"]` since `from` is a Python keyword; `description` holds its text, or a `{truncated, length}` record past 500 characters; `files` holds the `added`, `removed`, and `replaced` paths. The `revisions(changes)` expand decodes the same way.

### get_sled_coverage()

Get the per-state coverage rollup as a `SledCoverage`: `generated_at`, `totals` (a `SledCoverageTotals`), and `states` (each a `SledStateCoverage`). Takes no parameters; not shaped or paginated.

```python
coverage = client.get_sled_coverage()
print(coverage.totals)
for row in coverage.states:
    print(row.state, row.total_count, row.by_status, row.last_change_observed_at)
```

**Call this before treating a per-state count as market size.** A thin result for a state is at least as likely to be a portal Tango does not read as a quiet market, and that is the ambiguity this endpoint exists to resolve. Every state row carries all five status buckets whether or not they have rows, so a total and two buckets never invite subtraction.

### list_sled_forecasts()

List planned state procurements.

```python
forecasts = client.list_sled_forecasts(
    state=None,
    agency=None,
    procurement_category=None,
    procurement_method=None,
    contract_number=None,
    incumbent_name=None,
    advertisement_after=None,
    advertisement_before=None,
    first_seen_after=None,
    first_seen_before=None,
    modified_after=None,
    modified_before=None,
    search=None,
    ordering=None,
)
```

**Notes:**
- **Forecasts carry no liveness at all** — no deadline to have passed, so there is no `status` field, no `active` filter, and no open-only default. Currency is the caller's call from `estimated_advertisement_date`.
- `estimated_advertisement_date` is the **start of the published quarter**, not a posting date. `estimated_advertisement_raw` keeps the portal's own words (`"Q3 (Jan.-March 2027)"`), and a large share of rows publish no quarter at all.
- `estimated_value(min,max,raw)` is parsed from a free-text award band at serve time. **A band naming one number is a floor, so `max` is `None`** — never read a missing `max` as an unbounded ceiling. `raw` is always there to check the parse against.
- `incumbent_name` is published text, not a resolved Tango entity.
- `ordering`: `rank`, `estimated_advertisement_date`, `first_seen_at`, `last_seen_at`, `modified`.

### get_sled_forecast()

```python
forecast = client.get_sled_forecast("FORECAST_UUID")
```

---

## GSA eBuy

GSA eBuy requests for quotes, proposals and information (RFQs, RFPs, RFIs), keyed by `rfq_id`.

**Access is scoped to your account.** You see only requests posted under the GSA schedule contracts linked to your account, and the endpoints require the Pro tier or above (below it they return 403). With no linked contract, `list_ebuy_requests()` returns an empty page rather than an error, and `get_ebuy_request()` raises `TangoNotFoundError` for a request outside your scope, the same as for an id that does not exist. Use `get_ebuy_access()` to tell "no access" from "no matches".

### list_ebuy_requests()

List requests with filtering and shaping.

```python
requests = client.list_ebuy_requests(
    page=1,
    limit=25,
    shape=ShapeConfig.EBUY_REQUESTS_MINIMAL,
    # Filter parameters (all optional)
    search=None,
    rfq_id=None,
    reference_number=None,
    request_type=None,
    status=None,
    sin=None,
    schedule=None,
    buyer_agency=None,
    agency=None,
    contract_number=None,
    issue_date_after=None,
    issue_date_before=None,
    close_date_after=None,
    close_date_before=None,
    ordering=None,
)
```

**Filter Parameters:**
- `search` - Full-text search over the title, description, reference number, request id and attachment text. Results rank by relevance unless `ordering` is given
- `rfq_id` - Exact request id, e.g. `"RFQ1835158"`
- `reference_number` - The buyer's own solicitation number; dashes are ignored
- `request_type` - `"RFQ"`, `"RFP"` or `"RFI"`
- `status` - `"Open"` or `"Cancelled"`, as last seen (see the note below)
- `sin` - Special Item Number, e.g. `"54151S"`
- `schedule` - GSA schedule
- `buyer_agency` - The buyer agency as eBuy names it (free text)
- `agency` - A Tango agency name, abbreviation, code or organization key, e.g. `"GSA"`. Matches the whole organization subtree, so a department includes its sub-agencies. Requires Tango API 5.3.0
- `contract_number` - Narrow to requests posted under one of your own linked contracts. A contract not linked to your account returns an empty page, not an error
- `issue_date_after` / `issue_date_before` - Issue date range (`YYYY-MM-DD`, inclusive)
- `close_date_after` / `close_date_before` - Close date range (`YYYY-MM-DD`, inclusive)
- `ordering` - `issue_date` (the default, as `-issue_date`), `close_date`, `last_seen` or `modified`; prefix `-` for descending

String filters accept several values joined with `|` (OR).

**Returns:** [PaginatedResponse](#paginatedresponse) with request dictionaries

**Example:**
```python
requests = client.list_ebuy_requests(status="Open", sin="54151S", ordering="close_date")

for req in requests.results:
    print(f"{req['rfq_id']} closes {req['close_date']}: {req['title']}")
    print(f"  last seen {req['last_seen']}")
```

**Notes:**
- **`status` is frozen at the last state the request was seen in.** Only currently-active requests are carried, so a request that closes stops appearing rather than getting a final row. `Open` means "open the last time it was seen", not "open now"; read `last_seen` for staleness.
- The contract number a request was posted under is never returned in any payload.
- `buyer_agency_code` and some other buyer and contact fields are sparse on older requests.

### get_ebuy_request()

Get a single request by `rfq_id`.

```python
request = client.get_ebuy_request(
    "RFQ1835158",
    shape=ShapeConfig.EBUY_REQUESTS_COMPREHENSIVE,
)

for attachment in request["attachments"]:
    print(attachment["doc_seq_num"], attachment["doc_name"], attachment["is_link"])
```

The default shape returns every field plus two expands: `organization` (the buyer office, with the same seven keys as other resources' `organization` expand) and `attachments`. Each attachment carries `doc_seq_num`, `doc_name`, `doc_type`, `doc_path`, `is_link`, `doc_session_date`, `cui_status`, and `cui_marking`. `is_link=True` means `doc_path` is an outbound URL with no stored document behind it. `amendments`, `line_items` and `addresses` are lists of objects, served as eBuy publishes them.

**Reading a document's text — `attachments(extracted_text)`** (Tango API 5.9.1):

```python
request = client.get_ebuy_request(
    "RFQ1835158",
    shape="rfq_id,attachments(doc_seq_num,doc_name,extracted_text)",
)

for attachment in request["attachments"]:
    text = attachment.get("extracted_text")
    if text:
        print(attachment["doc_name"], len(text))
```

- `extracted_text` is the text extracted from the attachment's document.
- **It is returned only when you name it.** The default shape does not include it, and neither does `attachments(*)`.
- **The API omits the key, rather than sending null**, for an attachment with no text: an external link, an empty scan, or a document that has not been extracted yet. The SDK's shaped result reads an omitted key as `None`, so treat `None` as "no text", not as an error.

### get_ebuy_attachment_url()

Get a short-lived download URL for one stored attachment.

```python
url = client.get_ebuy_attachment_url("RFQ1835158", doc_seq_num=1)
```

**Returns:** The signed URL the API redirects to, as a string. The SDK reads the redirect without following it, so no document is downloaded. The URL expires after about five minutes: fetch it promptly, and call this again rather than storing it.

**Raises:**
- `TangoAttachmentLinkError` (a `TangoValidationError`) - The entry is an external link (`is_link`), not a stored document. The link is on `error.url`
- `TangoNotFoundError` - The request is unknown or outside your scope, the attachment does not exist, or its document has not been captured yet

### get_ebuy_access()

Check whether your account can read eBuy requests.

```python
access = client.get_ebuy_access()
if not access.enabled:
    print(access.reason)  # "tier_required" or "no_contract_grant"
print(access.contracts)   # your own linked contracts, sorted
```

**Returns:** `EbuyAccess` with `enabled` (bool), `reason` (`"tier_required"`, `"no_contract_grant"` or `None`; `tier_required` wins when both apply) and `contracts` (list of str).

---

## DLA DIBBS

DLA DIBBS requests for quote (`list_dibbs_rfqs()` / `get_dibbs_rfq()`), requests for proposal (`list_dibbs_rfps()` / `get_dibbs_rfp()`) and awards (`list_dibbs_awards()` / `get_dibbs_award()`), each keyed by `uuid`.
Every list method has an `iterate_*` twin.

### list_dibbs_rfqs()

```python
rfqs = client.list_dibbs_rfqs(
    page=1,
    limit=25,
    shape=ShapeConfig.DIBBS_RFQS_MINIMAL,
    # Filter parameters (all optional)
    nsn=None,
    part_number=None,
    fsc=None,
    solicitation=None,
    purchase_request=None,
    organization=None,
    status_code=None,
    set_aside=None,
    open=None,
    quantity_min=None,
    quantity_max=None,
    issue_date_after=None,
    issue_date_before=None,
    return_by_date_after=None,
    return_by_date_before=None,
    search=None,
    ordering=None,
    # Small plan and above (Tango API 5.25.0)
    approved_source_cage_code=None,
    approved_part_number=None,
    reference_cage_code=None,
    prior_awardee_cage_code=None,
)
```

**Filters parsed from the solicitation document** (Small plan and above; below it the API returns 403 and the SDK raises `TangoAPIError` with `code == "tier_required"`):
- `approved_source_cage_code` - RFQs whose solicitation names this CAGE code as an approved source
- `approved_part_number` - RFQs whose solicitation lists this part number for an approved source (exact match)
- `reference_cage_code` - RFQs whose solicitation cites a basic or reference drawing from this CAGE code
- `prior_awardee_cage_code` - RFQs whose NSN's procurement history includes an award to this CAGE code

String filters accept a list or several values joined with `|` (OR).
`open=True` keeps RFQs whose `return_by_date` has not passed; `is_open` is derived at query time, so filter with `open` rather than on the field.

### get_dibbs_rfq()

```python
rfq = client.get_dibbs_rfq(
    "<uuid>",
    shape="uuid,solicitation,nsn,details(buyer_name,delivery_days),text(page_count,extracted_text)",
)
# Each is None for an RFQ not yet parsed, and below the Small plan.
if rfq["details"]:
    print(rfq["details"]["buyer_name"])
if rfq["text"]:
    print(rfq["text"]["page_count"])
```

### RFQ expands parsed from the solicitation document

Tango API 5.25.0 added four expands parsed from each RFQ's solicitation PDF, and 5.26.0 added `text`; all five need the Small plan or above.
Below it the API does not refuse the request: it strips these expands and names them in `meta.upgrade_hints.fields` (on a list page, `page.meta`).

| Expand | Shape | Fields |
| --- | --- | --- |
| `details` | object or `None` | `acceptance_point`, `buyer_code`, `buyer_email`, `buyer_name`, `buyer_phone`, `clause_codes` (list of str), `clin`, `delivery_days` (int), `dpas_rating`, `excerpt`, `first_article_required` (bool), `fob`, `form_type`, `has_drawings` (bool), `inspection_point`, `pack_code`, `packaging` (dict), `packaging_standard`, `qup`, `special_marking_code` |
| `approved_sources` | list | `cage_code`, `company_name`, `part_number` |
| `reference_drawings` | list | `cage_code`, `drawing_kind`, `drawing_number` |
| `procurement_history` | list, the NSN's prior awards | `award_date` (date), `cage_code`, `contract_number`, `quantity` (Decimal), `surplus` (bool), `unit_cost` (Decimal) |
| `text` | object or `None` | `char_count` (int), `page_count` (int), `extraction_status`, `extracted_at` (datetime), `extracted_text` |

**`text.extracted_text` is served by `get_dibbs_rfq()` only.** Bodies average about 68,000 characters and reach about 1.2 million, so the list endpoint leaves them out: naming `text(extracted_text)` on `list_dibbs_rfqs()` raises `TangoValidationError` (a 400 `unknown_field`), and `text(*)` there returns only the counts and status.

---

## Budget

Federal account × fiscal year budget rollups, covering the full budget lifecycle (requested → enacted → apportioned → obligated → outlayed), pre-computed ratios and trends, the contract / assistance / unlinked breakdown, and request-vs-actual spend.

### list_budget_accounts()

List budget accounts. One row per `(federal_account_symbol, fiscal_year)`.

```python
accounts = client.list_budget_accounts(
    page=1,
    limit=25,
    shape=ShapeConfig.BUDGET_ACCOUNTS_MINIMAL,
    # Filter parameters (all optional)
    federal_account_symbol=None,
    fiscal_year=None,
    fiscal_year_gte=None,
    fiscal_year_lte=None,
    agency_code=None,
    bureau_name=None,
    account_title=None,
    bea_category=None,
    on_off_budget=None,
    subfunction_code=None,
    account_category=None,
    account_category_in=None,
    data_through_period=None,
    data_through_period_gte=None,
    data_through_period_lte=None,
    data_through_period_isnull=None,
    search=None,
    ordering=None,
)
```

**Filter Parameters:**
- `federal_account_symbol` - Exact federal account symbol (e.g., `"097-0100"`)
- `fiscal_year` - Fiscal year (exact)
- `fiscal_year_gte` / `fiscal_year_lte` - Fiscal year range
- `agency_code` - Agency code (exact)
- `bureau_name` - Bureau name (exact)
- `account_title` - Account title (case-insensitive substring match)
- `bea_category` - BEA category (exact)
- `on_off_budget` - On/off budget flag (exact)
- `subfunction_code` - Subfunction code (exact)
- `account_category` - Account category (exact): `budgetary` or `credit_financing` today; treat it as an open string
- `account_category_in` - Account categories to match any of, as a list or a comma-separated string (e.g. `"budgetary,credit_financing"`)
- `agency_code_in`, `bea_category_in`, `bureau_name_in`, `federal_account_symbol_in`, `fiscal_year_in`, `subfunction_code_in` (keyword-only) - Values to match any of, as a list or a comma-separated string; sent as the API's `*__in` filters
- `bureau_name_icontains` (keyword-only) - Bureau name contains (case-insensitive)
- `data_through_period` - File A period (1-12) the account-year's figures run through (exact); below 12 the year is partial
- `data_through_period_gte` / `data_through_period_lte` - `data_through_period` range
- `data_through_period_isnull` - `True` for accounts with no File A data, `False` for accounts with it
- `search` - Full-text search over `account_title`, `agency_name`, `bureau_name`
- `ordering` - Sort field; prefix with `-` for descending. The default is the latest fiscal year first, then largest `enacted_ba` first, with accounts that have no `enacted_ba` last.

**Source anomalies:** the default shape includes `account_category` and `source_anomalies`. `source_anomalies` is a list of problems found in the source data behind the account, and `[]` when there are none. Each element is a `BudgetAccountSourceAnomaly` (a `TypedDict`; every key is optional and may be `None`, so read keys with `.get()`): `code`, `field`, `bound_field`, `action` (`capped` or `flagged`), `reported_value`, `served_value`, `likely_cause`, `affected_fields`, `message`, and `source` (`dataset`, `fiscal_year`, and `rows` of `fiscal_period`, `piid`, `parent_piid`, `tas`, `reporting_agency_id`, `transaction_obligated_amount`, `file_c_source`). Today `code` is one of `contract_exceeds_obligations`, `assistance_exceeds_obligations` or `contract_without_obligations`; treat it as an open string. There is no filter on anomalies.

```python
for acct in client.list_budget_accounts(fiscal_year=2025).results:
    for anomaly in acct["source_anomalies"] or []:
        print(acct["federal_account_symbol"], anomaly.get("code"), anomaly.get("action"))
```

**Returns:** [PaginatedResponse](#paginatedresponse) of `BudgetAccount` records (see [ShapeConfig](#shapeconfig-predefined-shapes) for the default shape).

**Example:**
```python
accounts = client.list_budget_accounts(
    agency_code="097",
    fiscal_year_gte=2023,
    ordering="-enacted_ba",
    limit=10,
)

for acct in accounts.results:
    print(f"{acct.federal_account_symbol} FY{acct.fiscal_year}: "
          f"enacted ${acct.enacted_ba:,}")
```

### get_budget_account()

Get a single budget account by id.

```python
account = client.get_budget_account(
    12345,
    shape=ShapeConfig.BUDGET_ACCOUNTS_MINIMAL,
)
```

**Parameters:**
- `id` (str | int): Budget account id.
- `shape` (str, optional): Response shape. Defaults to `BUDGET_ACCOUNTS_MINIMAL`.
- `flat` / `flat_lists` / `joiner`: See [Shaping Guide](SHAPES.md).

**Returns:** A `BudgetAccount` record.

### get_budget_account_quarters()

Get quarterly TAS-grain flow for a budget account. FY21+ only.

```python
quarters = client.get_budget_account_quarters(12345, limit=25)
```

**Parameters:**
- `id` (str | int): Budget account id.
- `tas` (str, optional): Narrow to a single Treasury Account Symbol.
- `limit` (int): Results per page (max 100).
- `page` (int, keyword-only, optional): Page number, starting at 1; omitted, the API returns page 1.

**Returns:** A `BudgetAccountPage` of `BudgetAccountQuarter` rows, amounts as `Decimal`: a [PaginatedResponse](#paginatedresponse) that also carries the account-year's `federal_account_symbol` and `fiscal_year`.

### get_budget_account_recipients()

Get funding-office × recipient contract-flow detail for a budget account.

```python
recipients = client.get_budget_account_recipients(
    12345,
    funding_organization_id=None,
    limit=25,
)
```

**Parameters:**
- `id` (str | int): Budget account id.
- `funding_organization_id` (str, optional): Narrow to a single funding office (Organization UUID).
- `limit` (int): Results per page (max 100).
- `page` (int, keyword-only, optional): Page number, starting at 1; omitted, the API returns page 1.

**Returns:** A `BudgetAccountPage` of `BudgetAccountRecipient` rows, with the account-year's `federal_account_symbol` and `fiscal_year`; each row's `contracts` are `BudgetFlowContract`s.

---

## Business Types

Business type classifications.

### list_business_types()

List available business type codes.

```python
business_types = client.list_business_types(page=1, limit=25)
```

**Parameters:**
- `page` (int): Page number
- `limit` (int): Results per page

**Returns:** [PaginatedResponse](#paginatedresponse) of `BusinessType` records, or, given any `shape` (`""` included), the dicts the API sent

**Example:**
```python
business_types = client.list_business_types(limit=50)

for biz_type in business_types.results:
    print(f"{biz_type.code}: {biz_type.name}")
```

**Business Type Fields:**
- `code` - Business type code
- `name` - Business type name

---

## NAICS

NAICS (North American Industry Classification System) codes.

### list_naics()

List NAICS codes with optional filtering.

```python
naics = client.list_naics(
    page=1,
    limit=25,
    # Filter parameters (all optional)
    employee_limit=None,
    employee_limit_gte=None,
    employee_limit_lte=None,
    revenue_limit=None,
    revenue_limit_gte=None,
    revenue_limit_lte=None,
    search=None,
)
```

**Filter Parameters:**
- `employee_limit` - Exact employee size standard
- `employee_limit_gte` / `employee_limit_lte` - Employee limit range
- `revenue_limit` - Exact revenue size standard
- `revenue_limit_gte` / `revenue_limit_lte` - Revenue limit range
- `search` - Full-text search (code or description)

**Returns:** [PaginatedResponse](#paginatedresponse) of `Naics` records, or, given any `shape` (`""` included), the dicts the API sent

**Example:**
```python
naics = client.list_naics(search="software", limit=10)

for code in naics.results:
    print(f"{code.code}: {code.description}")
```

### get_naics()

Get a single NAICS code by code string.

```python
naics = client.get_naics("541511")
```

**Returns:** A `Naics` record, or, given any `shape` (`""` included), the dict the API sent.

### get_naics_metrics()

Get computed metrics for a NAICS code.

```python
metrics = client.get_naics_metrics(code="541511", months=12, period_grouping="month")
```

**Returns:** A `MetricsResponse`: `count`, `description`, the code in `naics_code`, and `results`, each period a `MetricsRow`.

---

## PSC

Product and Service Codes.

### list_psc()

```python
psc = client.list_psc(page=1, limit=25)
```

### get_psc()

```python
psc = client.get_psc("D302")
```

Both return `PSC` records, or, given any `shape` (`""` included), the dicts the API sent.

### get_psc_metrics()

```python
metrics = client.get_psc_metrics(code="D302", months=12, period_grouping="month")
```

**Parameters:**
- `code` (str): PSC code. Required.
- `months` (int): Trailing window in months.
- `period_grouping` (str): `"month"`, `"quarter"` or `"year"`.
- `group_by` (`"agency"` | `"department"` | list | None): Split each period by funding organization. `agency` is an L2 short code such as `"2100"`; `department` is the CGAC code, e.g. `"97"` for DoD.
- `fiscal_year` (bool): Bucket by federal fiscal year instead of calendar periods. Default `False`.
- `rolling` (bool): Add rolling averages. The API skips them, with a `warning`, when `group_by` is set. Default `False`.

**Returns:** A `MetricsResponse`, the code in `psc_code`.

`get_naics_metrics()` and `get_entity_metrics()` take the same options.

---

## MAS SINs

GSA Multiple Award Schedule Special Item Numbers.

### list_mas_sins()

```python
sins = client.list_mas_sins(page=1, limit=25)
```

### get_mas_sin()

```python
sin = client.get_mas_sin("54151S")
```

Both return `MasSin` records, or, given any `shape` (`""` included), the dicts the API sent; `expiration_date` is a `date`.

---

## Assistance Listings (CFDA)

Catalog of Federal Domestic Assistance listings.

### list_assistance_listings()

```python
listings = client.list_assistance_listings(page=1, limit=25)
```

### get_assistance_listing()

```python
listing = client.get_assistance_listing("10.310")
```

Both return `AssistanceListing` records, or, given any `shape` (`""` included), the dicts the API sent.

---

## Departments

### list_departments()

```python
depts = client.list_departments(page=1, limit=25)
```

Takes keyword-only `shape`, `flat`, `flat_lists`, and `joiner` (see [Shaping Guide](SHAPES.md)); omitted, the API applies its own default shape. Rows are `Department` records, or, given any `shape` (`""` included), the dicts the API sent.

### get_department()

```python
dept = client.get_department("097")
```

Takes keyword-only `shape`, `flat`, `flat_lists`, and `joiner` (see [Shaping Guide](SHAPES.md)); omitted, the API applies its own default shape. Returns a `Department` record, or, given any `shape` (`""` included), the dict the API sent. A `Department` carries `code` (the CGAC code, as a string), `name`, `abbreviation`, `cgac`, `description`, `congressional_justification`, and `website`, and an agency's `department` is the same record.

---

## Business Types (by code)

### get_business_type()

Get a single business type by code.

```python
bt = client.get_business_type("A6")
```

Returns a `BusinessType` record, or, given any `shape` (`""` included), the dict the API sent.

---

## IT Dashboard

Federal IT investments from the OMB IT Dashboard.

### list_itdashboard_investments()

```python
investments = client.list_itdashboard_investments(
    page=1,
    limit=25,
    search=None,
    agency_code=None,
    type_of_investment=None,
    # Pro/Business+ tier-gated filters available
)
```

**Notes:**
- Filter tier-gating: `search` is free; `agency_code`, `type_of_investment` require Pro; `agency_name`, `cio_rating`, `performance_risk` require Business+.
- With no `shape`, the client's `default_shape_mode` picks it: `ShapeConfig.ITDASHBOARD_INVESTMENTS_MINIMAL` by default.

### get_itdashboard_investment()

```python
investment = client.get_itdashboard_investment("023-000001234")
```

---

## Entity Sub-resources

### list_entity_contracts()

```python
contracts = client.list_entity_contracts("ABCDEF123456", limit=25)
```

### list_entity_idvs()

```python
idvs = client.list_entity_idvs("ABCDEF123456", limit=25)
```

### list_entity_otas() / list_entity_otidvs()

```python
otas = client.list_entity_otas("ABCDEF123456", limit=25)
otidvs = client.list_entity_otidvs("ABCDEF123456", limit=25)
```

### list_entity_subawards()

```python
subawards = client.list_entity_subawards("ABCDEF123456", limit=25)
subawards = client.list_entity_subawards("ABCDEF123456", fiscal_year_gte=2023, awarding_agency="9700")
```

Takes the same filters as [`list_subawards()`](#list_subawards) as keyword-only arguments: `award_key`, `awarding_agency`, `fiscal_year`, `fiscal_year_gte`, `fiscal_year_lte`, `funding_agency`, `prime_uei`, `recipient`, and `sub_uei`. `get_contract_subawards()` takes them too.

### list_entity_lcats()

```python
lcats = client.list_entity_lcats("ABCDEF123456", limit=25)
lcats = client.list_entity_lcats("ABCDEF123456", shape="labor_category,current_price,idv(piid)")
```

Takes keyword-only `shape`, `flat`, `flat_lists`, and `joiner` (see [Shaping Guide](SHAPES.md)); omitted, the API applies its own default shape. Rows are `Lcat` records, or, given any `shape` (`""` included), the dicts the API sent: `current_price` is a `Decimal`, `contract_start` and `contract_end` are `date`s, and `idv`, `recipient`, and `business_size` are records too.

### get_entity_metrics()

```python
metrics = client.get_entity_metrics("ABCDEF123456", months=12, period_grouping="month")
# five fiscal years of obligations, split by funding department
by_dept = client.get_entity_metrics(
    "ABCDEF123456", months=60, period_grouping="year", group_by="department", fiscal_year=True
)
```

Takes the same `group_by`, `fiscal_year` and `rolling` options as [`get_psc_metrics()`](#get_psc_metrics), and returns a `MetricsResponse` naming the entity in `recipient`.

### get_entity_budget_flows()

Get budget flows for an entity (`/api/entities/{uei}/budget-flows/`) — the federal accounts that funded contracts and assistance awarded to this entity.

```python
flows = client.get_entity_budget_flows("ABCDEF123456", fiscal_year=2024)
for row in flows.results:
    print(row.federal_account_symbol, row.contract_obligated, row.account.account_title)
# next page
more = client.get_entity_budget_flows("ABCDEF123456", page=2, fiscal_year=2024)
```

**Parameters:**
- `uei` (str): Entity UEI. Required.
- `page` (int): Page number. Default 1.
- `limit` (int): Results per page. Default 25, max 100.
- `fiscal_year` (int | None): Optional fiscal year filter.

**Returns:** An `EntityBudgetFlowPage` — standard `count / next / previous / results`, plus the `uei` and the `fiscal_year` filter (`None` without one). Each row carries the account's context in `account` and the contracts behind it in `contracts`; the route is not shaped.

---

## IDV LCATs

### list_idv_lcats()

```python
lcats = client.list_idv_lcats("GS-00F-XXXX", limit=25)
```

Takes the same keyword-only `shape`, `flat`, `flat_lists`, and `joiner` as [`list_entity_lcats()`](#list_entity_lcats).

---

## Agency Sub-resources

### list_agency_awarding_contracts()

List contracts where the agency is the awarding agency.

```python
contracts = client.list_agency_awarding_contracts("4700", limit=25)
```

### list_agency_funding_contracts()

List contracts where the agency is the funding agency.

```python
contracts = client.list_agency_funding_contracts("4700", limit=25)
```

---

## Resolve / Validate

### resolve()

Resolve a free-text name to ranked entity or organization candidates.

```python
result = client.resolve(
    name="Lockheed Martin",
    target_type="entity",  # or "organization"
    state="MD",     # optional
    city="Bethesda", # optional
    context="defense contractor",  # optional
)

for candidate in result.candidates:
    print(candidate.identifier, candidate.display_name)
```

**Notes:**
- Free-tier: up to 3 candidates with `identifier` and `display_name`.
- Pro+: up to 5 candidates with additional `match_tier` field.

### validate()

Validate the format of a PIID, solicitation number, or UEI.

```python
result = client.validate(identifier_type="uei", value="ABCDEF123456")
# identifier_type is one of: "piid", "solicitation", "uei"
```

**Note:** The parameter is named `identifier_type` (not `type`) to avoid shadowing the Python builtin.

---

## Webhook Alerts

The Alerts API is the canonical (and only) write surface for webhook subscriptions. Every alert maps to one of the five `alerts.*.match` event types and delivers when its saved-search filters match new or modified records.

### list_webhook_alerts()

```python
alerts = client.list_webhook_alerts(page=1, page_size=25)
```

### get_webhook_alert()

```python
alert = client.get_webhook_alert("ALERT_UUID")
```

### create_webhook_alert()

```python
alert = client.create_webhook_alert(
    name="New cloud IT contracts",
    query_type="contract",
    filters={"naics": "541511"},
)
```

For multi-endpoint accounts, pin the delivery target with `endpoint=`:

```python
alert = client.create_webhook_alert(
    name="New cloud IT contracts",
    query_type="contract",
    filters={"naics": "541511"},
    endpoint="ENDPOINT_UUID",
)
```

**Notes:**
- `name` and `query_type` are required. `query_type` is **singular** (e.g. `"contract"`, not `"contracts"`).
- `endpoint=` is optional and only required when the account has multiple webhook endpoints; for single-endpoint accounts the server auto-resolves.

### update_webhook_alert()

```python
alert = client.update_webhook_alert("ALERT_UUID", name="Updated name")
```

### delete_webhook_alert()

```python
client.delete_webhook_alert("ALERT_UUID")
```

---

## Utility

### get_version()

```python
version = client.get_version()
print(version.version, version.date)
```

**Returns:** A `VersionInfo`.

### list_api_keys()

```python
keys = client.list_api_keys()
```

**Returns:** A list of `ApiKey`s, one per key, each with `name`, `key`, `created` (a `datetime`), and `is_active`. The endpoint isn't paginated.

---

## Webhooks

Webhook APIs let **Large / Enterprise** users manage delivery endpoints and discover the supported event-type catalog. Filter subscriptions (alerts) live in the [Webhook Alerts](#webhook-alerts) section above.

> **For testing, signing, and a CLI tool**, see [`docs/WEBHOOKS.md`](WEBHOOKS.md). This section covers SDK method signatures only.

### list_webhook_event_types()

Discover supported `event_type` values.

```python
info = client.list_webhook_event_types()
print(info.event_types[0].event_type)
```

### list_webhook_endpoints()

List your webhook endpoint(s).

```python
endpoints = client.list_webhook_endpoints(page=1, limit=25)
```

### get_webhook_endpoint()

```python
endpoint = client.get_webhook_endpoint("ENDPOINT_UUID")
```

**Returns:** A `WebhookEndpoint`. `created_at` and `updated_at` are `datetime`s, and `disabled_reason` and `disabled_at` say why and when Tango switched the endpoint off (`None` while it is on). `previous_secret_expires_at` is when a rotated-out secret stops signing (`None` outside a rotation overlap). Reads never return the signing `secret`, and custom headers are write-only, so neither comes back.

### create_webhook_endpoint() / update_webhook_endpoint() / delete_webhook_endpoint()

In production, MakeGov provisions the initial endpoint for you. These are most useful for dev/self-service.

```python
endpoint = client.create_webhook_endpoint("https://example.com/tango/webhooks", name="primary")
endpoint.secret  # returned only on create; store it now
endpoint = client.update_webhook_endpoint(endpoint.id, is_active=False)
client.delete_webhook_endpoint(endpoint.id)
```

### rotate_webhook_endpoint_secret()

Issue a new signing secret and return it once, on `secret`.

```python
endpoint = client.rotate_webhook_endpoint_secret(endpoint.id, overlap_hours=24)
endpoint.secret                      # the new secret
endpoint.previous_secret_expires_at  # when the old one stops signing
```

`overlap_hours` (server default 24, range 0 to 168) is how long the old secret keeps signing alongside the new one; 0 retires it at once. The server answers 400 for an out-of-range value and 503 (`signing_secret_unavailable`) when it can't encrypt secrets; create can return that 503 too.

### test_webhook_delivery()

Send an immediate test webhook to your configured endpoint.

```python
result = client.test_webhook_delivery()
print(result.success, result.status_code, result.message)
```

The result never carries the receiver's response body: the API withholds it.

### get_webhook_sample_payload()

Fetch Tango-shaped sample deliveries.

```python
sample = client.get_webhook_sample_payload(event_type="alerts.contract.match")
print(sample["event_type"], sample["sample_delivery"]["timestamp"])
```

Each `sample_delivery` carries its `delivery_id`, and its `timestamp` is a `datetime`.

### Deliveries / redelivery

The API does not currently expose a public `/api/webhooks/deliveries/` or redelivery endpoint. Use:

- `test_webhook_delivery()` for connectivity checks
- `get_webhook_sample_payload()` for building handlers

### Receiving webhooks (signature verification)

Every delivery carries two HMAC-SHA256 signature headers:

- `X-Tango-Webhook-Signature: t=<unix seconds>,v1=<hex>[,v1=<hex>]` — the digest of `"<t>." + raw body`, one `v1` per active secret. Verify this one.
- `X-Tango-Signature: sha256=<hex>` — the digest of the raw body alone, current secret only. Deprecated.

The SDK ships a stdlib-only verifier that matches the Tango API's signing scheme byte-for-byte. Use it instead of hand-rolling — it's importable from a default install (no extras needed):

```python
from tango.webhooks import WebhookSignatureError, verify_webhook_signature

try:
    verify_webhook_signature(raw_body, request.headers.get("X-Tango-Webhook-Signature"), secret)
except WebhookSignatureError:
    return 401
```

It raises a `WebhookSignatureError` subclass for a missing or malformed header, a timestamp more than `tolerance` seconds (default 300) from now, or no matching `v1`. `secret` may be a list during a rotation. See [`docs/WEBHOOKS.md`](WEBHOOKS.md#signature-verification-in-your-handler) for the details and the migration off `X-Tango-Signature`.

---

## Webhook tooling (`tango.webhooks`)

The `tango.webhooks` subpackage adds testing and developer-tooling primitives on top of the API methods above. Signing helpers ship with the default install; the receiver and CLI ship with `pip install 'tango-python[webhooks]'`. See [`docs/WEBHOOKS.md`](WEBHOOKS.md) for usage guides; this section is the import-level reference.

### Signing (default install)

```python
from tango.webhooks import (
    verify_webhook_signature,           # (body, header, secrets, *, tolerance=300, now=None) -> ParsedWebhookSignature; raises WebhookSignatureError
    parse_webhook_signature_header,     # (header: str | None) -> ParsedWebhookSignature (timestamp, signatures)
    generate_webhook_signature_header,  # (body, secrets, *, timestamp=None) -> "t=<t>,v1=<hex>[,v1=<hex>]"
    generate_timestamped_signature,     # (body, secret, timestamp) -> bare hex of HMAC("<t>." + body)
    WebhookSignatureError,              # base; subclasses SignatureHeaderMissingError, SignatureHeaderMalformedError,
                                        # SignatureTimestampError, SignatureMismatchError, each with a `reason`
    WEBHOOK_SIGNATURE_HEADER,           # "X-Tango-Webhook-Signature"
    DEFAULT_TOLERANCE_SECONDS,          # 300

    # Deprecated legacy header:
    verify_signature,        # (body: bytes, secret: str, header: str | None) -> bool; emits DeprecationWarning
    generate_signature,      # (body: bytes, secret: str) -> str  ("sha256=<hex>" wire form)
    parse_signature_header,  # (header: str | None) -> str | None  (strips "sha256=")
    LEGACY_SIGNATURE_HEADER, # "X-Tango-Signature"
    SIGNATURE_HEADER,        # "X-Tango-Signature" (the legacy header, kept for compatibility)
    SIGNATURE_PREFIX,        # "sha256="
)
```

### `WebhookReceiver` (with `[webhooks]` extra)

A stdlib-based local HTTP receiver, useful in tests and during local development.

```python
from tango import WebhookReceiver, Delivery  # exported from top-level tango package
# or: from tango.webhooks.receiver import WebhookReceiver, Delivery

with WebhookReceiver(secret="dev").run() as rx:
    # ... cause something to POST to rx.url ...
    deliveries: list[Delivery] = rx.deliveries
```

Constructor (all keyword arguments):

| Arg | Default | Meaning |
|---|---|---|
| `secret` | `""` | Shared secret, or a list of them during a rotation. Empty means signatures are not verified. |
| `path` | `/tango/webhooks` | URL path to accept POSTs on. |
| `host` | `127.0.0.1` | Bind address. |
| `port` | `0` | TCP port. `0` = OS picks a free port. |
| `forward_to` | `None` | Optional URL to mirror each delivery to. |
| `max_history` | `256` | Cap on the in-memory `deliveries` deque. |
| `on_delivery` | `None` | Callback fired for every delivery (verified or not). |
| `require_signature` | `None` | Override default (require iff `secret` is set). |
| `tolerance` | `300` | Seconds the signed timestamp may differ from now. Zero or less raises `ValueError` at construction. |
| `allow_legacy_signature` | `False` | Also accept a valid deprecated `X-Tango-Signature` when `X-Tango-Webhook-Signature` is absent (never when it is present but fails). |

The receiver verifies `X-Tango-Webhook-Signature`. Each `Delivery` is a dataclass: `received_at`, `path`, `signature_header` (legacy header value), `webhook_signature_header`, `body_bytes`, `body_json`, `verified`, `signature_error` (failure `reason` or `None`), `remote_addr`, `forward_status`, `forward_error`.

### `simulate.sign` and `simulate.deliver`

```python
from tango.webhooks import sign, SignedRequest
from tango.webhooks import simulate

# Offline — produce the signed wire form without POSTing:
signed: SignedRequest = sign({"events": [{"event_type": "..."}]}, secret="s")
signed.body               # bytes you would put on the wire
signed.webhook_signature  # "t=<now>,v1=<hex>", the X-Tango-Webhook-Signature value
signed.signature          # bare lowercase hex of the legacy X-Tango-Signature
signed.headers            # Content-Type plus both signature headers
# sign(payload, ["new", "old"], timestamp=1700000000) reproduces a rotation-overlap delivery

# With delivery — sign and POST to a target URL:
result = simulate.deliver(target_url="http://localhost:8011/tango/webhooks",
                          payload={...}, secret="s")
result.status_code   # status from the receiver
result.signature     # bare hex of the legacy header
result.webhook_signature  # X-Tango-Webhook-Signature value
result.sent_bytes    # exact bytes that were POSTed
result.response_body # body the receiver returned
```

`simulate.deliver` and `simulate.sign` accept payloads as `dict`, `list`, `str`, or raw `bytes`. Dicts/lists are serialized via `json.dumps(..., sort_keys=True, separators=(",", ":"))` so signatures are reproducible across runs.

### CLI entry point

The `tango[webhooks]` extra also installs a `tango` console script. See [`docs/WEBHOOKS.md` § CLI reference](WEBHOOKS.md#cli-reference) for the full command list.

---

## Response Objects

### PaginatedResponse

All list methods return a `PaginatedResponse` object with the following attributes:

```python
response = client.list_contracts(limit=25)

# Attributes
response.count      # Total number of results
response.next       # URL to next page (or None)
response.previous   # URL to previous page (or None)
response.results    # List of result dictionaries
response.count_type # "exact" or "approximate" (the API's X-Results-CountType header)
response.upstream_warnings  # parts of a combined opportunities listing missing from this page, or None
```

`upstream_warnings` is set only by `list_opportunities()`: a combined listing (`domain="sam,ebuy"`) lists there the parts the API couldn't include in this page, such as `"ebuy: unavailable"`.

#### Iterators

Every paginated list method has an `iterate_*` twin, named without the `list_` or `get_` prefix, that takes the same arguments and yields every row across pages, following each response's `next`. See the [Pagination Guide](PAGINATION.md#iterators).

```python
for idv in client.iterate_idvs(awarding_agency="4700", limit=100):
    print(idv["key"])
```

#### Exact counts

`list_opportunities()`, `list_notices()`, `list_contracts()` and `list_idvs()` report an estimated `count` (`count_type == "approximate"`) once a filtered result set passes 10,000 matches, and that estimate is only a lower bound.
Pass `exact=True` to get an exact count instead; it is more expensive for the API, so ask only when you need the total.
On opportunities and notices it requires Tango API 5.11.1.

```python
page = client.list_opportunities(agency="DOD", limit=1, exact=True)
print(page.count, page.count_type)  # count_type is "exact"
```

**Example:**
```python
contracts = client.list_contracts(limit=25)

print(f"Total contracts: {contracts.count:,}")
print(f"Results on this page: {len(contracts.results)}")

# Iterate through results
for contract in contracts.results:
    print(contract['piid'])

# Check for more pages (contracts use keyset pagination via cursor)
if contracts.next:
    next_page = client.list_contracts(cursor=contracts.cursor, limit=25)
```

**Pagination Example (contracts use keyset pagination, not page numbers):**
```python
cursor = None
all_results = []
page_num = 1

while True:
    response = client.list_contracts(cursor=cursor, limit=100)
    all_results.extend(response.results)

    print(f"Batch {page_num}: {len(response.results)} results")

    if not response.next:
        break

    cursor = response.cursor  # use cursor for next page
    page_num += 1

print(f"Total collected: {len(all_results)} results")
```

---

## ShapeConfig (predefined shapes)

The SDK provides predefined shape strings as constants on `ShapeConfig`. Use them as the `shape` argument for list/get methods when you want a consistent, validated set of fields without building a custom shape string.

```python
from tango import TangoClient, ShapeConfig

client = TangoClient()

# In the default "minimal" mode, a call with no shape sends the method's preset (see Default shapes)
contracts = client.list_contracts(limit=10)  # uses CONTRACTS_MINIMAL

# Or pass the constant explicitly
contracts = client.list_contracts(shape=ShapeConfig.CONTRACTS_MINIMAL, limit=10)
entity = client.get_entity("UEI_KEY", shape=ShapeConfig.ENTITIES_COMPREHENSIVE)
```

**Available constants (by resource):**

| Constant | Used by | Description |
|----------|---------|-------------|
| `CONTRACTS_MINIMAL` | `list_contracts` | key, piid, award_date, recipient(display_name), description, total_contract_value |
| `ENTITIES_MINIMAL` | `list_entities` | uei, legal_business_name, cage_code, business_types |
| `ENTITIES_COMPREHENSIVE` | `get_entity` | Full entity profile (addresses, naics, psc, obligations, etc.) |
| `FORECASTS_MINIMAL` | `list_forecasts` | id, title, anticipated_award_date, fiscal_year, naics_code, status |
| `OPPORTUNITIES_MINIMAL` | `list_opportunities` | opportunity_id, title, solicitation_number, response_deadline, active |
| `NOTICES_MINIMAL` | `list_notices` | notice_id, title, solicitation_number, posted_date |
| `GRANTS_MINIMAL` | `list_grants` | grant_id, opportunity_number, title, status(*), agency_code |
| `ASSISTANCE_AWARDS_MINIMAL` | `list_assistance_*`, `get_assistance_*` | The API's own default: key, fain, uri, award_date, fiscal_year, assistance_type(code,description), record_type, cfda_number, assistance_listing(number,title), title, obligated, pragmatic_obligations, face_value_of_loan, loan_subsidy_cost, awarding_office(*), funding_office(*), recipient(*), place_of_performance(*), period_of_performance(start_date,current_end_date) |
| `IDVS_MINIMAL` | `list_idvs`, `list_vehicle_awardees` | key, piid, award_date, recipient(display_name,uei), description, total_contract_value, obligated, idv_type |
| `IDVS_COMPREHENSIVE` | `get_idv` | Full IDV with offices, place_of_performance, competition, transactions, etc. |
| `VEHICLES_MINIMAL` | `list_vehicles` | uuid, solicitation_identifier, is_synthetic_solicitation, program_acronym, organization_id, organization, vehicle_type, description, idv_count, holder_count, order_winner_count, awardee_count, order_count, total_obligated, vehicle_obligations, vehicle_contracts_value, latest_award_date, solicitation_title, solicitation_date |
| `VEHICLES_COMPREHENSIVE` | `get_vehicle` | Full vehicle with competition_details, fiscal_year, set_aside, etc. |
| `VEHICLE_AWARDEES_MINIMAL` | `list_vehicle_awardees` | uuid, key, piid, award_date, title, order_count, idv_obligations, idv_contracts_value, recipient(display_name,uei) |
| `ORGANIZATIONS_MINIMAL` | `list_organizations` | key, fh_key, name, level, type, short_name |
| `OTAS_MINIMAL` | `list_otas` | key, piid, award_date, recipient(display_name,uei), description, total_contract_value, obligated |
| `OTIDVS_MINIMAL` | `list_otidvs` | key, piid, award_date, recipient(display_name,uei), description, total_contract_value, obligated, idv_type |
| `SUBAWARDS_MINIMAL` | `list_subawards` | award_key, prime_recipient(uei,display_name), subaward_recipient(uei,display_name) |
| `SUBGRANTS_MINIMAL` | `list_subgrants`, `get_subgrant`, and the per-award and per-entity subgrant lists | award_key, prime_recipient(uei,display_name), subgrant_recipient(uei,display_name) |
| `GSA_ELIBRARY_CONTRACTS_MINIMAL` | `list_gsa_elibrary_contracts` | uuid, contract_number, schedule, active, listed, delisted_on, current_option_period_end_date, recipient(display_name,uei), idv(key,award_date) |
| `PROTESTS_MINIMAL` | `list_protests` | case_id, case_number, title, source_system, outcome, filed_date |
| `CONTRACT_APPEALS_MINIMAL` | `list_contract_appeals` | uuid, board, docket_numbers, decision_date, appellant, judge, decision_type, url |
| `CONTRACT_APPEALS_COMPREHENSIVE` | `get_contract_appeal` | The list fields plus docket_raw, docket_source, decision_date_repaired, decision_type_raw, listing_year, first_listed_at, listed, text_status, text_char_count (omits `decision_text`, which needs an Enterprise plan) |
| `FEDERAL_REGISTER_MINIMAL` | `list_federal_register_documents` | uuid, document_number, publication_date, type, subtype, title, abstract, action, agencies, cfr_references, citation, significant, comments_close_on, effective_on, html_url, pdf_url |
| `FEDERAL_REGISTER_COMPREHENSIVE` | `get_federal_register_document` | The list fields plus dates, signing_date, start_page, end_page, volume, docket_ids, dockets, regulation_id_numbers, topics, correction_of, corrections, executive_order_number, presidential_document_number, proclamation_number, comment_url, regulations_dot_gov_url, raw_text_url, body_html_url (omits `full_text`) |
| `AWARD_ANNOUNCEMENTS_MINIMAL` | `list_award_announcements` | uuid, source, source_name, source_url, published_date, award_date, title, amount, value_kind, action_type, announcement_type, awardee_count, piids, is_modification, is_multiple_award, is_withdrawn, and the `awardees` expand |
| `AWARD_ANNOUNCEMENTS_COMPREHENSIVE` | `get_award_announcement` | The list fields plus source_record_id, text, obligated_at_award, award_kind, award_uuids, civilian, component, contracting_activity, corrections, and the `organization` expand |
| `EBUY_REQUESTS_MINIMAL` | `list_ebuy_requests` | rfq_id, request_type, title, schedule, sin, status, buyer_name, buyer_agency, buyer_agency_code, reference_number, issue_date, close_date, attachment_count, link_count, contains_cui, last_seen |
| `EBUY_REQUESTS_COMPREHENSIVE` | `get_ebuy_request` | Every field, plus the `organization` and `attachments` expands (without `extracted_text`, which must be named) |
| `BUDGET_ACCOUNTS_MINIMAL` | `list_budget_accounts`, `get_budget_account` | id, federal_account_symbol, fiscal_year, data_through_period, agency_code/name, bureau_name, account_title, bea_category, on_off_budget, subfunction_code, account_category, lifecycle (requested/enacted/apportioned/obligated/outlayed/unobligated), contract & assistance rollups, attribution_status, attribution_confidence, contract_obligated_estimated, key ratios, next-year growth, source_anomalies |
| `VEHICLE_ORDERS_MINIMAL` | `list_vehicle_orders` | key, piid, award_date, recipient(display_name,uei), total_contract_value, obligated |
| `ITDASHBOARD_INVESTMENTS_MINIMAL` | `list_itdashboard_investments` | Minimal IT Dashboard investment fields |
| `ITDASHBOARD_INVESTMENTS_COMPREHENSIVE` | `get_itdashboard_investment` | Full investment fields: uii, agency_code, agency_name, bureau_code, bureau_name, investment_title, type_of_investment, part_of_it_portfolio, updated_time, url, organization(*) |
| `SLED_OPPORTUNITIES_MINIMAL` | `list_sled_opportunities` | opportunity_id, solicitation_number, solicitation_type, title, state, jurisdiction, agency, status, status_reason, delisted_at, posted_date, response_deadline, source_url, has_documents, first_seen_at, last_change_seen_at (no `description` — detail-only on the API) |
| `SLED_OPPORTUNITIES_COMPREHENSIVE` | `get_sled_opportunity` | Full solicitation with description, the raw portal status, the delisting timestamp, both deadlines, bid opening, category codes, and organization / contact / meta / attachments / revisions |
| `SLED_FORECASTS_MINIMAL` | `list_sled_forecasts` | forecast_id, state, agency, title, estimated_advertisement_date, estimated_advertisement_raw, procurement_category, procurement_method, contract_number, incumbent_name, source_url, estimated_value(*) |
| `SLED_FORECASTS_COMPREHENSIVE` | `get_sled_forecast` | Full forecast with description, contract_term, mbe_dbe_goal, delivery_location, and organization / contact / estimated_value |

All predefined shapes are validated at SDK release time (see [Developer Guide](DEVELOPERS.md#sdk-conformance-maintainers)). For custom shapes, see the [Shaping Guide](SHAPES.md).

---

## Error Handling

The SDK provides specific exception types for different error scenarios.

### Exception Types

```python
from tango import (
    TangoAPIError,       # Base exception
    TangoAuthError,      # 401 - Authentication failed
    TangoNotFoundError,  # 404 - Resource not found
    TangoValidationError,  # 400 - Invalid parameters
    TangoRateLimitError,  # 429 - Rate limit exceeded
    TangoTimeoutError,  # No response within the client's timeout
)
```

### TangoAPIError

Base exception for all Tango API errors.

**Attributes:**
- `message` (str): Error message
- `status_code` (int, optional): HTTP status code
- `response_data` (dict): Parsed response body; `{}` when the body is empty or not JSON
- `detail` (str, optional): The API's explanation: the body's `detail`, or its `error` when it has no `detail`
- `code` (str, optional): The API's stable error code, such as `tier_required` on a plan gate; `None` when the body has none
- `issues` (list of dict): One entry per rejected shape path, as `{path, reason}`; `[]` when the body has none

Today's API sends most errors as `{"error": "..."}`, `code` only on plan gates, and `issues` only on shape errors. A future API release adds `code` to every error and `issues` with `location` and `suggestion` for rejected query parameters; see [Error Handling](ERRORS.md#what-the-api-sends-today).

### TangoAuthError

Raised when authentication fails (401).

**Common causes:**
- Invalid API key
- Expired API key
- Missing API key for protected endpoint

### TangoNotFoundError

Raised when a resource is not found (404).

**Common causes:**
- Invalid agency code
- Invalid entity key
- Resource doesn't exist

### TangoValidationError

Raised when request parameters are invalid (400).

**Attributes:** everything on `TangoAPIError`, plus:
- `available_fields` (dict, optional): The endpoint's valid shape fields, when a shape error includes them

### TangoRateLimitError

Raised when rate limit is exceeded (429).

### TangoTimeoutError

Raised when a request gets no response within the client's `timeout`. `status_code` is `None`.

### Error Handling Examples

```python
from tango import (
    TangoClient,
    TangoAPIError,
    TangoAuthError,
    TangoNotFoundError,
    TangoValidationError,
    TangoRateLimitError,
)

client = TangoClient(api_key="your-api-key")

# Handle specific errors
try:
    agency = client.get_agency("INVALID")
except TangoNotFoundError:
    print("Agency not found")
except TangoAuthError:
    print("Authentication failed - check your API key")
except TangoAPIError as e:
    print(f"API error: {e.message}")

# Handle validation errors with details
try:
    contracts = client.list_contracts(
        award_date_gte="invalid-date"
    )
except TangoValidationError as e:
    print(f"Validation error: {e.message}")
    if e.response_data:
        print(f"Details: {e.response_data}")

# Handle rate limiting
try:
    contracts = client.list_contracts(limit=100)
except TangoRateLimitError:
    print("Rate limit exceeded - please wait before retrying")
    # Implement exponential backoff here

# Catch-all for any API error
try:
    result = client.list_contracts()
except TangoAPIError as e:
    print(f"An error occurred: {e.message}")
    if e.status_code:
        print(f"Status code: {e.status_code}")
```

---

## Best Practices

### 1. Use Response Shaping

Always use response shaping for better performance:

```python
# ❌ Without shaping (slow, large response)
contracts = client.list_contracts(limit=100)

# ✅ With shaping (fast, small response)
contracts = client.list_contracts(
    shape="key,piid,recipient(display_name),total_contract_value",
    limit=100
)
```

See [Shaping Guide](SHAPES.md) for details.

### 2. Handle Pagination Properly

Don't fetch all results at once - paginate responsibly:

```python
# ✅ Good - process batch by batch (contracts use keyset/cursor pagination)
cursor = None
batches = 0
while batches < 10:  # Limit to 10 batches
    contracts = client.list_contracts(cursor=cursor, limit=100)
    process_contracts(contracts.results)

    if not contracts.next:
        break
    cursor = contracts.cursor
    batches += 1
```

### 3. Use Filters to Narrow Results

Filter on the server side instead of client side:

```python
# ❌ Don't do this
all_contracts = client.list_contracts(limit=1000)
gsa_contracts = [c for c in all_contracts.results if c['awarding_agency']['code'] == 'GSA']

# ✅ Do this instead
gsa_contracts = client.list_contracts(
    awarding_agency="GSA",
    limit=100
)
```

### 4. Handle Errors Gracefully

Always wrap API calls in try-except blocks:

```python
try:
    contracts = client.list_contracts(limit=10)
except TangoAPIError as e:
    logger.error(f"Failed to fetch contracts: {e.message}")
    # Handle error appropriately
```

### 5. Use Environment Variables for API Keys

Never hardcode API keys:

```python
# ❌ Don't do this
client = TangoClient(api_key="sk_live_abc123...")

# ✅ Do this instead
import os
client = TangoClient(api_key=os.getenv("TANGO_API_KEY"))

# Or just use the default (loads from environment)
client = TangoClient()
```

---

## Additional Resources

- [Shaping Guide](SHAPES.md) - Response shaping syntax, examples, and field reference
- [Developer Guide](DEVELOPERS.md) - Dynamic models, predefined shapes, and SDK conformance (maintainers)
- [Quick Start](quick_start.ipynb) - Interactive notebook with examples
- [GitHub Repository](https://github.com/makegov/tango-python) - Source code and examples
- [Tango API Documentation](https://tango.makegov.com/docs) - Full API documentation
