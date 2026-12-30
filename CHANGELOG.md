# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [3.2.1] - 2026-12-30

### Fixed

- **An id or code is sent as one URL path segment**: every method that puts an id, code, or key in the path now percent-encodes it, so a value containing `?`, `#`, or `%` reaches the API as given. A value that is empty, contains `/`, or is `.` or `..` raises `TangoValidationError`; no id the API accepts contains a slash. Pass values unencoded; one you encode yourself is now encoded twice.

## [3.2.0] - 2026-12-29

### Added

- **DIBBS RFQ expands parsed from the solicitation document**: `details`, `approved_sources`, `reference_drawings`, `procurement_history` (the NSN's prior awards), and `text` now validate in a `shape` on `list_dibbs_rfqs()` and `get_dibbs_rfq()` and parse to typed values (dates, `Decimal` prices and quantities, flags, lists). Needs the Small plan or above and Tango API 5.25.0 (`text`: 5.26.0); below Small the API strips them and names them in `meta.upgrade_hints.fields`.
- **`text.extracted_text`, the RFQ's full solicitation text, on `get_dibbs_rfq()`**: the list endpoint refuses it with a 400 `unknown_field` (`TangoValidationError`), and `text(*)` there returns only the counts and status.
- **`approved_source_cage_code`, `approved_part_number`, `reference_cage_code`, and `prior_awardee_cage_code` on `list_dibbs_rfqs()`**: each takes a list or `|`-joined values, and below the Small plan the API answers 403 `tier_required`. Needs Tango API 5.25.0.

## [3.1.0] - 2026-12-23

### Added

- **`active`, `listed`, `delisted_on`, and `current_option_period_end_date` on the `GsaElibraryContract` model**: whether a contract is active, whether GSA still lists it on eLibrary, when GSA stopped listing it, and when its current option period ends. `ShapeConfig.GSA_ELIBRARY_CONTRACTS_MINIMAL` now requests all four. Needs Tango API 5.27.0.
- **`active` and `delisted` on `list_gsa_elibrary_contracts()`**: filter by status. Keyword-only and unset by default.
- **Typed shape fields from the API's 5.29.0 filter/shape contract**: DIBBS RFQs gain `approved_sources`, `details`, `procurement_history`, `reference_drawings`, and `text`; opportunities and notices gain `deadline_suspect`, `deadline_suspect_reason`, `naics_source`, and `response_timezone`.
- **GSA eLibrary status fields in shapes**: GSA eLibrary contracts and an IDV's `gsa_elibrary` gain `active`, `listed`, `delisted_on`, and `current_option_period_end_date`.
- **eBuy CUI and contract vehicle fields in shapes**: eBuy requests gain `contains_cui`, their attachments `cui_marking` and `cui_status`, and a contract's `vehicle` gains `name` and `program_acronym`.

### Changed

- **`list_gsa_elibrary_contracts()` returns only active contracts unless `active` or `delisted` is passed**: the API now hides contracts GSA has delisted or whose current option period has ended. `get_gsa_elibrary_contract()` still returns a contract whatever its status.
- **The eBuy default shapes request the CUI fields**: `list_ebuy_requests()` and `get_ebuy_request()` now ask for `contains_cui`, and `get_ebuy_request()` for each attachment's `cui_status` and `cui_marking`, as the API's own default does, so a default call no longer reads them as `None`.
- **The IT Dashboard default shapes request `organization(*)`**: `list_itdashboard_investments()` and `get_itdashboard_investment()` now ask for the investment's organization, as the API's own default does, so a default call no longer reads it as `None`.

### Internal / Infra

- **The vendored filter/shape contract is now API 5.29.0**: the filters it adds to DIBBS RFQs, eBuy requests, notices, and opportunities are baselined in `contracts/conformance_baseline.json` until the SDK exposes them.
- **The overlay generator types fields from the contract's published response types**: `field_types` and `many` come before the observed types and the name, except where the SDK's flag, code, money, and object conventions apply; the overlay is unchanged until the vendored contract publishes types.
- **The contract staleness check and `scripts/refresh_contract.py` read the contract source from configuration**: CI reads it from the `TANGO_CONTRACT_REPO` secret and skips with a notice until that secret is set, and the script reads `TANGO_CONTRACT_CHECKOUT` (a local checkout) or `TANGO_CONTRACT_REPO` (an `owner/name` slug for `gh`) and fails with a clear message when neither is set.

## [3.0.0] - 2026-12-16

### Added

- **`verify_webhook_signature` verifies the new `X-Tango-Webhook-Signature` header**: `t=<unix>,v1=<hex>[,v1=<hex>]`, an HMAC-SHA256 over `"<t>." + raw body`, so a captured delivery stops verifying after the tolerance (default 300 seconds, configurable). It accepts a list of secrets for rotation, compares in constant time, and raises a `WebhookSignatureError` subclass with a stable `reason` per failure. `parse_webhook_signature_header`, `generate_webhook_signature_header`, and `generate_timestamped_signature` ship alongside it. Needs the Tango API that sends the header (API 5.22.0).
- **`TangoClient.rotate_webhook_endpoint_secret(endpoint_id, overlap_hours=...)` and `tango webhooks endpoints rotate-secret`**: issue a new signing secret, returned once, while the old one keeps signing for the overlap.
- **`WebhookEndpoint.previous_secret_expires_at`**: when a rotated-out secret stops signing.
- **`WebhookReceiver` and `tango webhooks listen` take `tolerance` and `allow_legacy_signature`, and `secret` accepts a list**: `Delivery` gains `webhook_signature_header` and `signature_error`.

### Changed

- **`simulate.sign`, `simulate.deliver`, and `tango webhooks simulate` send both signature headers**: `SignedRequest` and `SimulationResult` gain `webhook_signature`, and `sign` takes `timestamp=` and a list of secrets.
- **`WebhookEndpoint.secret` is set only by create and rotation**: Tango stops returning it from endpoint list, get, and update.

### Breaking

- **`WebhookReceiver` and `tango webhooks listen` verify `X-Tango-Webhook-Signature` by default**: a delivery carrying only `X-Tango-Signature` now gets a 401 unless `allow_legacy_signature=True` (`--allow-legacy-signature`), which applies only when the new header is absent, never when it is present but fails. A tolerance of zero or less raises `ValueError` at construction. Real Tango deliveries carry both headers.

### Deprecated

- **`verify_signature` and the body-only `X-Tango-Signature` header**: it carries no timestamp, so a captured delivery verifies forever. `verify_signature` still works but emits a `DeprecationWarning`; migrate to `verify_webhook_signature` (see `docs/WEBHOOKS.md`). Tango stops sending the header in API v6.1.0 (January 2027).

## [2.0.0] - 2026-12-10

### Added

- **`detail`, `code`, and `issues` on every `TangoAPIError`.** `detail` is the API's message, read from `error` when the body has no `detail`; the API currently sets `code` only on plan gates (`tier_required`) and `issues` only on shape errors (see `docs/ERRORS.md`).
- **`TangoAuthError` and `TangoNotFoundError` carry the parsed body on `response_data`.** Their messages are unchanged.
- **`EbuyOpportunity`, the eBuy listing's row type in `list_opportunities()`.** A dataclass of the listing's fields, `posted_at` and `closes_at` parsed to `datetime` (anything else there raises `ModelInstantiationError`), and an `extra` dict for other keys, exported from `tango`.
- **`default_shape_mode=` on `TangoClient`.** `"minimal"`, the default, sends each route's `ShapeConfig` preset when a call passes no `shape`, and `"api_default"` sends none; a passed `shape` always wins, and `flat`, `flat_lists`, and `joiner` go out either way (see `docs/SHAPES.md#default-shapes`).
- **`timeout=` on `TangoClient`.** Seconds to wait on each request, or an `httpx.Timeout` for per-phase limits. Keyword-only and defaults to 30, the value the client always used.
- **`TangoTimeoutError`**, a `TangoAPIError` subclass raised when a request gets no response within the client's `timeout`. Timeouts raised a bare `TangoAPIError`; code catching that still catches this. Exported from `tango`.
- **`TangoClient` reads `TANGO_BASE_URL`** when `base_url` isn't passed, before falling back to `https://tango.makegov.com`. Only the webhooks CLI read it before.
- **List values for multi-value filters.** A named filter the API reads several values from is typed `str | Sequence[str]`; the method joins a list or tuple with `|`, with commas for budget `*_in`, `group_by`, and `ordering`, or as repeated `type` keys on organizations (see `docs/CLIENT.md#list-parameters`).
- **Lists on the remaining OR filters.** `recipient` on the assistance, subaward, and subgrant lists, `search` on `list_organizations()`, `uei`, `sin`, and `search` on `list_gsa_elibrary_contracts()`, `jurisdiction` and `solicitation_type` on `list_sled_opportunities()`, and `contract_number` on `list_ebuy_requests()` take a list joined with `|`.
- **`list_subgrants()` encodes like the subgrant sub-routes.** `key` and `prime_assistance_group` take a list joined with `|`, and `ordering` one joined with commas; it sent all three as given. `list_opportunities(domain=...)` takes a list joined with commas.
- **`PipeJoined`, `CommaJoined`, and `RepeatedKey`** say how a passthrough filter's several values go out; a plain list there raises `TangoValidationError`. Exported from `tango`.
- **`joiner` on the 49 shaped methods that lacked it**, so `shape`, `flat`, `flat_lists`, and `joiner` always come as a set. Keyword-only, and sent only when it isn't the default `.`, so existing calls send the same request.
- **`shape`, `flat`, `flat_lists`, and `joiner` on the agency, office, and department methods, `list_entity_lcats()`, and `list_idv_lcats()`.** Keyword-only and unset by default. `list_agencies()` and `get_agency()` return the API's dicts given any `shape`, `""` included, and `Agency` objects otherwise.
- **`key` on `list_contracts()`, `list_idvs()`, `list_otas()`, and `list_otidvs()`, `id` on `list_forecasts()`, and `opportunity_id` on `list_opportunities()`.** Each filters by the identifier the detail route takes, OR several with `|`. Keyword-only and unset by default.
- **Subaward filters on `get_contract_subawards()` and `list_entity_subawards()`**: `award_key`, `awarding_agency`, `fiscal_year`, `fiscal_year_gte`, `fiscal_year_lte`, `funding_agency`, `prime_uei`, `recipient`, and `sub_uei`, as on `list_subawards()`. Keyword-only and unset by default.
- **Seven multi-value filters on `list_budget_accounts()`**: `agency_code_in`, `bea_category_in`, `bureau_name_in`, `federal_account_symbol_in`, `fiscal_year_in`, `subfunction_code_in`, and `bureau_name_icontains`. Each `*_in` takes a list or a comma-joined string, as `account_category_in` now does.
- **Named filters on `list_idv_awards()`, `list_idv_child_idvs()`, and `list_otidv_awards()`**, one keyword-only argument per filter each route reads except `solicitation_identifier`, which the API is renaming. A child's own key is `award_key` or `idv_key`, sent as `key`, since `key` names the parent; the passthrough still works.
- **`verbose=` on `list_sled_opportunities()`.** Keyword-only and off by default, it sends `verbose=true`, which widens the API's own default shape with `description` and `contact(*)`; it matters only when no shape goes out, with `shape=""` or in `api_default` mode.
- **An `iterate_*` method for each of the 77 paginated lists**, such as `iterate_contracts()`. Each takes its list method's arguments, yields rows lazily, and follows each page's `next` to the last page (see `docs/PAGINATION.md#iterators`).
- **Subgrants**, the subawards under financial-assistance primes: `list_subgrants()`, `get_subgrant()`, `list_assistance_{grant,loan,direct_payment,other}_subgrants()`, `list_entity_subgrants()`, and an iterator per list (see `docs/API_REFERENCE.md#subgrants`).
- **`Subgrant` shape schema and `ShapeConfig.SUBGRANTS_MINIMAL`**, the subgrant twin of `SUBAWARDS_MINIMAL` and the subgrant methods' default shape. `Subgrant` is exported from `tango`.
- **Typed records for the routes the API doesn't shape**: `AwardTransaction`, `BudgetAccountQuarter`, `BudgetAccountRecipient`, `EntityBudgetFlow` and its `BudgetFlow*` parts, `MetricsResponse`, `MetricsRow`, `VersionInfo`, and `SledCoverage` with its parts, exported from `tango`.
- **`disabled_reason` and `disabled_at` on `WebhookEndpoint`**, why and when Tango switched the endpoint off, and **`delivery_id` on a sample delivery**. The API sent both, and the SDK dropped them.
- **`exact=` on `list_idv_awards()` and `list_idv_child_idvs()`.** Sends `exact=true` for an exact `count` instead of the estimate a filtered list past 10,000 matches reports, as `list_idvs()` does. Keyword-only and off by default.
- **`Naics`, `PSC`, `BusinessType`, `Department`, `Office`, `MasSin`, `AssistanceListing`, `Lcat`, and `SledRevisionChanges`**, the typed records the reference, labor-category, and SLED revision routes now return, exported from `tango`.
- **`page=` on `get_contract_transactions()` and `list_idv_transactions()`.** The transactions endpoints page by number, and these methods had no way to ask for anything past page 1. Keyword-only and optional, so existing calls send the same request.
- **`domain` on `list_opportunities()`.** Picks which listing to search; the API defaults to `"sam"` and returns 400 for a value it doesn't accept. Keyword-only and unset by default, so existing calls send the same request.
- **`PaginatedResponse.upstream_warnings`.** `list_opportunities()` fills it from the response's `upstream_warnings`, which lists the parts of a combined listing (`domain="sam,ebuy"`) the API couldn't include in that page, such as `"ebuy: unavailable"`. `None` when the API sends none; every other list method leaves it `None`.
- **Financial-assistance award methods** for `/api/assistance/{grants,loans,direct_payments,other}/` (Tango API 5.12.1): `list_assistance_*` with every API filter and cursor pagination, and `get_assistance_*` by key (see `docs/API_REFERENCE.md#financial-assistance-awards`).
- **Assistance award sub-routes**: `list_assistance_*_transactions()` and `list_assistance_*_listings()` page through an award's transactions and its money by assistance listing.
- **`AssistanceAward` shape schema and `ShapeConfig.ASSISTANCE_AWARDS_MINIMAL`**, the API's own default shape, so every assistance field and expansion validates client-side.
- **Award announcements** (Tango API 5.14.0). Two methods over the new `/api/news/award_announcements/` resource: `list_award_announcements()` and `get_award_announcement()` (by `uuid`), plus `AwardAnnouncement` and `AwardAnnouncementAwardee` schemas and the `AWARD_ANNOUNCEMENTS_MINIMAL` and `AWARD_ANNOUNCEMENTS_COMPREHENSIVE` shapes, including the `awardees` and `organization` expands. Each row names its `source`: `official_release` rows are the Department of War's daily contracts release as published, and `makegov_generated` rows are written by MakeGov from FPDS data with a language model and are not government text. Filter by text, source, agency, dates, amount, contract number, awardee and flags, and order by `published_date`, `amount` or `rank`. Withdrawn announcements are hidden from lists unless `include_withdrawn=True`.
- **`alerts.award_announcement.match` is an alertable event type** (Tango API 5.14.0). `create_webhook_alert(query_type="award_announcement", ...)` works.

### Changed

- **`limit` is sent as given.** List methods clamped it to 100 (500 on transactions) before sending; the API clamps to each endpoint's own maximum instead, which is higher on some routes and tiers. A `limit` above the maximum still returns the maximum.
- **GET requests retry transient failures (`retries=`, default 3).** Timeouts, connection errors, 408s, 5xx, and 429s with a wait of 10 s or less retry with backoff; writes never retry, and `retries=0` turns it off (see `docs/CLIENT.md#retry-semantics`).
- **Every shaped method sends `joiner` only when it isn't the default `.`.** The methods that already took `joiner` sent `joiner=.` with every `flat=True` request; the API's separator defaults to `.`, so responses are unchanged.
- **The vendored filter and shape contract is Tango API 5.20.3's.** Besides the version, it gates a protest docket's `decision_text` to Enterprise, like the case's own. `docs/API_REFERENCE.md` now says that `decision_text`, on the case or inside a docket, is absent rather than null below Enterprise, and that a SLED solicitation's `revisions(changes)` is absent below Small.
- **Requests send `User-Agent: tango-python/<version>` by default**, the version the package carries, so the API can tell this SDK's traffic apart; they sent httpx's own. `user_agent=` still replaces it.

### Breaking

- **Removed `search_opportunity_attachments()`.** The API retired attachment search and answers 404 for every query.
- **Removed `cursor` and `ordering` from `get_contract_transactions()`, and `cursor` from `list_idv_transactions()`.** The transactions endpoints page by number and read neither, so these only ever returned page 1; pass `page=`.
- **Removed `shape`, `flat`, and `flat_lists` from `list_sled_opportunity_revisions()`, whose endpoint is not shaped.** Rows carry every field it returns, `changes` included when your plan has it, and the filters after `limit` are keyword-only, so an old positional call raises `TypeError`.
- **Removed `ShapeConfig.SLED_REVISIONS_MINIMAL`**, which no method sends.
- **Removed `Contract`'s `id`, `award_id`, `recipient_name`, `award_amount`, `awarding_agency`, and `funding_agency`.** The API never returns them; read `recipient.display_name`, `obligated` or `total_contract_value`, and `awarding_office` or `funding_office`.
- **Removed `PaginatedResponse.page_metadata`**, which was always `None`: the API has never sent it. Read `meta` instead.
- **The assistance transactions and listings sub-routes return typed rows.** Each is an `AssistanceTransaction` or `AssistanceAwardListing`, a dict that keeps every key the API sends, with typed attribute access; amounts are `Decimal` instead of `float`, and dates `date` or `datetime`.
- **`shape=""` returns the API's default fields as plain dicts on every shaped method.** Most methods parsed each row against the empty shape and raised `ShapeParseError` on any non-empty response, and `get_agency()` and `list_business_types()` returned their dataclasses.
- **`list_opportunities()` returns a row the API didn't shape as it was sent.** A row with `domain: "ebuy"` is an `EbuyOpportunity` and one with another `domain` the plain dict the API sent, where both were parsed against `shape` and lost most fields; a default SAM.gov row is shape-parsed as before.
- **A `name(*)` expand decodes its fields to their types.** Its values came back as raw JSON (floats, date strings) and an expand the schema lacked was dropped; every key is now kept and parsed where the schema knows it, and `name(*)` on a non-object field raises `ShapeValidationError`.
- **Shaped fields decode to the types the API sends, checked against prod responses.** SBIR `solicitation_number` (which parsed to `None`) and code fields such as `cgac` and `fh_key` stay strings, budget-account amounts parse to `Decimal`, and protest dates to `date`.
- **A generated schema no longer retypes a curated model.** Schemas the overlay built for nested expands could share a model's name, such as `Vehicle` or `Organization`, and replace its field types, so a vehicle's `last_date_to_order` came back as a string.
- **Subaward `subaward_details.action_date` and `fsrs_details.last_modified_date` parse to `datetime`, as the API sends them.** `entity_start_date` parses to `date` from either ISO form the API sends (`2001-05-01` or `19980701`).
- **A contract's `vehicle(*)` expand has its own schema.** Its choice fields are bare codes and its `description` a list, unlike `/api/vehicles/`; protest dockets keep `base_case_number`.
- **A 400 or 429 whose body is not JSON raises `TangoValidationError` or `TangoRateLimitError`.** It escaped the client as a raw `JSONDecodeError`, so a proxy's HTML error page bypassed `except TangoAPIError`.
- **A JSON body of the wrong kind raises `TangoAPIError`.** A method that reads an object, or `list_api_keys()`, which reads an array, failed later with a bare `TypeError` or `KeyError`.
- **A `joiner` that can occur inside a field name raises `TangoValidationError`.** `joiner="_"` split `award_date` into `{"award": {"date": ...}}` when unflattening; letters, digits, and single underscores are refused, and `__` still works (see `docs/SHAPES.md`).
- **A custom `joiner` without `flat=True` raises `TangoValidationError`.** Nothing is flattened then, so the SDK sent nothing and the `joiner` did nothing.
- **A passthrough filter can't carry a paging or shaping param.** `page`, `cursor`, `limit`, `shape`, `flat`, `flat_lists`, or `joiner` in extra keyword arguments or a `filters` dict raises `TangoValidationError`; `list_contracts()` and `list_idv_awards()` dropped them silently.
- **`list_contracts()` takes its page size from `filters` only when `limit` isn't passed.** It read `SearchFilters.limit` only when `limit` was 25 and dropped it otherwise; two different values now raise, and `SearchFilters.limit` defaults to `None`.
- **A passthrough number goes out in plain decimal.** A float in extra keyword arguments or a `filters` dict went out in exponent form when very large or small (`1e-07`); it now sends `0.0000001`, a NaN or infinity raises `TangoValidationError`, and a bool still sends `true` or `false`.
- **Each concept decodes to one type wherever it appears, whichever JSON form the API sends.** Every field whose value changed since 1.21.0 is listed in `docs/SHAPES.md#changed-in-200`.
- **Codes are `str`.** NAICS codes, department codes and `department_id`, IT Dashboard `agency_code` and `bureau_code`, and PSC category codes came back as JSON integers (PSC level 2 as `Decimal`); a code the API sends as an integer is now its decimal string.
- **Amounts and ratios are `Decimal`.** Budget-account contract rollups, vehicle `metrics(*)`, grant funding ceilings, and IDV fee ranges came back as JSON numbers, and notice `award_amount` and `price_evaluation_percent_difference` as strings.
- **`Y`/`N` flags are `bool`**: `government_furnished_property`, `local_area_set_aside`, `purchase_card_as_payment_method`, `simplified_procedures_for_certain_commercial_items`, OTA and OT IDV `consortia`, and DIBBS RFQ `set_aside`. `exclusion_status_flag`, which SAM also sends as `D`, stays a string.
- **`notice_history[].index` is an `int`, and exclusion `delisted_at`, MAS SIN `expiration_date`, and entity `workforce.last_verified` are `date`s.** Each came back as the string the API sent.
- **Every `datetime` is timezone-aware.** One the API sends without a UTC offset, such as subaward `action_date` or attachment `posted_date`, is read as UTC; 1.x returned it naive.
- **A value in none of its type's forms raises `ModelInstantiationError` naming the field.** 1.x decoded an unreadable date or amount to `None`, and returned a value a parser rejected as sent.
- **Objects inside a record decode to typed records.** An entity's `past_performance` and `federal_obligations`, budget-account `appendix` and `source_anomalies`, organization budget rollups, and a vehicle's `agency_details`, whose offices arrive as JSON text, were dicts of raw JSON.
- **Contract and IDV transactions are `AwardTransaction`s.** `get_contract_transactions()` and `list_idv_transactions()` returned dicts, and `action_type` is its `{code, description}` where the API sends one.
- **The other routes the API doesn't shape return typed records**: budget-account quarters and recipients, entity budget flows, the three metrics methods (`MetricsResponse`), `get_version()`, `get_sled_coverage()`, and SLED revisions, where 1.x returned dicts of raw JSON.
- **Webhook and API key timestamps are `datetime`s**: a `WebhookEndpoint`'s `created_at` and `updated_at`, a `WebhookAlert`'s `created_at` and `last_checked_at`, and a sample delivery's `timestamp` were strings, and `list_api_keys()` returns `ApiKey`s whose `created` is a `datetime`.
- **Removed `WebhookTestDeliveryResult.response_body`.** The API withholds the receiver's response body, so it was always `None`.
- **A bare `transactions` leaf's snapshot fields are typed.** The stored transactions, which an IDV's `awards(key,transactions)` now sends too, decode their dates to `date`, `last_modified_date` to `datetime`, amounts to `Decimal`, and two `Y`/`N` flags to `bool`.
- **The reference-data and labor-category methods return typed records when no shape goes out.** The `list_*` and `get_*` methods for NAICS, PSC, business types, departments, offices, MAS SINs, and assistance listings, plus `list_entity_lcats()` and `list_idv_lcats()`, return `Naics`, `PSC`, `BusinessType`, `Department`, `Office`, `MasSin`, `AssistanceListing`, and `Lcat` records, dicts that keep every key the API sent with typed attribute access, where they returned the raw dicts: codes are strings, dates `date`s, and prices `Decimal`s. A `shape`, `""` included, still returns the dicts. `BusinessType` is a record rather than a dataclass and drops `description` and `business_type_code`, which the API never sent.
- **An agency's `department` is a `Department` record with the seven fields the API sends**: `abbreviation`, `cgac`, `description`, `congressional_justification`, and `website` join `code` and `name`. `Department` is no longer a dataclass, so it can't be built from keyword arguments.
- **`list_otidv_awards()` rows decode against the `OTA` schema, as the route serves OTAs.** They decoded as contracts, so a shape naming an OTA field such as `consortia` or `type_of_ot_agreement` raised `ShapeValidationError`; a contract-only field now does.
- **Objects the API serves inside a row decode to typed records**: an award's `competition` and `legislative_mandates` codes, a vehicle's `contract_type`, `type_of_idc`, `vehicle_type`, and `who_can_use`, Federal Register `agencies`, a forecast's `primary_contact`, an assistance recipient's `highest_owner` and `business_types`, and an exclusion's `primary_address`, `secondary_address`, and `references` were plain dicts (see `docs/SHAPES.md#changed-in-200`).
- **A SLED revision's `changes` is a `SledRevisionChanges` holding only the fields that moved, each typed.** `due_date` and `posted_date` hold `datetime`s, `category_codes` lists of codes, `description` its text or a `{truncated, length}` record past 500 characters, and `files` the `added`, `removed`, and `replaced` paths; `list_sled_opportunity_revisions()` returned it as the raw dict, and the `revisions(changes)` expand typed only the fields prod had been seen to send.

### Fixed

- **`flat`, `flat_lists`, and `joiner` go out when no `shape` does.** A call with `shape=""`, or with none on a route with no SDK preset like `list_naics()`, dropped them though the API flattens its default fields too; that flat response is unflattened wherever a shaped one is.
- **`page=` on `get_budget_account_quarters()` and `get_budget_account_recipients()`.** Both endpoints page by number, and these methods could only reach page 1. Keyword-only and optional, so existing calls send the same request.
- **`create_webhook_alert()` documents the frequencies the API accepts: `realtime`, `daily`, and `custom`.** It listed `weekly`, which the API rejects.
- **Subaward shapes take `amount_suspect`, `retired_at`, and the other fields the API added.** A shape naming one raised `ShapeValidationError`.
- **`list_api_keys()` is annotated `list[dict[str, Any]]`.** The endpoint returns a bare array of `{name, key, created, is_active}`, not a dict; the value returned is unchanged.
- **`list_organizations(type=...)` takes a list and sends it as repeated `type` keys.** The API reads several types that way and silently ignores `"A|B"`, so several types could not be requested before.
- **`ShapeConfig.BUDGET_ACCOUNTS_MINIMAL` matches the API default it mirrors.** It adds `attribution_status`, `attribution_confidence`, and `contract_obligated_estimated`, so `list_budget_accounts()` and `get_budget_account()` return the data-quality signal by default.
- **The budget-account quarter and recipient pages carry `federal_account_symbol` and `fiscal_year`, and the entity budget-flow page `uei` and `fiscal_year`.** The API sends them beside `results`, and the SDK dropped them; the pages are now a `BudgetAccountPage` and an `EntityBudgetFlowPage`.
- **Schema fields prod sends as null are optional**, so the generated types admit `None`: award `parent_award`, `place_of_performance` and its `country_code`, `country_name`, and `state_name`, `subawards_summary`, `funding_office`, `transactions`, `competition.number_of_offers_received`, and the `employment_eligibility_verification` and `service_contract_inventory` mandates; entity `registration_status`; notice `attachment_count`, `last_updated`, `posted_date`, `psc_code`, `response_deadline`, and `sam_url`; opportunity `description`, `response_deadline`, and `office`; and forecast `contract_vehicle`, `estimated_period`, `place_of_performance`, and `set_aside`.
- **`list_contracts(filters=SearchFilters(sort=..., order=...))` now sends only `ordering`.** It also sent `sort` and `order` raw alongside the `ordering` it built from them. The API treats `sort` as a deprecated alias of `ordering` and has no `order` parameter, which it will answer with a 400 once list endpoints reject parameters they do not read. `sort` and `order` on `SearchFilters`, a filters dict, and the `list_contracts()` keywords keep working, and an explicit `ordering=` still wins.
- **`TangoRateLimitError.limit_type` returns `premium_daily` for a per-feature cap instead of `daily`.** A detail that names no rate is now classified only by the words "daily" or "burst", never by "minutes" or "day" in its wait time.

### Internal / Infra

- **The overlay's type map derives from the pinned prod observations.** `contracts/observed_types.json` is the four SDKs' shared record, pinned byte for byte, and `scripts/derive_shape_types.py` gives each path its concept's type, replacing `scripts/probe_shape_types.py`.
- **CI fails when the type map or the overlay is stale** (`derive_shape_types.py --check`, `generate_shape_overlay.py --check`), and a test decodes each resource's rows in every JSON form the record names.
- **The filter conformance check checks each typed filter's list encoding.** `contracts/or_filters.json`, pinned from the API's filter code, says which params the API reads as `|`-joined, comma-joined, or repeated values, and a typed argument that encodes otherwise, or takes a list for a single-value param, fails the check.
- **The filter conformance check covers the IDV, contract, and entity sub-routes.** It skips path arguments such as `uei`, reads a helper keyword (`key=subgrant_key`) as the param it sends, and baselines `contracts_subawards`' `include_retired` and `key` as for `subawards`.
- **A test fails when a schema field prod sends as null isn't optional**, read from the pinned `contracts/observed_types.json`. The type map no longer treats an exclusion's addresses and `references` as upstream maps, and the shape-coverage gate checks the labor-category and OT IDV award routes.
- **Changelog entries are fragments now**: a PR adds `changelog.d/<branch>.md` instead of editing `CHANGELOG.md`, and the new `Changelog check` workflow requires one when source changes.
- **A labeled merge releases itself**: `version.yml` folds fragments on every merge to `main` and, when a merged PR carries a `version:*` label, bumps every version source (`scripts/bump_version.py`), then tags, creates the GitHub Release, and publishes to PyPI through `makegov/actions`.
- **`docs-dispatch.yml` notifies the docs site through an AWS relay**: it assumes the role in `SDK_DOCS_DISPATCH_ROLE_ARN` over GitHub OIDC and invokes the `sdk-docs-dispatch` Lambda, so the repo holds no GitHub App key.

## [1.21.0] - 2026-10-29

### Added

- **`fsc` on `list_dibbs_rfqs()`, `list_dibbs_rfps()` and `list_dibbs_awards()` (Tango API 5.13.0).** Filters DIBBS records by Federal Supply Class, the first four digits of the NSN (`fsc="6515"`); OR several with `|` (`"6515|6530"`). Each value must be exactly four digits, or the API returns 400. Optional and keyword-style, appended after the existing parameters, so existing calls send the same request.

## [1.20.0] - 2026-10-24

### Added

- **`exact=True` on `list_opportunities()`, `list_notices()`, `list_contracts()` and `list_idvs()`.** Past 10,000 matches these endpoints report an estimated `count` that is only a lower bound; `exact=True` sends `?exact=true` for a real count (opportunities and notices require Tango API 5.11.1). Keyword-only and off by default, so existing calls send the same request.

## [1.19.0] - 2026-10-21

### Added

- **`group_by`, `fiscal_year` and `rolling` on `get_entity_metrics()`, `get_naics_metrics()` and `get_psc_metrics()`.** The metrics endpoints have always accepted these query parameters, but the SDK built only the path, so callers could not split obligations by funding `"agency"` or `"department"` or bucket them by federal fiscal year. Each is optional; existing calls send the same request as before.

## [1.18.2] - 2026-10-19

### Fixed

- **`TangoRateLimitError.limit_type` no longer reports a daily lockout as `burst`.** It matched "minute" anywhere in the API's detail, and a daily 429 reads `Rate limit exceeded for daily. Please try again in 16 hours, 58 minutes.`, so callers were told to retry a burst limit they could not clear until midnight UTC. It now reads the rate's name from `exceeded for <name>` and checks for daily first.

## [1.18.1] - 2026-10-19

### Fixed

- **API errors now carry the server's reason.** A 403 or other non-2xx response the SDK had no dedicated exception for raised `TangoAPIError("API request failed with status 403")` and threw the response body away, so a caller refused for a G2X-only shape field or a plan-gated filter couldn't tell why. The message now ends with the API's own explanation (`API request failed with status 403: G2X shape fields are not allowed for your account.`), and the parsed body is on `response_data`. Non-JSON bodies, such as a proxy's 502 page, keep the old message.

## [1.18.0] - 2026-10-19

### Added

- **`obligations_by_fiscal_year(fiscal_year, obligated)` shape expand on contracts, IDVs, OTAs and OTIDVs** (Tango API 5.11.0). Returns the award's obligations per federal fiscal year, each rounded to cents, with `fiscal_year` parsed as `int` and `obligated` as `Decimal`. It is always `None` on IDVs and OTIDVs, whose transactions report a running lifetime total.
- **`attachments(extraction_status)` shape field on opportunities and notices** (Tango API 5.11.0). Reports `pending`, `extracting`, `completed`, `failed` or `unsupported` for each attachment, so you can tell why `extracted_text` is missing.

### Changed

- Re-vendored `contracts/filter_shape_contract.json` (Tango API 5.11.0) and regenerated the shape overlay.
- Documented that `recipient_uei` on `list_contracts()` (and `uei` on the IDV, OTA and OTIDV lists) accepts several UEIs joined by `|` (Tango API 5.11.0); the SDK already passed the value through unchanged.

## [1.17.0] - 2026-10-16

### Added

- **`commercial_item_acquisition_procedures` filter on `list_contracts()` and `list_idvs()`** (Tango API 5.10.0). Filters by the FPDS commercial item acquisition procedures code: `A` (commercial products/services), `B` (products or services pursuant to FAR 12.102(f)), `C` (services pursuant to FAR 12.102(g)), `D` (commercial procedures not used) or `E` (DoD Section 803 Commercial Solutions Opening). Codes are case-insensitive and pipe-separated for OR, e.g. `"A|E"`; an unknown or multi-character code matches nothing. The API does not offer it on OTAs or OTIDVs, so `list_otas()` and `list_otidvs()` do not take it. The field itself was already returned in responses.

### Changed

- Re-vendored `contracts/filter_shape_contract.json` (Tango API 5.10.0).

## [1.16.0] - 2026-10-10

### Added

- **Extracted text on eBuy request attachments** (Tango API 5.9.1). `attachments(extracted_text)` on eBuy requests returns the text extracted from an attachment's document. It is returned only when named: the default `get_ebuy_request()` shape and `attachments(*)` leave it out. An attachment with no text (an external link, an empty scan, or a document not yet extracted) is sent by the API without the key rather than with a null; the SDK's shaped result reads that as `None`.

### Changed

- Re-vendored `contracts/filter_shape_contract.json` (Tango API 5.9.1).

## [1.15.0] - 2026-10-06

### Added

- **`matched_by` on agency-filter diagnostics** (Tango API 5.9.0). Each entry of `PaginatedResponse.meta["resolved_filters"][<filter name>]` that resolved now says how its token matched: `key` (an organization UUID), `code` (a 3-digit CGAC or 4-digit FPDS code), `name` (the organization's name, including a department's everyday name, a spelling variant or a rename), `alias` (an abbreviation or the organization's own alias) or `fuzzy` (a looser text match, worth checking against the resolved name). An entry that did not resolve has no `matched_by`. `meta` is passed through as the API sends it, so no code change was needed to receive the field; this release documents it and pins it with a test. `agency_warnings`, `unresolved_agency_tokens` and `resolved_agencies` are unchanged.
- **File and link counts on opportunities and notices** (Tango API 5.9.0). An attachment's `type` is `file` (a document attached to the notice; only files have extracted text) or `link` (a URL the notice lists), and the new fields count each: `meta.files_count` and `meta.links_count` on opportunities, `file_count` and `link_count` on notices. The existing `meta.attachments_count` and `attachment_count` still count every attachment, links included, and an attachment of any other type counts only there, so files plus links need not equal the total. The new fields are `None` until a record has been counted, so treat `None` as unknown, not zero. All four are accepted in custom shapes, as is `opportunity(meta(files_count,links_count))` on vehicles; no default SDK shape names them.

### Changed

- Re-vendored `contracts/filter_shape_contract.json` (Tango API 5.9.0) and regenerated `tango/shapes/generated_overlay.py`.

## [1.14.0] - 2026-10-02

### Added

- **`PaginatedResponse.count_type`**: `"exact"` or `"approximate"`, read from the API's `X-Results-CountType` header on every list method (`None` when the API doesn't send it). Past 1,000 matches the contract, IDV, opportunity and notice lists may return a query-planner estimate as `count`, which can be well off; this is how a caller tells the two apart. It is taken from each response itself, so concurrent calls on one client can't see each other's value the way `last_response_headers` can.

## [1.13.0] - 2026-10-02

### Added

- **`holder_count` and `order_winner_count` on vehicles** (Tango API 5.8.0). `holder_count` is the number of distinct companies holding one of the vehicle's IDVs, and `order_winner_count` is the number of distinct companies that have won a task order under it. Both are in the default `VEHICLES_MINIMAL` and `VEHICLES_COMPREHENSIVE` shapes and accepted in custom shapes.
- **`data_through_period` on budget accounts** (Tango API 5.8.0). The File A period (1-12) an account-year's figures run through; below 12 the year is partial, and `None` means there is no File A data. It is in the default `BUDGET_ACCOUNTS_MINIMAL` shape and accepted in custom shapes.
- **`list_budget_accounts(data_through_period=..., data_through_period_gte=..., data_through_period_lte=..., data_through_period_isnull=...)`** filters by that period, exactly, by range, or by whether it is set.

### Changed

- Re-vendored `contracts/filter_shape_contract.json` (Tango API 5.8.0) and regenerated `tango/shapes/generated_overlay.py`.

### Deprecated

- **`awardee_count` on vehicles.** It is the same value as `order_winner_count`; use that instead. The API removes it at its next major version, and the SDK's default vehicle shapes will drop it then.

## [1.12.0] - 2026-10-02

### Added

- **`account_category` and `source_anomalies` on budget accounts** (Tango API 5.7.0). Both are in the default `BUDGET_ACCOUNTS_MINIMAL` shape and accepted in custom shapes. `account_category` is `budgetary` or `credit_financing` today. `source_anomalies` lists the problems found in the source data behind an account, and is `[]` when there are none. Each element is typed as the new `BudgetAccountSourceAnomaly` `TypedDict` (with `BudgetAccountAnomalySource` and `BudgetAccountAnomalySourceRow` for its nested `source`), and every key is optional. Treat `account_category` and an anomaly's `code` as open strings, since new values may appear.
- **`list_budget_accounts(account_category=..., account_category_in=...)`** filters by account category, exactly or against a comma-separated list.

### Changed

- **`list_budget_accounts()` documents the API's default ordering**: the latest fiscal year first, then largest `enacted_ba` first, with accounts that have no `enacted_ba` last.
- Re-vendored `contracts/filter_shape_contract.json` (Tango API 5.7.0) and regenerated `tango/shapes/generated_overlay.py`.

### Fixed

- **`list_idvs()`, `list_idv_awards()`, `list_idv_child_idvs()` and `list_idv_transactions()` now return the API's pagination `cursor`.** They dropped it, so `response.cursor` was always `None` and a caller following the cursor stopped after the first page.

## [1.11.0] - 2026-09-29

### Added

- **Award fields on opportunities and notices** (Tango API 5.5.0) — new `awarded` / `awardee_uei` filters on `list_opportunities()`, plus award leaves and an `awards(...)` expand in the opportunity and notice shapes (see `docs/API_REFERENCE.md`).

## [1.10.0] - 2026-09-29

### Added

- **`list_sbir_topics(cycle_name=...)`** filters topics by their DSIP solicitation cycle (e.g. `DOD_SBIR_2026_P1_CBZ`), and `SbirTopic` gains a `cycle_name` field (Tango API 5.3.1). The vendored API contract is refreshed to 5.3.1.

## [1.9.0] - 2026-09-28

### Added
- **GSA eBuy requests** (Tango API 5.1.0). Four methods over the `/api/ebuy/` resource: `list_ebuy_requests()`, `get_ebuy_request()`, `get_ebuy_attachment_url()` and `get_ebuy_access()`, plus `EbuyRequest` / `EbuyAttachment` schemas, an `EbuyAccess` result type, and the `EBUY_REQUESTS_MINIMAL` / `EBUY_REQUESTS_COMPREHENSIVE` defaults. These are the RFQs, RFPs and RFIs posted to GSA eBuy. All fourteen of the API's filters are explicit named parameters, including `search` (which also matches attachment text), `reference_number`, `sin`, `agency` and `contract_number`.

  Access is scoped to your account: you see only requests posted under the GSA schedule contracts linked to it, and the endpoints require the Pro tier or above. With no linked contract, `list_ebuy_requests()` returns an empty page rather than an error, so `get_ebuy_access()` reports whether access is enabled, why not (`tier_required` or `no_contract_grant`), and which contracts are linked. `status` is frozen at the last state a request was seen in, because a request that closes stops appearing rather than getting a final row; read `last_seen` for staleness. `get_ebuy_attachment_url()` returns the short-lived signed URL the API redirects to without downloading the document, and raises the new `TangoAttachmentLinkError` (a `TangoValidationError`) with the link on `.url` when the entry is an external link rather than a stored document. The `agency` filter requires Tango API 5.3.0.
- **`alerts.ebuy_request.match` is an alertable event type.** `create_webhook_alert(query_type="ebuy_request", ...)` works.

## [1.8.0] - 2026-09-28

### Added
- **Federal Register documents** (Tango API 5.3.0). Two methods over the new `/api/federal_register/` resource: `list_federal_register_documents()` and `get_federal_register_document()`, plus a `FederalRegisterDocument` schema and the `FEDERAL_REGISTER_MINIMAL` / `FEDERAL_REGISTER_COMPREHENSIVE` defaults. These are the rules, proposed rules, notices and presidential documents published in the Federal Register since 1994. All seventeen of the API's filters are explicit named parameters, including `comments_open`, `cfr_title` / `cfr_part`, `rin`, and both `agency` (a Tango organization, including its sub-agencies) and `fr_agency` (the Federal Register's own agency slug).

  `get_federal_register_document()` takes the document's `uuid`, not its `document_number`, because a document number is not unique on its own: the Federal Register reused some before 2016. Look a document up by number with `list_federal_register_documents(document_number=...)`. `full_text` is available on the detail method only when named in `shape`, and neither default shape includes it, since it can run to several MB. `ordering="rank"` requires a non-empty `search`, matching the API.
- **`alerts.federal_register.match` is an alertable event type.** `create_webhook_alert(query_type="federal_register", ...)` works.
- **`agency` filter on `list_budget_accounts()`, `list_exclusions()` and `list_itdashboard_investments()`** (Tango API 5.3.0). It takes a Tango agency name, abbreviation, code or organization key (e.g. `EPA`) and matches the whole organization subtree, so a department includes its sub-agencies; OR several with `|`. On exclusions it scopes by the excluding agency. On IT Dashboard it is available at every plan.
- **The `organization` expand is accepted on budget accounts, exclusions, SBIR topics and SBIR solicitations**, along with the `organization_id` field on budget accounts and exclusions. `organization(...)` carries `agency_code`, `agency_name`, `department_code`, `department_name`, `office_code`, `office_name` and `organization_id`. The SDK rejected these shapes client-side before. The default shapes are unchanged.

### Fixed
- **`list_itdashboard_investments()` documents the API's current filter tiers.** `agency_name` is available at every plan, not Business+ only.

## [1.7.0] - 2026-09-23

### Added
- **Contract Disputes Act appeals** (Tango API 4.26.0). Two methods over the new `/api/contract_appeals/` resource: `list_contract_appeals()` and `get_contract_appeal()`, plus a `ContractAppeal` schema and the `CONTRACT_APPEALS_MINIMAL` / `CONTRACT_APPEALS_COMPREHENSIVE` defaults. These are decisions of the Civilian Board of Contract Appeals (CBCA) and the Armed Services Board of Contract Appeals (ASBCA) — appeals of a contracting officer's final decision under an existing contract, which is a different dispute from a bid protest and shares no identifiers with `list_protests()`. All ten of the API's filters are explicit named parameters.

  Three behaviors are documented on the methods and the model, because each is otherwise a support question. **`decision_text` needs an Enterprise plan, and below that tier the key is absent rather than null** — read it with `.get()`. **Searching that text is free at every plan**: `search=` matches inside the decision body and returns no fragment of it, so buying the body does not change what you can find. And **`docket` accepts a docket as it is cited** — a leading `CBCA` / `ASBCA` and `No.` / `Nos.` are ignored, while commas stay part of a docket (`7092-C(6682, 6765, 6767)`) rather than separating two.

  Neither default shape names `decision_text`: the body runs to roughly 100K characters, so putting it in a default would make every fetch ask for something most callers cannot read. `ordering="rank"` requires a non-empty `search`, matching the API.
- **`alerts.contract_appeal.match` is an alertable event type.** `create_webhook_alert(query_type="contract_appeal", ...)` works. That method's `query_type` docstring now names the full current set and points at `list_webhook_event_types()` as the authority, since a list written into a docstring can only go stale.

### Fixed
- **`attachments(doc_role, doc_role_alt)` on opportunities and notices no longer raises `ShapeValidationError`.** The Tango API serves both fields on a Pro plan or above, but the SDK rejected them client-side after the request had already been made. `doc_role` says what an attachment is for (`requirement`, `instructions`, `pricing`, `terms`, `reference` or `unknown`) and `doc_role_alt` is a runner-up role that is usually null. Both must be named in the shape, since `attachments(*)` does not include them, and an attachment that has not been classified omits both keys, so read them with `.get()`.
- **The shape overlay generator no longer lets one resource's view of a model hide fields from another's.** An opportunity is reachable both from `list_opportunities()` and as the `opportunity` expand on vehicles, and the vehicles embed exposes fewer attachment fields. Whichever tree was generated last replaced the other, so the opportunity schema lost fields its own endpoint serves. The generator now adds the missing fields instead of replacing the schema, and keeps every existing field's type as it was.
- **SLED solicitations accept `delisted_at` and `meta(jurisdiction_declared)`.** Both were rejected client-side even though the API returns them. `delisted_at` is when a portal dropped a solicitation from its listing before its deadline, which is what `status_reason="delisted"` means. `meta.jurisdiction_declared` says whether the source stated the jurisdiction level itself or Tango classified it from the issuer's name. `delisted_at` is now in both `SLED_OPPORTUNITIES_MINIMAL` and `SLED_OPPORTUNITIES_COMPREHENSIVE`, matching the API's own list default.

### Changed
- **SLED response values now carry the types the API returns.** The SDK's SLED schema had guessed several types from field names. `posted_date`, `response_deadline`, `response_deadline_original` and `bid_opening_date` on `SledOpportunity` now parse to timezone-aware `datetime` values (before, `posted_date` and `bid_opening_date` were truncated to a `date` and the two deadlines stayed strings), as does `estimated_advertisement_date` on `SledForecast`. `estimated_value(min, max)` on forecasts now parses to `Decimal`. `category_codes` is typed as a list of `{scheme, code}` objects, `attachments` and `revisions` as lists, `meta(last_change_source_declared)` and `revisions(source_declared)` as booleans, and `attachments(size_bytes, pages)` and `revisions(sequence)` as integers. If you compared any of the date fields as strings, compare them as `datetime` values instead.
- Re-vendored `contracts/filter_shape_contract.json` (Tango API 5.1.0) and regenerated `tango/shapes/generated_overlay.py`. The one resource the SDK does not wrap yet, `ebuy/requests`, is recorded in `contracts/shape_coverage_baseline.json` as a known gap.
- The `ContractAppeal` shape schema is hand-curated in `tango/shapes/explicit_schemas.py` rather than left to the generated overlay. The generator falls back to name heuristics for a resource the live-API type probe has not sampled yet, and those heuristics get four of this resource's fields wrong: `docket_numbers` is a list, `listed` and `decision_date_repaired` are booleans, and `listing_year` is an integer.

### Documentation
- `list_protests()` and `docs/API_REFERENCE.md` now describe all three protest venues: GAO, the U.S. Court of Federal Claims (COFC) and the SBA Office of Hearings and Appeals (SBA OHA). `naics_code` is documented as the NAICS code at issue in an SBA OHA size or NAICS appeal, which GAO and COFC protests never carry, rather than the solicitation's code. `case_number` examples now cover each venue's format, and `naics_code` is listed among the filter parameters.
- `docs/API_REFERENCE.md` documents the document-role fields on opportunity and notice attachments, and `delisted_at` and `meta.jurisdiction_declared` on SLED solicitations.
- New **Contract Appeals** section in `docs/API_REFERENCE.md`, leading with what separates an appeal from a protest, plus the two new `ShapeConfig` constants in the shapes table.
- Added `alerts.contract_appeal.match` to the event-type listing in `docs/WEBHOOKS.md`.

## [1.6.0] - 2026-09-10

### Added
- **`attachments(extracted_text)` — SLED document bodies on the Small plan and above** (Tango API 4.25.1). Re-vendored the contract and regenerated the shape overlay, so `shape="...,attachments(name,extracted_text)"` now validates instead of being rejected client-side. Three properties are documented on the model and in `docs/API_REFERENCE.md`, because each is otherwise a support question: the leaf must be **named** (neither `SLED_OPPORTUNITIES_MINIMAL` nor `SLED_OPPORTUNITIES_COMPREHENSIVE` includes it, and `attachments(*)` does not carry it, because the API only resolves the body for a caller who asked); the **key is absent rather than null** when the text is not being served, so read it with `.get()`; and a **contested document never returns text at any plan**. Searching document text stays ungated on every plan and returns no fragment of it — buying the body does not change search.
- **State, local and education (SLED) procurement** (Tango API 4.25.0). Six methods over the new `/api/sled/` namespace: `list_sled_opportunities()`, `get_sled_opportunity()`, `list_sled_opportunity_revisions()`, `get_sled_coverage()`, `list_sled_forecasts()`, `get_sled_forecast()`, plus `SledOpportunity` / `SledOpportunityRevision` / `SledForecast` schemas and five `ShapeConfig` defaults. Every one of the API's 27 solicitation filters and 13 forecast filters is an explicit named parameter.

  Four behaviors are documented on the methods themselves because each misleads a caller who assumes federal semantics. **Passing neither `status` nor `active` returns open solicitations only** — that default is the API's, and the SDK deliberately does not synthesize a `status` param, since doing so would make `active=False` unreachable (pinned by a test). **`status` is Tango-derived and refreshed every fifteen minutes**; the portal's own word is served as `source_status`, is frozen at last capture, and is not a liveness filter. **Category scheme tagging is mid-migration**, so `naics=` matches only the small tagged share and `category_code=` is the escape hatch. And **`meta.attachment_count` can be lower than `len(attachments)`**, because an auto-generated portal cover sheet is listed and flagged `is_generated_summary` but excluded from the count.

  `SLED_REVISIONS_MINIMAL` omits `changes` on purpose: the per-field before/after needs a Small plan, so naming it by default would 403 a Free caller. `changed_fields` is in the default and available at every plan.
- **`previous_uii` on `list_itdashboard_investments()`.** The Tango API has accepted this filter for a while — it resolves a retired UII forward to whatever superseded it — and the SDK never picked it up, so it was a silent no-op for anyone who passed it through. Ungated, unlike its analytical neighbours on that endpoint. Found by the SDK's own filter-conformance check, not by SLED work.

### Changed
- Re-vendored `contracts/filter_shape_contract.json` (schema_version 2, 48 resources) and regenerated `tango/shapes/generated_overlay.py` from it — 535 fields across 33 containers, 84 nested schemas. Besides the SLED expands this closes three entity gaps the older contract could not see: `relationships(confidence, verification_method)` and the whole `workforce(*)` expand were reachable on the API and rejected client-side by the SDK's schema.
- Baselined 14 reverse-shape-coverage gaps in `contracts/shape_coverage_baseline.json`. All 14 are nested sub-resource routes the newer contract publishes for the first time (`entities_contracts`, `idvs_awards`, `vehicles_orders`, and similar); none is SLED, and none is a regression — they are pre-existing SDK gaps that only became visible with the re-vendored contract. The gate reports 0 new drift.

### Documentation
- New **State & Local (SLED)** section in `docs/API_REFERENCE.md` covering all six methods, both defaults that surprise people, and the five new `ShapeConfig` constants.
- Corrected `docs/WEBHOOKS.md`. It stated flatly that "nothing fires when a record merely lapses"; that is now false for exactly one query type. `alerts.sled_opportunity.match` **does** fire on a closing, because SLED liveness is a stored column a fifteen-minute sweep writes rather than a query-time derivation. Also documented that there is no `sled_forecast` query type and that SLED revisions and attachments are not separately alertable.

## [1.5.1] - 2026-08-10

### Documentation
- Documented (and pinned with tests) the OR syntax `list_entities(socioeconomic=...)` has always supported: pipe-separated values match entities holding any of the listed designations, e.g. `socioeconomic="OY|A2"`; values are SAM business-type codes (e.g. `OY` Black American Owned, `A6` SBA-certified 8(a), `A2` Woman Owned), not set-aside codes.

### Changed
- The sdist no longer packages `.github/workflows`, so CI-only commits stop changing the sdist hash. ([#58](https://github.com/makegov/tango-python/pull/58))

## [1.5.0] - 2026-08-04

### Added
- **`relationships(type, source)` on entities.** Tango API 4.20.0 added two keys to each entry in the entity `relationships` expand: `type`, the stable relationship-type code (`prime_sub`, `parent_subsidiary`, `ultimate_parent`, `predecessor`), and `source`, where the tie came from (`sam`, `subawards`). Both are shape-selectable, so `shape="uei,relationships(type,source,uei)"` now resolves against the SDK's schema. Re-vendored the contract and regenerated the shape overlay; the coverage gate reports 0 gaps.
- `PaginatedResponse.meta` now carries the response-level `meta` block the API returns, with three accessors over it: `unresolved_agency_tokens` (agency tokens that matched nothing, per filter), `resolved_agencies` (the organization each token *did* match), and `agency_warnings` (the API's human-readable notes). Agency values resolve fuzzily, so a token can match an organization the caller did not intend and quietly scope the query to that subtree — and a token that resolves to nothing was previously dropped with no signal at all. Both cases were indistinguishable from "no such records exist". The API now reports both; until now the SDK read the envelope key-by-key and dropped `meta` on the floor, so SDK users were the one group that could not see it. `resolved_agencies` is the accessor that matters for the wrong-organization case: nothing is dropped there, so an unresolved-token check cannot detect it. All accessors return empty rather than raising when `meta` is absent (most responses) or malformed.
- A fully-unresolvable agency filter now raises `TangoValidationError` naming the offending value instead of returning an empty page. This needed no SDK change — the existing 400 handler already reads the API's `error` key — but it is new behavior for callers of `list_subawards()`, `list_opportunities()`, `list_notices()`, and `list_vehicles()`, which previously returned an empty result set. Contracts, IDVs, OTAs, and OTIDVs already behaved this way.

### Changed
- **The `relation` value vocabulary changed upstream — match on `type` instead.** In Tango API 4.20.0 the `relation` label stopped collapsing to `affiliate` for subcontracting and corporate-succession ties and now names the partner's role: `subcontractor` / `prime`, `predecessor` / `successor`, and `descendant` (rather than `child`) on the far side of an ultimate-parent tie. `affiliate` survives only as a fallback for a type the API doesn't recognize. This affects the large majority of relationship entries.

  No SDK code change is required — `relation` was and remains a `str`. But if you have application code branching on the string `affiliate`, switch it to `type`, which is stable and won't churn again. See the [entities data dictionary](https://docs.makegov.com/data-dictionary/entities/#relationships) for the full vocabulary table.

### Notes
- `PaginatedResponse.page_metadata` is documented as always `None`: the API has never emitted a `page_metadata` key, so the field has only ever read a value that does not exist. It is retained so existing attribute access keeps working. Use `meta`.

## [1.4.0] - 2026-07-20

### Added
- `list_protests()` now accepts `naics_code`, filtering protests by the solicitation's NAICS code. The API has always supported it (verified live: 15,027 protests unfiltered, 12 for `541519`, 2 for `336411`), but `protests` was absent from the conformance checker's resource-to-method map, so the gap was never reported.
- `list_psc()` now accepts `has_awards`, restricting results to codes with contract award history (2,526 PSC codes unfiltered, 2,243 with awards). `False` is sent explicitly rather than dropped, since the API distinguishes the two. This param has always worked but was invisible to the contract until the API started publishing params a view reads directly from the query string. The same API release also fixed a truthiness bug where `has_awards=false` filtered identically to `true`, and is deployed — verified live at 2,526 for `False` and 2,243 for `True`.

  One caveat that is not an SDK issue: `/api/psc/` responses are cached for 30 days per query-param key, so any `?has_awards=` key requested *before* that deploy still serves the old awards-only result until its entry expires or is invalidated.

### Fixed
- **The reverse shape-coverage gate was blind to seven resources, and the SDK's schemas had silently drifted behind four of them.** The gate skipped any resource whose contract shape tree was falsy (`if not shape: continue`). Tango published `"shape": null` for `entities`, `opportunities`, `notices`, `protests`, `itdashboard`, `events`, and `news` — five of them because its contract generator crashed on tier-aware viewsets — so the gate reported full coverage while checking nothing for them. Re-vendoring the fixed contract surfaced **69 real gaps** (36 fields, 20 expands, 13 flattened expands) across entities, notices, protests, and itdashboard, all now closed by a regenerated overlay.

  The user-visible consequence was worse than missing schema entries. Because `ShapeParser` validates client-side, the SDK *rejected* 13 fields the API accepts, before ever issuing a request — `list_entities(shape="display_name")` raised `ShapeValidationError` against an endpoint that returns 200 for it. Affected: `Entity`'s `display_name`, `entity_type`, `entity_structure`, `organization_structure`, `profit_structure`, `purpose_of_registration`, `country_of_incorporation`, `past_performance`, `registered`, `sba_business_types`, and `Protest`'s `decisions`, `resolved_agency`, `resolved_protester`. All 13 now validate. Note that `registered` and `sba_business_types` regressed *in 1.3.0* — they validated under 1.1.1 — so the overlay generation had narrowed `Entity` while nothing was watching.

  The gate no longer skips silently: a resource declaring `shape_supported: true` with no shape tree is now a hard finding (`contract_missing_shape`) reported as an upstream contract defect rather than an SDK one. Contracts predating `schema_version: 2` omit the key, where a null tree stays genuinely ambiguous and skipping remains correct.
- **Seven resources with working SDK methods were never conformance-checked at all.** `RESOURCE_TO_METHOD` omitted `protests`, `psc`, `mas_sins`, `departments`, `business_types`, and `assistance_listings` entirely, and mapped `offices` to `None` as "not yet implemented" even though `list_offices` exists. Their filter coverage had never been validated. Wiring them up found one real gap (`protests.naics_code`, above); the other six were already complete. `events` and `news` stay mapped to `None` — genuinely absent from the SDK, now with a note explaining that `list_webhook_event_types` is unrelated.
- **`refresh_contract.py` + `probe_shape_types.py` re-run against the corrected contract.** `contracts/observed_shape_types.json` gained live-sampled types for the five newly-visible resources (entities alone contributes 136 observed paths), so the regenerated overlay resolves their types from real API responses rather than name heuristics.

### Changed
- `CONTRACT_OMITTED_PARAMS` now warns when an entry is no longer needed, mirroring how baseline entries are burned down, and the list is now **empty** — which is the goal state. It briefly held `mas_sins: search`, added because the API applies it (330 results unfiltered, 0 for a nonsense term, 32 for `office`) while the contract recorded `filter_params: []`, so the checker would otherwise have flagged a working parameter as a silent no-op and invited its removal. Both that entry and `budget/accounts: search` were retired by the new warning once the API's contract generator learned to publish them. The carve-out mechanism stays for the next such case.

## [1.3.0] - 2026-07-19

### Added
- **DIBBS, exclusions, and SBIR/STTR endpoint support.** Six endpoint families
  Tango shipped in v4.16–v4.18 had no SDK support at all — no models, no methods.
  Added `list_dibbs_rfqs`/`get_dibbs_rfq`, `list_dibbs_rfps`/`get_dibbs_rfp`,
  `list_dibbs_awards`/`get_dibbs_award`, `list_exclusions`/`get_exclusion`,
  `list_sbir_topics`/`get_sbir_topic`, and
  `list_sbir_solicitations`/`get_sbir_solicitation`, with all 85 filter params,
  shape schemas, and `ShapeConfig` defaults. New models: `DibbsRfq`, `DibbsRfp`,
  `DibbsAward`, `Exclusion`, `SbirTopic`, `SbirSolicitation`.

  Two API behaviors are worth knowing. `is_open` (DIBBS) and
  `is_currently_excluded` (exclusions) are derived at query time, so filter with
  the `open` / `active` kwargs rather than shaping on those fields. And DIBBS
  `total_contract_price` is the *order* total repeated on every line item —
  never sum it across rows; deduplicate on award + delivery-order number first.
- **Reverse shape-coverage: the SDK now captures every field and expand the API
  returns.** The conformance check only validated one direction — that the SDK's
  shape constants reference *allowed* fields. Nothing checked the reverse, so the
  hand-maintained `tango/shapes/explicit_schemas.py` had silently fallen ~200+
  fields behind the API: 209 leaf fields, 41 whole nested expand branches, and 3
  resources (naics, psc, mas_sins) the typed shape API could not request at all.
  A new generated overlay (`tango/shapes/generated_overlay.py`, produced by
  `scripts/generate_shape_overlay.py` and merged over the base by `SchemaRegistry`)
  closes all of them, with types resolved from live-API sampling rather than
  guessed. Notable now-shapeable data: contract/IDV acquisition attributes
  (`fair_opportunity_limited_sources`, `subcontracting_plan`, …), `contracts.officers`
  and `period_of_performance`, the full `organizations` hierarchy
  (`obligation_rank`, `l1..l8_fh_key`, `budget_appropriation`, `children`/`parent`),
  `otas`/`otidvs` `transactions`, and the deep `vehicles.awardees[.orders]` tree.
  Code-object expands (`set_aside`, `award_type`, `idv_type`, …), previously
  modeled inconsistently as `str`/bare `dict`, now uniformly resolve to
  `{code, description}`.
- **Reverse shape-coverage gate.** `scripts/check_shape_coverage.py` walks Tango's
  shape trees (from the vendored contract) against the SDK schemas and fails when
  the SDK misses anything the API exposes and it isn't in
  `contracts/shape_coverage_baseline.json`. Offline against the vendored contract —
  no token, runs on forks — and wired into the `lint.yml` conformance job.
  Regenerate the overlay with `scripts/generate_shape_overlay.py` (from the vendored
  contract + `contracts/observed_shape_types.json`, no API key); refresh the type
  observations with `scripts/probe_shape_types.py` (maintainer-run, needs a key).
- **Contract-first conformance system.** The canonical API filter/shape
  contract is now vendored at `contracts/filter_shape_contract.json` (refresh
  with the new `scripts/refresh_contract.py`), so the conformance check runs
  out of the box — locally, in CI, and on forks — with no API source checkout or
  access token. `scripts/check_filter_shape_conformance.py` gained three new
  checks on top of filter coverage: **staleness** (an SDK filter argument the
  API no longer accepts is an error — it would silently no-op), **types**
  (each argument's annotation is validated against the contract's
  `schema_version: 2` per-filter type metadata), and a **known-gaps baseline**
  (`contracts/conformance_baseline.json`) that downgrades accepted missing
  params from errors to warnings so backlog is tracked instead of silent. A
  new `--suggest` flag prints ready-to-paste typed parameter scaffolds for
  any missing filters. The first run against the current API surface found 7
  real coverage gaps, now baselined: `key` on contracts/IDVs/OTAs/OTIDVs,
  `cage` on entities, `id` on forecasts, and `opportunity_id` on
  opportunities.
- `TangoValidationError` now exposes the API's structured validation details
  directly: `.issues` (the list of `{"path": ..., "reason": ...}` entries the
  server returns for shape errors) and `.available_fields` (the endpoint's
  valid field set, when included). Both were previously reachable only by
  digging through `.response_data`. ([#45](https://github.com/makegov/tango-python/issues/45))

### Changed
- The CI conformance job (`lint.yml`) now runs unconditionally against the
  vendored contract instead of silently skipping when
  `TANGO_API_REPO_ACCESS_TOKEN` is absent; the token is only used for a
  best-effort staleness notice comparing the vendored contract to the API source's HEAD.
  `scripts/pr_review.py` likewise defaults its conformance step to the
  vendored contract (override with `TANGO_CONTRACT_MANIFEST`).
- 400 error messages now name the rejected field(s) and reason when the API
  returns structured `issues` — e.g.
  `Invalid request parameters: Invalid shape: tradeoff_process (unknown_field)`
  instead of just `Invalid request parameters: Invalid shape`. ([#45](https://github.com/makegov/tango-python/issues/45))

### Fixed
- **`docs/WEBHOOKS.md` listed only five of the eight webhook alert types.** It
  was missing `alerts.exclusion.match`, `alerts.dibbs_rfq.match`, and
  `alerts.dibbs_rfp.match`. No SDK change was needed — event types are served by
  the API and never hardcoded, so the new types already worked — but the
  hand-written list had gone stale. Also documents two things that surprise
  people: DIBBS *awards* are not alertable, and nothing fires when a record
  merely lapses (an exclusion hitting its termination date, or an RFQ/RFP
  passing its close date, emits no event). A production smoke test now asserts
  every live event type appears in the doc, so the list cannot silently fall
  behind again.
- **Refreshed the vendored API contract, which had gone stale by seven
  resources.** It tracked 25 resources against Tango's current 32, so the
  conformance and coverage checks were validating against out-of-date truth and
  could not see DIBBS, exclusions, SBIR, or `budget/accounts` at all. Refreshing
  it also surfaced 72 additional fields on existing resources, now covered.
  Nested routes are keyed with a slash (`budget/accounts`), which silently broke
  the old `budget_accounts` mapping — both keys are now accepted.
- **`check_filter_shape_conformance.py` no longer reports false stale params.**
  It resolved SDK arguments to API params only through an explicit
  `api_param_mapping` dict, so methods that express the translation as tuple
  tables — `("account_title__icontains", account_title)` and
  `range_filters = (("apportioned", apportioned, apportioned_gte, ...))` — looked
  like they exposed dozens of params the API rejects. They do not:
  `list_budget_accounts` correctly sends `apportioned__gte`, `fiscal_year__lte`,
  and `account_title__icontains`. The checker now understands both tuple forms
  (in `Assign`, `AnnAssign`, and inline `for` iterables), with an explicit
  `api_param_mapping` still taking precedence. This let `budget/accounts` be
  conformance-checked for the first time; its genuinely missing lookup variants
  (`agency_code__in`, `bureau_name__icontains`, …) are now baselined.

## [1.2.0] - 2026-06-05

### Added
- `list_budget_accounts()` now exposes the full range-filter surface that the
  REST endpoint has always supported. Every numeric metric on
  `/api/budget/accounts/` — the 26 fields in the backend's
  `RANGE_NUMERIC_FIELDS` list (`enacted_ba`, `apportioned`, `obligated_total`,
  `unobligated_balance`, `contract_obligated`,
  `contract_share_of_obligated_capped`, `ba_growth_next_year_pct`,
  `actual_vs_requested_contract`, all the ratio fields and their `_capped`
  variants, etc.) — is now accepted in three forms: exact match (`field=`),
  greater-or-equal (`field_gte=`), and less-or-equal (`field_lte=`).
  Previously only the identity / taxonomy filters were exposed, which forced
  callers to discover accounts by exact symbol lookup; the new surface makes
  pipeline-style queries (e.g. "all FY24 accounts where contract share ≥ 60%,
  unobligated balance ≥ $200M, and next-year growth ≥ 15%, sorted by largest
  headroom first") a single SDK call. The new params map to the API's
  `field__gte` / `field__lte` form; `ordering=` already accepted any of these
  fields and continues to.

## [1.1.3] - 2026-06-04

### Added
- Reference-data list/get methods now accept `shape` (and the associated
  `flat` / `flat_lists`) parameters, matching the underlying API which has
  always supported the shape system via `ShapeOnDemandMixin`. Affected:
  `list_naics` / `get_naics`, `list_psc` / `get_psc`,
  `list_assistance_listings` / `get_assistance_listing`,
  `list_business_types` / `get_business_type`,
  `list_mas_sins` / `get_mas_sin`. When `shape` is omitted, behavior is
  unchanged — the API applies its own per-resource default.
  `list_business_types` returns raw dicts (instead of `BusinessType`
  instances) when a `shape` is supplied so the caller gets exactly the
  shape requested.

## [1.1.2] - 2026-06-04

### Changed
- `get_entity_budget_flows()` now exposes the backend's standard page/limit
  pagination and `fiscal_year` filter, and returns
  `PaginatedResponse[dict[str, Any]]` instead of a raw dict. The backend has
  always paginated this endpoint via `StandardResultsSetPagination`; the
  previous signature gave callers no way to reach pages beyond the first or
  to narrow by fiscal year. Callers that were indexing `result["results"]`
  on the old return value should switch to `result.results` (and can now use
  `result.next` / `page=` to walk further pages).
- Completed the strict-`mypy` burn-down across `tango/shapes/` (parser,
  generator, factory, schema). All changes are type-annotation/typing
  corrections with no runtime behavior change, except:
  - `FieldSchema.nested_model` is now typed `type | str | None` (it always
    accepted string model names from the explicit schemas; the annotation was
    wrong). `ModelFactory.validate_data` and `ShapeParser._validate_field_spec`
    likewise accept `type | str` for the model argument.
  - Removed two dead `elif field_spec.is_wildcard:` branches (in
    `TypeGenerator.generate_type` and `ModelFactory.create_instance`) and the
    now-orphaned `_parse_nested_wildcard` helper. These were unreachable —
    wildcard field specs are fully handled by the top-of-loop branch that
    `continue`s before reaching them — so removal is behavior-preserving.

### Docs
- `docs/API_REFERENCE.md` now documents the Budget surface that shipped in
  v1.1.0: a new `## Budget` section covering `list_budget_accounts`,
  `get_budget_account`, `get_budget_account_quarters`, and
  `get_budget_account_recipients`; a `get_entity_budget_flows()` entry under
  Entity Sub-resources; a `BUDGET_ACCOUNTS_MINIMAL` row in the ShapeConfig
  table; and a Budget entry in the table of contents.

### CI
- Bumped GitHub Actions off the deprecated Node 20 runtime (forced off
  2026-06-02): `actions/checkout` v4→v6, `astral-sh/setup-uv` v4→v8.1.0
  (pinned exact — no floating `v8` major tag is published yet), and
  `codecov/codecov-action` v3→v5 (with the renamed `files:` input).
- `mypy` is now a **hard gate** in `lint.yml` (no longer advisory). The
  `tango/` package type-checks cleanly under strict mypy.

## [1.1.1] - 2026-05-29

### Removed
- The `notebooks` optional extra (`jupyter`, `ipykernel`). It only powered local
  editing of `docs/quick_start.ipynb`, which still renders on GitHub/PyPI without
  it, and its transitive tree (jupyter-server, jupyterlab, nbconvert, tornado,
  etc.) accounted for the bulk of the repo's open Dependabot alerts. Contributors
  who want to re-run the notebook can `pip install jupyter` directly. The shipped
  SDK is unaffected — its only runtime dependency remains `httpx`.

### Changed
- Refreshed the dev/test dependency lock to clear the remaining Dependabot
  alerts (patched `idna`, `pygments`, `pytest`, `python-dotenv`; dropped
  `urllib3`/`requests` transitives). Dev-tool majors moved forward
  (`mypy` 1.18→2.1, `pytest` 8→9, `ruff` 0.14→0.15, `vcrpy` 7→8); all lint,
  type, and test gates stay green. No change to the shipped SDK's runtime deps.

## [1.1.0] - 2026-05-29

### Fixed
- `_parse_webhook_alert`: aligned the parser output with the `WebhookAlert`
  type contract. Sparse server payloads now hydrate `query_type` and `filters`
  as `""` / `{}` (matching their declared non-null types) rather than `None`,
  and `status` is typed as the `Literal["active", "paused"]` the model promises.
  Clears the four type-check errors this introduced; no change for full payloads.
- `Contract` model: removed dead fields (`id`, `award_id`, `recipient_name`,
  `award_amount`, `awarding_agency`, `funding_agency`) and added the real API
  fields (`key`, `piid`, `obligated`, `total_contract_value`,
  `base_and_exercised_options_value`, `awarding_office`, `funding_office`,
  `naics_code`, `psc_code`, `set_aside`, `solicitation_identifier`,
  `parent_award`, `legislative_mandates`, `subawards_summary`,
  `place_of_performance`). The deprecated fields remain declared with `None`
  defaults for one minor cycle (they never returned data) and will be removed
  in `2.0.0`. New `OrganizationOfficePayload` dataclass for the office fields.
  (`Contract` is a documentation-only dataclass — not instantiated or exported
  — so there is no runtime impact.)
- `list_contracts`: no longer sends `page=1` to the cursor-only `/api/contracts/`
  endpoint. When no cursor is supplied, neither `page` nor `cursor` is sent and
  the API returns the first page by default.
- Shape validation: registered the `ContractOrIDVCompetition` nested schema
  (alias of `Competition`) so nested selections like
  `competition(extent_competed,number_of_offers_received)` on contract / IDV
  shapes validate instead of raising `ShapeValidationError`.

### Added
- Budget accounts surface (Tango API v4.6.8): `list_budget_accounts`,
  `get_budget_account`, `get_budget_account_quarters`,
  `get_budget_account_recipients`. New `BudgetAccount` dataclass exported from
  the top-level package, plus `ShapeConfig.BUDGET_ACCOUNTS_MINIMAL`.
- Singleton detail GETs: `get_contract`, `get_contract_subawards`,
  `get_contract_transactions`, `get_forecast`, `get_grant`, `get_notice`,
  `get_opportunity`, `get_subaward`.
- `get_entity_budget_flows(uei)` for `/api/entities/{uei}/budget-flows/`.
- `list_otidv_awards(key)` for `/api/otidvs/{key}/awards/` (parity with Node).
- `grant_id` filter kwarg on `list_grants` (supports multi-value OR via `|`).

### CI
- Re-enabled `lint.yml` as a PR + push-to-main gate. `ruff format` and
  `ruff check` are hard gates; `mypy` runs advisory (continue-on-error) pending
  burn-down of ~28 pre-existing type errors. The filter/shape conformance check
  is a separate job that skips cleanly until a `TANGO_API_REPO_ACCESS_TOKEN`
  secret for the private manifest repo is configured, at which point it becomes
  a hard gate.

## [1.0.0] - 2026-05-13

> First stable release. `tango-python` is now at full API parity with the
> Tango HTTP surface, the legacy subject-based webhook subscription
> mechanism has been removed in favor of filter alerts, the shape parser
> agrees byte-for-byte with the server's expand-alias handling, and the
> SDK's docs are auto-published to `docs.makegov.com/sdks/python/` via the
> composer pipeline. From `1.x` on,
> we'll only do breaking changes on a major bump.
>
> Originally tracked as: API parity (PR #25), subject-based webhook
> removal (PR #27), shape-validator alias support (PR #28), and the
> docs-only content port.

### Added
- `ordering` parameter on `list_forecasts`, `list_grants`, `list_subawards`, `list_gsa_elibrary_contracts`, and `list_opportunities`. Prefix with `-` for descending. Closes a parity gap with the API surface (these endpoints all accept `?ordering=` server-side).
- `create_webhook_endpoint` accepts `name=` (keyword-only) and now **requires** it. The Tango API enforces unique `(user, name)` on endpoints; omitting `name` returns a 400 server-side, so the SDK raises `TangoValidationError` client-side instead of round-tripping. (0.7.0 — never publicly released — emitted a `DeprecationWarning` instead.)
- `update_webhook_endpoint` accepts `name=` for renaming an endpoint.
- Webhook alerts (filter subscriptions): `list_webhook_alerts`, `get_webhook_alert`, `create_webhook_alert`, `update_webhook_alert`, `delete_webhook_alert` — the canonical write surface over `/api/webhooks/alerts/`. New `WebhookAlert` dataclass exported from the top-level package.
- `resolve(name, target_type, ...)` — POST `/api/resolve/` to rank entity / organization candidates from a free-text name. Returns `ResolveResult` with `ResolveCandidate` entries (both exported).
- `validate(identifier_type, value)` — POST `/api/validate/` to validate the format of a PIID, solicitation number, or UEI. Returns `ValidateResult` (exported).
- Reference data: `list_departments`, `get_department`, `list_psc`, `get_psc`, `get_psc_metrics`, `get_naics`, `get_naics_metrics`, `get_business_type`, `list_assistance_listings`, `get_assistance_listing`, `list_mas_sins`, `get_mas_sin`.
- Entity sub-resources: `list_entity_contracts`, `list_entity_idvs`, `list_entity_otas`, `list_entity_otidvs`, `list_entity_subawards`, `list_entity_lcats`, `get_entity_metrics`. All shape-aware where the underlying endpoint supports shaping.
- IDV sub-resources: `list_idv_lcats`.
- Agency sub-resources: `list_agency_awarding_contracts`, `list_agency_funding_contracts`.
- Misc: `search_opportunity_attachments(q, top_k, include_extracted_text)` for `/api/opportunities/attachment-search/`; `get_version()` for `/api/version/`; `list_api_keys()` for `/api/api-keys/`.

### Changed
- `create_webhook_alert` accepts `endpoint=` (keyword-only). Required for accounts with multiple webhook endpoints; auto-resolves for single-endpoint accounts. Closes the multi-endpoint smoke-test gap.
- `test_webhook_delivery` now sends the canonical `endpoint` body key instead of the deprecated `endpoint_id` alias. The Python kwarg name stays `endpoint_id=` for backwards compatibility; the wire payload is what changed.
- **`generate_signature(body, secret)` now returns the full wire form `"sha256=<hex>"`** instead of bare hex. Callers can assign the return value directly to the `X-Tango-Signature` header without wrapping in a format string. This is a breaking change for code that relied on the bare-hex return; pass it through `parse_signature_header()` to recover the previous form. `verify_signature` accepts both prefixed and bare-hex inputs (unchanged), so receivers continue to work either way.

### Removed
- **Subject-based webhook subscription surface**. Migrate to `create_webhook_alert(...)` and the alerts API.
  - Methods: `list_webhook_subscriptions`, `get_webhook_subscription`, `create_webhook_subscription`, `update_webhook_subscription`, `delete_webhook_subscription`.
  - Dataclasses: `WebhookSubscription`, `WebhookSubjectTypeDefinition`. Both are no longer exported from the top-level `tango` package — importing them raises `ImportError`.
  - Fields: `default_subject_type` removed from `WebhookEventType`; `subject_types` and `subject_type_definitions` removed from `WebhookEventTypesResponse`. The server's `/api/webhooks/event-types/` response no longer carries these.
  - CLI: the entire `tango webhooks subscriptions` Click subgroup (`list` / `get` / `create` / `delete`). Use the SDK's `client.create_webhook_alert(...)` etc. directly — there is no CLI subgroup for alerts.
- `ordering` kwarg from `list_notices` and `list_protests`. The notices and protests viewsets reject every `?ordering=` value at runtime; the kwarg silently sent unsupported values. Other five list methods retain `ordering`.

### Fixed
- `TangoClient._post()` and `_patch()` accept both `json_data=` (positional) and `json=` (keyword) for backward compatibility. Internal callers and docs examples that use `json=` no longer fail with `TypeError`. Passing **both** now raises `TangoValidationError` rather than silently preferring one — that ambiguity would hide caller bugs.
- `get_psc_metrics` / `get_naics_metrics` / `get_entity_metrics` docstrings — `period_grouping` values are `"month"` / `"quarter"` / `"year"` (the path-segment values the API accepts), not `"monthly"` / `"quarterly"`.
- `docs/API_REFERENCE.md#get_agency` — example uses `client.get_agency("GSA")` consistently and notes the parameter accepts CGAC / FPDS / short code / abbreviation / canonical name.
- `README.md` Quick Start — `get_agency()` returns an `Agency` dataclass, so the example uses attribute access (`agency.name`) instead of `agency['name']` which would `TypeError`.
- `scripts/smoke_api_parity.py` — `list_business_types(limit=1)` is now wrapped in the `run(...)` helper so a failure on that call records FAIL instead of aborting the smoke run.
- `tango webhooks endpoints create` CLI now accepts and requires `--name` (passed through to `create_webhook_endpoint(name=...)`). Previously the option was absent, meaning the CLI could never set a custom endpoint name and every call would 400 server-side (the server enforces `unique(user, name)`).
- `WebhookAlert.query_type` and `WebhookAlert.filters` tightened from `Optional` to non-optional (`str` and `dict[str, Any]` respectively). Legacy nullable rows were purged when the API removed subject-based subscriptions; the server model and serializer guarantee non-null values for all current data. `WebhookAlert.status` narrowed from `str` to `Literal["active", "paused"]` — the server serializer produces exactly those two values.
- **Shape validator agrees with server on `naics(...)` / `psc(...)` expansions.** The client-side `ShapeParser.validate()` previously rejected the canonical `shape=naics(code,description)` form (which the server has always accepted) and also rejected the alias `shape=naics_code(code,description)`. The parser now mirrors the API's expand aliases and rewrites `naics_code(...)` / `psc_code(...)` to their canonical `naics(...)` / `psc(...)` form at parse time. Bare scalar leaves (`shape=naics_code` / `shape=psc_code`) are left untouched and still return the raw column value, matching the server. Schemas for `Contract`, `Forecast`, `Opportunity`, `Notice`, and `Vehicle` gained explicit `naics` / `psc` expand entries backed by the existing `CodeDescription` nested model.
- **`Subaward` schema matches the server's `SubawardSerializer`.** The previous `SUBAWARD_SCHEMA` declared two fields the server has never exposed (`id`, `amount`) and was missing every real field on the resource — including `piid`, `key`, `awarding_office` / `funding_office` / `place_of_performance` / `subaward_details` / `fsrs_details` / `highly_compensated_officers` / `usaspending_permalink`, and the denormalized `prime_awardee_*` / `recipient_*` lookup columns. Shape strings that referenced any real field (e.g. `shape="piid"`) would fail client-side validation with `unknown_field`, and conversely the SDK happily passed `shape="id"` / `shape="amount"` through to the server, where they were rejected. `SUBAWARD_SCHEMA` is now derived directly from `awards.serializers.subawards.SubawardSerializer` and the resource's runtime `available_fields`. The `Subaward` dataclass in `tango/models.py` was updated to match. New nested schemas `SubawardDetails`, `FsrsDetails`, `SubawardPlaceOfPerformance`, and `HighlyCompensatedOfficer` are registered so the corresponding shape expansions validate end-to-end.

### Documentation
- New `docs/ERRORS.md` — full exception hierarchy, recovery patterns, and the shape-error classes (`ShapeValidationError`, `ShapeParseError`, `TypeGenerationError`, `ModelInstantiationError`). Ported from `docs.makegov.com/sdks/python/errors.md` ahead of the docs-site auto-pull cutover.
- New `docs/PAGINATION.md` — page-based vs cursor-based strategies, iteration patterns, and the `PaginatedResponse` field reference. Ported from `docs.makegov.com/sdks/python/pagination.md`.
- New `docs/CLIENT.md` — `TangoClient` constructor reference, `rate_limit_info` / `last_response_headers` properties, and retry-semantics note (the SDK has no built-in retry). Ported from `docs.makegov.com/sdks/python/client.md`.

### CI
- New `.github/workflows/docs-dispatch.yml` — fires on push to `main` when `docs/**`, `README.md`, or `CHANGELOG.md` changes and dispatches `external_updated` to the docs site so it rebuilds with the latest SDK content. Required for the docs site's auto-pull pipeline.

## [0.6.0] - 2026-05-07

### Added
- Vehicles: new top-level fields `program_acronym`, `idv_count`, `total_obligated`, `is_synthetic_solicitation`, `latest_award_date`, `description`, `opportunity_id`.
- Vehicles: new `metrics(*)` shape expansion bundling 12 computed metrics: `avg_offers_received`, `award_concentration_hhi`, `order_concentration_hhi`, `competed_rate`, `using_agency_count`, `avg_order_value`, `max_order_value`, `top_recipient_share`, `recent_obligations_24mo`, `recent_orders_24mo`, `days_since_last_order`, `obligation_to_ceiling_ratio`. Backed by a new `VehicleMetrics` schema.
- `list_vehicle_orders(uuid, ...)` for the new `/api/vehicles/{uuid}/orders/` endpoint, returning task orders under the vehicle's IDVs with two-phase pagination.
- `list_vehicles` gained 21 explicit filter parameters per API 4.3.0: `vehicle_type`, `type_of_idc`, `contract_type`, `set_aside` (multi-value via `|`), `who_can_use`, `naics_code`, `psc_code`, `program_acronym`, `agency`, `organization_id`, `total_obligated_min`/`max`, `idv_count_min`/`max`, `order_count_min`/`max`, `fiscal_year`, `award_date_after`/`before`, `last_date_to_order_after`/`before`.
- `list_vehicle_awardees` gained a `search` parameter for entity-aware full-text search across IDV fields and recipient entity details (API 4.3.0).
- `ordering` parameter on `list_vehicles` (whitelist: `vehicle_obligations`, `latest_award_date`, `total_obligated`, `award_date`, `last_date_to_order`, `fiscal_year`, `idv_count`, `order_count`) and on `list_vehicle_orders` (whitelist: `award_date`, `obligated`, `total_contract_value`). Prefix with `-` for descending.
- `ShapeConfig.VEHICLE_ORDERS_MINIMAL` default for the new orders endpoint.
- Shaping: New `organization(*)` expand on `Vehicle`, `Forecast`, `Grant`, `ITDashboardInvestment`, and `Protest` schemas — returns the canonical 7-key office payload (`organization_id`, `office_code`, `office_name`, `agency_code`, `agency_name`, `department_code`, `department_name`). Selectable as the bare leaf (`shape=...,organization`) or as a sub-selectable expansion (`shape=...,organization(office_code,...)`).
- Shaping: New `vehicle(*)` expand on `Contract` — request the parent vehicle inline from `/api/contracts/` (API 4.2.0).
- `Vehicle` and `VehicleMetrics` are now exported from the top-level `tango` package.
- `tango.webhooks` subpackage with HMAC-SHA256 signing helpers (`verify_signature`, `generate_signature`, `parse_signature_header`) that match the Tango API's signing scheme byte-for-byte. Importable from a default `pip install tango-python` (pure stdlib).
- `WebhookReceiver`: a stdlib-based local HTTP listener for development and integration tests. Verifies signatures, optionally forwards each delivery to a downstream URL, and records deliveries in memory for inspection. Usable as a context manager (`with WebhookReceiver(secret=...).run() as rx: ...`).
- `tango.webhooks.simulate.deliver(...)`: locally sign and POST a payload to any URL — no Tango involvement. Useful for offline iteration on receiver code.
- New `tango[webhooks]` extra (adds `click`) ships a `tango` console script covering the full webhook lifecycle for developer integrations:
  - `listen` — local receiver
  - `simulate` — sign a payload locally; with `--to`, also POST it
  - `trigger` — ask Tango to send a real test delivery
  - `fetch-sample` — print the canonical payload Tango emits for an event type
  - `list-event-types` — discover what's subscribable
  - `endpoints list|get|create|delete` — manage delivery endpoints
  - `subscriptions list|get|create|delete` — manage what events you receive
  Together these let a developer go from zero to receiving real Tango webhooks without leaving the shell or dropping into Python.

### Changed
- `ShapeConfig.VEHICLES_MINIMAL` and `VEHICLES_COMPREHENSIVE` now include the new top-level fields and the `organization` expansion. `VEHICLES_COMPREHENSIVE` defaults to `metrics(*)` and no longer pulls the deprecated `competition_details(*)` blob.

### Deprecated
- Vehicles shape fields `agency_details`, `competition_details`, and the `opportunity` expansion. The upstream API now sends a `Deprecation: true` header for these and recomputes them at request time. Explicit use in `shape=...` emits a Python `DeprecationWarning`. Sunset timeline TBD upstream.

### Notes
- Console script name `tango` may be revisited in a future release if it conflicts with sibling tooling (`tango-scripts` reuses the bare name).

### Documentation
- New `docs/WEBHOOKS.md` — comprehensive guide covering install, concepts, a zero-to-receiving quickstart, full CLI reference, and programmatic patterns for `WebhookReceiver` / `simulate.sign` / `simulate.deliver` in pytest fixtures.
- `docs/API_REFERENCE.md`: filled in `get_webhook_subscription`, replaced the hand-rolled signature-verification snippet with a pointer to `tango.webhooks.verify_signature`, and added a new "Webhook tooling (`tango.webhooks`)" section that documents every importable from the new subpackage.
- `README.md`: new "Webhook Tooling" section under Advanced Features, plus the new guide is linked from the Documentation index.

## [0.5.0] - 2026-04-08

### Added
- IT Dashboard investments: `list_itdashboard_investments`, `get_itdashboard_investment` (`/api/itdashboard/`) with shaping and filter params (`search`, `agency_code`, `agency_name`, `type_of_investment`, `updated_time_after`, `updated_time_before`, `cio_rating`, `cio_rating_max`, `performance_risk`). Tier-gated by the API: free tier gets `search`, pro adds structured filters, business+ adds CIO/performance analytics. New `ITDashboardInvestment` model and `ShapeConfig.ITDASHBOARD_INVESTMENTS_MINIMAL` / `ITDASHBOARD_INVESTMENTS_COMPREHENSIVE` defaults.

## [0.4.4] - 2026-03-25

### Added
- `parent_piid` filter parameter on `list_contracts` for filtering orders under a specific parent IDV PIID.
- `user_agent` and `extra_headers` parameters on `TangoClient` for custom request headers.
- `TangoClient.last_response_headers` property for accessing full HTTP headers from the most recent API response.

## [0.4.3] - 2026-03-21

### Added
- `TangoRateLimitError` now exposes `wait_in_seconds`, `detail`, and `limit_type` properties parsed from the API's 429 response body.
- `RateLimitInfo` dataclass for structured access to rate limit headers (`X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`, and per-window daily/burst variants).
- `TangoClient.rate_limit_info` property returns rate limit info from the most recent API response.

### Changed
- `_request` now passes the full 429 response body to `TangoRateLimitError` (previously discarded), enabling callers to access `wait_in_seconds` and the specific limit type that was exceeded.

## [0.4.2] - 2026-03-04

### Added
- Protests endpoints: `list_protests`, `get_protest` with shaping and filter params (`source_system`, `outcome`, `case_type`, `agency`, `case_number`, `solicitation_number`, `protester`, `filed_date_after`, `filed_date_before`, `decision_date_after`, `decision_date_before`, `search`).

### Changed
- Lint CI workflow disabled for push/PR (runs only on manual trigger) until the workflow can read the API contract source.
- Updated documents to reflect changes since v0.4.0
- Entities: `ENTITIES_COMPREHENSIVE` now uses `federal_obligations(*)` expansion; the API treats federal obligations as an expansion rather than a plain shape field.
- Docs: `SHAPES.md` documents `federal_obligations(*)` as an expansion for entity shaping.
- Integration tests: `test_parsing_nested_objects_with_missing_data` accepts award office fields (`office_code`, `agency_code`, `department_code`) and empty nested objects when the API returns partial data.

### Removed
- Assistance: `list_assistance` endpoint and all related tests, docs, and references.
- IDV summaries: `get_idv_summary` and `list_idv_summary_awards` endpoints and related integration tests, cassettes, and API reference section.

## [0.4.1] - 2026-03-03

### Added
- GSA eLibrary contracts: `list_gsa_elibrary_contracts`, `get_gsa_elibrary_contract` with shaping and filter params (`contract_number`, `key`, `piid`, `schedule`, `search`, `sin`, `uei`).

### Changed
- Conformance: replaced `**kwargs`/`**filters` with explicit filter parameters on `list_contracts`, `list_idvs`, `list_entities`, `list_forecasts`, `list_grants`, `list_notices`, `list_opportunities` for full filter/shape conformance. Backward compatibility preserved for `list_contracts(filters=SearchFilters(...))`.

## [0.4.0] - 2026-02-24

### Added
- Offices, Organizations, OTAs, OTIDVs, Subawards, NAICS, and Assistance endpoints.
- Filter/shape conformance tooling and documentation.

### Changed
- CI lint workflow runs filter/shape conformance when the manifest is available.

## [0.3.0] - 2026-02-09

### Added
- Vehicles endpoints: `list_vehicles`, `get_vehicle`, and `list_vehicle_awardees` (supports shaping + flattening).
- IDV endpoints: `list_idvs`, `get_idv`, `list_idv_awards`, `list_idv_child_idvs`, `list_idv_transactions`, `get_idv_summary`, `list_idv_summary_awards`.
- Webhooks v2 client support: event type discovery, subscription CRUD, endpoint management, test delivery, and sample payload helpers.

### Changed
- Expanded explicit schemas to support common IDV shaping expansions (award offices, officers, period of performance, etc.).
- HTTP client now supports PATCH/DELETE helpers for webhook management endpoints.

## [0.2.0] - 2025-11-16

- Entirely refactored SDK
