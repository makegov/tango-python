# Response Shaping Guide

Response shaping lets you control which fields the API returns, making your requests faster and more efficient. Instead of receiving hundreds of fields you don't need, you specify exactly what you want.

**See also:** [API Reference](API_REFERENCE.md) for method parameters and [ShapeConfig (predefined shapes)](API_REFERENCE.md#shapeconfig-predefined-shapes); [Developer Guide](DEVELOPERS.md) for dynamic models and maintainer conformance.

## Why Use Response Shaping?

**Performance Benefits:**
- **60-80% smaller responses** - Faster downloads, lower bandwidth costs
- **Faster API responses** - Less data to process and serialize
- **Clearer code** - Explicitly state what data you're using

**Example:** A full contract response is ~2.4 MB. With shaping, you can reduce it to 320 KB (87% smaller) while getting all the data you actually need.

## Quick Start

```python
from tango import TangoClient

client = TangoClient(api_key="your-api-key")

# Without a shape - the SDK sends its minimal preset (see Default shapes below)
contracts = client.list_contracts(limit=10)

# With shaping - returns only what you specify (faster, smaller)
contracts = client.list_contracts(
    limit=10,
    shape="key,piid,recipient(display_name),total_contract_value"
)

# Or use a predefined shape constant
from tango import ShapeConfig
contracts = client.list_contracts(shape=ShapeConfig.CONTRACTS_MINIMAL, limit=10)

# Access the data
for contract in contracts.results:
    print(f"{contract['piid']}: {contract['recipient']['display_name']}")
```

## Default shapes

A shaped method called without `shape` still sends one. Which one is the client's `default_shape_mode`:

| Mode | What a call with no `shape` sends | What comes back |
|---|---|---|
| `"minimal"` (the default) | The route's `ShapeConfig` preset, e.g. `CONTRACTS_MINIMAL` for `list_contracts()` and `ENTITIES_COMPREHENSIVE` for `get_entity()` | Typed rows with dict and attribute access |
| `"api_default"` | No shape, so the API applies its own default fields | The plain dicts the API sent |

MINIMAL means the SDK's own preset: a small field set, validated against the SDK's schemas at release, so a default call stays fast and its rows stay typed. The API's default is usually wider and can change with the API. Switch modes on the client:

```python
from tango import TangoClient

client = TangoClient(default_shape_mode="api_default")
client.default_shape_mode  # "api_default"; TangoClient() gives "minimal"
```

Per call, in either mode:

- `shape="..."` (a string or a `ShapeConfig` constant) is sent as given; an explicit shape always wins.
- `shape=""` sends no shape, so the API applies its own default, and rows come back as plain dicts.

The mode applies to every shaped `list_*`, `get_*`, and `iterate_*` method. Routes with no SDK preset, such as `get_agency()` or `list_naics()`, send no shape unless you pass one, whatever the mode.

## Predefined shapes (ShapeConfig)

Instead of writing shape strings by hand, you can use the SDK’s predefined constants. In the default `"minimal"` mode each list/get method sends its preset when you omit `shape` (see [Default shapes](#default-shapes)); you can also pass a constant explicitly.

```python
from tango import TangoClient, ShapeConfig

client = TangoClient()

# These are equivalent (list_contracts defaults to CONTRACTS_MINIMAL)
contracts = client.list_contracts(limit=10)
contracts = client.list_contracts(shape=ShapeConfig.CONTRACTS_MINIMAL, limit=10)

# Other resources
entities = client.list_entities(shape=ShapeConfig.ENTITIES_MINIMAL)
idvs = client.list_idvs(shape=ShapeConfig.IDVS_MINIMAL)
grants = client.list_grants(shape=ShapeConfig.GRANTS_MINIMAL)
```

**Available constants:** Contracts (`CONTRACTS_MINIMAL`), Entities (`ENTITIES_MINIMAL`, `ENTITIES_COMPREHENSIVE`), Forecasts, Opportunities, Notices, Grants, IDVs, Vehicles (`VEHICLES_MINIMAL`, `VEHICLES_COMPREHENSIVE`, `VEHICLE_AWARDEES_MINIMAL`, `VEHICLE_ORDERS_MINIMAL`), Organizations, OTAs, OTIDVs, Subawards. See [API Reference – ShapeConfig](API_REFERENCE.md#shapeconfig-predefined-shapes) for the full table and which method uses which constant.

> **Vehicles `metrics(*)` expansion:** The vehicles surface bundles 12 computed metrics under a single `metrics(*)` expansion (e.g. `award_concentration_hhi`, `competed_rate`, `top_recipient_share`). It is included in `VEHICLES_COMPREHENSIVE` by default. The `agency_details`, `competition_details`, and `opportunity` shape entries are deprecated and emit `DeprecationWarning` if requested explicitly.

## Basic Shaping

### Simple Fields

List the fields you want, separated by commas:

```python
# Just the basics
contracts = client.list_contracts(
    shape="key,piid,description,award_date",
    limit=10
)

# Access the fields
for contract in contracts.results:
    print(f"{contract['piid']}: {contract['description']}")
    print(f"Date: {contract['award_date']}")
```

### Nested Fields

Use parentheses to select fields from nested objects:

```python
# Get recipient information
contracts = client.list_contracts(
    shape="key,piid,recipient(display_name,uei,cage_code)",
    limit=10
)

for contract in contracts.results:
    recipient = contract['recipient']
    print(f"Recipient: {recipient['display_name']}")
    print(f"UEI: {recipient['uei']}")
```

### Multiple Levels

You can nest as deeply as needed. Contract location information is on `place_of_performance` (not nested inside `recipient`):

```python
# Get place of performance details
contracts = client.list_contracts(
    shape="key,recipient(display_name),place_of_performance(city_name,state_code,zip_code)",
    limit=10
)

for contract in contracts.results:
    location = contract['place_of_performance']
    print(f"{location['city_name']}, {location['state_code']} {location['zip_code']}")
```

## Common Use Cases

### 1. Quick Lists and Dropdowns

When you just need basic info for a list or dropdown:

```python
# Minimal data for a dropdown
contracts = client.list_contracts(
    shape="key,piid,recipient(display_name)",
    limit=100
)

# Build a dropdown
for contract in contracts.results:
    print(f"{contract['piid']} - {contract['recipient']['display_name']}")
```

### 2. Data Analysis

When analyzing contracts, focus on the metrics:

```python
# Get financial and timing data
contracts = client.list_contracts(
    shape="key,piid,award_date,fiscal_year,total_contract_value,obligated",
    awarding_agency="GSA",
    limit=1000
)

# Analyze
total_value = sum(c.get('total_contract_value', 0) or 0 for c in contracts.results)
print(f"Total contract value: ${total_value:,.2f}")
```

### 3. Geographic Analysis

When you need location data:

```python
# Get place of performance details
# Note: use city_name (not city); congressional_district is not a shape field
contracts = client.list_contracts(
    shape="key,piid,place_of_performance(city_name,state_code)",
    limit=100
)

# Group by state
from collections import Counter
states = Counter(c['place_of_performance']['state_code'] for c in contracts.results if c.get('place_of_performance') and c['place_of_performance'].get('state_code'))
print(f"Top states: {states.most_common(5)}")
```

### 4. Vendor Research

When researching vendors and recipients:

```python
# Get detailed vendor information
# Note: entity physical_address uses 'city' and 'state_or_province_code'
# business_types is a list of dicts with 'code' and 'description'
entities = client.list_entities(
    shape="uei,legal_business_name,dba_name,business_types,physical_address(city,state_or_province_code)",
    limit=50
)

for entity in entities.results:
    print(f"{entity['legal_business_name']}")
    print(f"Business Types: {', '.join(bt['code'] for bt in entity.get('business_types', []))}")
    if entity.get('physical_address'):
        addr = entity['physical_address']
        print(f"Location: {addr.get('city')}, {addr.get('state_or_province_code')}")
```

### 5. Agency Research

When analyzing agency activity:

```python
# Get agency and classification details
# Note: use awarding_office (not awarding_agency) for agency name/code sub-fields
contracts = client.list_contracts(
    shape="key,awarding_office(agency_name,agency_code),naics(code,description),psc(code,description),total_contract_value",
    fiscal_year=2024,
    limit=500
)

# Analyze by agency
from collections import defaultdict
by_agency = defaultdict(float)
for contract in contracts.results:
    if contract.get('awarding_office'):
        agency = contract['awarding_office']['agency_name']
        value = float(contract.get('total_contract_value', 0) or 0)
        by_agency[agency] += value

# Top agencies by value
top_agencies = sorted(by_agency.items(), key=lambda x: x[1], reverse=True)[:10]
for agency, value in top_agencies:
    print(f"{agency}: ${value:,.2f}")
```

## Advanced Techniques

### Using Wildcards

Get all fields from a nested object with `*`:

```python
# Get all recipient fields
contracts = client.list_contracts(
    shape="key,piid,recipient(*)",
    limit=10
)

# All recipient fields are now available
for contract in contracts.results:
    recipient = contract['recipient']
    # Has all fields: display_name, uei, cage_code, legal_business_name, etc.
```

Every key the API sends under `name(*)` is kept, and the ones the SDK's schema knows decode to their types (`Decimal`, `date`, `datetime`, and nested objects), as with a named selection such as `recipient(uei,display_name)`. `name(*)` must name a field that holds an object; anything else raises `ShapeValidationError`.

### Flattening Responses

Convert nested structures to flat keys with dot notation:

```python
# Flatten nested objects
contracts = client.list_contracts(
    shape="key,piid,recipient(display_name,uei)",
    flat=True,
    limit=10
)

# Fields are now flattened
for contract in contracts.results:
    print(contract['piid'])
    print(contract['recipient.display_name'])
    print(contract['recipient.uei'])
```

Every method that takes `shape` also takes `flat`, `flat_lists`, and `joiner`. `joiner` sets the separator the API puts between flattened keys (default `.`), and the SDK unflattens shaped results on the same separator. A non-default `joiner` without `flat=True` raises `TangoValidationError`, since nothing is joined. All three go out with or without a `shape`, so `shape=""` and `"api_default"` mode flatten the API's default fields too. A `joiner` made only of letters, digits, and single underscores, such as `_`, raises `TangoValidationError` before any request, since it can sit inside a field name like `award_date`; `__` is safe, because no field name contains it.

```python
appeals = client.list_contract_appeals(shape="docket,board(name)", flat=True, joiner="__")
```

## Best Practices

### 1. Start Minimal, Add as Needed

Start with the minimum fields you need, then add more:

```python
# Start here
shape = "key,piid,recipient(display_name)"

# Add more as you need them
shape = "key,piid,recipient(display_name,uei),total_contract_value"

# Keep adding
shape = "key,piid,recipient(display_name,uei),total_contract_value,award_date,fiscal_year"
```

### 2. Use Shapes for Large Queries

The bigger the query, the more important shaping becomes:

```python
# Small query - shaping optional
contracts = client.list_contracts(limit=5)

# Medium query - shaping recommended
contracts = client.list_contracts(
    shape="key,piid,recipient(display_name),total_contract_value",
    limit=100
)

# Large query - shaping highly recommended
contracts = client.list_contracts(
    shape="key,piid,recipient(display_name),total_contract_value",
    limit=1000
)
```

### 3. Reuse Common Shapes

Define shapes as constants for reuse:

```python
# Define your common shapes
SHAPES = {
    'list': "key,piid,recipient(display_name),total_contract_value",
    'detail': "key,piid,description,recipient(*),awarding_office(*),total_contract_value,award_date",
    'analysis': "key,fiscal_year,total_contract_value,obligated,award_date",
    'geographic': "key,piid,place_of_performance(city_name,state_code)"
}

# Use them
contracts = client.list_contracts(shape=SHAPES['list'], limit=100)
contract_detail = client.list_contracts(shape=SHAPES['detail'], limit=1)
```

### 4. Document Your Shapes

When using custom shapes in production, document why you chose those fields:

```python
# Dashboard summary shape
# - key: Contract identifier
# - piid: Display to users
# - recipient.display_name: Main label
# - total_contract_value: Summary metric
DASHBOARD_SHAPE = "key,piid,recipient(display_name),total_contract_value"

contracts = client.list_contracts(shape=DASHBOARD_SHAPE, limit=50)
```

## Field types

Each field decodes to one type wherever it appears, whichever JSON form the API sends it in:

- Codes and identifiers (NAICS, PSC, UEI, CAGE, agency and department codes, and `*_number` identifiers) are `str`. One the API sends as a JSON integer comes back as its decimal string, without the zero padding the integer already lost.
- Counts, ranks, years, and indexes are `int`, read from a digit string too.
- Amounts and ratios are `Decimal`, from a JSON number or a numeric string such as `"0.00"`.
- `Y`/`N` flags such as `government_furnished_property` are `bool`.
- Dates are `date`, from `2001-05-01` or `20010501`. Datetimes are timezone-aware `datetime`s, and one the API sends without a UTC offset is read as UTC.
- A value in none of its type's forms raises `ModelInstantiationError` naming the field.

### Changed in 2.0.0

Each field whose decoded value changed since 1.21.0, at the model that owns it; a copy elsewhere, such as a vehicle's awardees and orders or an IDV's awards, changed the same way. A typed record is a `dict` with attribute access. Every `datetime` the API sends without a UTC offset is also read as UTC now, where 1.x returned it naive.

| Model | Field | 1.21.0 returned | 2.0.0 returns |
| --- | --- | --- | --- |
| `AssistanceListing` | `number` | `Decimal` | `str` |
| `BudgetAccount` | `actual_vs_requested_contract` | `float` | `Decimal` |
| `BudgetAccount` | `actual_vs_requested_contract_capped` | `float` | `Decimal` |
| `BudgetAccount` | `appendix.request` | `dict` | a typed record |
| `BudgetAccount` | `apportioned` | `float` | `Decimal` |
| `BudgetAccount` | `apportioned_to_enacted_pct` | `float` | `Decimal` |
| `BudgetAccount` | `apportioned_to_enacted_pct_capped` | `float` | `Decimal` |
| `BudgetAccount` | `assistance_obligated` | `float` | `Decimal` |
| `BudgetAccount` | `assistance_outlayed` | `float` | `Decimal` |
| `BudgetAccount` | `assistance_share_of_obligated` | `float` | `Decimal` |
| `BudgetAccount` | `assistance_share_of_obligated_capped` | `float` | `Decimal` |
| `BudgetAccount` | `ba_growth_next_year` | `float` | `Decimal` |
| `BudgetAccount` | `ba_growth_next_year_pct` | `float` | `Decimal` |
| `BudgetAccount` | `contract_obligated` | `float` | `Decimal` |
| `BudgetAccount` | `contract_obligated_5yr_cagr` | `float` | `Decimal` |
| `BudgetAccount` | `contract_obligated_estimated` | `float` | `Decimal` |
| `BudgetAccount` | `contract_obligated_yoy_pct` | `float` | `Decimal` |
| `BudgetAccount` | `contract_outlayed` | `float` | `Decimal` |
| `BudgetAccount` | `contract_share_of_obligated` | `float` | `Decimal` |
| `BudgetAccount` | `contract_share_of_obligated_capped` | `float` | `Decimal` |
| `BudgetAccount` | `enacted_ba` | `float` | `Decimal` |
| `BudgetAccount` | `enacted_ba_5yr_cagr` | `float` | `Decimal` |
| `BudgetAccount` | `enacted_ba_yoy_pct` | `float` | `Decimal` |
| `BudgetAccount` | `enacted_to_requested_pct` | `float` | `Decimal` |
| `BudgetAccount` | `enacted_to_requested_pct_capped` | `float` | `Decimal` |
| `BudgetAccount` | `next_year_requested_ba` | `float` | `Decimal` |
| `BudgetAccount` | `obligated_to_apportioned_pct` | `float` | `Decimal` |
| `BudgetAccount` | `obligated_to_apportioned_pct_capped` | `float` | `Decimal` |
| `BudgetAccount` | `obligated_to_enacted_pct` | `float` | `Decimal` |
| `BudgetAccount` | `obligated_to_enacted_pct_capped` | `float` | `Decimal` |
| `BudgetAccount` | `obligated_total` | `float` | `Decimal` |
| `BudgetAccount` | `obligated_yoy_pct` | `float` | `Decimal` |
| `BudgetAccount` | `outlayed_to_obligated_pct` | `float` | `Decimal` |
| `BudgetAccount` | `outlayed_to_obligated_pct_capped` | `float` | `Decimal` |
| `BudgetAccount` | `outlayed_total` | `float` | `Decimal` |
| `BudgetAccount` | `requested_ba` | `float` | `Decimal` |
| `BudgetAccount` | `requested_contractual_services` | `float` | `Decimal` |
| `BudgetAccount` | `requested_personnel_share` | `float` | `Decimal` |
| `BudgetAccount` | `source_anomalies` | a list of `dict` | a list of typed records |
| `BudgetAccount` | `unlinked_obligated` | the JSON value as sent | `Decimal` |
| `BudgetAccount` | `unobligated_balance` | `float` | `Decimal` |
| `BudgetAccount` | `unobligated_pct` | `float` | `Decimal` |
| `Contract` | `competition.contract_type` | `dict` | a typed record |
| `Contract` | `competition.extent_competed` | `dict` | a typed record |
| `Contract` | `competition.other_than_full_and_open_competition` | `dict` | a typed record |
| `Contract` | `competition.solicitation_procedures` | `dict` | a typed record |
| `Contract` | `government_furnished_property` | `str` | `bool` |
| `Contract` | `legislative_mandates.clinger_cohen_act_planning` | `dict` | a typed record |
| `Contract` | `legislative_mandates.construction_wage_rate_requirements` | `dict` | a typed record |
| `Contract` | `legislative_mandates.interagency_contracting_authority` | `dict` | a typed record |
| `Contract` | `legislative_mandates.labor_standards` | `dict` | a typed record |
| `Contract` | `legislative_mandates.materials_supplies_articles_equipment` | `dict` | a typed record |
| `Contract` | `legislative_mandates.other_statutory_authority` | `dict` | a typed record |
| `Contract` | `local_area_set_aside` | `str` | `bool` |
| `Contract` | `naics_code` | `int` | `str` |
| `Contract` | `price_evaluation_percent_difference` | `str` | `Decimal` |
| `Contract` | `purchase_card_as_payment_method` | `str` | `bool` |
| `Contract` | `simplified_procedures_for_certain_commercial_items` | `str` | `bool` |
| `Contract` | `transactions.action_type` | `dict` or `str` | a typed record, or the bare code where the API sends only that |
| `Contract` | `vehicle.last_date_to_order` | `str` | `date` |
| `Department` | `code` | `int` | `str` |
| `DibbsRfq` | `set_aside` | `str` | `bool` |
| `Entity` | `entity_start_date` | `str` | `date` |
| `Entity` | `federal_obligations.active` | `dict` | a typed record |
| `Entity` | `federal_obligations.total` | `dict` | a typed record |
| `Entity` | `past_performance.summary` | `dict` | a typed record |
| `Entity` | `past_performance.top_agencies` | a list of `dict` | a list of typed records |
| `Entity` | `workforce.last_verified` | `str` | `date` |
| `Exclusion` | `delisted_at` | `str` | `date` |
| `Exclusion` | `primary_address` | `dict` | a typed record |
| `Exclusion` | `references` | `dict` | a typed record |
| `Exclusion` | `secondary_address` | `dict` | a typed record |
| `Exclusion` | `termination_date` | `str` | `date` |
| `FederalRegisterDocument` | `agencies` | a list of `dict` | a list of typed records |
| `Forecast` | `display.primary_contact` | `dict` | a typed record |
| `Forecast` | `primary_contact` | `dict` | a typed record |
| `Grant` | `funding_details.award_ceiling` | `int` | `Decimal` |
| `Grant` | `funding_details.award_floor` | `int` | `Decimal` |
| `Grant` | `funding_details.estimated_total_funding` | `int` | `Decimal` |
| `IDV` | `competition.contract_type` | `dict` | a typed record |
| `IDV` | `competition.extent_competed` | `dict` | a typed record |
| `IDV` | `competition.other_than_full_and_open_competition` | `dict` | a typed record |
| `IDV` | `competition.solicitation_procedures` | `dict` | a typed record |
| `IDV` | `fee_range_lower_value` | `int` | `Decimal` |
| `IDV` | `fee_range_upper_value` | `int` | `Decimal` |
| `IDV` | `government_furnished_property` | `str` | `bool` |
| `IDV` | `legislative_mandates.clinger_cohen_act_planning` | `dict` | a typed record |
| `IDV` | `legislative_mandates.construction_wage_rate_requirements` | `dict` | a typed record |
| `IDV` | `legislative_mandates.interagency_contracting_authority` | `dict` | a typed record |
| `IDV` | `legislative_mandates.labor_standards` | `dict` | a typed record |
| `IDV` | `legislative_mandates.materials_supplies_articles_equipment` | `dict` | a typed record |
| `IDV` | `legislative_mandates.other_statutory_authority` | `dict` | a typed record |
| `IDV` | `local_area_set_aside` | `str` | `bool` |
| `IDV` | `naics_code` | `int` | `str` |
| `IDV` | `simplified_procedures_for_certain_commercial_items` | `str` | `bool` |
| `IDV` | `subawards_summary.count` | the JSON value as sent | `int` |
| `IDV` | `transactions.action_type` | `str` | a typed record, or the bare code where the API sends only that |
| `ITDashboardInvestment` | `agency_code` | `int` | `str` |
| `ITDashboardInvestment` | `bureau_code` | `int` | `str` |
| `ITDashboardInvestment` | `details.national_security_system_identifier` | `int` | `str` |
| `MasSin` | `expiration_date` | `str` | `date` |
| `Naics` | `code` | `int` | `str` |
| `Naics` | `federal_obligations.active` | `dict` | a typed record |
| `Naics` | `federal_obligations.total` | `dict` | a typed record |
| `Naics` | `size_standards.revenue_limit` | `int` | `Decimal` |
| `Notice` | `attachments.posted_date` | `str` | `datetime` |
| `Notice` | `award_amount` | `str` | `Decimal` |
| `OTA` | `consortia` | `str` | `bool` |
| `OTA` | `transactions.action_type` | `str` | a typed record, or the bare code where the API sends only that |
| `OTA` | `transactions.obligated` | `float` | `Decimal` |
| `OTIDV` | `consortia` | `str` | `bool` |
| `OTIDV` | `transactions.action_type` | `str` | a typed record, or the bare code where the API sends only that |
| `OTIDV` | `transactions.obligated` | `float` | `Decimal` |
| `Opportunity` | `attachments.posted_date` | `date` | `datetime` |
| `Opportunity` | `award_amount` | `str` | `Decimal` |
| `Opportunity` | `awards.award_amount` | the JSON value as sent | `Decimal` |
| `Opportunity` | `naics_code` | `int` | `str` |
| `Opportunity` | `notice_history.index` | `str` | `int` |
| `Opportunity` | `notice_history.posted_date` | `date` | `datetime` |
| `Organization` | `budget_appropriation.summary` | `dict` | a typed record |
| `Organization` | `budget_appropriation.top_accounts` | a list of `dict` | a list of typed records |
| `Organization` | `budget_spending.summary` | `dict` | a typed record |
| `Organization` | `budget_spending.top_accounts` | a list of `dict` | a list of typed records |
| `Organization` | `end_date` | the JSON value as sent | `datetime` |
| `Organization` | `obligation_rank` | the JSON value as sent | `int` |
| `PSC` | `current.end_date` | the JSON value as sent | `date` |
| `PSC` | `level_1_category_code` | `int` | `str` |
| `PSC` | `level_2_category_code` | `Decimal` | `str` |
| `Protest` | `decision_date` | `datetime` | `date` |
| `Protest` | `dockets.decision_date` | `datetime` | `date` |
| `Protest` | `dockets.due_date` | `datetime` | `date` |
| `Protest` | `dockets.filed_date` | `datetime` | `date` |
| `Protest` | `dockets.posted_date` | `datetime` | `date` |
| `Protest` | `due_date` | `datetime` | `date` |
| `Protest` | `filed_date` | `datetime` | `date` |
| `Protest` | `posted_date` | `datetime` | `date` |
| `SbirSolicitation` | `documents.n_chars` | the JSON value as sent | `int` |
| `SbirSolicitation` | `documents.n_pages` | the JSON value as sent | `int` |
| `SbirSolicitation` | `solicitation_number` | `Decimal` | `str` |
| `SbirTopic` | `solicitation.out_of_cycle` | the JSON value as sent | `bool` |
| `SbirTopic` | `solicitation.solicitation_number` | `Decimal` | `str` |
| `SbirTopic` | `solicitation_number` | `Decimal` | `str` |
| `SledOpportunity` | `category_codes` | a list of `dict` | a list of typed records |
| `SledOpportunity` | `revisions.changes` | `dict` | a typed record |
| `Subaward` | `fsrs_details.last_modified_date` | `date` | `datetime` |
| `Subaward` | `subaward_details.action_date` | `date` | `datetime` |
| `Subaward` | `subaward_details.amount` | `float` | `Decimal` |
| `Vehicle` | `agency_details` | `dict` | a typed record |
| `Vehicle` | `competition_details.simplified_procedures_for_certain_commercial_items` | `str` | `bool` |
| `Vehicle` | `contract_type` | `dict` | a typed record |
| `Vehicle` | `last_date_to_order` | `str` | `date` |
| `Vehicle` | `metrics.avg_offers_received` | `float` | `Decimal` |
| `Vehicle` | `metrics.avg_order_value` | `float` | `Decimal` |
| `Vehicle` | `metrics.award_concentration_hhi` | `float` | `Decimal` |
| `Vehicle` | `metrics.competed_rate` | `float` | `Decimal` |
| `Vehicle` | `metrics.max_order_value` | `float` | `Decimal` |
| `Vehicle` | `metrics.obligation_to_ceiling_ratio` | `float` | `Decimal` |
| `Vehicle` | `metrics.order_concentration_hhi` | `float` | `Decimal` |
| `Vehicle` | `metrics.recent_obligations_24mo` | `float` | `Decimal` |
| `Vehicle` | `metrics.top_recipient_share` | `float` | `Decimal` |
| `Vehicle` | `type_of_idc` | `dict` | a typed record |
| `Vehicle` | `vehicle_type` | `dict` | a typed record |
| `Vehicle` | `who_can_use` | `dict` | a typed record |

The webhook models' timestamps are `datetime`s where 1.21.0 returned strings: a `WebhookEndpoint`'s `created_at` and `updated_at`, a `WebhookAlert`'s `created_at` and `last_checked_at`, and a sample delivery's `timestamp`.

The routes the API doesn't shape return typed records where 1.21.0 returned dicts of raw JSON:

| Method | 2.0.0 returns |
| --- | --- |
| `get_contract_transactions()` and `list_idv_transactions()` rows | `AwardTransaction` |
| `get_budget_account_quarters()` and `get_budget_account_recipients()` | a `BudgetAccountPage` of `BudgetAccountQuarter` or `BudgetAccountRecipient` rows |
| `get_entity_budget_flows()` | an `EntityBudgetFlowPage` of `EntityBudgetFlow` rows |
| `get_naics_metrics()`, `get_psc_metrics()`, and `get_entity_metrics()` | `MetricsResponse` |
| `get_version()` | `VersionInfo` |
| `get_sled_coverage()` | `SledCoverage` |
| `list_sled_opportunity_revisions()` rows | `SledOpportunityRevision`, with `observed_at` a `datetime` |
| `list_api_keys()` | `ApiKey`s, with `created` a `datetime` |

With no `shape`, the reference methods return typed records where 1.21.0 returned the API's dicts: `Naics`, `PSC`, `BusinessType`, `Department`, `Office`, `MasSin`, and `AssistanceListing` from their `list_*` and `get_*` methods, and `Lcat` from `list_entity_lcats()` and `list_idv_lcats()`. A shape, `""` included, still returns the dicts. An agency's `department` is a `Department` record too, and `list_otidv_awards()` rows decode against the `OTA` schema rather than `Contract`.

## Field Reference

### Common Contract Fields

**Identifiers:**
- `key` - Unique contract identifier
- `piid` - Procurement Instrument Identifier

**Basic Info:**
- `description` - Contract description
- `award_date` - Date awarded
- `fiscal_year` - Fiscal year

**Financial:**
- `total_contract_value` - Total contract value
- `obligated` - Total obligated amount (note: field is `obligated`, not `total_obligated`)

**Parties:**
- `recipient(...)` - The vendor/recipient
- `awarding_office(...)` - The office awarding the contract
- `funding_office(...)` - The office funding the contract

**Classification:**
- `naics(code,description)` - Industry classification
- `psc(code,description)` - Product/Service code

**Location:**
- `place_of_performance(...)` - Where work is performed
- `recipient_location(...)` - Vendor location

### Common Entity Fields

**Basic:**
- `uei` - Unique Entity Identifier
- `cage_code` - Commercial and Government Entity code
- `legal_business_name` - Official business name
- `display_name` - Display name
- `dba_name` - Doing Business As name

**Classification:**
- `business_types` - Array of business type codes
- `primary_naics` - Primary NAICS code
- `naics_codes` - All NAICS codes

**Contact:**
- `email_address` - Email
- `entity_url` - Website
- `physical_address(...)` - Physical address
- `mailing_address(...)` - Mailing address

**Financial:**
- `federal_obligations(*)` - Expansion for total/active federal obligations

## Performance Comparison

Here's what you can expect when using shapes:

| Use Case | Fields Returned | Payload Size | vs. Full Response |
|----------|----------------|--------------|-------------------|
| Full response | ~200 fields | 2.4 MB | Baseline |
| Dropdown | 3-4 fields | 180 KB | 92% smaller |
| List view | 6-8 fields | 320 KB | 87% smaller |
| Detail view | 20-30 fields | 780 KB | 68% smaller |
| Analysis | 8-10 fields | 250 KB | 90% smaller |

## Troubleshooting

### Fields Not Appearing

If fields aren't showing up in the response:

1. **Check your shape syntax** - Make sure parentheses match and commas are correct
2. **Field doesn't exist** - The field might not exist for that record
3. **Typo** - Double-check field names (they're case-sensitive)

```python
# ❌ Wrong
shape = "key,piid recipient(display_name)"  # Missing comma

# ✅ Correct
shape = "key,piid,recipient(display_name)"
```

### Unexpected Structure

If the structure isn't what you expected:

```python
# Shape specifies nested structure
contracts = client.list_contracts(
    shape="key,recipient(display_name,uei)",
    limit=1
)

# Access nested fields
contract = contracts.results[0]
print(contract['recipient']['display_name'])  # Nested access
print(contract['recipient']['uei'])

# Use .get() for safety
display_name = contract.get('recipient', {}).get('display_name', 'Unknown')
```

## Examples by Resource Type

### Contracts

```python
# Minimal for lists
"key,piid,recipient(display_name),total_contract_value"

# For analysis (use 'obligated', not 'total_obligated')
"key,fiscal_year,award_date,total_contract_value,obligated,naics(code)"

# For geographic analysis (use city_name; congressional_district not available)
"key,piid,place_of_performance(city_name,state_code)"

# Full detail (use awarding_office for agency breakdown)
"key,piid,description,recipient(*),awarding_office(*),total_contract_value,award_date,naics(*),psc(*)"
```

### Entities

```python
# Minimal for lookups
"uei,legal_business_name,cage_code,business_types"

# For vendor research (entity physical_address uses state_or_province_code, not state_code)
"uei,legal_business_name,dba_name,business_types,physical_address(city,state_or_province_code),primary_naics"

# Full profile
"uei,legal_business_name,dba_name,cage_code,business_types,physical_address(*),email_address,entity_url"
```

### Forecasts

```python
# Minimal
"id,title,anticipated_award_date,fiscal_year"

# With classification
"id,title,anticipated_award_date,fiscal_year,naics_code,status"
```

### Opportunities

```python
# Minimal
"opportunity_id,title,solicitation_number,response_deadline"

# With details
"opportunity_id,title,solicitation_number,description,response_deadline,active,naics_code,psc_code"
```

## Next Steps

- **Try the examples** - Copy and paste these examples to get started
- **Experiment** - Start with minimal shapes and add fields as needed
- **Profile your queries** - Use network tools to see the size difference
- **Define patterns** - Create reusable shapes for your common queries

For more help, see:
- [API Reference](API_REFERENCE.md) - Method parameters, [ShapeConfig table](API_REFERENCE.md#shapeconfig-predefined-shapes), and field context
- [Developer Guide](DEVELOPERS.md) - Dynamic models, predefined shapes in depth, and SDK conformance (for maintainers)
- [Quick Start Guide](quick_start.ipynb) - Interactive examples