"""Tango API utility models and shape configurations

This module contains utility classes and predefined shape configurations for the Tango SDK.
All resource models (Contract, Entity, Grant, etc.) are now dynamically generated at runtime
based on the shape parameter provided to API methods.

For schema definitions used by the dynamic model system, see tango.shapes.explicit_schemas.

Note: The minimal class definitions below (Contract, Entity, etc.) are kept ONLY for schema
registry purposes and are NOT used for creating instances. All instances are created dynamically.
"""

from dataclasses import dataclass, field, fields
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Final, Literal, NotRequired, TypedDict, TypeVar

from tango.exceptions import ModelInstantiationError
from tango.shapes.factory import ShapedModel

T = TypeVar("T")


# ============================================================================
# UTILITY CLASSES
# ============================================================================


@dataclass
class RateLimitInfo:
    """Rate limit information from API response headers."""

    limit: int | None = None
    remaining: int | None = None
    reset: int | None = None
    daily_limit: int | None = None
    daily_remaining: int | None = None
    daily_reset: int | None = None
    burst_limit: int | None = None
    burst_remaining: int | None = None
    burst_reset: int | None = None


@dataclass
class SearchFilters:
    """Search filter parameters for contract search

    This is a convenience class for passing search parameters to list_contracts().
    All fields are optional and will be converted to query parameters.
    You can also pass these parameters directly to list_contracts() as keyword arguments.

    Note: Some parameters are automatically mapped to the correct API parameter names:
    - keyword → search
    - naics_code → naics
    - psc_code → psc
    - recipient_name → recipient
    - recipient_uei → uei
    - set_aside_type → set_aside
    - sort + order → ordering

    Note: Contracts use cursor-based pagination. Use cursor from previous response
    to get the next page.
    """

    # list_contracts() reads `limit` only when its own `limit` isn't passed, and refuses `cursor`: pass `cursor=`.
    cursor: str | None = None
    limit: int | None = None

    # Text search
    keyword: str | None = None  # Mapped to 'search' API param

    # Date filters
    award_date_gte: str | None = None
    award_date_lte: str | None = None
    pop_start_date_gte: str | None = None  # Period of performance start date >=
    pop_start_date_lte: str | None = None  # Period of performance start date <=
    pop_end_date_gte: str | None = None  # Period of performance end date >=
    pop_end_date_lte: str | None = None  # Period of performance end date <=
    expiring_gte: str | None = None  # Expiring on or after
    expiring_lte: str | None = None  # Expiring on or before

    # Party filters
    awarding_agency: str | None = None
    funding_agency: str | None = None
    recipient_name: str | None = None  # Mapped to 'recipient' API param
    recipient_uei: str | None = None  # Mapped to 'uei' API param

    # Classification filters
    naics_code: str | None = None  # Mapped to 'naics' API param
    psc_code: str | None = None  # Mapped to 'psc' API param
    set_aside_type: str | None = None  # Mapped to 'set_aside' API param

    # Type filters
    fiscal_year: int | None = None
    fiscal_year_gte: int | None = None  # Fiscal year >=
    fiscal_year_lte: int | None = None  # Fiscal year <=
    award_type: str | None = None

    # Identifiers
    piid: str | None = None  # Procurement Instrument Identifier
    solicitation_identifier: str | None = None

    # Sorting
    sort: str | None = None  # Combined with 'order' into 'ordering' API param
    order: str | None = None  # 'asc' or 'desc'

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for API parameters"""
        return {k: v for k, v in self.__dict__.items() if v is not None}


class _ListValue:
    """Several values for one passthrough query param, with the encoding the API reads them in spelled out."""

    __slots__ = ("values",)

    def __init__(self, *values: str) -> None:
        if not values or not all(isinstance(value, str) for value in values):
            raise TypeError(f"{type(self).__name__} takes one or more strings, got {values!r}")
        self.values: tuple[str, ...] = values

    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and other.values == self.values

    def __hash__(self) -> int:
        return hash((type(self), self.values))

    def __repr__(self) -> str:
        return f"{type(self).__name__}({', '.join(map(repr, self.values))})"


class PipeJoined(_ListValue):
    """Passthrough values the API ORs from one `a|b` param, the way most of its filters read several values."""

    def encode(self) -> str:
        return "|".join(self.values)


class CommaJoined(_ListValue):
    """Passthrough values the API reads from one `a,b` param, like its `*__in` filters and multi-field `ordering`."""

    def encode(self) -> str:
        return ",".join(self.values)


class RepeatedKey(_ListValue):
    """Passthrough values sent as one `key=value` pair each, like organizations' `type`."""

    def encode(self) -> list[str]:
        return list(self.values)


# ============================================================================
# MINIMAL CLASS DEFINITIONS FOR SCHEMA REGISTRY
# These are NOT used for creating instances - only for schema validation
# ============================================================================


class Department(ShapedModel):
    """A federal department: a row of `/api/departments/`, and an agency's or office's `department`, a dict with typed attribute access.

    `code` is the CGAC code as a string, though the API sends an integer.
    """

    code: str | None
    name: str | None
    abbreviation: str | None
    cgac: str | None
    description: str | None
    congressional_justification: str | None
    website: str | None


@dataclass
class Agency:
    """Schema definition for Agency (not used for instances)"""

    code: str
    name: str
    abbreviation: str | None = None
    department: Department | None = None


@dataclass
class Location:
    """Schema definition for Location (not used for instances)"""

    address_line1: str | None = None
    address_line2: str | None = None
    city: str | None = None
    state: str | None = None
    state_code: str | None = None
    zip_code: str | None = None
    zip: str | None = None
    zip4: str | None = None
    country: str | None = None
    country_code: str | None = None
    county: str | None = None
    congressional_district: str | None = None
    latitude: float | None = None
    longitude: float | None = None


@dataclass
class NAICSCode:
    """Schema definition for NAICS Code (not used for instances)"""

    code: str
    description: str | None = None
    year: int | None = None


@dataclass
class PSCCode:
    """Schema definition for PSC Code (not used for instances)"""

    code: str
    description: str | None = None


class BusinessType(ShapedModel):
    """A SAM business type: a row of `/api/business_types/`, a dict with typed attribute access."""

    code: str | None
    name: str | None


class Naics(ShapedModel):
    """A NAICS code: a row of `/api/naics/`, a dict with typed attribute access.

    `size_standards` and `federal_obligations` come only when the shape, or a size-standard filter, asks for them.
    """

    code: str | None
    description: str | None
    size_standards: ShapedModel | None
    federal_obligations: ShapedModel | None


class PSC(ShapedModel):
    """A Product Service Code: a row of `/api/psc/`, a dict with typed attribute access."""

    code: str | None
    parent: str | None
    category: str | None
    level_1_category: str | None
    level_1_category_code: str | None
    level_2_category: str | None
    level_2_category_code: str | None
    current: ShapedModel | None
    historical: list[ShapedModel] | None


class MasSin(ShapedModel):
    """A GSA MAS Special Item Number: a row of `/api/mas_sins/`, a dict with typed attribute access."""

    sin: str | None
    title: str | None
    description: str | None
    large_category_code: str | None
    large_category_name: str | None
    sub_category_code: str | None
    sub_category_name: str | None
    psc_code: str | None
    naics_codes: list[str] | None
    service_comm_code: str | None
    set_aside_code: str | None
    expiration_date: date | None
    olm: bool | None
    state_local: bool | None
    tdr: bool | None


class Lcat(ShapedModel):
    """One GSA CALC labor-category rate: a row of an entity's or an IDV's `/lcats/` sub-route, a dict with typed attribute access."""

    uuid: str | None
    labor_category: str | None
    current_price: Decimal | None
    education_level: str | None
    min_years_experience: int | None
    experience_range: str | None
    security_clearance: str | None
    worksite: str | None
    schedule: str | None
    sin: str | None
    category: str | None
    subcategory: str | None
    contract_start: date | None
    contract_end: date | None
    business_size: ShapedModel | None
    idv: ShapedModel | None
    recipient: ShapedModel | None


@dataclass
class RecipientProfile:
    """Schema definition for RecipientProfile (not used for instances)"""

    uei: str | None = None
    cage_code: str | None = None
    display_name: str | None = None
    legal_business_name: str | None = None
    parent_uei: str | None = None
    parent_name: str | None = None
    business_types: list[str] | None = None
    location: Location | None = None


class Office(ShapedModel):
    """A contracting office: a row of `/api/offices/`, a dict with typed attribute access."""

    code: str | None
    name: str | None
    office_code: str | None
    office_name: str | None
    agency_code: str | None
    agency_name: str | None
    department_code: str | None
    department_name: str | None
    agency: ShapedModel | None
    department: ShapedModel | None


@dataclass
class PlaceOfPerformance:
    """Schema definition for PlaceOfPerformance (not used for instances)"""

    city_name: str | None = None
    state_code: str | None = None
    state_name: str | None = None
    country_code: str | None = None
    country_name: str | None = None
    zip_code: str | None = None


@dataclass
class Competition:
    """Schema definition for Competition (not used for instances)"""

    contract_type: dict[str, Any] | None = None
    extent_competed: dict[str, Any] | None = None
    number_of_offers_received: int | None = None
    other_than_full_and_open_competition: dict[str, Any] | None = None
    solicitation_date: date | None = None
    solicitation_identifier: str | None = None
    solicitation_procedures: dict[str, Any] | None = None


@dataclass
class ContractOrIDVCompetition:
    """Schema definition for ContractOrIDVCompetition (alias for Competition)"""

    contract_type: dict[str, Any] | None = None
    extent_competed: dict[str, Any] | None = None
    number_of_offers_received: int | None = None
    other_than_full_and_open_competition: dict[str, Any] | None = None
    solicitation_date: date | None = None
    solicitation_identifier: str | None = None
    solicitation_procedures: dict[str, Any] | None = None


@dataclass
class ParentAward:
    """Schema definition for ParentAward (not used for instances)"""

    key: str
    piid: str | None = None
    description: str | None = None
    idv_type: str | None = None


@dataclass
class LegislativeMandates:
    """Schema definition for LegislativeMandates (not used for instances)"""

    clinger_cohen_act_planning: dict[str, Any] | None = None
    construction_wage_rate_requirements: dict[str, Any] | None = None
    employment_eligibility_verification: dict[str, Any] | None = None
    interagency_contracting_authority: dict[str, Any] | None = None
    labor_standards: dict[str, Any] | None = None
    materials_supplies_articles_equipment: dict[str, Any] | None = None
    other_statutory_authority: dict[str, Any] | None = None
    service_contract_inventory: dict[str, Any] | None = None


@dataclass
class SubawardsSummary:
    """Schema definition for SubawardsSummary (not used for instances)"""

    count: int
    total_amount: Decimal


@dataclass
class FiscalYearObligation:
    """Schema definition for FiscalYearObligation (not used for instances).

    One entry of an award's ``obligations_by_fiscal_year``: the obligations dated in one federal fiscal year, rounded to cents.
    """

    fiscal_year: int
    obligated: Decimal


@dataclass
class OrganizationOfficePayload:
    """Schema definition for OrganizationOfficePayload (not used for instances).

    Returned for a contract's ``awarding_office`` / ``funding_office``.
    """

    organization_id: str | None = None
    office_code: str | None = None
    office_name: str | None = None
    agency_code: str | None = None
    agency_name: str | None = None
    department_code: str | None = None
    department_name: str | None = None


@dataclass
class Contract:
    """Schema definition for Contract (not used for instances).

    Mirrors the API ``ContractList`` schema (``ContractListSerializer``).
    ``/api/contracts/`` is shape-on-demand: which fields appear in a response
    depends on the ``?shape=`` query param, so every field is optional.
    """

    key: str | None = None
    piid: str | None = None
    award_date: date | None = None
    fiscal_year: int | None = None
    obligated: Decimal | None = None
    base_and_exercised_options_value: Decimal | None = None
    total_contract_value: Decimal | None = None
    naics_code: str | None = None
    psc_code: str | None = None
    set_aside: str | None = None
    solicitation_identifier: str | None = None
    description: str | None = None
    awarding_office: OrganizationOfficePayload | None = None
    funding_office: OrganizationOfficePayload | None = None
    recipient: RecipientProfile | None = None
    parent_award: ParentAward | None = None
    legislative_mandates: LegislativeMandates | None = None
    place_of_performance: PlaceOfPerformance | None = None
    subawards_summary: SubawardsSummary | None = None


@dataclass
class IDV:
    """Schema definition for IDV (used by Vehicles awardees shaping)"""

    uuid: str
    key: str
    piid: str | None = None
    award_date: date | None = None
    description: str | None = None
    recipient: RecipientProfile | None = None


@dataclass
class Organization:
    """Schema definition for Organization (not used for instances)"""

    key: str
    fh_key: str | None = None
    name: str | None = None
    level: int | None = None
    type: str | None = None


@dataclass
class OTA:
    """Schema definition for OTA / Other Transaction Agreement (not used for instances)"""

    key: str
    piid: str | None = None
    award_date: date | None = None
    description: str | None = None
    recipient: RecipientProfile | None = None


@dataclass
class OTIDV:
    """Schema definition for OTIDV / Other Transaction IDV (not used for instances)"""

    key: str
    piid: str | None = None
    award_date: date | None = None
    description: str | None = None
    recipient: RecipientProfile | None = None


@dataclass
class Subaward:
    """Schema definition for Subaward (not used for instances)

    Mirrors the server's ``SubawardSerializer``. Fields are:

    - ``key`` / ``award_key`` / ``piid`` — identifiers (the prime award PIID is
      denormalized onto the subaward row).
    - ``prime_awardee_*`` and ``recipient_*`` — denormalized lookup fields the
      API exposes alongside ``prime_recipient`` / ``subaward_recipient``
      expansions for filter parity.
    - ``usaspending_permalink`` — direct USAspending URL for the subaward.

    Expandable objects (request via ``shape="..."``):
        ``awarding_office``, ``funding_office`` — AwardOffice payload
        ``prime_recipient``, ``subaward_recipient`` — RecipientProfile
        ``place_of_performance`` — city/state/zip/country_code
        ``subaward_details`` — action_date/amount/fiscal_year/number/type/description
        ``fsrs_details`` — FSRS submission provenance
        ``highly_compensated_officers`` — list of {name, amount}
    """

    key: str | None = None
    award_key: str | None = None
    piid: str | None = None
    usaspending_permalink: str | None = None
    prime_awardee_name: str | None = None
    prime_awardee_uei: str | None = None
    recipient_business_types: list[str] | None = None
    recipient_dba_name: str | None = None
    recipient_duns: str | None = None
    recipient_name: str | None = None
    recipient_parent_duns: str | None = None
    recipient_parent_name: str | None = None
    recipient_parent_uei: str | None = None
    recipient_uei: str | None = None


class Subgrant:
    """Schema definition for Subgrant (not used for instances).

    A subaward under a financial-assistance prime, from `/api/assistance/subgrants/` and its sub-routes. Shape-on-demand, so every field is optional.

    `key` is the report UUID `get_subgrant()` takes; `award_key`, `fain`, and `prime_assistance_group` identify the prime.

    `retired_at` marks a report USAspending retired; lists hide those unless `include_retired=True`. `subgrant_recipient.duns` is always null.
    """

    key: str | None = None
    award_key: str | None = None
    fain: str | None = None
    assistance_listings: str | None = None
    prime_assistance_group: str | None = None
    prime_awardee_uei: str | None = None
    prime_recipient_id: str | None = None
    recipient_uei: str | None = None
    recipient_id: str | None = None
    recipient_parent_uei: str | None = None
    recipient_parent_id: str | None = None
    place_of_performance_id: str | None = None
    pop_cd_original: str | None = None
    pop_cd_current: str | None = None
    amount_suspect: bool | None = None
    retired_at: datetime | None = None
    usaspending_permalink: str | None = None


@dataclass
class GsaElibraryContract:
    """Schema definition for GSA eLibrary Contract (not used for instances)"""

    uuid: str
    contract_number: str | None = None
    schedule: str | None = None
    cooperative_purchasing: bool | None = None
    disaster_recovery_purchasing: bool | None = None
    file_urls: list[str] | None = None
    sins: list[str] | None = None
    active: bool | None = None
    listed: bool | None = None
    delisted_on: date | None = None
    current_option_period_end_date: date | None = None


@dataclass
class ITDashboardInvestment:
    """Schema definition for IT Dashboard Investment (not used for instances)

    Federal IT investment from itdashboard.gov, exposed at /api/itdashboard/.
    Identified by ``uii`` (Unique Investment Identifier).

    Tier-gated shape expansions:
        Free        base fields only
        Pro+        ``funding`` and ``details`` expansions
        Business+   nested sub-tables (``cio_evaluation``, ``contracts``,
                    ``projects``, ``cost_pools_towers``, ``funding_sources``,
                    ``performance_metrics``, ``performance_actual``,
                    ``operational_analysis``) and ``business_case_html``
    """

    uii: str
    agency_code: str | None = None
    agency_name: str | None = None
    bureau_code: str | None = None
    bureau_name: str | None = None
    investment_title: str | None = None
    type_of_investment: str | None = None
    part_of_it_portfolio: str | None = None
    updated_time: datetime | None = None
    url: str | None = None
    business_case_html: str | None = None
    funding: dict[str, Any] | None = None
    details: dict[str, Any] | None = None
    cio_evaluation: list[dict[str, Any]] | None = None
    contracts: list[dict[str, Any]] | None = None
    projects: list[dict[str, Any]] | None = None
    cost_pools_towers: list[dict[str, Any]] | None = None
    funding_sources: list[dict[str, Any]] | None = None
    performance_metrics: list[dict[str, Any]] | None = None
    performance_actual: list[dict[str, Any]] | None = None
    operational_analysis: list[dict[str, Any]] | None = None


@dataclass
class Vehicle:
    """Schema definition for Vehicle (not used for instances)"""

    uuid: str
    solicitation_identifier: str
    agency_id: str
    is_synthetic_solicitation: bool | None = None
    program_acronym: str | None = None
    description: list[str] | None = None
    idv_count: int | None = None
    holder_count: int | None = None
    order_winner_count: int | None = None
    total_obligated: Decimal | None = None
    latest_award_date: date | None = None
    solicitation_title: str | None = None
    solicitation_date: date | None = None
    award_date: date | None = None
    last_date_to_order: date | None = None
    fiscal_year: int | None = None


@dataclass
class VehicleMetrics:
    """Schema definition for the Vehicle `metrics(*)` expansion (not used for instances)"""

    avg_offers_received: Decimal | None = None
    award_concentration_hhi: Decimal | None = None
    order_concentration_hhi: Decimal | None = None
    competed_rate: Decimal | None = None
    using_agency_count: int | None = None
    avg_order_value: Decimal | None = None
    max_order_value: Decimal | None = None
    top_recipient_share: Decimal | None = None
    recent_obligations_24mo: Decimal | None = None
    recent_orders_24mo: int | None = None
    days_since_last_order: int | None = None
    obligation_to_ceiling_ratio: Decimal | None = None


@dataclass
class Entity:
    """Schema definition for Entity (not used for instances)"""

    key: str
    display_name: str
    uei: str | None = None
    cage_code: str | None = None
    legal_business_name: str | None = None
    business_types: list[str] | None = None
    physical_address: Location | None = None


@dataclass
class Grant:
    """Schema definition for Grant (not used for instances)"""

    grant_id: int
    opportunity_number: str
    title: str
    agency_code: str | None = None
    status: str | None = None
    description: str | None = None
    last_updated: datetime | None = None


@dataclass
class Forecast:
    """Schema definition for Forecast (not used for instances)"""

    id: int
    title: str
    description: str | None = None
    anticipated_award_date: date | None = None
    fiscal_year: int | None = None
    naics_code: str | None = None
    status: str | None = None
    is_active: bool | None = None
    agency: str | None = None


@dataclass
class Opportunity:
    """Schema definition for Opportunity (not used for instances)

    The ``attachments(...)`` expand can carry two document-role fields on a Pro plan or above: ``doc_role``, what the document is for (one of ``requirement``, ``instructions``, ``pricing``, ``terms``, ``reference``, ``unknown``), and ``doc_role_alt``, a runner-up role that is usually null.
    Both must be named, e.g. ``attachments(name,url,doc_role,doc_role_alt)``, because ``attachments(*)`` does not include them.
    An attachment Tango has not classified omits both keys rather than returning null, so read them with ``.get()``.
    A Free-plan request that names them gets the response without them, plus an entry in ``meta.upgrade_hints``.

    The award fields (``award_date``, ``award_amount``, ``awardee``, ``awardee_uei``) are filled only where SAM.gov posted an award notice, and ``award_amount`` is the text SAM.gov published, not a number.
    SAM.gov often posts an award as its own opportunity; when that award notice references its solicitation, ``solicitation_opportunity_id`` points back to it, and the solicitation's ``awards(...)`` expand lists up to ten of the most recent linked awards, with ``award_count`` giving the full count.
    An award notice that does not reference its solicitation is not linked.

    The ``meta(...)`` expand counts an opportunity's attachments three ways (Tango API 5.9.0).
    An attachment's ``type`` is ``file`` (a document attached to the notice; only files have extracted text) or ``link`` (a URL the notice lists).
    ``meta.files_count`` and ``meta.links_count`` count each, and ``meta.attachments_count`` counts every attachment, links included.
    An attachment of any other type counts only in the total, so files plus links need not equal it.
    ``files_count`` and ``links_count`` are null until the record has been counted, so treat null as unknown, not zero.
    """

    opportunity_id: str
    title: str
    solicitation_number: str | None = None
    description: str | None = None
    response_deadline: datetime | None = None
    active: bool | None = None
    naics_code: str | None = None
    psc_code: str | None = None
    award_number: str | None = None
    awarded: bool | None = None
    award_date: date | None = None
    award_amount: Decimal | None = None
    awardee: str | None = None
    awardee_uei: str | None = None
    award_count: int | None = None
    solicitation_opportunity_id: str | None = None
    awards: list[dict[str, Any]] | None = None


@dataclass
class Notice:
    """Schema definition for Notice (not used for instances)

    The ``attachments(...)`` expand can carry two document-role fields on a Pro plan or above: ``doc_role``, what the document is for (one of ``requirement``, ``instructions``, ``pricing``, ``terms``, ``reference``, ``unknown``), and ``doc_role_alt``, a runner-up role that is usually null.
    Both must be named, e.g. ``attachments(name,url,doc_role,doc_role_alt)``, because ``attachments(*)`` does not include them.
    An attachment Tango has not classified omits both keys rather than returning null, so read them with ``.get()``.
    A Free-plan request that names them gets the response without them, plus an entry in ``meta.upgrade_hints``.

    ``file_count`` and ``link_count`` (Tango API 5.9.0) split ``attachment_count`` by attachment ``type``: ``file`` is a document attached to the notice (only files have extracted text) and ``link`` is a URL the notice lists.
    ``attachment_count`` still counts every attachment, links included, and an attachment of any other type counts only there, so files plus links need not equal it.
    ``file_count`` and ``link_count`` are null until the notice has been counted, so treat null as unknown, not zero.
    """

    notice_id: str
    title: str
    solicitation_number: str | None = None
    description: str | None = None
    posted_date: datetime | None = None
    naics_code: str | None = None
    award_number: str | None = None
    award_date: date | None = None
    award_amount: Decimal | None = None
    awardee: str | None = None
    awardee_uei: str | None = None
    attachment_count: int | None = None
    file_count: int | None = None
    link_count: int | None = None


@dataclass
class Protest:
    """Schema definition for Protest (not used for instances)

    Bid protest records at /api/protests/. Case-level object identified by case_id (UUID).
    See https://tango.makegov.com/docs/api-reference/protests.md.
    """

    case_id: str
    case_number: str | None = None
    title: str | None = None
    source_system: str | None = None
    outcome: str | None = None
    agency: str | None = None
    protester: str | None = None
    solicitation_number: str | None = None
    case_type: str | None = None
    filed_date: date | None = None
    posted_date: date | None = None
    decision_date: date | None = None
    due_date: date | None = None
    docket_url: str | None = None
    decision_url: str | None = None
    digest: str | None = None
    dockets: list[dict[str, Any]] | None = None


class AssistanceListing(ShapedModel):
    """An Assistance Listing (CFDA program): a row of `/api/assistance_listings/`, a dict with typed attribute access."""

    number: str | None
    title: str | None
    popular_name: str | None
    objectives: str | None
    applicant_eligibility: str | None
    benefit_eligibility: str | None
    published_date: date | None
    archived_date: date | None


@dataclass
class APIKey:
    """Schema definition for API Key"""

    key: str
    name: str
    created_at: str | None = None


@dataclass
class WebhookEventType:
    event_type: str
    description: str
    schema_version: int


@dataclass
class WebhookEventTypesResponse:
    event_types: list[WebhookEventType]


class WebhookSampleDelivery(TypedDict):
    timestamp: datetime
    delivery_id: str
    events: list[dict[str, Any]]


class WebhookSample(TypedDict):
    sample_delivery: WebhookSampleDelivery


class WebhookSamplePayloadSingleResponse(TypedDict):
    event_type: str
    sample_delivery: WebhookSampleDelivery
    signature_header: str
    legacy_signature_header: NotRequired[str]
    note: str


class WebhookSamplePayloadAllResponse(TypedDict):
    samples: dict[str, WebhookSample]
    usage: str
    signature_header: str
    legacy_signature_header: NotRequired[str]
    note: str


WebhookSamplePayloadResponse = WebhookSamplePayloadSingleResponse | WebhookSamplePayloadAllResponse


@dataclass
class WebhookEndpoint:
    """A webhook endpoint. `disabled_reason` and `disabled_at` say why and when Tango switched it off, and are `None` while it is on.

    The headers set through `custom_headers`, `destination_type`, or `auth_token` are write-only, so they never come back here.

    `secret` is set only by create and `rotate_webhook_endpoint_secret`; reads leave it `None`. `previous_secret_expires_at` is when a rotated-out secret stops signing.
    """

    id: str
    name: str
    callback_url: str
    is_active: bool
    created_at: datetime | None
    updated_at: datetime | None
    secret: str | None = None
    disabled_reason: str | None = None
    disabled_at: datetime | None = None
    previous_secret_expires_at: datetime | None = None


@dataclass
class WebhookTestDeliveryResult:
    success: bool
    status_code: int | None = None
    response_time_ms: int | None = None
    endpoint_url: str | None = None
    message: str | None = None
    error: str | None = None
    test_payload: dict[str, Any] | None = None


@dataclass
class WebhookAlert:
    """Filter-based webhook subscription (alert), backed by
    ``/api/webhooks/alerts/``.

    The canonical (and only) write surface for webhook subscriptions —
    every delivery is filter-driven; subject-based subscriptions were
    removed in v0.7.0.

    Field notes:
        query_type: Always non-null on current data. Legacy subject-based rows
            (which had null query_type) were purged when the API removed
            subject-based subscriptions.
        filters: Always non-null on current data; the API stores
            ``filter_definition`` as non-nullable since that removal.
        status: Exactly ``"active"`` or ``"paused"`` — the server serializer
            maps ``is_active=True`` → ``"active"`` and ``False`` → ``"paused"``.
    """

    alert_id: str
    name: str
    query_type: str
    filters: dict[str, Any]
    frequency: str
    cron_expression: str | None
    status: Literal["active", "paused"]
    created_at: datetime | None
    last_checked_at: datetime | None = None
    match_count: int = 0


@dataclass
class ResolveCandidate:
    """A single ranked candidate from /api/resolve/."""

    identifier: str | None = None
    display_name: str | None = None
    match_tier: str | None = None
    extra: dict[str, Any] | None = None


@dataclass
class ResolveResult:
    """Result of POST /api/resolve/ — ranked entity/organization candidates."""

    candidates: list[ResolveCandidate]
    count: int


@dataclass
class ValidateResult:
    """Result of POST /api/validate/ — identifier format validation."""

    result: str  # "valid" | "not_valid" | "low_confidence"
    type: str
    value: str
    errors: list[str] | None = None


class BudgetAccountAnomalySourceRow(TypedDict, total=False):
    """One source record behind a budget-account source anomaly.

    Every key is optional and any value may be ``None``.
    """

    fiscal_period: int | None
    piid: str | None
    parent_piid: str | None
    tas: str | None
    reporting_agency_id: str | None
    transaction_obligated_amount: float | str | None
    file_c_source: str | None


class BudgetAccountAnomalySource(TypedDict, total=False):
    """Where a budget-account source anomaly was found.

    Every key is optional and any value may be ``None``.
    """

    dataset: str | None
    fiscal_year: int | None
    rows: list[BudgetAccountAnomalySourceRow] | None


class BudgetAccountSourceAnomaly(TypedDict, total=False):
    """One problem found in the source data behind a budget account.

    An element of ``BudgetAccount.source_anomalies``. Every key is optional and
    any value may be ``None``, so read keys with ``.get()``. ``code`` and
    ``action`` are open strings: today ``code`` is one of
    ``contract_exceeds_obligations``, ``assistance_exceeds_obligations`` or
    ``contract_without_obligations``, and ``action`` is ``capped`` or
    ``flagged``, but new values may appear.
    """

    code: str | None
    field: str | None
    bound_field: str | None
    action: str | None
    reported_value: float | str | None
    served_value: float | str | None
    likely_cause: str | None
    affected_fields: list[str] | None
    message: str | None
    source: BudgetAccountAnomalySource | None


@dataclass
class BudgetAccount:
    """Schema definition for BudgetAccount (not used for instances).

    Federal account x fiscal year budget rollup. ``/api/budget/accounts/`` is
    shape-on-demand: which fields appear depends on the ``?shape=`` query param,
    so every field is optional. Mirrors the API ``BudgetAccount`` schema.
    """

    id: int | None = None
    federal_account_symbol: str | None = None
    fiscal_year: int | None = None
    # File A period (1-12) this account-year's figures run through; below 12 the year is partial, and `None` means no File A data.
    data_through_period: int | None = None
    agency_code: str | None = None
    agency_name: str | None = None
    bureau_name: str | None = None
    account_title: str | None = None
    bea_category: str | None = None
    on_off_budget: str | None = None
    subfunction_code: str | None = None
    # ``budgetary`` or ``credit_financing`` today; treat as an open string.
    account_category: str | None = None
    # Lifecycle
    requested_ba: Decimal | None = None
    enacted_ba: Decimal | None = None
    apportioned: Decimal | None = None
    obligated_total: Decimal | None = None
    outlayed_total: Decimal | None = None
    unobligated_balance: Decimal | None = None
    # Contract / assistance / unlinked breakdown
    contract_obligated: Decimal | None = None
    contract_outlayed: Decimal | None = None
    n_contracts: int | None = None
    n_unique_contract_recipients: int | None = None
    assistance_obligated: Decimal | None = None
    assistance_outlayed: Decimal | None = None
    n_grants: int | None = None
    n_unique_grant_recipients: int | None = None
    unlinked_obligated: Decimal | None = None
    contract_share_of_obligated: Decimal | None = None
    contract_share_of_obligated_capped: Decimal | None = None
    contract_share_capped_flag: bool | None = None
    assistance_share_of_obligated: Decimal | None = None
    assistance_share_of_obligated_capped: Decimal | None = None
    assistance_share_capped_flag: bool | None = None
    # Problems found in the source data; ``[]`` when there are none.
    source_anomalies: list[BudgetAccountSourceAnomaly] | None = None
    # Forward-look
    next_year_requested_ba: Decimal | None = None
    ba_growth_next_year: Decimal | None = None
    ba_growth_next_year_pct: Decimal | None = None
    # Ratios
    enacted_to_requested_pct: Decimal | None = None
    enacted_to_requested_pct_capped: Decimal | None = None
    enacted_to_requested_pct_capped_flag: bool | None = None
    apportioned_to_enacted_pct: Decimal | None = None
    apportioned_to_enacted_pct_capped: Decimal | None = None
    apportioned_to_enacted_pct_capped_flag: bool | None = None
    obligated_to_apportioned_pct: Decimal | None = None
    obligated_to_apportioned_pct_capped: Decimal | None = None
    obligated_to_apportioned_pct_capped_flag: bool | None = None
    obligated_to_enacted_pct: Decimal | None = None
    obligated_to_enacted_pct_capped: Decimal | None = None
    obligated_to_enacted_pct_capped_flag: bool | None = None
    outlayed_to_obligated_pct: Decimal | None = None
    outlayed_to_obligated_pct_capped: Decimal | None = None
    outlayed_to_obligated_pct_capped_flag: bool | None = None
    unobligated_pct: Decimal | None = None
    # Trends
    enacted_ba_yoy_pct: Decimal | None = None
    obligated_yoy_pct: Decimal | None = None
    contract_obligated_yoy_pct: Decimal | None = None
    enacted_ba_5yr_cagr: Decimal | None = None
    contract_obligated_5yr_cagr: Decimal | None = None
    # Request-vs-actual
    requested_contractual_services: Decimal | None = None
    requested_personnel_share: Decimal | None = None
    actual_vs_requested_contract: Decimal | None = None
    actual_vs_requested_contract_capped: Decimal | None = None
    actual_vs_requested_contract_capped_flag: bool | None = None
    # Provenance + narrative
    appendix_pdf_url: str | None = None
    account_narrative_excerpt: str | None = None
    top_contract_recipients: list[str] | None = None
    top_grant_recipients: list[str] | None = None
    created: datetime | None = None
    modified: datetime | None = None


class DibbsRfq:
    """Schema definition for DibbsRfq (not used for instances).

    DLA DIBBS request-for-quote solicitations at ``/api/dibbs/rfqs/``. Shape-on-demand,
    so every field is optional. ``is_open`` is derived at query time from
    ``return_by_date``, so it is not filterable as a stored field — use the ``open``
    filter instead. See https://tango.makegov.com/docs/api-reference/dibbs.md.
    """

    uuid: str | None = None
    solicitation: str | None = None
    solicitation_formatted: str | None = None
    nsn: str | None = None
    part_number: str | None = None
    nomenclature: str | None = None
    purchase_request: str | None = None
    quantity: int | None = None
    unit_of_issue: str | None = None
    issue_date: str | None = None
    return_by_date: str | None = None
    status_code: str | None = None
    set_aside: str | None = None
    is_open: bool | None = None
    document_url: str | None = None
    organization: dict[str, Any] | None = None
    # Parsed from the solicitation document; Small plan and above. `text.extracted_text` is served on retrieve only.
    details: dict[str, Any] | None = None
    approved_sources: list[dict[str, Any]] | None = None
    reference_drawings: list[dict[str, Any]] | None = None
    procurement_history: list[dict[str, Any]] | None = None
    text: dict[str, Any] | None = None


class DibbsRfp:
    """Schema definition for DibbsRfp (not used for instances).

    DLA DIBBS request-for-proposal solicitations at ``/api/dibbs/rfps/``.
    Shape-on-demand, so every field is optional. ``is_open`` is derived at query time
    from ``closes_date`` — use the ``open`` filter to select on it.
    See https://tango.makegov.com/docs/api-reference/dibbs.md.
    """

    uuid: str | None = None
    solicitation: str | None = None
    nsn: str | None = None
    part_number: str | None = None
    nomenclature: str | None = None
    buyer_code: str | None = None
    issued_date: str | None = None
    closes_date: str | None = None
    is_open: bool | None = None
    document_url: str | None = None
    tech_docs_url: str | None = None
    organization: dict[str, Any] | None = None


class DibbsAward:
    """Schema definition for DibbsAward (not used for instances).

    DLA DIBBS awards at ``/api/dibbs/awards/``. Shape-on-demand, so every field is
    optional.

    WARNING: ``total_contract_price`` is the *order* total repeated on every line
    item of the award — never sum it across rows, or you will multiply the value by
    the line-item count. See
    https://tango.makegov.com/docs/api-reference/dibbs.md.
    """

    uuid: str | None = None
    award_number: str | None = None
    delivery_order_number: str | None = None
    delivery_order_counter: int | None = None
    solicitation: str | None = None
    purchase_request: str | None = None
    nsn: str | None = None
    part_number: str | None = None
    nomenclature: str | None = None
    awardee_cage: str | None = None
    award_date: str | None = None
    posted_date: str | None = None
    last_mod_posting_date: str | None = None
    total_contract_price: str | None = None
    total_contract_price_text: str | None = None
    awardee: dict[str, Any] | None = None
    organization: dict[str, Any] | None = None


class Exclusion:
    """Schema definition for Exclusion (not used for instances).

    SAM.gov exclusion (debarment) records at ``/api/exclusions/``. Shape-on-demand,
    so every field is optional. ``is_currently_excluded`` is derived at query time
    from the activate/termination dates — use the ``active`` filter to select on it.
    See https://tango.makegov.com/docs/api-reference/exclusions.md.
    """

    exclusion_key: str | None = None
    classification_type: str | None = None
    exclusion_type: str | None = None
    exclusion_program: str | None = None
    display_name: str | None = None
    entity_name: str | None = None
    entity_uei: str | None = None
    uei: str | None = None
    cage_code: str | None = None
    npi: str | None = None
    ct_code: str | None = None
    prefix: str | None = None
    first_name: str | None = None
    middle_name: str | None = None
    last_name: str | None = None
    suffix: str | None = None
    excluding_agency_code: str | None = None
    excluding_agency_name: str | None = None
    activate_date: str | None = None
    termination_date: str | None = None
    termination_type: str | None = None
    create_date: str | None = None
    update_date: str | None = None
    delisted_at: str | None = None
    is_currently_excluded: bool | None = None
    is_fascsa_order: bool | None = None
    additional_comments: str | None = None
    evs_investigation_status: str | None = None
    dnb_open_data: str | None = None
    primary_address: dict[str, Any] | None = None
    secondary_address: dict[str, Any] | None = None
    more_locations: Any | None = None
    references: Any | None = None
    vessel_call_sign: str | None = None
    vessel_flag: str | None = None
    vessel_grt: str | None = None
    vessel_owner: str | None = None
    vessel_tonnage: str | None = None
    vessel_type: str | None = None


class SbirTopic:
    """Schema definition for SbirTopic (not used for instances).

    SBIR/STTR topics at ``/api/sbir/topics/``. Shape-on-demand, so every field is
    optional. ``listed_open`` reflects the source listing rather than a computed
    window. See https://tango.makegov.com/docs/api-reference/sbir.md.
    """

    topic_id: str | None = None
    topic_node_id: str | None = None
    topic_number: str | None = None
    title: str | None = None
    description: str | None = None
    agency: str | None = None
    activity: str | None = None
    year: int | None = None
    solicitation_number: str | None = None
    cycle_name: str | None = None
    solicitation_status: str | None = None
    release_date: str | None = None
    open_date: str | None = None
    close_date: str | None = None
    due_dates_text: str | None = None
    listed_open: bool | None = None
    topic_url: str | None = None
    official_solicitation_url: str | None = None
    doc_source: str | None = None
    source_last_updated: str | None = None
    solicitation: dict[str, Any] | None = None
    opportunity: dict[str, Any] | None = None
    grant: dict[str, Any] | None = None


class SbirSolicitation:
    """Schema definition for SbirSolicitation (not used for instances).

    DoD DSIP SBIR/STTR solicitations at ``/api/sbir/solicitations/``. Shape-on-demand,
    so every field is optional. See
    https://tango.makegov.com/docs/api-reference/sbir.md.
    """

    solicitation_id: str | None = None
    solicitation_number: str | None = None
    solicitation_cycle_id: str | None = None
    title: str | None = None
    program: str | None = None
    activity: str | None = None
    cycle: str | None = None
    cycle_name: str | None = None
    solicitation_status: str | None = None
    out_of_cycle: bool | None = None
    year: int | None = None
    start_date: str | None = None
    end_date: str | None = None
    sol_download_url: str | None = None
    source_last_updated: str | None = None
    topics: list[dict[str, Any]] | None = None
    documents: list[dict[str, Any]] | None = None


class SledOpportunity:
    """Schema definition for SledOpportunity (not used for instances).

    State, local and education solicitations at ``/api/sled/opportunities/``.
    Shape-on-demand, so every field is optional. See
    https://tango.makegov.com/docs/api-reference/sled.md.

    Two behaviors have no federal equivalent. ``status`` is Tango-derived and
    refreshed every fifteen minutes; ``source_status`` is the portal's own word,
    frozen at last capture, and most of what it calls open has a passed deadline
    — so never filter liveness on it. And a list request that passes neither
    ``status`` nor ``active`` returns open solicitations only, while a detail
    request returns the solicitation whatever its status.

    ``snippet`` is present only under ``search=``, and only on rows that matched
    on their description; a title-or-agency match carries none.

    Searching document text and reading it are separate: ``search=`` matches
    inside attachment text on every plan and returns no fragment of it, while
    ``attachments(extracted_text)`` serves the body on a Small plan or above.

    ``delisted_at`` is when a portal dropped the solicitation from its listing before its deadline, which is the reading behind ``status_reason="delisted"``; it is null when the solicitation was never delisted or has been seen again since.

    ``meta(jurisdiction_declared)`` is a boolean saying whether the source stated the jurisdiction level itself; ``False`` means Tango classified it from the issuer's name.
    """

    opportunity_id: str | None = None
    solicitation_number: str | None = None
    solicitation_type: str | None = None
    solicitation_type_source: str | None = None
    title: str | None = None
    description: str | None = None
    state: str | None = None
    jurisdiction: str | None = None
    agency: str | None = None
    status: str | None = None
    status_reason: str | None = None
    delisted_at: str | None = None
    status_computed_at: str | None = None
    source_status: str | None = None
    source_url: str | None = None
    posted_date: str | None = None
    response_deadline: str | None = None
    response_deadline_original: str | None = None
    bid_opening_date: str | None = None
    bid_opening_raw: str | None = None
    category_codes: list[Any] | None = None
    has_documents: bool | None = None
    first_seen_at: str | None = None
    last_seen_at: str | None = None
    last_change_seen_at: str | None = None
    modified: str | None = None
    snippet: str | None = None
    organization: dict[str, Any] | None = None
    contact: dict[str, Any] | None = None
    meta: dict[str, Any] | None = None
    # Each entry carries document metadata and extraction stats. `extracted_text`
    # — the body — needs a Small plan, is served ONLY when named explicitly, and
    # its key is absent rather than null when it is not being served.
    attachments: list[dict[str, Any]] | None = None
    # Each entry's `changes` needs a Small plan; below it the key is absent rather than null.
    revisions: list[dict[str, Any]] | None = None
    raw: dict[str, Any] | None = None


class SledRevisionChanges(ShapedModel):
    """A SLED revision's `changes`: each field that moved, keyed by name, and no other, so read one that may not have moved with `.get()`.

    A text field, a date, and `category_codes` each hold `from` and `to` (read them as `changes["title"]["from"]`, since `from` is a keyword); `description` holds its text, or a `{truncated, length}` record when it ran past 500 characters; `files` holds the `added`, `removed`, and `replaced` paths.
    """

    _sparse = True

    title: ShapedModel | None
    description: ShapedModel | None
    source_status: ShapedModel | None
    due_date: ShapedModel | None
    posted_date: ShapedModel | None
    category_codes: ShapedModel | None
    agency: ShapedModel | None
    contact_name: ShapedModel | None
    contact_email: ShapedModel | None
    contact_phone: ShapedModel | None
    solicitation_number: ShapedModel | None
    files: ShapedModel | None


class SledOpportunityRevision(ShapedModel):
    """One observed change to a SLED solicitation: a row of `/api/sled/opportunities/{opportunity_id}/revisions/`, a dict with typed attribute access.

    `observed_at` is the scrape that saw the change, not the date the agency made it, so `kind` is Tango's inference from the diff on about 95% of revisions and `source_declared` is true only where a portal's own amendment marker moved.
    `changes` (each changed field's before and after) needs a Small plan or above and reads `None` otherwise; `changed_fields` names what moved at every plan.
    Every key the API sends is kept.
    """

    observed_at: datetime | None
    sequence: int | None
    kind: str | None
    changed_fields: list[str] | None
    changes: SledRevisionChanges | None
    source_declared: bool | None


class SledForecast:
    """Schema definition for SledForecast (not used for instances).

    Planned state procurements at ``/api/sled/forecasts/``. Shape-on-demand, so
    every field is optional. See
    https://tango.makegov.com/docs/api-reference/sled.md.

    Forecasts carry no liveness at all: there is no deadline to have passed, so
    there is no ``status`` field and no ``active`` filter.
    ``estimated_advertisement_date`` is the START of the published quarter rather
    than a posting date, and ``estimated_advertisement_raw`` keeps the portal's
    own words.
    """

    forecast_id: str | None = None
    state: str | None = None
    agency: str | None = None
    title: str | None = None
    description: str | None = None
    estimated_advertisement_date: str | None = None
    estimated_advertisement_raw: str | None = None
    procurement_category: str | None = None
    procurement_method: str | None = None
    contract_term: str | None = None
    contract_number: str | None = None
    incumbent_name: str | None = None
    mbe_dbe_goal: str | None = None
    delivery_location: str | None = None
    source_url: str | None = None
    source_status: str | None = None
    has_documents: bool | None = None
    first_seen_at: str | None = None
    last_seen_at: str | None = None
    modified: str | None = None
    organization: dict[str, Any] | None = None
    contact: dict[str, Any] | None = None
    estimated_value: dict[str, Any] | None = None
    raw: dict[str, Any] | None = None


class ContractAppeal:
    """Schema definition for ContractAppeal (not used for instances).

    Contract Disputes Act appeal decisions at ``/api/contract_appeals/``, from the
    Civilian Board of Contract Appeals (CBCA) and the Armed Services Board of
    Contract Appeals (ASBCA). These are appeals of a contracting officer's
    decision, not bid protests — protests live at ``/api/protests/``.
    Shape-on-demand, so every field is optional.

    One row is one decision as the board's own listing publishes it, so several
    fields describe the listing rather than the dispute. ``listed`` goes false
    once the board's newest listing stops carrying the decision; the row itself is
    kept, never dropped. ``docket_numbers`` holds the dockets with the board
    prefix stripped (``3288-R``, ``59116``) and a consolidated appeal carries
    several, while ``docket_raw`` keeps the listing's own text.

    ``decision_text`` is the extracted decision body and needs an Enterprise plan.
    Below that tier the key is ABSENT rather than null, so read it with ``.get()``.
    Searching that text is free at every plan: ``search=`` matches inside it and
    returns no fragment of it.
    """

    uuid: str | None = None
    board: str | None = None
    docket_numbers: list[str] | None = None
    docket_source: str | None = None
    docket_raw: str | None = None
    decision_date: date | None = None
    decision_date_raw: str | None = None
    decision_date_repaired: bool | None = None
    appellant: str | None = None
    judge: str | None = None
    decision_type: str | None = None
    decision_type_raw: str | None = None
    url: str | None = None
    document_id: str | None = None
    listing_url: str | None = None
    listing_year: int | None = None
    first_listed_at: datetime | None = None
    listed: bool | None = None
    text_status: str | None = None
    text_char_count: int | None = None
    decision_text: str | None = None


class FederalRegisterDocument:
    """Schema definition for FederalRegisterDocument (not used for instances).

    Federal Register documents at ``/api/federal_register/``: rules, proposed rules, notices and presidential documents published since 1994.
    Shape-on-demand, so every field is optional.

    A document is identified by ``uuid``.
    ``document_number`` alone is not unique: the Federal Register reused some numbers before 2016, so ``document_number=`` can match more than one document.

    ``agencies``, ``cfr_references``, ``dockets`` and ``topics`` are the Federal Register's own structures, served as published.
    ``full_text`` can run to several MB, so it is available on the detail endpoint only and only when named in ``shape``.
    """

    uuid: str | None = None
    document_number: str | None = None
    publication_date: date | None = None
    citation: str | None = None
    title: str | None = None
    type: str | None = None
    subtype: str | None = None
    abstract: str | None = None
    action: str | None = None
    dates: str | None = None
    comments_close_on: date | None = None
    effective_on: date | None = None
    signing_date: date | None = None
    start_page: int | None = None
    end_page: int | None = None
    page_length: int | None = None
    volume: int | None = None
    significant: bool | None = None
    toc_doc: str | None = None
    toc_subject: str | None = None
    correction_of: str | None = None
    corrections: list[str] | None = None
    disposition_notes: str | None = None
    executive_order_notes: str | None = None
    executive_order_number: str | None = None
    presidential_document_number: str | None = None
    proclamation_number: str | None = None
    not_received_for_publication: str | None = None
    comment_url: str | None = None
    regulations_dot_gov_url: str | None = None
    html_url: str | None = None
    body_html_url: str | None = None
    pdf_url: str | None = None
    public_inspection_pdf_url: str | None = None
    raw_text_url: str | None = None
    agencies: list[dict[str, Any]] | None = None
    cfr_references: list[dict[str, Any]] | None = None
    dockets: list[dict[str, Any]] | None = None
    docket_ids: list[str] | None = None
    topics: list[str] | None = None
    regulation_id_numbers: list[str] | None = None
    regulation_id_number_info: dict[str, Any] | None = None
    regulations_dot_gov_info: dict[str, Any] | None = None
    full_text: str | None = None


class AssistanceRecipient:
    """Schema definition for AssistanceRecipient (not used for instances).

    An assistance award's ``recipient``: Tango's shared recipient record, shaped like an entity.
    Every assistance recipient has one, including the many with no UEI; for a recipient with a UEI, ``uuid`` is the entity's own UUID.
    ``business_types`` is a list of ``{code, description}`` in USAspending's recipient-type codes, not SAM.gov's.
    """

    uuid: str | None = None
    uei: str | None = None
    duns: str | None = None
    legal_business_name: str | None = None
    legal_business_name_raw: str | None = None
    county: str | None = None
    congressional_district: str | None = None
    congressional_district_original: str | None = None
    highest_owner: dict[str, Any] | None = None
    business_types: list[dict[str, Any]] | None = None


class AssistanceTransaction(ShapedModel):
    """One action on an assistance award: a row of the `/transactions/` sub-route, a dict with typed attribute access.

    Every key the API sends is kept; the ones named here are parsed (`Decimal` amounts, `date` and `datetime` values) and read `None` when absent.

    Also the schema of the `transactions` expansion on `AssistanceAward`.
    """

    key: str | None
    modification_number: str | None
    transaction_date: date | None
    action_type: str | None
    assistance_type_code: str | None
    correction_delete_indicator: str | None
    cfda_number: str | None
    obligated: Decimal | None
    pragmatic_obligations: Decimal | None
    non_federal_funding_amount: Decimal | None
    indirect_cost_federal_share_amount: Decimal | None
    face_value_of_loan: Decimal | None
    loan_subsidy_cost: Decimal | None
    award_amount_basis: str | None
    award_recipient_basis: str | None
    action_date_fiscal_year: int | None
    last_modified_date: datetime | None
    initial_report_date: datetime | None


class AssistanceAwardListing(ShapedModel):
    """An assistance award's money under one assistance listing (CFDA) program: a row of the `/listings/` sub-route, a dict with typed attribute access.

    Every key the API sends is kept; the ones named here are parsed (`Decimal` amounts, `date` values) and read `None` when absent.

    Also the schema of the `listings` expansion on `AssistanceAward`.
    """

    cfda_number: str | None
    is_primary: bool | None
    obligated: Decimal | None
    pragmatic_obligations: Decimal | None
    non_federal_funding_amount: Decimal | None
    indirect_cost_federal_share_amount: Decimal | None
    face_value_of_loan: Decimal | None
    loan_subsidy_cost: Decimal | None
    transactions_count: int | None
    first_action_date: date | None
    last_action_date: date | None


class AwardTransaction(ShapedModel):
    """One action on an award, a dict with typed attribute access: a row of a contract's or IDV's `/transactions/` sub-route, or of an award's `transactions`.

    `action_type` is the action's `{code, description}`, or its bare code where the API sends only that.
    A bare `transactions` leaf, such as an IDV's `awards(key,transactions)`, sends the stored snapshot, which also fills the fields after `action_type`; the sub-routes and the `transactions(...)` expand send only the first five.
    Every key the API sends is kept.
    """

    modification_number: str | None
    transaction_date: date | None
    obligated: Decimal | None
    description: str | None
    action_type: ShapedModel | str | None
    transaction_number: str | None
    created_by: str | None
    created_date: date | None
    last_modified_by: str | None
    last_modified_date: datetime | None
    current_completion_date: date | None
    ultimate_completion_date: date | None
    last_date_to_order: date | None
    base_and_all_options_value: Decimal | None
    base_and_exercised_options_value: Decimal | None
    total_estimated_order_value: Decimal | None
    non_governmental_dollars: Decimal | None
    undefinitized_action: str | None
    contingency_humanitarian_or_peacekeeping_operation: str | None
    purchase_card_as_payment_method: bool | None
    domestic_or_foreign_entity: str | None
    approved_by: str | None
    approval_date: date | None
    status: str | None
    closed_status: bool | None
    closed_by: str | None
    closed_date: date | None


class BudgetAccountQuarter(ShapedModel):
    """One Treasury Account Symbol in one quarter: a row of a budget account's `/quarters/` sub-route, a dict with typed attribute access."""

    tas: str | None
    quarter: int | None
    period: str | None
    obligated_quarterly: Decimal | None
    outlayed_quarterly: Decimal | None
    obligated_cumulative: Decimal | None
    outlayed_cumulative: Decimal | None
    quarterly_source: str | None


class BudgetFlowRecipient(ShapedModel):
    """The recipient a budget account's `/recipients/` row names."""

    uei: str | None
    legal_business_name: str | None
    dba_name: str | None


class BudgetFlowContract(ShapedModel):
    """One contract behind a budget flow row; `period_of_performance` holds its `start_date`, `current_end_date`, and `ultimate_completion_date`."""

    key: str | None
    piid: str | None
    award_date: date | None
    naics_code: str | None
    psc_code: str | None
    obligated: Decimal | None
    period_of_performance: ShapedModel | None


class BudgetFlowAccount(ShapedModel):
    """The budget account context of an entity's `/budget-flows/` row."""

    account_title: str | None
    agency_code: str | None
    agency_name: str | None
    bureau_name: str | None
    bea_category: str | None
    enacted_ba: Decimal | None
    obligated_total: Decimal | None
    contract_share_of_obligated_capped: Decimal | None


class BudgetAccountRecipient(ShapedModel):
    """One funding office and recipient of a budget account: a row of its `/recipients/` sub-route, a dict with typed attribute access.

    `contracts` holds the largest contracts behind the row; when it was cut short, `contracts_truncated` is true and `piids` lists every PIID.
    """

    funding_organization_id: str | None
    recipient_id: str | None
    contract_obligated: Decimal | None
    contract_outlayed: Decimal | None
    n_contracts: int | None
    piids: list[str] | None
    contracts_truncated: bool | None
    funding_office: ShapedModel | None
    recipient: BudgetFlowRecipient | None
    contracts: list[BudgetFlowContract] | None


class EntityBudgetFlow(ShapedModel):
    """One federal account-year that paid an entity: a row of its `/budget-flows/` sub-route, a dict with typed attribute access.

    `contracts` holds the largest contracts behind the row; when it was cut short, `contracts_truncated` is true and `piids` lists every PIID.
    """

    federal_account_symbol: str | None
    fiscal_year: int | None
    funding_organization_id: str | None
    contract_obligated: Decimal | None
    contract_outlayed: Decimal | None
    n_contracts: int | None
    piids: list[str] | None
    contracts_truncated: bool | None
    account: BudgetFlowAccount | None
    funding_office: ShapedModel | None
    contracts: list[BudgetFlowContract] | None


class MetricsRow(ShapedModel):
    """One period of a metrics response; `agency` and `department` come with `group_by`, and `rolling_avg` with `rolling`."""

    year: int | None
    quarter: int | None
    month: int | None
    agency: str | None
    department: str | None
    awards_count: int | None
    awards_obligated: Decimal | None
    subawards_count: int | None
    subawards_obligated: Decimal | None
    rolling_avg: Decimal | None


class MetricsResponse(ShapedModel):
    """A NAICS, PSC, or entity metrics response, a dict with typed attribute access.

    The subject is in `naics_code`, `psc_code`, or `recipient`, whichever the route names, and `warning` says when the API skipped rolling averages.
    """

    count: int | None
    description: str | None
    warning: str | None
    naics_code: ShapedModel | None
    psc_code: ShapedModel | None
    recipient: ShapedModel | None
    results: list[MetricsRow] | None


class VersionInfo(ShapedModel):
    """`/api/version/`: the API's contract `version` and its build `date`."""

    version: str | None
    date: str | None


class ApiKey(ShapedModel):
    """One of your API keys, from `list_api_keys()`: a dict with typed attribute access."""

    name: str | None
    key: str | None
    created: datetime | None
    is_active: bool | None


class SledCoverageTotals(ShapedModel):
    """The SLED corpus totals; `by_status` maps each status to its count."""

    opportunities: int | None
    forecasts: int | None
    jurisdictions_covered: int | None
    by_status: dict[str, int] | None


class SledStateCoverage(ShapedModel):
    """One state's SLED coverage; `by_status` maps each of the five statuses to its count, zero included."""

    state: str | None
    total_count: int | None
    by_status: dict[str, int] | None
    jurisdictions: list[str] | None
    last_change_observed_at: datetime | None


class SledCoverage(ShapedModel):
    """`/api/sled/opportunities/coverage/`: when it was built, the corpus totals, and one row per state."""

    generated_at: datetime | None
    totals: SledCoverageTotals | None
    states: list[SledStateCoverage] | None


class AssistanceAward:
    """Schema definition for AssistanceAward (not used for instances).

    Financial-assistance awards from USAspending at ``/api/assistance/grants/``, ``/api/assistance/loans/``, ``/api/assistance/direct_payments/`` and ``/api/assistance/other/``.
    The four endpoints serve the same fields; an award lives under the one its latest action's assistance type belongs to.
    Shape-on-demand, so every field is optional.

    ``key`` is the award's identifier. A retired key (listed in ``former_award_keys``) still resolves to the award that carries it now.
    To compare dollars across the four endpoints, read ``pragmatic_obligations``: the obligation for grants and payments, the subsidy cost for loans.
    ``recipient`` is ``None`` on aggregate and PII-redacted records (``record_type`` ``1`` and ``3``).
    """

    key: str | None = None
    fain: str | None = None
    uri: str | None = None
    award_date: date | None = None
    last_action_date: date | None = None
    last_modified_date: datetime | None = None
    fiscal_year: int | None = None
    assistance_type: dict[str, Any] | None = None
    record_type: str | None = None
    cfda_number: str | None = None
    assistance_listing: dict[str, Any] | None = None
    title: str | None = None
    summary: str | None = None
    purposes_differ: bool | None = None
    obligated: Decimal | None = None
    pragmatic_obligations: Decimal | None = None
    non_federal_funding_amount: Decimal | None = None
    indirect_cost_federal_share_amount: Decimal | None = None
    face_value_of_loan: Decimal | None = None
    loan_subsidy_cost: Decimal | None = None
    insurance_coverage_amount: Decimal | None = None
    award_total_obligated: Decimal | None = None
    award_total_outlayed: Decimal | None = None
    award_total_non_federal_funding: Decimal | None = None
    award_total_face_value_of_loan: Decimal | None = None
    award_total_loan_subsidy_cost: Decimal | None = None
    covid19_obligated: Decimal | None = None
    covid19_outlayed: Decimal | None = None
    iija_obligated: Decimal | None = None
    iija_outlayed: Decimal | None = None
    transactions_count: int | None = None
    listings_count: int | None = None
    assistance_types_count: int | None = None
    award_amount_basis: str | None = None
    award_recipient_basis: str | None = None
    business_funds_indicator: str | None = None
    disaster_emergency_fund_codes: str | None = None
    funding_opportunity_number: str | None = None
    funding_opportunity_goals_text: str | None = None
    sai_number: str | None = None
    former_award_keys: list[str] | None = None
    treasury_accounts_funding_this_award: str | None = None
    federal_accounts_funding_this_award: str | None = None
    object_classes_funding_this_award: str | None = None
    program_activities_funding_this_award: str | None = None
    awarding_office: OrganizationOfficePayload | None = None
    funding_office: OrganizationOfficePayload | None = None
    recipient: AssistanceRecipient | None = None
    recipient_address: dict[str, Any] | None = None
    place_of_performance: dict[str, Any] | None = None
    period_of_performance: dict[str, Any] | None = None
    officers: dict[str, Any] | None = None
    obligations_by_fiscal_year: list[FiscalYearObligation] | None = None
    listings: list[AssistanceAwardListing] | None = None
    transactions: list[AssistanceTransaction] | None = None


class AwardAnnouncementAwardee:
    """Schema definition for one entry in an award announcement's ``awardees`` (not used for instances).

    ``uei`` is set only where one was resolved: official releases print none.
    ``small_business`` is never set on a generated announcement.
    """

    name: str | None = None
    uei: str | None = None
    location: str | None = None
    small_business: bool | None = None


class AwardAnnouncement:
    """Schema definition for AwardAnnouncement (not used for instances).

    Federal award announcements at ``/api/news/award_announcements/`` (Tango API 5.14.0), from two sources named on every row in ``source``.
    Shape-on-demand, so every field is optional.

    ``official_release`` rows are the awards of $7.5 million or more in the Department of War's daily contracts release, with the text as published.
    ``makegov_generated`` rows cover new civilian IDVs of $25 million or more and every new OTA and OT IDV.
    MakeGov writes them from FPDS data with a language model, and they are not government text.

    ``text`` is left out of the list default because a release paragraph can run past 16,000 characters; name it in ``shape`` to get it on a list.
    ``amount`` is the announced dollar value and ``value_kind`` says what kind of value it is, e.g. ``ceiling`` or ``face_value``.
    ``corrections`` is the history of corrections applied to an official paragraph, in publish order, as DoD published them.
    """

    uuid: str | None = None
    source: str | None = None
    source_name: str | None = None
    source_url: str | None = None
    source_record_id: str | None = None
    published_date: date | None = None
    award_date: date | None = None
    title: str | None = None
    text: str | None = None
    amount: Decimal | None = None
    value_kind: str | None = None
    obligated_at_award: Decimal | None = None
    action_type: str | None = None
    announcement_type: str | None = None
    award_kind: str | None = None
    awardee_count: int | None = None
    piids: list[str] | None = None
    award_uuids: list[str] | None = None
    civilian: bool | None = None
    component: str | None = None
    contracting_activity: str | None = None
    is_modification: bool | None = None
    is_multiple_award: bool | None = None
    corrections: list[dict[str, Any]] | None = None
    is_withdrawn: bool | None = None
    awardees: list[AwardAnnouncementAwardee] | None = None
    organization: dict[str, Any] | None = None


class EbuyAttachment:
    """Schema definition for one entry in an eBuy request's ``attachments`` (not used for instances).

    ``is_link=True`` means the entry is an outbound URL in ``doc_path`` with no stored document behind it, so ``get_ebuy_attachment_url()`` raises ``TangoAttachmentLinkError`` for it.

    ``extracted_text`` (Tango API 5.9.1) is the text extracted from the attachment's document.
    It must be named, e.g. ``attachments(doc_seq_num,doc_name,extracted_text)``, because neither the default response nor ``attachments(*)`` includes it.
    An attachment with no text (a link, an empty scan, or a document not yet extracted) omits the key from the API response rather than returning null; the SDK's shaped result reads that as ``None``.
    """

    doc_seq_num: int | None = None
    doc_name: str | None = None
    doc_type: int | None = None
    doc_path: str | None = None
    is_link: bool | None = None
    doc_session_date: datetime | None = None
    extracted_text: str | None = None


class EbuyRequest:
    """Schema definition for EbuyRequest (not used for instances).

    GSA eBuy requests (RFQs, RFPs, RFIs) at ``/api/ebuy/requests/``, keyed by ``rfq_id``.
    Shape-on-demand, so every field is optional.

    The resource is scoped to your account: you see only requests posted under the GSA schedule contracts linked to it.

    ``status`` is frozen at the last state the request was seen in.
    Only currently-active requests are carried, so a request that closes stops appearing rather than getting a final row, and ``Open`` means "open the last time it was seen".
    Read ``last_seen`` for staleness.

    ``buyer_agency_code`` and some other buyer and contact fields are sparse on older requests.
    The contract number a request was posted under is never returned.
    """

    rfq_id: str | None = None
    request_type: str | None = None
    title: str | None = None
    description: str | None = None
    schedule: str | None = None
    sin: str | None = None
    status: str | None = None
    buyer_name: str | None = None
    buyer_agency: str | None = None
    buyer_agency_code: str | None = None
    buyer_email: str | None = None
    buyer_user_id: str | None = None
    reference_number: str | None = None
    award_method: str | None = None
    contract_type: str | None = None
    commercial_type: str | None = None
    follow_on: bool | None = None
    source_sought: bool | None = None
    issue_date: datetime | None = None
    close_date: datetime | None = None
    cancel_date: datetime | None = None
    last_mod_date: datetime | None = None
    pop_start_date: datetime | None = None
    pop_end_date: datetime | None = None
    oco_name: str | None = None
    oco_title: str | None = None
    oco_agency: str | None = None
    oco_phone: str | None = None
    oco_aac: str | None = None
    ocs_name: str | None = None
    ocs_title: str | None = None
    ocs_agency: str | None = None
    ocs_phone: str | None = None
    ocs_aac: str | None = None
    amendment_count: int | None = None
    mod_version: int | None = None
    qa_document_count: int | None = None
    attachment_count: int | None = None
    link_count: int | None = None
    amendments: list[dict[str, Any]] | None = None
    line_items: list[dict[str, Any]] | None = None
    addresses: list[dict[str, Any]] | None = None
    detail_fetched: bool | None = None
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    organization: dict[str, Any] | None = None
    attachments: list[EbuyAttachment] | None = None


@dataclass
class EbuyAccess:
    """Result of ``GET /api/ebuy/access/``: whether your account can read eBuy requests.

    ``list_ebuy_requests()`` returns an empty page, not an error, when no contract is linked, so this is how to tell "no access" from "no matches".
    """

    enabled: bool
    reason: Literal["tier_required", "no_contract_grant"] | None
    contracts: list[str]


def _parse_api_datetime(field_name: str, value: Any) -> datetime | None:
    """An ISO 8601 timestamp from the API as a `datetime`, `None` when null or empty; any other value raises rather than vanish."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
    raise ModelInstantiationError(
        f"`{field_name}` is not an ISO 8601 timestamp: {value!r}",
        field_name=field_name,
        expected_type=datetime,
        actual_value=value,
    )


@dataclass
class EbuyOpportunity:
    """One row of the eBuy listing in `list_opportunities()`, returned when `domain` includes `"ebuy"`.

    The API ignores `shape` for these rows and sends every field below on each one; any field but `domain` can be `None`.
    `posted_at` and `closes_at` are parsed to `datetime`; a value that isn't a timestamp raises `ModelInstantiationError`.
    Keys this class doesn't name land in `extra`, so a field the API adds later is still readable.
    """

    domain: str
    request_id: str | None = None
    request_type: str | None = None
    title: str | None = None
    description: str | None = None
    set_aside_type: str | None = None
    contract_type: str | None = None
    award_method: str | None = None
    reference_number: str | None = None
    buyer_name: str | None = None
    buyer_department: str | None = None
    buyer_agency: str | None = None
    posted_at: datetime | None = None
    closes_at: datetime | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "EbuyOpportunity":
        """Build one from a row as the API sent it."""
        named = {f.name for f in fields(cls)} - {"extra"}
        return cls(
            domain=data["domain"],
            request_id=data.get("request_id"),
            request_type=data.get("request_type"),
            title=data.get("title"),
            description=data.get("description"),
            set_aside_type=data.get("set_aside_type"),
            contract_type=data.get("contract_type"),
            award_method=data.get("award_method"),
            reference_number=data.get("reference_number"),
            buyer_name=data.get("buyer_name"),
            buyer_department=data.get("buyer_department"),
            buyer_agency=data.get("buyer_agency"),
            posted_at=_parse_api_datetime("posted_at", data.get("posted_at")),
            closes_at=_parse_api_datetime("closes_at", data.get("closes_at")),
            extra={key: value for key, value in data.items() if key not in named},
        )


@dataclass
class PaginatedResponse[T]:
    """Paginated API response

    Generic container for paginated list responses from the Tango API.
    The results list contains dynamically generated model instances based
    on the shape parameter used in the API request.

    Attributes:
        count: Total number of results available
        next: URL for the next page of results (None if last page)
        previous: URL for the previous page of results (None if first page)
        results: List of result items (type depends on shape parameter)
        cursor: Cursor token for cursor-based pagination (None if not available)
        meta: Response-level metadata the API attached to this page, when present.
            Currently carries agency-filter diagnostics: ``resolved_filters`` maps each agency filter to the organizations its ``|``-separated tokens resolved to (or ``None``), and ``warnings`` lists human-readable notes about tokens that were dropped or matched loosely.
            Each ``resolved_filters`` entry that resolved also carries ``matched_by`` (Tango API 5.9.0+), saying how the token matched: ``"key"`` (an organization UUID), ``"code"`` (a 3-digit CGAC or 4-digit FPDS code), ``"name"`` (the organization's name, including a department's everyday name, a spelling variant or a rename), ``"alias"`` (an abbreviation or the organization's own alias) or ``"fuzzy"`` (a looser text match, worth checking against the resolved ``name``).
            An entry that did not resolve has no ``matched_by``.
            See :meth:`agency_warnings`, :meth:`unresolved_agency_tokens` and :meth:`resolved_agencies`.
        count_type: ``"exact"`` or ``"approximate"``, from the API's ``X-Results-CountType`` header; ``None`` when the endpoint doesn't send it.
            The contract, IDV, opportunity and notice lists can switch to a query-planner estimate past 1,000 matches, which can be well off.
        upstream_warnings: The parts of a combined opportunities listing (`domain="sam,ebuy"`) the API couldn't include in this page, such as `"ebuy: unavailable"`; `None` when the page is complete or the endpoint doesn't send them.

    Examples:
        >>> from tango import TangoClient, ShapeConfig
        >>> client = TangoClient(api_key="your-key")
        >>> response = client.list_contracts(shape=ShapeConfig.CONTRACTS_MINIMAL)
        >>> print(f"Total: {response.count}")
        >>> for contract in response.results:
        ...     print(contract["piid"])
        >>> # Use cursor for next page
        >>> if response.cursor:
        ...     next_response = client.list_contracts(cursor=response.cursor)
    """

    count: int
    next: str | None
    previous: str | None
    results: list[T]
    cursor: str | None = None
    meta: dict[str, Any] | None = None
    count_type: str | None = None
    upstream_warnings: list[str] | None = None

    @property
    def agency_warnings(self) -> list[str]:
        """Warnings the API raised about agency filters on this request.

        Empty when every supplied agency token resolved cleanly. A non-empty list
        means part of the filter did not apply, so a small or empty ``results`` is
        not evidence that no such records exist.

        Examples:
            >>> response = client.list_contracts(awarding_agency="GSA|NOTANAGENCY")
            >>> for warning in response.agency_warnings:
            ...     print(warning)
            Agency filter 'awarding_agency': 'NOTANAGENCY' did not match any organization and was ignored.
        """
        if not self.meta:
            return []
        warnings = self.meta.get("warnings")
        return list(warnings) if isinstance(warnings, list) else []

    @property
    def unresolved_agency_tokens(self) -> dict[str, list[str]]:
        """Agency tokens that matched no organization, keyed by filter name.

        Empty when everything resolved. Use this to fail loudly in a pipeline
        rather than treating a silently-narrowed result set as an answer.

        Examples:
            >>> response = client.list_contracts(awarding_agency="GSA|NOTANAGENCY")
            >>> response.unresolved_agency_tokens
            {'awarding_agency': ['NOTANAGENCY']}
        """
        if not self.meta:
            return {}
        resolved = self.meta.get("resolved_filters")
        if not isinstance(resolved, dict):
            return {}
        dropped: dict[str, list[str]] = {}
        for filter_name, entries in resolved.items():
            if not isinstance(entries, list):
                continue
            tokens = [
                entry["token"]
                for entry in entries
                if isinstance(entry, dict)
                and entry.get("resolved") is None
                and entry.get("token") is not None
            ]
            if tokens:
                dropped[filter_name] = tokens
        return dropped

    @property
    def resolved_agencies(self) -> dict[str, list[dict[str, Any]]]:
        """What each agency token actually resolved to, keyed by filter name.

        Agency resolution is fuzzy, so a token can match an organization the caller
        did not intend and scope the query to that subtree instead. Checking the
        resolved ``name`` is the only way to catch that from the client side — an
        unresolved-token check cannot, because nothing was dropped.

        Examples:
            >>> response = client.list_contracts(awarding_agency="HUD")
            >>> [org["name"] for org in response.resolved_agencies["awarding_agency"]]
            ['Department of Housing and Urban Development']
        """
        if not self.meta:
            return {}
        resolved = self.meta.get("resolved_filters")
        if not isinstance(resolved, dict):
            return {}
        matched: dict[str, list[dict[str, Any]]] = {}
        for filter_name, entries in resolved.items():
            if not isinstance(entries, list):
                continue
            orgs = [
                entry["resolved"]
                for entry in entries
                if isinstance(entry, dict) and isinstance(entry.get("resolved"), dict)
            ]
            if orgs:
                matched[filter_name] = orgs
        return matched


@dataclass
class BudgetAccountPage[T](PaginatedResponse[T]):
    """A page of a budget account's quarters or recipients, with the account-year the API names beside the rows."""

    federal_account_symbol: str | None = None
    fiscal_year: int | None = None


@dataclass
class EntityBudgetFlowPage(PaginatedResponse[EntityBudgetFlow]):
    """A page of an entity's budget flows, with the `uei` and the `fiscal_year` filter (`None` without one) the API names beside the rows."""

    uei: str | None = None
    fiscal_year: int | None = None


class ShapeConfig:
    """Predefined response shape configurations used as defaults for API methods

    These shapes are used as defaults when no shape parameter is provided.
    Users can provide any valid shape string - these are just convenient defaults.
    """

    # Default for list_contracts() and search_contracts()
    CONTRACTS_MINIMAL: Final = (
        "key,piid,award_date,recipient(display_name),description,total_contract_value"
    )

    # Default for list_entities()
    ENTITIES_MINIMAL: Final = "uei,legal_business_name,cage_code,business_types"

    # Default for get_entity()
    ENTITIES_COMPREHENSIVE: Final = (
        "uei,legal_business_name,dba_name,cage_code,"
        "business_types,primary_naics,naics_codes,psc_codes,"
        "email_address,entity_url,description,capabilities,keywords,"
        "physical_address,mailing_address,"
        "federal_obligations(*),congressional_district"
    )

    # Default for list_forecasts()
    FORECASTS_MINIMAL: Final = "id,title,anticipated_award_date,fiscal_year,naics_code,status"

    # Default for list_opportunities()
    OPPORTUNITIES_MINIMAL: Final = (
        "opportunity_id,title,solicitation_number,response_deadline,active"
    )

    # Default for list_notices()
    NOTICES_MINIMAL: Final = "notice_id,title,solicitation_number,posted_date"

    # Default for list_protests()
    PROTESTS_MINIMAL: Final = "case_id,case_number,title,source_system,outcome,filed_date"

    # Default for list_contract_appeals(). Mirrors the API's own list default.
    CONTRACT_APPEALS_MINIMAL: Final = (
        "uuid,board,docket_numbers,decision_date,appellant,judge,decision_type,url"
    )

    # Default for get_contract_appeal(). Mirrors the API's own retrieve default.
    # `decision_text` is left out on purpose: it runs to ~100K characters and
    # needs an Enterprise plan, so naming it by default would make every detail
    # fetch ask for a body most callers cannot read.
    CONTRACT_APPEALS_COMPREHENSIVE: Final = (
        "uuid,board,docket_numbers,decision_date,appellant,judge,decision_type,url,"
        "docket_raw,docket_source,decision_date_repaired,decision_type_raw,"
        "listing_year,first_listed_at,listed,text_status,text_char_count"
    )

    # Default for list_federal_register_documents(). Mirrors the API's own list default.
    FEDERAL_REGISTER_MINIMAL: Final = (
        "uuid,document_number,publication_date,type,subtype,title,abstract,action,"
        "agencies,cfr_references,citation,significant,comments_close_on,effective_on,"
        "html_url,pdf_url"
    )

    # Default for get_federal_register_document(). Mirrors the API's own retrieve default.
    # `full_text` is left out on purpose: it can run to several MB.
    FEDERAL_REGISTER_COMPREHENSIVE: Final = (
        "uuid,document_number,publication_date,type,subtype,title,abstract,action,"
        "agencies,cfr_references,citation,significant,comments_close_on,effective_on,"
        "html_url,pdf_url,dates,signing_date,start_page,end_page,volume,docket_ids,"
        "dockets,regulation_id_numbers,topics,correction_of,corrections,"
        "executive_order_number,presidential_document_number,proclamation_number,"
        "comment_url,regulations_dot_gov_url,raw_text_url,body_html_url"
    )

    # Default for list_award_announcements(). Mirrors the API's own list default. `text` is left out on purpose: a release paragraph can run past 16,000 characters.
    AWARD_ANNOUNCEMENTS_MINIMAL: Final = (
        "uuid,source,source_name,source_url,published_date,award_date,title,amount,"
        "value_kind,action_type,announcement_type,awardee_count,piids,is_modification,"
        "is_multiple_award,is_withdrawn,awardees(*)"
    )

    # Default for get_award_announcement(). Mirrors the API's own retrieve default.
    AWARD_ANNOUNCEMENTS_COMPREHENSIVE: Final = (
        "uuid,source,source_name,source_url,published_date,award_date,title,amount,"
        "value_kind,action_type,announcement_type,awardee_count,piids,is_modification,"
        "is_multiple_award,is_withdrawn,awardees(*),source_record_id,text,obligated_at_award,"
        "award_kind,award_uuids,civilian,component,contracting_activity,corrections,"
        "organization(*)"
    )

    # Default for list_ebuy_requests(). Mirrors the API's own list default.
    EBUY_REQUESTS_MINIMAL: Final = (
        "rfq_id,request_type,title,schedule,sin,status,buyer_name,buyer_agency,"
        "buyer_agency_code,reference_number,issue_date,close_date,attachment_count,"
        "link_count,contains_cui,last_seen"
    )

    # Default for get_ebuy_request(). Mirrors the API's own retrieve default; the attachment fields are named rather than `attachments(*)` so their dates parse. `extracted_text` is left out because document bodies are large and the API serves them only when named.
    EBUY_REQUESTS_COMPREHENSIVE: Final = (
        "rfq_id,request_type,title,description,schedule,sin,status,buyer_name,"
        "buyer_agency,buyer_agency_code,buyer_email,buyer_user_id,reference_number,"
        "award_method,contract_type,commercial_type,follow_on,source_sought,issue_date,"
        "close_date,cancel_date,last_mod_date,pop_start_date,pop_end_date,oco_name,"
        "oco_title,oco_agency,oco_phone,oco_aac,ocs_name,ocs_title,ocs_agency,ocs_phone,"
        "ocs_aac,amendment_count,mod_version,qa_document_count,attachment_count,"
        "link_count,contains_cui,amendments,line_items,addresses,detail_fetched,first_seen,"
        "last_seen,organization(*),"
        "attachments(doc_seq_num,doc_name,doc_type,doc_path,is_link,doc_session_date,"
        "cui_status,cui_marking)"
    )

    # Default for list_dibbs_rfqs()
    DIBBS_RFQS_MINIMAL: Final = (
        "uuid,solicitation,nsn,part_number,nomenclature,quantity,issue_date,return_by_date,is_open"
    )

    # Default for list_dibbs_rfps()
    DIBBS_RFPS_MINIMAL: Final = (
        "uuid,solicitation,nsn,part_number,nomenclature,issued_date,closes_date,is_open"
    )

    # Default for list_dibbs_awards(). total_contract_price is the ORDER total
    # repeated per line item — never sum it across rows.
    DIBBS_AWARDS_MINIMAL: Final = (
        "uuid,award_number,solicitation,nsn,part_number,nomenclature,"
        "awardee_cage,award_date,total_contract_price"
    )

    # Default for list_exclusions()
    EXCLUSIONS_MINIMAL: Final = (
        "exclusion_key,display_name,entity_name,uei,classification_type,exclusion_type,"
        "excluding_agency_name,activate_date,termination_date,is_currently_excluded"
    )

    # Default for list_sbir_topics()
    SBIR_TOPICS_MINIMAL: Final = (
        "topic_id,topic_number,title,agency,activity,year,"
        "solicitation_number,open_date,close_date,listed_open"
    )

    # Default for list_sbir_solicitations()
    SBIR_SOLICITATIONS_MINIMAL: Final = (
        "solicitation_id,solicitation_number,title,program,activity,"
        "cycle_name,solicitation_status,year,start_date,end_date"
    )

    # Default for list_sled_opportunities(). `description` is detail-only on the
    # API (median ~550 chars, tail past 120k), so it is not in the list default.
    SLED_OPPORTUNITIES_MINIMAL: Final = (
        "opportunity_id,solicitation_number,solicitation_type,title,state,"
        "jurisdiction,agency,status,status_reason,delisted_at,posted_date,"
        "response_deadline,source_url,has_documents,first_seen_at,"
        "last_change_seen_at"
    )

    # Default for get_sled_opportunity(). `attachments(*)` deliberately does not
    # pull `attachments(extracted_text)`: the body needs a Small plan and the API
    # only resolves it when a caller names the leaf, so putting it in a default
    # shape would make every detail fetch pay for a document nobody asked to read.
    SLED_OPPORTUNITIES_COMPREHENSIVE: Final = (
        "opportunity_id,solicitation_number,solicitation_type,"
        "solicitation_type_source,title,description,state,jurisdiction,agency,"
        "status,status_reason,delisted_at,status_computed_at,source_status,"
        "source_url,posted_date,response_deadline,response_deadline_original,"
        "bid_opening_date,bid_opening_raw,category_codes,has_documents,"
        "first_seen_at,last_seen_at,last_change_seen_at,"
        "organization(*),contact(*),meta(*),attachments(*),revisions(*)"
    )

    # Default for list_sled_forecasts()
    SLED_FORECASTS_MINIMAL: Final = (
        "forecast_id,state,agency,title,estimated_advertisement_date,"
        "estimated_advertisement_raw,procurement_category,procurement_method,"
        "contract_number,incumbent_name,source_url,estimated_value(*)"
    )

    # Default for get_sled_forecast()
    SLED_FORECASTS_COMPREHENSIVE: Final = (
        "forecast_id,state,agency,title,description,"
        "estimated_advertisement_date,estimated_advertisement_raw,"
        "procurement_category,procurement_method,contract_term,contract_number,"
        "incumbent_name,mbe_dbe_goal,delivery_location,source_url,source_status,"
        "has_documents,first_seen_at,last_seen_at,"
        "organization(*),contact(*),estimated_value(*)"
    )

    # Default for list_grants()
    GRANTS_MINIMAL: Final = "grant_id,opportunity_number,title,status(*),agency_code"

    # Default for list_idvs()
    IDVS_MINIMAL: Final = "key,piid,award_date,recipient(display_name,uei),description,total_contract_value,obligated,idv_type"

    # Default for get_idv()
    IDVS_COMPREHENSIVE: Final = (
        "key,piid,award_date,description,fiscal_year,total_contract_value,obligated,"
        "idv_type,multiple_or_single_award_idv,type_of_idc,period_of_performance(start_date,last_date_to_order),"
        "recipient(display_name,legal_business_name,uei,cage),"
        "awarding_office(*),funding_office(*),place_of_performance(*),parent_award(key,piid),"
        "competition(*),legislative_mandates(*),transactions(*),subawards_summary(*)"
    )

    # Default for list_vehicles()
    VEHICLES_MINIMAL: Final = (
        "uuid,solicitation_identifier,is_synthetic_solicitation,program_acronym,"
        "organization_id,organization,vehicle_type,description,"
        "idv_count,holder_count,order_winner_count,awardee_count,order_count,total_obligated,"
        "vehicle_obligations,vehicle_contracts_value,latest_award_date,"
        "solicitation_title,solicitation_date"
    )

    # Default for get_vehicle()
    VEHICLES_COMPREHENSIVE: Final = (
        "uuid,solicitation_identifier,is_synthetic_solicitation,agency_id,program_acronym,"
        "organization_id,organization(*),vehicle_type,who_can_use,"
        "solicitation_title,solicitation_description,solicitation_date,opportunity_id,"
        "naics_code,psc_code,set_aside,"
        "fiscal_year,award_date,latest_award_date,last_date_to_order,"
        "description,idv_count,holder_count,order_winner_count,awardee_count,order_count,"
        "total_obligated,"
        "vehicle_obligations,vehicle_contracts_value,"
        "type_of_idc,contract_type,metrics(*)"
    )

    # Default for list_vehicle_awardees()
    VEHICLE_AWARDEES_MINIMAL: Final = "uuid,key,piid,award_date,title,order_count,idv_obligations,idv_contracts_value,recipient(display_name,uei)"

    # Default for list_vehicle_orders()
    VEHICLE_ORDERS_MINIMAL: Final = (
        "key,piid,award_date,obligated,total_contract_value,description,recipient(display_name,uei)"
    )

    # Default for list_budget_accounts() / get_budget_account()
    # Mirrors the API's BUDGET_ACCOUNT_DEFAULT_SHAPE.
    BUDGET_ACCOUNTS_MINIMAL: Final = (
        "id,federal_account_symbol,fiscal_year,data_through_period,agency_code,agency_name,"
        "bureau_name,"
        "account_title,bea_category,on_off_budget,subfunction_code,account_category,"
        "requested_ba,enacted_ba,apportioned,obligated_total,outlayed_total,"
        "unobligated_balance,contract_obligated,attribution_status,attribution_confidence,"
        "contract_obligated_estimated,contract_share_of_obligated_capped,"
        "assistance_obligated,obligated_to_apportioned_pct_capped,"
        "obligated_to_enacted_pct_capped,outlayed_to_obligated_pct_capped,"
        "ba_growth_next_year_pct,source_anomalies"
    )

    # Default for list_organizations()
    ORGANIZATIONS_MINIMAL: Final = "key,fh_key,name,level,type,short_name"

    # Default for the list_assistance_* and get_assistance_* methods. Mirrors the API's own default, which list and detail share.
    ASSISTANCE_AWARDS_MINIMAL: Final = (
        "key,fain,uri,award_date,fiscal_year,assistance_type(code,description),"
        "record_type,cfda_number,assistance_listing(number,title),title,"
        "obligated,pragmatic_obligations,face_value_of_loan,loan_subsidy_cost,"
        "awarding_office(*),funding_office(*),recipient(*),place_of_performance(*),"
        "period_of_performance(start_date,current_end_date)"
    )

    # Default for list_otas()
    OTAS_MINIMAL: Final = (
        "key,piid,award_date,recipient(display_name,uei),description,total_contract_value,obligated"
    )

    # Default for list_otidvs()
    OTIDVS_MINIMAL: Final = "key,piid,award_date,recipient(display_name,uei),description,total_contract_value,obligated,idv_type"

    # Default for list_subawards()
    # Note: API does not accept "id" or "amount" in shape (unknown_field). Use only accepted fields.
    SUBAWARDS_MINIMAL: Final = (
        "award_key,prime_recipient(uei,display_name),subaward_recipient(uei,display_name)"
    )

    # Default for list_subgrants(), get_subgrant() and the per-award and per-entity subgrant lists: the subgrant twin of SUBAWARDS_MINIMAL.
    SUBGRANTS_MINIMAL: Final = (
        "award_key,prime_recipient(uei,display_name),subgrant_recipient(uei,display_name)"
    )

    # Default for list_gsa_elibrary_contracts()
    GSA_ELIBRARY_CONTRACTS_MINIMAL: Final = (
        "uuid,contract_number,schedule,active,listed,delisted_on,current_option_period_end_date,"
        "recipient(display_name,uei),idv(key,award_date)"
    )

    # Default for list_itdashboard_investments()
    # Free-tier safe: matches the API's INVESTMENT_LIST_DEFAULT_SHAPE.
    ITDASHBOARD_INVESTMENTS_MINIMAL: Final = (
        "uii,agency_name,bureau_name,investment_title,"
        "type_of_investment,part_of_it_portfolio,updated_time,url,organization(*)"
    )

    # Default for get_itdashboard_investment()
    # Free-tier safe: matches the API's INVESTMENT_RETRIEVE_DEFAULT_SHAPE.
    ITDASHBOARD_INVESTMENTS_COMPREHENSIVE: Final = (
        "uii,agency_code,agency_name,bureau_code,bureau_name,"
        "investment_title,type_of_investment,part_of_it_portfolio,"
        "updated_time,url,organization(*)"
    )
