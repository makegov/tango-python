"""Explicit schema definitions for all Tango resource types

This module provides comprehensive schema definitions for all resource types
that are independent of the dataclass definitions. These schemas are used by
the SchemaRegistry for validation and type generation.

Schemas are aligned with the API reference at https://tango.makegov.com/api/
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from tango.shapes.schema import FieldSchema

# ============================================================================
# NESTED MODEL SCHEMAS
# ============================================================================

OFFICE_SCHEMA: dict[str, FieldSchema] = {
    "agency": FieldSchema(name="agency", type=str, is_optional=False, is_list=False),
    "code": FieldSchema(name="code", type=str, is_optional=False, is_list=False),
    "name": FieldSchema(name="name", type=str, is_optional=True, is_list=False),
}

# Awards endpoints often return a richer office object (awarding/funding office).
AWARD_OFFICE_SCHEMA: dict[str, FieldSchema] = {
    "office_code": FieldSchema(name="office_code", type=str, is_optional=True, is_list=False),
    "office_name": FieldSchema(name="office_name", type=str, is_optional=True, is_list=False),
    "agency_code": FieldSchema(name="agency_code", type=str, is_optional=True, is_list=False),
    "agency_name": FieldSchema(name="agency_name", type=str, is_optional=True, is_list=False),
    "department_code": FieldSchema(
        name="department_code", type=str, is_optional=True, is_list=False
    ),
    "department_name": FieldSchema(
        name="department_name", type=str, is_optional=True, is_list=False
    ),
}

# Canonical 7-key office payload returned by the `organization(...)` shape
# expand on awards, vehicles, forecasts, grants, IT Dashboard, and protests.
# Resolved deterministically from the resource's organization_id.
ORGANIZATION_OFFICE_SCHEMA: dict[str, FieldSchema] = {
    "organization_id": FieldSchema(
        name="organization_id", type=str, is_optional=True, is_list=False
    ),
    "office_code": FieldSchema(name="office_code", type=str, is_optional=True, is_list=False),
    "office_name": FieldSchema(name="office_name", type=str, is_optional=True, is_list=False),
    "agency_code": FieldSchema(name="agency_code", type=str, is_optional=True, is_list=False),
    "agency_name": FieldSchema(name="agency_name", type=str, is_optional=True, is_list=False),
    "department_code": FieldSchema(
        name="department_code", type=str, is_optional=True, is_list=False
    ),
    "department_name": FieldSchema(
        name="department_name", type=str, is_optional=True, is_list=False
    ),
}

PERIOD_OF_PERFORMANCE_IDV_SCHEMA: dict[str, FieldSchema] = {
    "start_date": FieldSchema(name="start_date", type=date, is_optional=True, is_list=False),
    "last_date_to_order": FieldSchema(
        name="last_date_to_order", type=date, is_optional=True, is_list=False
    ),
}

OFFICERS_SCHEMA: dict[str, FieldSchema] = {
    "highly_compensated_officer_1_name": FieldSchema(
        name="highly_compensated_officer_1_name", type=str, is_optional=True, is_list=False
    ),
    "highly_compensated_officer_1_amount": FieldSchema(
        name="highly_compensated_officer_1_amount", type=Decimal, is_optional=True, is_list=False
    ),
    "highly_compensated_officer_2_name": FieldSchema(
        name="highly_compensated_officer_2_name", type=str, is_optional=True, is_list=False
    ),
    "highly_compensated_officer_2_amount": FieldSchema(
        name="highly_compensated_officer_2_amount", type=Decimal, is_optional=True, is_list=False
    ),
    "highly_compensated_officer_3_name": FieldSchema(
        name="highly_compensated_officer_3_name", type=str, is_optional=True, is_list=False
    ),
    "highly_compensated_officer_3_amount": FieldSchema(
        name="highly_compensated_officer_3_amount", type=Decimal, is_optional=True, is_list=False
    ),
    "highly_compensated_officer_4_name": FieldSchema(
        name="highly_compensated_officer_4_name", type=str, is_optional=True, is_list=False
    ),
    "highly_compensated_officer_4_amount": FieldSchema(
        name="highly_compensated_officer_4_amount", type=Decimal, is_optional=True, is_list=False
    ),
    "highly_compensated_officer_5_name": FieldSchema(
        name="highly_compensated_officer_5_name", type=str, is_optional=True, is_list=False
    ),
    "highly_compensated_officer_5_amount": FieldSchema(
        name="highly_compensated_officer_5_amount", type=Decimal, is_optional=True, is_list=False
    ),
}


LOCATION_SCHEMA: dict[str, FieldSchema] = {
    "city_name": FieldSchema(name="city_name", type=str, is_optional=True, is_list=False),
    "country_code": FieldSchema(name="country_code", type=str, is_optional=False, is_list=False),
    "country_name": FieldSchema(name="country_name", type=str, is_optional=False, is_list=False),
    "state_code": FieldSchema(name="state_code", type=str, is_optional=True, is_list=False),
    "state_name": FieldSchema(name="state_name", type=str, is_optional=False, is_list=False),
    "zip_code": FieldSchema(name="zip_code", type=str, is_optional=True, is_list=False),
}


PLACE_OF_PERFORMANCE_SCHEMA: dict[str, FieldSchema] = {
    "city_name": FieldSchema(name="city_name", type=str, is_optional=True, is_list=False),
    "state_code": FieldSchema(name="state_code", type=str, is_optional=True, is_list=False),
    "state_name": FieldSchema(name="state_name", type=str, is_optional=True, is_list=False),
    "country_code": FieldSchema(name="country_code", type=str, is_optional=True, is_list=False),
    "country_name": FieldSchema(name="country_name", type=str, is_optional=True, is_list=False),
    "zip_code": FieldSchema(name="zip_code", type=str, is_optional=True, is_list=False),
}


COMPETITION_SCHEMA: dict[str, FieldSchema] = {
    "contract_type": FieldSchema(
        name="contract_type",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "extent_competed": FieldSchema(
        name="extent_competed",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "number_of_offers_received": FieldSchema(
        name="number_of_offers_received", type=int, is_optional=True, is_list=False
    ),
    "other_than_full_and_open_competition": FieldSchema(
        name="other_than_full_and_open_competition",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "solicitation_date": FieldSchema(
        name="solicitation_date", type=date, is_optional=True, is_list=False
    ),
    "solicitation_identifier": FieldSchema(
        name="solicitation_identifier", type=str, is_optional=True, is_list=False
    ),
    "solicitation_procedures": FieldSchema(
        name="solicitation_procedures",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
}


PARENT_AWARD_SCHEMA: dict[str, FieldSchema] = {
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "idv_type": FieldSchema(name="idv_type", type=str, is_optional=True, is_list=False),
    "key": FieldSchema(name="key", type=str, is_optional=False, is_list=False),
    "piid": FieldSchema(name="piid", type=str, is_optional=True, is_list=False),
}


LEGISLATIVE_MANDATES_SCHEMA: dict[str, FieldSchema] = {
    "clinger_cohen_act_planning": FieldSchema(
        name="clinger_cohen_act_planning",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "construction_wage_rate_requirements": FieldSchema(
        name="construction_wage_rate_requirements",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "employment_eligibility_verification": FieldSchema(
        name="employment_eligibility_verification", type=bool, is_optional=True, is_list=False
    ),
    "interagency_contracting_authority": FieldSchema(
        name="interagency_contracting_authority",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "labor_standards": FieldSchema(
        name="labor_standards",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "materials_supplies_articles_equipment": FieldSchema(
        name="materials_supplies_articles_equipment",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "other_statutory_authority": FieldSchema(
        name="other_statutory_authority",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "service_contract_inventory": FieldSchema(
        name="service_contract_inventory", type=bool, is_optional=True, is_list=False
    ),
}


SUBAWARDS_SUMMARY_SCHEMA: dict[str, FieldSchema] = {
    "count": FieldSchema(name="count", type=int, is_optional=False, is_list=False),
    "total_amount": FieldSchema(
        name="total_amount", type=Decimal, is_optional=False, is_list=False
    ),
}


FISCAL_YEAR_OBLIGATION_SCHEMA: dict[str, FieldSchema] = {
    "fiscal_year": FieldSchema(name="fiscal_year", type=int, is_optional=False, is_list=False),
    "obligated": FieldSchema(name="obligated", type=Decimal, is_optional=False, is_list=False),
}


DEPARTMENT_SCHEMA: dict[str, FieldSchema] = {
    "abbreviation": FieldSchema(name="abbreviation", type=str, is_optional=True, is_list=False),
    "code": FieldSchema(name="code", type=str, is_optional=True, is_list=False),
    "name": FieldSchema(name="name", type=str, is_optional=False, is_list=False),
}


CONTACT_SCHEMA: dict[str, FieldSchema] = {
    "email": FieldSchema(name="email", type=str, is_optional=True, is_list=False),
    "fax": FieldSchema(name="fax", type=str, is_optional=True, is_list=False),
    "full_name": FieldSchema(name="full_name", type=str, is_optional=True, is_list=False),
    "phone": FieldSchema(name="phone", type=str, is_optional=True, is_list=False),
    "title": FieldSchema(name="title", type=str, is_optional=True, is_list=False),
}


RECIPIENT_PROFILE_SCHEMA: dict[str, FieldSchema] = {
    "uei": FieldSchema(name="uei", type=str, is_optional=True, is_list=False),
    "cage_code": FieldSchema(name="cage_code", type=str, is_optional=True, is_list=False),
    "display_name": FieldSchema(name="display_name", type=str, is_optional=True, is_list=False),
    "legal_business_name": FieldSchema(
        name="legal_business_name", type=str, is_optional=True, is_list=False
    ),
    "parent_uei": FieldSchema(name="parent_uei", type=str, is_optional=True, is_list=False),
    "parent_name": FieldSchema(name="parent_name", type=str, is_optional=True, is_list=False),
    "business_types": FieldSchema(name="business_types", type=str, is_optional=True, is_list=True),
    "location": FieldSchema(
        name="location", type=dict, is_optional=True, is_list=False, nested_model="Location"
    ),
    # Award endpoints may expose these legacy identifiers/fields.
    "cage": FieldSchema(name="cage", type=str, is_optional=True, is_list=False),
    "duns": FieldSchema(name="duns", type=str, is_optional=True, is_list=False),
}


# ============================================================================
# MAIN RESOURCE SCHEMAS
# ============================================================================

# A contract's `vehicle(...)` expand. Unlike `/api/vehicles/`, its choice fields are bare codes and `description` lists each IDV's description.
CONTRACT_VEHICLE_SCHEMA: dict[str, FieldSchema] = {
    "agency_id": FieldSchema(name="agency_id", type=str, is_optional=True, is_list=False),
    "award_date": FieldSchema(name="award_date", type=date, is_optional=True, is_list=False),
    "contract_type": FieldSchema(name="contract_type", type=str, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=True),
    "fiscal_year": FieldSchema(name="fiscal_year", type=int, is_optional=True, is_list=False),
    "last_date_to_order": FieldSchema(
        name="last_date_to_order", type=date, is_optional=True, is_list=False
    ),
    "naics_code": FieldSchema(name="naics_code", type=str, is_optional=True, is_list=False),
    "psc_code": FieldSchema(name="psc_code", type=str, is_optional=True, is_list=False),
    "set_aside": FieldSchema(name="set_aside", type=str, is_optional=True, is_list=False),
    "solicitation_date": FieldSchema(
        name="solicitation_date", type=date, is_optional=True, is_list=False
    ),
    "solicitation_description": FieldSchema(
        name="solicitation_description", type=str, is_optional=True, is_list=False
    ),
    "solicitation_identifier": FieldSchema(
        name="solicitation_identifier", type=str, is_optional=True, is_list=False
    ),
    "solicitation_title": FieldSchema(
        name="solicitation_title", type=str, is_optional=True, is_list=False
    ),
    "type_of_idc": FieldSchema(name="type_of_idc", type=str, is_optional=True, is_list=False),
    "uuid": FieldSchema(name="uuid", type=str, is_optional=True, is_list=False),
    "vehicle_type": FieldSchema(name="vehicle_type", type=str, is_optional=True, is_list=False),
    "who_can_use": FieldSchema(name="who_can_use", type=str, is_optional=True, is_list=False),
}

CONTRACT_SCHEMA: dict[str, FieldSchema] = {
    "award_date": FieldSchema(name="award_date", type=date, is_optional=True, is_list=False),
    "awarding_office": FieldSchema(
        name="awarding_office", type=dict, is_optional=False, is_list=False, nested_model="Office"
    ),
    "base_and_exercised_options_value": FieldSchema(
        name="base_and_exercised_options_value", type=Decimal, is_optional=True, is_list=False
    ),
    "commercial_item_acquisition_procedures": FieldSchema(
        name="commercial_item_acquisition_procedures", type=dict, is_optional=False, is_list=False
    ),
    "competition": FieldSchema(
        name="competition",
        type=dict,
        is_optional=False,
        is_list=False,
        nested_model="ContractOrIDVCompetition",
    ),
    "consolidated_contract": FieldSchema(
        name="consolidated_contract", type=dict, is_optional=False, is_list=False
    ),
    "contingency_humanitarian_or_peacekeeping_operation": FieldSchema(
        name="contingency_humanitarian_or_peacekeeping_operation",
        type=str,
        is_optional=True,
        is_list=False,
    ),
    "contract_bundling": FieldSchema(
        name="contract_bundling", type=dict, is_optional=False, is_list=False
    ),
    "contract_financing": FieldSchema(
        name="contract_financing", type=str, is_optional=True, is_list=False
    ),
    "cost_accounting_standards_clause": FieldSchema(
        name="cost_accounting_standards_clause", type=dict, is_optional=False, is_list=False
    ),
    "cost_or_pricing_data": FieldSchema(
        name="cost_or_pricing_data", type=str, is_optional=True, is_list=False
    ),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "dod_acquisition_program": FieldSchema(
        name="dod_acquisition_program", type=str, is_optional=True, is_list=False
    ),
    "dod_transaction_number": FieldSchema(
        name="dod_transaction_number", type=str, is_optional=True, is_list=False
    ),
    "domestic_or_foreign_entity": FieldSchema(
        name="domestic_or_foreign_entity", type=dict, is_optional=False, is_list=False
    ),
    "epa_designated_product": FieldSchema(
        name="epa_designated_product", type=dict, is_optional=False, is_list=False
    ),
    "evaluated_preference": FieldSchema(
        name="evaluated_preference", type=dict, is_optional=False, is_list=False
    ),
    "fair_opportunity_limited_sources": FieldSchema(
        name="fair_opportunity_limited_sources", type=dict, is_optional=False, is_list=False
    ),
    "fed_biz_opps": FieldSchema(name="fed_biz_opps", type=str, is_optional=True, is_list=False),
    "fiscal_year": FieldSchema(name="fiscal_year", type=int, is_optional=False, is_list=False),
    "foreign_funding": FieldSchema(
        name="foreign_funding", type=str, is_optional=True, is_list=False
    ),
    "funding_office": FieldSchema(
        name="funding_office", type=dict, is_optional=True, is_list=False, nested_model="Office"
    ),
    "government_furnished_property": FieldSchema(
        name="government_furnished_property", type=bool, is_optional=True, is_list=False
    ),
    "information_technology_commercial_item_category": FieldSchema(
        name="information_technology_commercial_item_category",
        type=dict,
        is_optional=False,
        is_list=False,
    ),
    "inherently_governmental_functions": FieldSchema(
        name="inherently_governmental_functions", type=dict, is_optional=False, is_list=False
    ),
    "key": FieldSchema(name="key", type=str, is_optional=False, is_list=False),
    "legislative_mandates": FieldSchema(
        name="legislative_mandates",
        type=dict,
        is_optional=False,
        is_list=False,
        nested_model="LegislativeMandates",
    ),
    "local_area_set_aside": FieldSchema(
        name="local_area_set_aside", type=bool, is_optional=True, is_list=False
    ),
    "major_program": FieldSchema(name="major_program", type=str, is_optional=True, is_list=False),
    "naics_code": FieldSchema(name="naics_code", type=str, is_optional=True, is_list=False),
    # Expand form: shape=naics(code,description). The API also accepts
    # naics_code(...) as an alias which the SDK parser normalizes to naics.
    "naics": FieldSchema(
        name="naics",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "number_of_actions": FieldSchema(
        name="number_of_actions", type=int, is_optional=True, is_list=False
    ),
    "number_of_offers_source": FieldSchema(
        name="number_of_offers_source", type=str, is_optional=True, is_list=False
    ),
    "obligated": FieldSchema(name="obligated", type=Decimal, is_optional=True, is_list=False),
    "parent_award": FieldSchema(
        name="parent_award", type=dict, is_optional=True, is_list=False, nested_model="ParentAward"
    ),
    "performance_based_service_acquisition": FieldSchema(
        name="performance_based_service_acquisition", type=str, is_optional=True, is_list=False
    ),
    "piid": FieldSchema(name="piid", type=str, is_optional=True, is_list=False),
    "place_of_manufacture": FieldSchema(
        name="place_of_manufacture", type=dict, is_optional=False, is_list=False
    ),
    "place_of_performance": FieldSchema(
        name="place_of_performance",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="PlaceOfPerformance",
    ),
    "price_evaluation_percent_difference": FieldSchema(
        name="price_evaluation_percent_difference", type=Decimal, is_optional=True, is_list=False
    ),
    "psc_code": FieldSchema(name="psc_code", type=str, is_optional=True, is_list=False),
    # Expand form: shape=psc(code,description). The API also accepts
    # psc_code(...) as an alias which the SDK parser normalizes to psc.
    "psc": FieldSchema(
        name="psc", type=dict, is_optional=True, is_list=False, nested_model="CodeDescription"
    ),
    "purchase_card_as_payment_method": FieldSchema(
        name="purchase_card_as_payment_method", type=bool, is_optional=True, is_list=False
    ),
    "recipient": FieldSchema(
        name="recipient",
        type=dict,
        is_optional=False,
        is_list=False,
        nested_model="RecipientProfile",
    ),
    "recovered_materials_sustainability": FieldSchema(
        name="recovered_materials_sustainability", type=str, is_optional=True, is_list=False
    ),
    "research": FieldSchema(name="research", type=dict, is_optional=False, is_list=False),
    "sam_exception": FieldSchema(name="sam_exception", type=dict, is_optional=False, is_list=False),
    "set_aside": FieldSchema(name="set_aside", type=str, is_optional=False, is_list=False),
    "simplified_procedures_for_certain_commercial_items": FieldSchema(
        name="simplified_procedures_for_certain_commercial_items",
        type=bool,
        is_optional=True,
        is_list=False,
    ),
    "small_business_competitiveness_demonstration_program": FieldSchema(
        name="small_business_competitiveness_demonstration_program",
        type=str,
        is_optional=True,
        is_list=False,
    ),
    "solicitation_identifier": FieldSchema(
        name="solicitation_identifier", type=str, is_optional=True, is_list=False
    ),
    "subawards_summary": FieldSchema(
        name="subawards_summary",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SubawardsSummary",
    ),
    "subcontracting_plan": FieldSchema(
        name="subcontracting_plan", type=dict, is_optional=False, is_list=False
    ),
    "total_contract_value": FieldSchema(
        name="total_contract_value", type=Decimal, is_optional=True, is_list=False
    ),
    "tradeoff_process": FieldSchema(
        name="tradeoff_process", type=dict, is_optional=False, is_list=False
    ),
    "transactions": FieldSchema(
        name="transactions",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="AwardTransaction",
    ),
    "type_of_set_aside_source": FieldSchema(
        name="type_of_set_aside_source", type=str, is_optional=True, is_list=False
    ),
    "undefinitized_action": FieldSchema(
        name="undefinitized_action", type=str, is_optional=True, is_list=False
    ),
    "vehicle": FieldSchema(
        name="vehicle",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="ContractVehicle",
    ),
    "obligations_by_fiscal_year": FieldSchema(
        name="obligations_by_fiscal_year",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="FiscalYearObligation",
    ),
}


ENTITY_SCHEMA: dict[str, FieldSchema] = {
    "business_types": FieldSchema(
        name="business_types", type=dict, is_optional=True, is_list=False
    ),
    "cage_code": FieldSchema(name="cage_code", type=str, is_optional=True, is_list=False),
    "capabilities": FieldSchema(name="capabilities", type=str, is_optional=True, is_list=False),
    "congressional_district": FieldSchema(
        name="congressional_district", type=str, is_optional=True, is_list=False
    ),
    "country_of_incorporation_code": FieldSchema(
        name="country_of_incorporation_code", type=str, is_optional=True, is_list=False
    ),
    "country_of_incorporation_desc": FieldSchema(
        name="country_of_incorporation_desc", type=str, is_optional=True, is_list=False
    ),
    "dba_name": FieldSchema(name="dba_name", type=str, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "dodaac": FieldSchema(name="dodaac", type=str, is_optional=True, is_list=False),
    "email_address": FieldSchema(name="email_address", type=str, is_optional=True, is_list=False),
    "entity_division_name": FieldSchema(
        name="entity_division_name", type=str, is_optional=True, is_list=False
    ),
    "entity_division_number": FieldSchema(
        name="entity_division_number", type=str, is_optional=True, is_list=False
    ),
    # Some rows send the basic ISO form (`19980701`).
    "entity_start_date": FieldSchema(
        name="entity_start_date", type=date, is_optional=True, is_list=False
    ),
    "entity_structure_code": FieldSchema(
        name="entity_structure_code", type=str, is_optional=True, is_list=False
    ),
    "entity_structure_desc": FieldSchema(
        name="entity_structure_desc", type=str, is_optional=True, is_list=False
    ),
    "entity_type_code": FieldSchema(
        name="entity_type_code", type=str, is_optional=True, is_list=False
    ),
    "entity_type_desc": FieldSchema(
        name="entity_type_desc", type=str, is_optional=True, is_list=False
    ),
    "entity_url": FieldSchema(name="entity_url", type=str, is_optional=True, is_list=False),
    "evs_source": FieldSchema(name="evs_source", type=str, is_optional=True, is_list=False),
    "exclusion_status_flag": FieldSchema(
        name="exclusion_status_flag", type=str, is_optional=True, is_list=False
    ),
    "exclusion_url": FieldSchema(name="exclusion_url", type=str, is_optional=True, is_list=False),
    "federal_obligations": FieldSchema(
        name="federal_obligations", type=dict, is_optional=False, is_list=False
    ),
    "fiscal_year_end_close_date": FieldSchema(
        name="fiscal_year_end_close_date", type=str, is_optional=True, is_list=False
    ),
    "highest_owner": FieldSchema(name="highest_owner", type=dict, is_optional=True, is_list=False),
    "immediate_owner": FieldSchema(
        name="immediate_owner", type=dict, is_optional=True, is_list=False
    ),
    "keywords": FieldSchema(name="keywords", type=str, is_optional=True, is_list=False),
    "last_update_date": FieldSchema(
        name="last_update_date", type=date, is_optional=True, is_list=False
    ),
    "legal_business_name": FieldSchema(
        name="legal_business_name", type=str, is_optional=False, is_list=False
    ),
    "mailing_address": FieldSchema(
        name="mailing_address", type=dict, is_optional=True, is_list=False
    ),
    "naics_codes": FieldSchema(name="naics_codes", type=dict, is_optional=True, is_list=False),
    "organization_structure_code": FieldSchema(
        name="organization_structure_code", type=str, is_optional=True, is_list=False
    ),
    "organization_structure_desc": FieldSchema(
        name="organization_structure_desc", type=str, is_optional=True, is_list=False
    ),
    "physical_address": FieldSchema(
        name="physical_address", type=dict, is_optional=True, is_list=False
    ),
    "primary_naics": FieldSchema(name="primary_naics", type=str, is_optional=True, is_list=False),
    "profit_structure_code": FieldSchema(
        name="profit_structure_code", type=str, is_optional=True, is_list=False
    ),
    "profit_structure_desc": FieldSchema(
        name="profit_structure_desc", type=str, is_optional=True, is_list=False
    ),
    "psc_codes": FieldSchema(name="psc_codes", type=str, is_optional=True, is_list=True),
    "public_display_flag": FieldSchema(
        name="public_display_flag", type=bool, is_optional=True, is_list=False
    ),
    "purpose_of_registration_code": FieldSchema(
        name="purpose_of_registration_code", type=str, is_optional=False, is_list=False
    ),
    "purpose_of_registration_desc": FieldSchema(
        name="purpose_of_registration_desc", type=str, is_optional=False, is_list=False
    ),
    "registered": FieldSchema(name="registered", type=bool, is_optional=True, is_list=False),
    "registration_status": FieldSchema(
        name="registration_status", type=bool, is_optional=True, is_list=False
    ),
    "relationships": FieldSchema(name="relationships", type=str, is_optional=False, is_list=True),
    "sam_activation_date": FieldSchema(
        name="sam_activation_date", type=date, is_optional=True, is_list=False
    ),
    "sam_expiration_date": FieldSchema(
        name="sam_expiration_date", type=date, is_optional=True, is_list=False
    ),
    "sam_registration_date": FieldSchema(
        name="sam_registration_date", type=date, is_optional=True, is_list=False
    ),
    "sba_business_types": FieldSchema(
        name="sba_business_types", type=dict, is_optional=True, is_list=False
    ),
    "state_of_incorporation_code": FieldSchema(
        name="state_of_incorporation_code", type=str, is_optional=True, is_list=False
    ),
    "state_of_incorporation_desc": FieldSchema(
        name="state_of_incorporation_desc", type=str, is_optional=True, is_list=False
    ),
    "submission_date": FieldSchema(
        name="submission_date", type=date, is_optional=True, is_list=False
    ),
    "uei": FieldSchema(name="uei", type=str, is_optional=False, is_list=False),
    "uei_creation_date": FieldSchema(
        name="uei_creation_date", type=date, is_optional=True, is_list=False
    ),
    "uei_expiration_date": FieldSchema(
        name="uei_expiration_date", type=date, is_optional=True, is_list=False
    ),
    "uei_status": FieldSchema(name="uei_status", type=bool, is_optional=True, is_list=False),
}


# A forecast's `primary_contact`.
FORECAST_CONTACT_SCHEMA: dict[str, FieldSchema] = {
    "name": FieldSchema(name="name", type=str, is_optional=True, is_list=False),
    "title": FieldSchema(name="title", type=str, is_optional=True, is_list=False),
    "email": FieldSchema(name="email", type=str, is_optional=True, is_list=False),
    "phone": FieldSchema(name="phone", type=str, is_optional=True, is_list=False),
}


FORECAST_SCHEMA: dict[str, FieldSchema] = {
    "agency": FieldSchema(name="agency", type=str, is_optional=False, is_list=False),
    "anticipated_award_date": FieldSchema(
        name="anticipated_award_date", type=date, is_optional=True, is_list=False
    ),
    "contract_vehicle": FieldSchema(
        name="contract_vehicle", type=str, is_optional=True, is_list=False
    ),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "estimated_period": FieldSchema(
        name="estimated_period", type=str, is_optional=True, is_list=False
    ),
    "external_id": FieldSchema(name="external_id", type=str, is_optional=False, is_list=False),
    "fiscal_year": FieldSchema(name="fiscal_year", type=int, is_optional=True, is_list=False),
    "id": FieldSchema(name="id", type=int, is_optional=False, is_list=False),
    "is_active": FieldSchema(name="is_active", type=bool, is_optional=True, is_list=False),
    "naics_code": FieldSchema(name="naics_code", type=str, is_optional=True, is_list=False),
    # Expand form: shape=naics(code,description). The API also accepts
    # naics_code(...) as an alias which the SDK parser normalizes to naics.
    "naics": FieldSchema(
        name="naics",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "place_of_performance": FieldSchema(
        name="place_of_performance", type=str, is_optional=True, is_list=False
    ),
    "primary_contact": FieldSchema(
        name="primary_contact",
        type=dict,
        is_optional=False,
        is_list=False,
        nested_model="ForecastContact",
    ),
    "set_aside": FieldSchema(name="set_aside", type=str, is_optional=True, is_list=False),
    "source_system": FieldSchema(name="source_system", type=str, is_optional=False, is_list=False),
    "status": FieldSchema(name="status", type=str, is_optional=True, is_list=False),
    "title": FieldSchema(name="title", type=str, is_optional=False, is_list=False),
    "organization": FieldSchema(
        name="organization",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
}


OPPORTUNITY_SCHEMA: dict[str, FieldSchema] = {
    "active": FieldSchema(name="active", type=bool, is_optional=True, is_list=False),
    "attachments": FieldSchema(
        name="attachments",
        type=dict,
        is_optional=False,
        is_list=True,
        nested_model="OpportunityAttachment",
    ),
    "award_number": FieldSchema(name="award_number", type=str, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "first_notice_date": FieldSchema(
        name="first_notice_date", type=datetime, is_optional=False, is_list=False
    ),
    "last_notice_date": FieldSchema(
        name="last_notice_date", type=datetime, is_optional=False, is_list=False
    ),
    "meta": FieldSchema(name="meta", type=dict, is_optional=False, is_list=False),
    "naics_code": FieldSchema(name="naics_code", type=str, is_optional=True, is_list=False),
    # Expand form: shape=naics(code,description). The API also accepts
    # naics_code(...) as an alias which the SDK parser normalizes to naics.
    "naics": FieldSchema(
        name="naics",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "notice_history": FieldSchema(
        name="notice_history",
        type=dict,
        is_optional=False,
        is_list=True,
        nested_model="NoticeHistory",
    ),
    "office": FieldSchema(
        name="office", type=dict, is_optional=True, is_list=False, nested_model="Office"
    ),
    "opportunity_id": FieldSchema(
        name="opportunity_id", type=str, is_optional=False, is_list=False
    ),
    "place_of_performance": FieldSchema(
        name="place_of_performance", type=dict, is_optional=True, is_list=False
    ),
    "primary_contact": FieldSchema(
        name="primary_contact", type=dict, is_optional=True, is_list=False, nested_model="Contact"
    ),
    "psc_code": FieldSchema(name="psc_code", type=str, is_optional=True, is_list=False),
    # Expand form: shape=psc(code,description). The API also accepts
    # psc_code(...) as an alias which the SDK parser normalizes to psc.
    "psc": FieldSchema(
        name="psc", type=dict, is_optional=True, is_list=False, nested_model="CodeDescription"
    ),
    "response_deadline": FieldSchema(
        name="response_deadline", type=datetime, is_optional=True, is_list=False
    ),
    "sam_url": FieldSchema(name="sam_url", type=str, is_optional=False, is_list=False),
    "set_aside": FieldSchema(name="set_aside", type=dict, is_optional=False, is_list=False),
    "solicitation_number": FieldSchema(
        name="solicitation_number", type=str, is_optional=True, is_list=False
    ),
    "title": FieldSchema(name="title", type=str, is_optional=False, is_list=False),
}


NOTICE_SCHEMA: dict[str, FieldSchema] = {
    "active": FieldSchema(name="active", type=bool, is_optional=False, is_list=False),
    "attachment_count": FieldSchema(
        name="attachment_count", type=int, is_optional=True, is_list=False
    ),
    "award_number": FieldSchema(name="award_number", type=str, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "last_updated": FieldSchema(
        name="last_updated", type=datetime, is_optional=True, is_list=False
    ),
    "naics_code": FieldSchema(name="naics_code", type=str, is_optional=True, is_list=False),
    # Expand form: shape=naics(code,description). The API also accepts
    # naics_code(...) as an alias which the SDK parser normalizes to naics.
    "naics": FieldSchema(
        name="naics",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "notice_id": FieldSchema(name="notice_id", type=str, is_optional=False, is_list=False),
    "opportunity": FieldSchema(name="opportunity", type=dict, is_optional=False, is_list=False),
    "posted_date": FieldSchema(name="posted_date", type=datetime, is_optional=True, is_list=False),
    "psc_code": FieldSchema(name="psc_code", type=str, is_optional=True, is_list=False),
    # Expand form: shape=psc(code,description). The API also accepts
    # psc_code(...) as an alias which the SDK parser normalizes to psc.
    "psc": FieldSchema(
        name="psc", type=dict, is_optional=True, is_list=False, nested_model="CodeDescription"
    ),
    "response_deadline": FieldSchema(
        name="response_deadline", type=datetime, is_optional=True, is_list=False
    ),
    "sam_url": FieldSchema(name="sam_url", type=str, is_optional=True, is_list=False),
    "set_aside": FieldSchema(name="set_aside", type=str, is_optional=True, is_list=False),
    "solicitation_number": FieldSchema(
        name="solicitation_number", type=str, is_optional=True, is_list=False
    ),
    "title": FieldSchema(name="title", type=str, is_optional=False, is_list=False),
}


# Docket-level fields for Protest dockets expansion: dockets(docket_number, filed_date, ...)
PROTEST_DOCKET_SCHEMA: dict[str, FieldSchema] = {
    "source_system": FieldSchema(name="source_system", type=str, is_optional=True, is_list=False),
    "case_number": FieldSchema(name="case_number", type=str, is_optional=True, is_list=False),
    "docket_number": FieldSchema(name="docket_number", type=str, is_optional=True, is_list=False),
    "title": FieldSchema(name="title", type=str, is_optional=True, is_list=False),
    "protester": FieldSchema(name="protester", type=str, is_optional=True, is_list=False),
    "agency": FieldSchema(name="agency", type=str, is_optional=True, is_list=False),
    "solicitation_number": FieldSchema(
        name="solicitation_number", type=str, is_optional=True, is_list=False
    ),
    "case_type": FieldSchema(name="case_type", type=str, is_optional=True, is_list=False),
    "outcome": FieldSchema(name="outcome", type=str, is_optional=True, is_list=False),
    "filed_date": FieldSchema(name="filed_date", type=date, is_optional=True, is_list=False),
    "posted_date": FieldSchema(name="posted_date", type=date, is_optional=True, is_list=False),
    "decision_date": FieldSchema(name="decision_date", type=date, is_optional=True, is_list=False),
    "due_date": FieldSchema(name="due_date", type=date, is_optional=True, is_list=False),
    "docket_url": FieldSchema(name="docket_url", type=str, is_optional=True, is_list=False),
    "decision_url": FieldSchema(name="decision_url", type=str, is_optional=True, is_list=False),
    "digest": FieldSchema(name="digest", type=str, is_optional=True, is_list=False),
    # Sent under `dockets(*)` though the contract's docket tree doesn't name it.
    "base_case_number": FieldSchema(
        name="base_case_number", type=str, is_optional=True, is_list=False
    ),
}

PROTEST_SCHEMA: dict[str, FieldSchema] = {
    "case_id": FieldSchema(name="case_id", type=str, is_optional=False, is_list=False),
    "case_number": FieldSchema(name="case_number", type=str, is_optional=True, is_list=False),
    "title": FieldSchema(name="title", type=str, is_optional=True, is_list=False),
    "source_system": FieldSchema(name="source_system", type=str, is_optional=True, is_list=False),
    "outcome": FieldSchema(name="outcome", type=str, is_optional=True, is_list=False),
    "agency": FieldSchema(name="agency", type=str, is_optional=True, is_list=False),
    "protester": FieldSchema(name="protester", type=str, is_optional=True, is_list=False),
    "solicitation_number": FieldSchema(
        name="solicitation_number", type=str, is_optional=True, is_list=False
    ),
    "case_type": FieldSchema(name="case_type", type=str, is_optional=True, is_list=False),
    "filed_date": FieldSchema(name="filed_date", type=date, is_optional=True, is_list=False),
    "posted_date": FieldSchema(name="posted_date", type=date, is_optional=True, is_list=False),
    "decision_date": FieldSchema(name="decision_date", type=date, is_optional=True, is_list=False),
    "due_date": FieldSchema(name="due_date", type=date, is_optional=True, is_list=False),
    "docket_url": FieldSchema(name="docket_url", type=str, is_optional=True, is_list=False),
    "decision_url": FieldSchema(name="decision_url", type=str, is_optional=True, is_list=False),
    "digest": FieldSchema(name="digest", type=str, is_optional=True, is_list=False),
    "dockets": FieldSchema(
        name="dockets", type=dict, is_optional=True, is_list=True, nested_model="ProtestDocket"
    ),
    "organization": FieldSchema(
        name="organization",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
}


CONTRACT_APPEAL_SCHEMA: dict[str, FieldSchema] = {
    "uuid": FieldSchema(name="uuid", type=str, is_optional=True, is_list=False),
    "board": FieldSchema(name="board", type=str, is_optional=True, is_list=False),
    "docket_numbers": FieldSchema(name="docket_numbers", type=str, is_optional=True, is_list=True),
    "docket_source": FieldSchema(name="docket_source", type=str, is_optional=True, is_list=False),
    "docket_raw": FieldSchema(name="docket_raw", type=str, is_optional=True, is_list=False),
    "decision_date": FieldSchema(name="decision_date", type=date, is_optional=True, is_list=False),
    "decision_date_raw": FieldSchema(
        name="decision_date_raw", type=str, is_optional=True, is_list=False
    ),
    "decision_date_repaired": FieldSchema(
        name="decision_date_repaired", type=bool, is_optional=True, is_list=False
    ),
    "appellant": FieldSchema(name="appellant", type=str, is_optional=True, is_list=False),
    "judge": FieldSchema(name="judge", type=str, is_optional=True, is_list=False),
    "decision_type": FieldSchema(name="decision_type", type=str, is_optional=True, is_list=False),
    "decision_type_raw": FieldSchema(
        name="decision_type_raw", type=str, is_optional=True, is_list=False
    ),
    "url": FieldSchema(name="url", type=str, is_optional=True, is_list=False),
    "document_id": FieldSchema(name="document_id", type=str, is_optional=True, is_list=False),
    "listing_url": FieldSchema(name="listing_url", type=str, is_optional=True, is_list=False),
    "listing_year": FieldSchema(name="listing_year", type=int, is_optional=True, is_list=False),
    "first_listed_at": FieldSchema(
        name="first_listed_at", type=datetime, is_optional=True, is_list=False
    ),
    "listed": FieldSchema(name="listed", type=bool, is_optional=True, is_list=False),
    "text_status": FieldSchema(name="text_status", type=str, is_optional=True, is_list=False),
    "text_char_count": FieldSchema(
        name="text_char_count", type=int, is_optional=True, is_list=False
    ),
    # Enterprise-only. The key is absent rather than null below that tier, so the
    # schema still carries it — the SDK must not reject a shape the API accepts.
    "decision_text": FieldSchema(name="decision_text", type=str, is_optional=True, is_list=False),
}


# One of a Federal Register document's `agencies`, as federalregister.gov lists it; `raw_name` is the only key every entry carries.
FEDERAL_REGISTER_AGENCY_SCHEMA: dict[str, FieldSchema] = {
    "id": FieldSchema(name="id", type=int, is_optional=True, is_list=False),
    "parent_id": FieldSchema(name="parent_id", type=int, is_optional=True, is_list=False),
    "name": FieldSchema(name="name", type=str, is_optional=True, is_list=False),
    "raw_name": FieldSchema(name="raw_name", type=str, is_optional=True, is_list=False),
    "slug": FieldSchema(name="slug", type=str, is_optional=True, is_list=False),
    "url": FieldSchema(name="url", type=str, is_optional=True, is_list=False),
    "json_url": FieldSchema(name="json_url", type=str, is_optional=True, is_list=False),
}


FEDERAL_REGISTER_DOCUMENT_SCHEMA: dict[str, FieldSchema] = {
    "uuid": FieldSchema(name="uuid", type=str, is_optional=True, is_list=False),
    "document_number": FieldSchema(
        name="document_number", type=str, is_optional=True, is_list=False
    ),
    "publication_date": FieldSchema(
        name="publication_date", type=date, is_optional=True, is_list=False
    ),
    "citation": FieldSchema(name="citation", type=str, is_optional=True, is_list=False),
    "title": FieldSchema(name="title", type=str, is_optional=True, is_list=False),
    "type": FieldSchema(name="type", type=str, is_optional=True, is_list=False),
    "subtype": FieldSchema(name="subtype", type=str, is_optional=True, is_list=False),
    "abstract": FieldSchema(name="abstract", type=str, is_optional=True, is_list=False),
    "action": FieldSchema(name="action", type=str, is_optional=True, is_list=False),
    "dates": FieldSchema(name="dates", type=str, is_optional=True, is_list=False),
    "comments_close_on": FieldSchema(
        name="comments_close_on", type=date, is_optional=True, is_list=False
    ),
    "effective_on": FieldSchema(name="effective_on", type=date, is_optional=True, is_list=False),
    "signing_date": FieldSchema(name="signing_date", type=date, is_optional=True, is_list=False),
    "start_page": FieldSchema(name="start_page", type=int, is_optional=True, is_list=False),
    "end_page": FieldSchema(name="end_page", type=int, is_optional=True, is_list=False),
    "page_length": FieldSchema(name="page_length", type=int, is_optional=True, is_list=False),
    "volume": FieldSchema(name="volume", type=int, is_optional=True, is_list=False),
    "significant": FieldSchema(name="significant", type=bool, is_optional=True, is_list=False),
    "toc_doc": FieldSchema(name="toc_doc", type=str, is_optional=True, is_list=False),
    "toc_subject": FieldSchema(name="toc_subject", type=str, is_optional=True, is_list=False),
    "correction_of": FieldSchema(name="correction_of", type=str, is_optional=True, is_list=False),
    "corrections": FieldSchema(name="corrections", type=str, is_optional=True, is_list=True),
    "disposition_notes": FieldSchema(
        name="disposition_notes", type=str, is_optional=True, is_list=False
    ),
    "executive_order_notes": FieldSchema(
        name="executive_order_notes", type=str, is_optional=True, is_list=False
    ),
    "executive_order_number": FieldSchema(
        name="executive_order_number", type=str, is_optional=True, is_list=False
    ),
    "presidential_document_number": FieldSchema(
        name="presidential_document_number", type=str, is_optional=True, is_list=False
    ),
    "proclamation_number": FieldSchema(
        name="proclamation_number", type=str, is_optional=True, is_list=False
    ),
    "not_received_for_publication": FieldSchema(
        name="not_received_for_publication", type=str, is_optional=True, is_list=False
    ),
    "comment_url": FieldSchema(name="comment_url", type=str, is_optional=True, is_list=False),
    "regulations_dot_gov_url": FieldSchema(
        name="regulations_dot_gov_url", type=str, is_optional=True, is_list=False
    ),
    "html_url": FieldSchema(name="html_url", type=str, is_optional=True, is_list=False),
    "body_html_url": FieldSchema(name="body_html_url", type=str, is_optional=True, is_list=False),
    "pdf_url": FieldSchema(name="pdf_url", type=str, is_optional=True, is_list=False),
    "public_inspection_pdf_url": FieldSchema(
        name="public_inspection_pdf_url", type=str, is_optional=True, is_list=False
    ),
    "raw_text_url": FieldSchema(name="raw_text_url", type=str, is_optional=True, is_list=False),
    "agencies": FieldSchema(
        name="agencies",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="FederalRegisterAgency",
    ),
    "cfr_references": FieldSchema(name="cfr_references", type=dict, is_optional=True, is_list=True),
    "dockets": FieldSchema(name="dockets", type=dict, is_optional=True, is_list=True),
    "docket_ids": FieldSchema(name="docket_ids", type=str, is_optional=True, is_list=True),
    "topics": FieldSchema(name="topics", type=str, is_optional=True, is_list=True),
    "regulation_id_numbers": FieldSchema(
        name="regulation_id_numbers", type=str, is_optional=True, is_list=True
    ),
    "regulation_id_number_info": FieldSchema(
        name="regulation_id_number_info", type=dict, is_optional=True, is_list=False
    ),
    "regulations_dot_gov_info": FieldSchema(
        name="regulations_dot_gov_info", type=dict, is_optional=True, is_list=False
    ),
    # Detail endpoint only, and only when named in the shape.
    "full_text": FieldSchema(name="full_text", type=str, is_optional=True, is_list=False),
}


AWARD_ANNOUNCEMENT_AWARDEE_SCHEMA: dict[str, FieldSchema] = {
    "name": FieldSchema(name="name", type=str, is_optional=True, is_list=False),
    "uei": FieldSchema(name="uei", type=str, is_optional=True, is_list=False),
    "location": FieldSchema(name="location", type=str, is_optional=True, is_list=False),
    "small_business": FieldSchema(
        name="small_business", type=bool, is_optional=True, is_list=False
    ),
}

AWARD_ANNOUNCEMENT_SCHEMA: dict[str, FieldSchema] = {
    "uuid": FieldSchema(name="uuid", type=str, is_optional=True, is_list=False),
    "source": FieldSchema(name="source", type=str, is_optional=True, is_list=False),
    "source_name": FieldSchema(name="source_name", type=str, is_optional=True, is_list=False),
    "source_url": FieldSchema(name="source_url", type=str, is_optional=True, is_list=False),
    "source_record_id": FieldSchema(
        name="source_record_id", type=str, is_optional=True, is_list=False
    ),
    "published_date": FieldSchema(
        name="published_date", type=date, is_optional=True, is_list=False
    ),
    "award_date": FieldSchema(name="award_date", type=date, is_optional=True, is_list=False),
    "title": FieldSchema(name="title", type=str, is_optional=True, is_list=False),
    "text": FieldSchema(name="text", type=str, is_optional=True, is_list=False),
    "amount": FieldSchema(name="amount", type=Decimal, is_optional=True, is_list=False),
    "value_kind": FieldSchema(name="value_kind", type=str, is_optional=True, is_list=False),
    "obligated_at_award": FieldSchema(
        name="obligated_at_award", type=Decimal, is_optional=True, is_list=False
    ),
    "action_type": FieldSchema(name="action_type", type=str, is_optional=True, is_list=False),
    "announcement_type": FieldSchema(
        name="announcement_type", type=str, is_optional=True, is_list=False
    ),
    "award_kind": FieldSchema(name="award_kind", type=str, is_optional=True, is_list=False),
    "awardee_count": FieldSchema(name="awardee_count", type=int, is_optional=True, is_list=False),
    "piids": FieldSchema(name="piids", type=str, is_optional=True, is_list=True),
    "award_uuids": FieldSchema(name="award_uuids", type=str, is_optional=True, is_list=True),
    "civilian": FieldSchema(name="civilian", type=bool, is_optional=True, is_list=False),
    "component": FieldSchema(name="component", type=str, is_optional=True, is_list=False),
    "contracting_activity": FieldSchema(
        name="contracting_activity", type=str, is_optional=True, is_list=False
    ),
    "is_modification": FieldSchema(
        name="is_modification", type=bool, is_optional=True, is_list=False
    ),
    "is_multiple_award": FieldSchema(
        name="is_multiple_award", type=bool, is_optional=True, is_list=False
    ),
    "corrections": FieldSchema(name="corrections", type=dict, is_optional=True, is_list=True),
    "is_withdrawn": FieldSchema(name="is_withdrawn", type=bool, is_optional=True, is_list=False),
    "awardees": FieldSchema(
        name="awardees",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="AwardAnnouncementAwardee",
    ),
    "organization": FieldSchema(
        name="organization",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
}

EBUY_ATTACHMENT_SCHEMA: dict[str, FieldSchema] = {
    "doc_seq_num": FieldSchema(name="doc_seq_num", type=int, is_optional=True, is_list=False),
    "doc_name": FieldSchema(name="doc_name", type=str, is_optional=True, is_list=False),
    "doc_type": FieldSchema(name="doc_type", type=int, is_optional=True, is_list=False),
    "doc_path": FieldSchema(name="doc_path", type=str, is_optional=True, is_list=False),
    "is_link": FieldSchema(name="is_link", type=bool, is_optional=True, is_list=False),
    "doc_session_date": FieldSchema(
        name="doc_session_date", type=datetime, is_optional=True, is_list=False
    ),
    # Only when named in the shape; the API omits the key for an attachment with no text.
    "extracted_text": FieldSchema(name="extracted_text", type=str, is_optional=True, is_list=False),
}


EBUY_REQUEST_SCHEMA: dict[str, FieldSchema] = {
    "rfq_id": FieldSchema(name="rfq_id", type=str, is_optional=True, is_list=False),
    "request_type": FieldSchema(name="request_type", type=str, is_optional=True, is_list=False),
    "title": FieldSchema(name="title", type=str, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "schedule": FieldSchema(name="schedule", type=str, is_optional=True, is_list=False),
    "sin": FieldSchema(name="sin", type=str, is_optional=True, is_list=False),
    "status": FieldSchema(name="status", type=str, is_optional=True, is_list=False),
    "buyer_name": FieldSchema(name="buyer_name", type=str, is_optional=True, is_list=False),
    "buyer_agency": FieldSchema(name="buyer_agency", type=str, is_optional=True, is_list=False),
    "buyer_agency_code": FieldSchema(
        name="buyer_agency_code", type=str, is_optional=True, is_list=False
    ),
    "buyer_email": FieldSchema(name="buyer_email", type=str, is_optional=True, is_list=False),
    "buyer_user_id": FieldSchema(name="buyer_user_id", type=str, is_optional=True, is_list=False),
    "reference_number": FieldSchema(
        name="reference_number", type=str, is_optional=True, is_list=False
    ),
    "award_method": FieldSchema(name="award_method", type=str, is_optional=True, is_list=False),
    "contract_type": FieldSchema(name="contract_type", type=str, is_optional=True, is_list=False),
    "commercial_type": FieldSchema(
        name="commercial_type", type=str, is_optional=True, is_list=False
    ),
    "follow_on": FieldSchema(name="follow_on", type=bool, is_optional=True, is_list=False),
    "source_sought": FieldSchema(name="source_sought", type=bool, is_optional=True, is_list=False),
    "issue_date": FieldSchema(name="issue_date", type=datetime, is_optional=True, is_list=False),
    "close_date": FieldSchema(name="close_date", type=datetime, is_optional=True, is_list=False),
    "cancel_date": FieldSchema(name="cancel_date", type=datetime, is_optional=True, is_list=False),
    "last_mod_date": FieldSchema(
        name="last_mod_date", type=datetime, is_optional=True, is_list=False
    ),
    "pop_start_date": FieldSchema(
        name="pop_start_date", type=datetime, is_optional=True, is_list=False
    ),
    "pop_end_date": FieldSchema(
        name="pop_end_date", type=datetime, is_optional=True, is_list=False
    ),
    "oco_name": FieldSchema(name="oco_name", type=str, is_optional=True, is_list=False),
    "oco_title": FieldSchema(name="oco_title", type=str, is_optional=True, is_list=False),
    "oco_agency": FieldSchema(name="oco_agency", type=str, is_optional=True, is_list=False),
    "oco_phone": FieldSchema(name="oco_phone", type=str, is_optional=True, is_list=False),
    "oco_aac": FieldSchema(name="oco_aac", type=str, is_optional=True, is_list=False),
    "ocs_name": FieldSchema(name="ocs_name", type=str, is_optional=True, is_list=False),
    "ocs_title": FieldSchema(name="ocs_title", type=str, is_optional=True, is_list=False),
    "ocs_agency": FieldSchema(name="ocs_agency", type=str, is_optional=True, is_list=False),
    "ocs_phone": FieldSchema(name="ocs_phone", type=str, is_optional=True, is_list=False),
    "ocs_aac": FieldSchema(name="ocs_aac", type=str, is_optional=True, is_list=False),
    "amendment_count": FieldSchema(
        name="amendment_count", type=int, is_optional=True, is_list=False
    ),
    "mod_version": FieldSchema(name="mod_version", type=int, is_optional=True, is_list=False),
    "qa_document_count": FieldSchema(
        name="qa_document_count", type=int, is_optional=True, is_list=False
    ),
    "attachment_count": FieldSchema(
        name="attachment_count", type=int, is_optional=True, is_list=False
    ),
    "link_count": FieldSchema(name="link_count", type=int, is_optional=True, is_list=False),
    "amendments": FieldSchema(name="amendments", type=dict, is_optional=True, is_list=True),
    "line_items": FieldSchema(name="line_items", type=dict, is_optional=True, is_list=True),
    "addresses": FieldSchema(name="addresses", type=dict, is_optional=True, is_list=True),
    "detail_fetched": FieldSchema(
        name="detail_fetched", type=bool, is_optional=True, is_list=False
    ),
    "first_seen": FieldSchema(name="first_seen", type=datetime, is_optional=True, is_list=False),
    "last_seen": FieldSchema(name="last_seen", type=datetime, is_optional=True, is_list=False),
    "organization": FieldSchema(
        name="organization",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
    "attachments": FieldSchema(
        name="attachments", type=dict, is_optional=True, is_list=True, nested_model="EbuyAttachment"
    ),
}


AGENCY_SCHEMA: dict[str, FieldSchema] = {
    "abbreviation": FieldSchema(name="abbreviation", type=str, is_optional=True, is_list=False),
    "code": FieldSchema(name="code", type=str, is_optional=False, is_list=False),
    "department": FieldSchema(name="department", type=int, is_optional=False, is_list=False),
    "name": FieldSchema(name="name", type=str, is_optional=False, is_list=False),
}


# Nested schemas for Grant fields
CFDA_NUMBER_SCHEMA: dict[str, FieldSchema] = {
    "number": FieldSchema(name="number", type=str, is_optional=True, is_list=False),
    "title": FieldSchema(name="title", type=str, is_optional=True, is_list=False),
}

CODE_DESCRIPTION_SCHEMA: dict[str, FieldSchema] = {
    "code": FieldSchema(name="code", type=str, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
}

GRANT_ATTACHMENT_SCHEMA: dict[str, FieldSchema] = {
    "attachment_id": FieldSchema(name="attachment_id", type=str, is_optional=True, is_list=False),
    "mime_type": FieldSchema(name="mime_type", type=str, is_optional=True, is_list=False),
    "name": FieldSchema(name="name", type=str, is_optional=True, is_list=False),
    "posted_date": FieldSchema(name="posted_date", type=datetime, is_optional=True, is_list=False),
    "resource_id": FieldSchema(name="resource_id", type=str, is_optional=True, is_list=False),
    "type": FieldSchema(name="type", type=str, is_optional=True, is_list=False),
    "url": FieldSchema(name="url", type=str, is_optional=True, is_list=False),
}

GRANT_SCHEMA: dict[str, FieldSchema] = {
    "agency_code": FieldSchema(name="agency_code", type=str, is_optional=True, is_list=False),
    "applicant_eligibility_description": FieldSchema(
        name="applicant_eligibility_description", type=str, is_optional=True, is_list=False
    ),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "funding_activity_category_description": FieldSchema(
        name="funding_activity_category_description", type=str, is_optional=True, is_list=False
    ),
    "grant_id": FieldSchema(name="grant_id", type=int, is_optional=False, is_list=False),
    "grantor_contact": FieldSchema(
        name="grantor_contact", type=dict, is_optional=True, is_list=True
    ),
    "last_updated": FieldSchema(
        name="last_updated", type=datetime, is_optional=True, is_list=False
    ),
    "opportunity_number": FieldSchema(
        name="opportunity_number", type=str, is_optional=False, is_list=False
    ),
    "status": FieldSchema(
        name="status", type=dict, is_optional=True, is_list=False, nested_model="CodeDescription"
    ),
    "title": FieldSchema(name="title", type=str, is_optional=False, is_list=False),
    # Expanded fields
    "cfda_numbers": FieldSchema(
        name="cfda_numbers",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="CFDANumber",
    ),
    "applicant_types": FieldSchema(
        name="applicant_types",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="CodeDescription",
    ),
    "category": FieldSchema(
        name="category", type=dict, is_optional=True, is_list=False, nested_model="CodeDescription"
    ),
    "funding_categories": FieldSchema(
        name="funding_categories",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="CodeDescription",
    ),
    "funding_details": FieldSchema(
        name="funding_details", type=dict, is_optional=True, is_list=True
    ),
    "funding_instruments": FieldSchema(
        name="funding_instruments",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="CodeDescription",
    ),
    "important_dates": FieldSchema(
        name="important_dates", type=dict, is_optional=True, is_list=True
    ),
    "attachments": FieldSchema(
        name="attachments",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="GrantAttachment",
    ),
    "organization": FieldSchema(
        name="organization",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
}


# ============================================================================
# VEHICLES (Awards) RESOURCE SCHEMAS
# ============================================================================

# Vehicles expose a "competition_details(...)" expansion that shapes an underlying JSON object.
# We model that as a nested schema to allow field selection (including wildcard use).
VEHICLE_COMPETITION_DETAILS_SCHEMA: dict[str, FieldSchema] = {
    "commercial_item_acquisition_procedures": FieldSchema(
        name="commercial_item_acquisition_procedures", type=str, is_optional=True, is_list=False
    ),
    "evaluated_preference": FieldSchema(
        name="evaluated_preference", type=dict, is_optional=True, is_list=False
    ),
    "extent_competed": FieldSchema(
        name="extent_competed", type=str, is_optional=True, is_list=False
    ),
    "most_recent_solicitation_date": FieldSchema(
        name="most_recent_solicitation_date", type=date, is_optional=True, is_list=False
    ),
    "number_of_offers_received": FieldSchema(
        name="number_of_offers_received", type=int, is_optional=True, is_list=False
    ),
    "original_solicitation_date": FieldSchema(
        name="original_solicitation_date", type=date, is_optional=True, is_list=False
    ),
    "other_than_full_and_open_competition": FieldSchema(
        name="other_than_full_and_open_competition", type=str, is_optional=True, is_list=False
    ),
    "set_aside": FieldSchema(name="set_aside", type=str, is_optional=True, is_list=False),
    "simplified_procedures_for_certain_commercial_items": FieldSchema(
        name="simplified_procedures_for_certain_commercial_items",
        type=bool,
        is_optional=True,
        is_list=False,
    ),
    "small_business_competitiveness_demonstration_program": FieldSchema(
        name="small_business_competitiveness_demonstration_program",
        type=str,
        is_optional=True,
        is_list=False,
    ),
    "solicitation_identifier": FieldSchema(
        name="solicitation_identifier", type=str, is_optional=True, is_list=False
    ),
    "solicitation_procedures": FieldSchema(
        name="solicitation_procedures", type=str, is_optional=True, is_list=False
    ),
}


# A vehicle's `agency_details`; the full shape sends each office as JSON text, which decodes to the same payload.
VEHICLE_AGENCY_DETAILS_SCHEMA: dict[str, FieldSchema] = {
    "awarding_office": FieldSchema(
        name="awarding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
    "funding_office": FieldSchema(
        name="funding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
}


# Vehicles expose a "metrics(...)" expansion bundling computed metrics.
VEHICLE_METRICS_SCHEMA: dict[str, FieldSchema] = {
    "avg_offers_received": FieldSchema(
        name="avg_offers_received", type=Decimal, is_optional=True, is_list=False
    ),
    "award_concentration_hhi": FieldSchema(
        name="award_concentration_hhi", type=Decimal, is_optional=True, is_list=False
    ),
    "order_concentration_hhi": FieldSchema(
        name="order_concentration_hhi", type=Decimal, is_optional=True, is_list=False
    ),
    "competed_rate": FieldSchema(
        name="competed_rate", type=Decimal, is_optional=True, is_list=False
    ),
    "using_agency_count": FieldSchema(
        name="using_agency_count", type=int, is_optional=True, is_list=False
    ),
    "avg_order_value": FieldSchema(
        name="avg_order_value", type=Decimal, is_optional=True, is_list=False
    ),
    "max_order_value": FieldSchema(
        name="max_order_value", type=Decimal, is_optional=True, is_list=False
    ),
    "top_recipient_share": FieldSchema(
        name="top_recipient_share", type=Decimal, is_optional=True, is_list=False
    ),
    "recent_obligations_24mo": FieldSchema(
        name="recent_obligations_24mo", type=Decimal, is_optional=True, is_list=False
    ),
    "recent_orders_24mo": FieldSchema(
        name="recent_orders_24mo", type=int, is_optional=True, is_list=False
    ),
    "days_since_last_order": FieldSchema(
        name="days_since_last_order", type=int, is_optional=True, is_list=False
    ),
    "obligation_to_ceiling_ratio": FieldSchema(
        name="obligation_to_ceiling_ratio", type=Decimal, is_optional=True, is_list=False
    ),
}


# IDV schema (used for `/api/idvs/`, and also by Vehicles awardees shaping).
IDV_SCHEMA: dict[str, FieldSchema] = {
    # Identifiers
    "uuid": FieldSchema(name="uuid", type=str, is_optional=True, is_list=False),
    "key": FieldSchema(name="key", type=str, is_optional=False, is_list=False),
    "piid": FieldSchema(name="piid", type=str, is_optional=True, is_list=False),
    # Core fields
    "award_date": FieldSchema(name="award_date", type=date, is_optional=True, is_list=False),
    "naics_code": FieldSchema(name="naics_code", type=str, is_optional=True, is_list=False),
    "psc_code": FieldSchema(name="psc_code", type=str, is_optional=True, is_list=False),
    "total_contract_value": FieldSchema(
        name="total_contract_value", type=Decimal, is_optional=True, is_list=False
    ),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "base_and_exercised_options_value": FieldSchema(
        name="base_and_exercised_options_value", type=Decimal, is_optional=True, is_list=False
    ),
    "fiscal_year": FieldSchema(name="fiscal_year", type=int, is_optional=True, is_list=False),
    "obligated": FieldSchema(name="obligated", type=Decimal, is_optional=True, is_list=False),
    "idv_type": FieldSchema(name="idv_type", type=dict, is_optional=True, is_list=False),
    "multiple_or_single_award_idv": FieldSchema(
        name="multiple_or_single_award_idv", type=dict, is_optional=True, is_list=False
    ),
    "type_of_idc": FieldSchema(name="type_of_idc", type=dict, is_optional=True, is_list=False),
    # Expansions / nested objects
    "recipient": FieldSchema(
        name="recipient",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="RecipientProfile",
    ),
    "place_of_performance": FieldSchema(
        name="place_of_performance",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="PlaceOfPerformance",
    ),
    "officers": FieldSchema(
        name="officers", type=dict, is_optional=True, is_list=False, nested_model="Officers"
    ),
    "parent_award": FieldSchema(
        name="parent_award",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="ParentAward",
    ),
    "awarding_office": FieldSchema(
        name="awarding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="AwardOffice",
    ),
    "funding_office": FieldSchema(
        name="funding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="AwardOffice",
    ),
    "legislative_mandates": FieldSchema(
        name="legislative_mandates",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="LegislativeMandates",
    ),
    "set_aside": FieldSchema(
        name="set_aside", type=dict, is_optional=True, is_list=False, nested_model="CodeDescription"
    ),
    "period_of_performance": FieldSchema(
        name="period_of_performance",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="IDVPeriodOfPerformance",
    ),
    "transactions": FieldSchema(
        name="transactions",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="AwardTransaction",
    ),
    "subawards_summary": FieldSchema(
        name="subawards_summary",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SubawardsSummary",
    ),
    "competition": FieldSchema(
        name="competition",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="ContractOrIDVCompetition",
    ),
    "awards": FieldSchema(
        name="awards", type=dict, is_optional=True, is_list=True, nested_model="Contract"
    ),
    # Alias expansion used in vehicle shaping: orders(...) == IDV child awards/contracts.
    "orders": FieldSchema(
        name="orders", type=dict, is_optional=True, is_list=True, nested_model="Contract"
    ),
    # Shapes that request naics(...) / psc(...)
    "naics": FieldSchema(
        name="naics",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "psc": FieldSchema(
        name="psc", type=dict, is_optional=True, is_list=False, nested_model="CodeDescription"
    ),
    # Vehicle membership rollups (present on `/api/vehicles/{uuid}/awardees/`).
    "title": FieldSchema(name="title", type=str, is_optional=True, is_list=False),
    "order_count": FieldSchema(name="order_count", type=int, is_optional=True, is_list=False),
    "idv_obligations": FieldSchema(
        name="idv_obligations", type=Decimal, is_optional=True, is_list=False
    ),
    "idv_contracts_value": FieldSchema(
        name="idv_contracts_value", type=Decimal, is_optional=True, is_list=False
    ),
    "obligations_by_fiscal_year": FieldSchema(
        name="obligations_by_fiscal_year",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="FiscalYearObligation",
    ),
}


VEHICLE_SCHEMA: dict[str, FieldSchema] = {
    "uuid": FieldSchema(name="uuid", type=str, is_optional=False, is_list=False),
    "solicitation_identifier": FieldSchema(
        name="solicitation_identifier", type=str, is_optional=False, is_list=False
    ),
    "is_synthetic_solicitation": FieldSchema(
        name="is_synthetic_solicitation", type=bool, is_optional=True, is_list=False
    ),
    "agency_id": FieldSchema(name="agency_id", type=str, is_optional=False, is_list=False),
    "organization_id": FieldSchema(
        name="organization_id", type=str, is_optional=True, is_list=False
    ),
    # Live awarding-org snapshot — canonical 7-key office payload. Selectable
    # as the bare leaf (`shape=...,organization` returns the full dict) or as
    # a sub-selectable expansion (`shape=...,organization(office_code,...)`).
    "organization": FieldSchema(
        name="organization",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
    # Choice fields are returned as {code, description} objects.
    "vehicle_type": FieldSchema(
        name="vehicle_type",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "program_acronym": FieldSchema(
        name="program_acronym", type=str, is_optional=True, is_list=False
    ),
    "who_can_use": FieldSchema(
        name="who_can_use",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "type_of_idc": FieldSchema(
        name="type_of_idc",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "contract_type": FieldSchema(
        name="contract_type",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    # Deprecated: recomputed from IDVs at request time. Upstream sends `Deprecation: true`.
    "agency_details": FieldSchema(
        name="agency_details",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="VehicleAgencyDetails",
    ),
    # The API sends the same list as `descriptions` here.
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=True),
    "descriptions": FieldSchema(name="descriptions", type=str, is_optional=True, is_list=True),
    "fiscal_year": FieldSchema(name="fiscal_year", type=int, is_optional=True, is_list=False),
    "award_date": FieldSchema(name="award_date", type=date, is_optional=True, is_list=False),
    "latest_award_date": FieldSchema(
        name="latest_award_date", type=date, is_optional=True, is_list=False
    ),
    "last_date_to_order": FieldSchema(
        name="last_date_to_order", type=date, is_optional=True, is_list=False
    ),
    # Denormalized rollups
    "idv_count": FieldSchema(name="idv_count", type=int, is_optional=True, is_list=False),
    "holder_count": FieldSchema(name="holder_count", type=int, is_optional=True, is_list=False),
    "order_winner_count": FieldSchema(
        name="order_winner_count", type=int, is_optional=True, is_list=False
    ),
    # Deprecated: same value as `order_winner_count`; removed at the next major API version.
    "awardee_count": FieldSchema(name="awardee_count", type=int, is_optional=True, is_list=False),
    "order_count": FieldSchema(name="order_count", type=int, is_optional=True, is_list=False),
    "total_obligated": FieldSchema(
        name="total_obligated", type=Decimal, is_optional=True, is_list=False
    ),
    "vehicle_obligations": FieldSchema(
        name="vehicle_obligations", type=Decimal, is_optional=True, is_list=False
    ),
    "vehicle_contracts_value": FieldSchema(
        name="vehicle_contracts_value", type=Decimal, is_optional=True, is_list=False
    ),
    # Opportunity-derived fields (SAM.gov)
    "solicitation_title": FieldSchema(
        name="solicitation_title", type=str, is_optional=True, is_list=False
    ),
    "solicitation_description": FieldSchema(
        name="solicitation_description", type=str, is_optional=True, is_list=False
    ),
    "solicitation_date": FieldSchema(
        name="solicitation_date", type=date, is_optional=True, is_list=False
    ),
    "opportunity_id": FieldSchema(name="opportunity_id", type=str, is_optional=True, is_list=False),
    "naics_code": FieldSchema(name="naics_code", type=str, is_optional=True, is_list=False),
    # Expand form: shape=naics(code,description). The API also accepts
    # naics_code(...) as an alias which the SDK parser normalizes to naics.
    "naics": FieldSchema(
        name="naics",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "psc_code": FieldSchema(name="psc_code", type=str, is_optional=True, is_list=False),
    # Expand form: shape=psc(code,description). The API also accepts
    # psc_code(...) as an alias which the SDK parser normalizes to psc.
    "psc": FieldSchema(
        name="psc", type=dict, is_optional=True, is_list=False, nested_model="CodeDescription"
    ),
    "set_aside": FieldSchema(name="set_aside", type=str, is_optional=True, is_list=False),
    # Shaping expansions
    "awardees": FieldSchema(
        name="awardees", type=dict, is_optional=True, is_list=True, nested_model="IDV"
    ),
    "metrics": FieldSchema(
        name="metrics",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="VehicleMetrics",
    ),
    # Deprecated expansions (upstream sends `Deprecation: true`).
    "opportunity": FieldSchema(
        name="opportunity", type=dict, is_optional=True, is_list=False, nested_model="Opportunity"
    ),
    "competition_details": FieldSchema(
        name="competition_details",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="VehicleCompetitionDetails",
    ),
}


# Top-level vehicle shape fields that upstream marks deprecated (the API sends
# `Deprecation: true` and recomputes them from IDVs at request time). The client
# emits a `DeprecationWarning` when callers explicitly include these in `shape`.
DEPRECATED_VEHICLE_SHAPE_FIELDS: frozenset[str] = frozenset(
    {"agency_details", "competition_details", "opportunity"}
)


# Organization (agencies hierarchy)
ORGANIZATION_SCHEMA: dict[str, FieldSchema] = {
    "key": FieldSchema(name="key", type=str, is_optional=True, is_list=False),
    "fh_key": FieldSchema(name="fh_key", type=str, is_optional=False, is_list=False),
    "name": FieldSchema(name="name", type=str, is_optional=True, is_list=False),
    "short_name": FieldSchema(name="short_name", type=str, is_optional=True, is_list=False),
    "level": FieldSchema(name="level", type=int, is_optional=True, is_list=False),
    "type": FieldSchema(name="type", type=str, is_optional=True, is_list=False),
}

# OTA (Other Transaction Agreement) - IDV-like
OTA_SCHEMA: dict[str, FieldSchema] = {
    "key": FieldSchema(name="key", type=str, is_optional=False, is_list=False),
    "piid": FieldSchema(name="piid", type=str, is_optional=True, is_list=False),
    "award_date": FieldSchema(name="award_date", type=date, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "total_contract_value": FieldSchema(
        name="total_contract_value", type=Decimal, is_optional=True, is_list=False
    ),
    "obligated": FieldSchema(name="obligated", type=Decimal, is_optional=True, is_list=False),
    "recipient": FieldSchema(
        name="recipient",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="RecipientProfile",
    ),
    "obligations_by_fiscal_year": FieldSchema(
        name="obligations_by_fiscal_year",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="FiscalYearObligation",
    ),
    "transactions": FieldSchema(
        name="transactions",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="AwardTransaction",
    ),
}

# OTIDV (Other Transaction IDV) - IDV-like
OTIDV_SCHEMA: dict[str, FieldSchema] = {
    "key": FieldSchema(name="key", type=str, is_optional=False, is_list=False),
    "piid": FieldSchema(name="piid", type=str, is_optional=True, is_list=False),
    "award_date": FieldSchema(name="award_date", type=date, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "total_contract_value": FieldSchema(
        name="total_contract_value", type=Decimal, is_optional=True, is_list=False
    ),
    "obligated": FieldSchema(name="obligated", type=Decimal, is_optional=True, is_list=False),
    "idv_type": FieldSchema(name="idv_type", type=str, is_optional=True, is_list=False),
    "recipient": FieldSchema(
        name="recipient",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="RecipientProfile",
    ),
    "obligations_by_fiscal_year": FieldSchema(
        name="obligations_by_fiscal_year",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="FiscalYearObligation",
    ),
    "transactions": FieldSchema(
        name="transactions",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="AwardTransaction",
    ),
}

# Subaward (prime/sub awards)
#
# Mirrors awards.serializers.subawards.SubawardSerializer on the server. The
# top-level field list is the canonical `Meta.fields` plus the denormalized
# lookup fields the API exposes for filter parity (prime_awardee_*,
# recipient_*, usaspending_permalink). Expandable objects are modeled with
# `nested_model` so callers can request, e.g. `awarding_office(office_code)`.

# `subaward_details` payload (action_date, amount, fiscal_year, ...).
SUBAWARD_DETAILS_SCHEMA: dict[str, FieldSchema] = {
    "action_date": FieldSchema(name="action_date", type=datetime, is_optional=True, is_list=False),
    "amount": FieldSchema(name="amount", type=Decimal, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "fiscal_year": FieldSchema(name="fiscal_year", type=int, is_optional=True, is_list=False),
    "number": FieldSchema(name="number", type=str, is_optional=True, is_list=False),
    "type": FieldSchema(name="type", type=str, is_optional=True, is_list=False),
}

# `fsrs_details` payload — provenance for the underlying FSRS submission.
FSRS_DETAILS_SCHEMA: dict[str, FieldSchema] = {
    "id": FieldSchema(name="id", type=str, is_optional=True, is_list=False),
    "last_modified_date": FieldSchema(
        name="last_modified_date", type=datetime, is_optional=True, is_list=False
    ),
    "month": FieldSchema(name="month", type=int, is_optional=True, is_list=False),
    "year": FieldSchema(name="year", type=int, is_optional=True, is_list=False),
}

# Subaward-specific place_of_performance — flat 4-key payload (city/state/zip/
# country_code), distinct from the richer PLACE_OF_PERFORMANCE_SCHEMA used by
# contracts/IDVs/vehicles.
SUBAWARD_PLACE_OF_PERFORMANCE_SCHEMA: dict[str, FieldSchema] = {
    "city": FieldSchema(name="city", type=str, is_optional=True, is_list=False),
    "country_code": FieldSchema(name="country_code", type=str, is_optional=True, is_list=False),
    "state": FieldSchema(name="state", type=str, is_optional=True, is_list=False),
    "zip": FieldSchema(name="zip", type=str, is_optional=True, is_list=False),
}

# `highly_compensated_officers` element shape (list-of-dict expansion).
HIGHLY_COMPENSATED_OFFICER_SCHEMA: dict[str, FieldSchema] = {
    "amount": FieldSchema(name="amount", type=Decimal, is_optional=True, is_list=False),
    "name": FieldSchema(name="name", type=str, is_optional=True, is_list=False),
}

SUBAWARD_SCHEMA: dict[str, FieldSchema] = {
    # Core identifiers
    "key": FieldSchema(name="key", type=str, is_optional=True, is_list=False),
    "award_key": FieldSchema(name="award_key", type=str, is_optional=True, is_list=False),
    "piid": FieldSchema(name="piid", type=str, is_optional=True, is_list=False),
    "usaspending_permalink": FieldSchema(
        name="usaspending_permalink", type=str, is_optional=True, is_list=False
    ),
    # Denormalized prime-awardee lookup fields (mirrored from prime_awardee_uei)
    "prime_awardee_name": FieldSchema(
        name="prime_awardee_name", type=str, is_optional=True, is_list=False
    ),
    "prime_awardee_uei": FieldSchema(
        name="prime_awardee_uei", type=str, is_optional=True, is_list=False
    ),
    # Denormalized subaward-recipient lookup fields (mirrored from recipient_uei)
    "recipient_business_types": FieldSchema(
        name="recipient_business_types", type=str, is_optional=True, is_list=True
    ),
    "recipient_dba_name": FieldSchema(
        name="recipient_dba_name", type=str, is_optional=True, is_list=False
    ),
    "recipient_duns": FieldSchema(name="recipient_duns", type=str, is_optional=True, is_list=False),
    "recipient_name": FieldSchema(name="recipient_name", type=str, is_optional=True, is_list=False),
    "recipient_parent_duns": FieldSchema(
        name="recipient_parent_duns", type=str, is_optional=True, is_list=False
    ),
    "recipient_parent_name": FieldSchema(
        name="recipient_parent_name", type=str, is_optional=True, is_list=False
    ),
    "recipient_parent_uei": FieldSchema(
        name="recipient_parent_uei", type=str, is_optional=True, is_list=False
    ),
    "recipient_uei": FieldSchema(name="recipient_uei", type=str, is_optional=True, is_list=False),
    # Expandable nested objects
    "awarding_office": FieldSchema(
        name="awarding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="AwardOffice",
    ),
    "funding_office": FieldSchema(
        name="funding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="AwardOffice",
    ),
    "fsrs_details": FieldSchema(
        name="fsrs_details",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="FsrsDetails",
    ),
    "highly_compensated_officers": FieldSchema(
        name="highly_compensated_officers",
        type=list,
        is_optional=True,
        is_list=True,
        nested_model="HighlyCompensatedOfficer",
    ),
    "place_of_performance": FieldSchema(
        name="place_of_performance",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SubawardPlaceOfPerformance",
    ),
    "prime_recipient": FieldSchema(
        name="prime_recipient",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="RecipientProfile",
    ),
    "subaward_details": FieldSchema(
        name="subaward_details",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SubawardDetails",
    ),
    "subaward_recipient": FieldSchema(
        name="subaward_recipient",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="RecipientProfile",
    ),
}

# Subgrant (a subaward under a financial-assistance prime)
#
# Mirrors the server's subgrant shaping: the subaward shape with the prime's `fain` and `assistance_listings`, and datetimes in its expands.

SUBGRANT_DETAILS_SCHEMA: dict[str, FieldSchema] = {
    "action_date": FieldSchema(name="action_date", type=datetime, is_optional=True, is_list=False),
    "amount": FieldSchema(name="amount", type=Decimal, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "fiscal_year": FieldSchema(name="fiscal_year", type=int, is_optional=True, is_list=False),
    "number": FieldSchema(name="number", type=str, is_optional=True, is_list=False),
    "type": FieldSchema(name="type", type=str, is_optional=True, is_list=False),
}

SUBGRANT_FSRS_DETAILS_SCHEMA: dict[str, FieldSchema] = {
    "id": FieldSchema(name="id", type=str, is_optional=True, is_list=False),
    "last_modified_date": FieldSchema(
        name="last_modified_date", type=datetime, is_optional=True, is_list=False
    ),
    "month": FieldSchema(name="month", type=int, is_optional=True, is_list=False),
    "year": FieldSchema(name="year", type=int, is_optional=True, is_list=False),
}

SUBGRANT_PRIME_RECIPIENT_SCHEMA: dict[str, FieldSchema] = {
    "uei": FieldSchema(name="uei", type=str, is_optional=True, is_list=False),
    "display_name": FieldSchema(name="display_name", type=str, is_optional=True, is_list=False),
}

SUBGRANT_RECIPIENT_SCHEMA: dict[str, FieldSchema] = {
    **SUBGRANT_PRIME_RECIPIENT_SCHEMA,
    "duns": FieldSchema(name="duns", type=str, is_optional=True, is_list=False),
}

SUBGRANT_SCHEMA: dict[str, FieldSchema] = {
    **{
        name: FieldSchema(name=name, type=str, is_optional=True, is_list=False)
        for name in (
            "key",
            "award_key",
            "fain",
            "assistance_listings",
            "prime_assistance_group",
            "prime_awardee_uei",
            "prime_recipient_id",
            "recipient_uei",
            "recipient_id",
            "recipient_parent_uei",
            "recipient_parent_id",
            "place_of_performance_id",
            "pop_cd_original",
            "pop_cd_current",
            "usaspending_permalink",
        )
    },
    "amount_suspect": FieldSchema(
        name="amount_suspect", type=bool, is_optional=True, is_list=False
    ),
    "retired_at": FieldSchema(name="retired_at", type=datetime, is_optional=True, is_list=False),
    "subgrant_details": FieldSchema(
        name="subgrant_details",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SubgrantDetails",
    ),
    "fsrs_details": FieldSchema(
        name="fsrs_details",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SubgrantFsrsDetails",
    ),
    "place_of_performance": FieldSchema(
        name="place_of_performance",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SubawardPlaceOfPerformance",
    ),
    "highly_compensated_officers": FieldSchema(
        name="highly_compensated_officers",
        type=list,
        is_optional=True,
        is_list=True,
        nested_model="HighlyCompensatedOfficer",
    ),
    "prime_recipient": FieldSchema(
        name="prime_recipient",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SubgrantPrimeRecipient",
    ),
    "subgrant_recipient": FieldSchema(
        name="subgrant_recipient",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SubgrantRecipient",
    ),
    "awarding_office": FieldSchema(
        name="awarding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="AwardOffice",
    ),
    "funding_office": FieldSchema(
        name="funding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="AwardOffice",
    ),
}

# GSA eLibrary Contract
GSA_ELIBRARY_IDV_REF_SCHEMA: dict[str, FieldSchema] = {
    "key": FieldSchema(name="key", type=str, is_optional=True, is_list=False),
    "award_date": FieldSchema(name="award_date", type=date, is_optional=True, is_list=False),
}

GSA_ELIBRARY_CONTRACT_SCHEMA: dict[str, FieldSchema] = {
    "uuid": FieldSchema(name="uuid", type=str, is_optional=False, is_list=False),
    "contract_number": FieldSchema(
        name="contract_number", type=str, is_optional=True, is_list=False
    ),
    "cooperative_purchasing": FieldSchema(
        name="cooperative_purchasing", type=bool, is_optional=True, is_list=False
    ),
    "disaster_recovery_purchasing": FieldSchema(
        name="disaster_recovery_purchasing", type=bool, is_optional=True, is_list=False
    ),
    "file_urls": FieldSchema(name="file_urls", type=str, is_optional=True, is_list=True),
    "schedule": FieldSchema(name="schedule", type=str, is_optional=True, is_list=False),
    "sins": FieldSchema(name="sins", type=str, is_optional=True, is_list=True),
    "active": FieldSchema(name="active", type=bool, is_optional=True, is_list=False),
    "listed": FieldSchema(name="listed", type=bool, is_optional=True, is_list=False),
    "delisted_on": FieldSchema(name="delisted_on", type=date, is_optional=True, is_list=False),
    "current_option_period_end_date": FieldSchema(
        name="current_option_period_end_date", type=date, is_optional=True, is_list=False
    ),
    "idv": FieldSchema(
        name="idv",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="GsaElibraryIdvRef",
    ),
    "recipient": FieldSchema(
        name="recipient",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="RecipientProfile",
    ),
}

# IT Dashboard Investment
ITDASHBOARD_INVESTMENT_SCHEMA: dict[str, FieldSchema] = {
    "uii": FieldSchema(name="uii", type=str, is_optional=False, is_list=False),
    "agency_code": FieldSchema(name="agency_code", type=str, is_optional=True, is_list=False),
    "agency_name": FieldSchema(name="agency_name", type=str, is_optional=True, is_list=False),
    "bureau_code": FieldSchema(name="bureau_code", type=str, is_optional=True, is_list=False),
    "bureau_name": FieldSchema(name="bureau_name", type=str, is_optional=True, is_list=False),
    "investment_title": FieldSchema(
        name="investment_title", type=str, is_optional=True, is_list=False
    ),
    "type_of_investment": FieldSchema(
        name="type_of_investment", type=str, is_optional=True, is_list=False
    ),
    "part_of_it_portfolio": FieldSchema(
        name="part_of_it_portfolio", type=str, is_optional=True, is_list=False
    ),
    "updated_time": FieldSchema(
        name="updated_time", type=datetime, is_optional=True, is_list=False
    ),
    "url": FieldSchema(name="url", type=str, is_optional=True, is_list=False),
    "business_case_html": FieldSchema(
        name="business_case_html", type=str, is_optional=True, is_list=False
    ),
    # Expansions: dict (funding/details) and list-of-dict (nested sub-tables).
    # Modeled as opaque dict/list since their inner shapes are dynamic.
    "funding": FieldSchema(name="funding", type=dict, is_optional=True, is_list=False),
    "details": FieldSchema(name="details", type=dict, is_optional=True, is_list=False),
    "cio_evaluation": FieldSchema(name="cio_evaluation", type=dict, is_optional=True, is_list=True),
    "contracts": FieldSchema(name="contracts", type=dict, is_optional=True, is_list=True),
    "projects": FieldSchema(name="projects", type=dict, is_optional=True, is_list=True),
    "cost_pools_towers": FieldSchema(
        name="cost_pools_towers", type=dict, is_optional=True, is_list=True
    ),
    "funding_sources": FieldSchema(
        name="funding_sources", type=dict, is_optional=True, is_list=True
    ),
    "performance_metrics": FieldSchema(
        name="performance_metrics", type=dict, is_optional=True, is_list=True
    ),
    "performance_actual": FieldSchema(
        name="performance_actual", type=dict, is_optional=True, is_list=True
    ),
    "operational_analysis": FieldSchema(
        name="operational_analysis", type=dict, is_optional=True, is_list=True
    ),
    "organization": FieldSchema(
        name="organization",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
}

# ============================================================================
# FINANCIAL ASSISTANCE AWARDS
# ============================================================================

ASSISTANCE_RECIPIENT_SCHEMA: dict[str, FieldSchema] = {
    "uuid": FieldSchema(name="uuid", type=str, is_optional=True, is_list=False),
    "uei": FieldSchema(name="uei", type=str, is_optional=True, is_list=False),
    "duns": FieldSchema(name="duns", type=str, is_optional=True, is_list=False),
    "legal_business_name": FieldSchema(
        name="legal_business_name", type=str, is_optional=True, is_list=False
    ),
    "legal_business_name_raw": FieldSchema(
        name="legal_business_name_raw", type=str, is_optional=True, is_list=False
    ),
    "county": FieldSchema(name="county", type=str, is_optional=True, is_list=False),
    "congressional_district": FieldSchema(
        name="congressional_district", type=str, is_optional=True, is_list=False
    ),
    "congressional_district_original": FieldSchema(
        name="congressional_district_original", type=str, is_optional=True, is_list=False
    ),
    "highest_owner": FieldSchema(
        name="highest_owner",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="AssistanceRecipientOwner",
    ),
    "business_types": FieldSchema(
        name="business_types",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="CodeDescription",
    ),
}

# A recipient's `highest_owner`: the ultimate parent USAspending names for it.
ASSISTANCE_RECIPIENT_OWNER_SCHEMA: dict[str, FieldSchema] = {
    "uei": FieldSchema(name="uei", type=str, is_optional=True, is_list=False),
    "duns": FieldSchema(name="duns", type=str, is_optional=True, is_list=False),
    "legal_business_name": FieldSchema(
        name="legal_business_name", type=str, is_optional=True, is_list=False
    ),
    "legal_business_name_raw": FieldSchema(
        name="legal_business_name_raw", type=str, is_optional=True, is_list=False
    ),
}

ASSISTANCE_RECIPIENT_ADDRESS_SCHEMA: dict[str, FieldSchema] = {
    "address_line1": FieldSchema(name="address_line1", type=str, is_optional=True, is_list=False),
    "address_line2": FieldSchema(name="address_line2", type=str, is_optional=True, is_list=False),
    "city": FieldSchema(name="city", type=str, is_optional=True, is_list=False),
    "state_or_province_code": FieldSchema(
        name="state_or_province_code", type=str, is_optional=True, is_list=False
    ),
    "zip_code": FieldSchema(name="zip_code", type=str, is_optional=True, is_list=False),
    "zip_code_plus4": FieldSchema(name="zip_code_plus4", type=str, is_optional=True, is_list=False),
    "country_code": FieldSchema(name="country_code", type=str, is_optional=True, is_list=False),
    "county_fips": FieldSchema(name="county_fips", type=str, is_optional=True, is_list=False),
    "state_fips": FieldSchema(name="state_fips", type=str, is_optional=True, is_list=False),
    "foreign_city_name": FieldSchema(
        name="foreign_city_name", type=str, is_optional=True, is_list=False
    ),
    "foreign_province_name": FieldSchema(
        name="foreign_province_name", type=str, is_optional=True, is_list=False
    ),
    "foreign_postal_code": FieldSchema(
        name="foreign_postal_code", type=str, is_optional=True, is_list=False
    ),
    "congressional_district_original": FieldSchema(
        name="congressional_district_original", type=str, is_optional=True, is_list=False
    ),
    "congressional_district_current": FieldSchema(
        name="congressional_district_current", type=str, is_optional=True, is_list=False
    ),
}

ASSISTANCE_PLACE_OF_PERFORMANCE_SCHEMA: dict[str, FieldSchema] = {
    "country": FieldSchema(name="country", type=str, is_optional=True, is_list=False),
    "state_code": FieldSchema(name="state_code", type=str, is_optional=True, is_list=False),
    "state_name": FieldSchema(name="state_name", type=str, is_optional=True, is_list=False),
    "state_fips": FieldSchema(name="state_fips", type=str, is_optional=True, is_list=False),
    "county_fips": FieldSchema(name="county_fips", type=str, is_optional=True, is_list=False),
    "county_name": FieldSchema(name="county_name", type=str, is_optional=True, is_list=False),
    "city_name": FieldSchema(name="city_name", type=str, is_optional=True, is_list=False),
    "zip_code": FieldSchema(name="zip_code", type=str, is_optional=True, is_list=False),
    "zip_plus_four": FieldSchema(name="zip_plus_four", type=str, is_optional=True, is_list=False),
    "code": FieldSchema(name="code", type=str, is_optional=True, is_list=False),
    "scope": FieldSchema(name="scope", type=str, is_optional=True, is_list=False),
    "foreign_location": FieldSchema(
        name="foreign_location", type=str, is_optional=True, is_list=False
    ),
}

ASSISTANCE_PERIOD_OF_PERFORMANCE_SCHEMA: dict[str, FieldSchema] = {
    "start_date": FieldSchema(name="start_date", type=date, is_optional=True, is_list=False),
    "current_end_date": FieldSchema(
        name="current_end_date", type=date, is_optional=True, is_list=False
    ),
}

ASSISTANCE_AWARD_LISTING_SCHEMA: dict[str, FieldSchema] = {
    "cfda_number": FieldSchema(name="cfda_number", type=str, is_optional=True, is_list=False),
    "is_primary": FieldSchema(name="is_primary", type=bool, is_optional=True, is_list=False),
    "obligated": FieldSchema(name="obligated", type=Decimal, is_optional=True, is_list=False),
    "pragmatic_obligations": FieldSchema(
        name="pragmatic_obligations", type=Decimal, is_optional=True, is_list=False
    ),
    "non_federal_funding_amount": FieldSchema(
        name="non_federal_funding_amount", type=Decimal, is_optional=True, is_list=False
    ),
    "indirect_cost_federal_share_amount": FieldSchema(
        name="indirect_cost_federal_share_amount", type=Decimal, is_optional=True, is_list=False
    ),
    "face_value_of_loan": FieldSchema(
        name="face_value_of_loan", type=Decimal, is_optional=True, is_list=False
    ),
    "loan_subsidy_cost": FieldSchema(
        name="loan_subsidy_cost", type=Decimal, is_optional=True, is_list=False
    ),
    "transactions_count": FieldSchema(
        name="transactions_count", type=int, is_optional=True, is_list=False
    ),
    "first_action_date": FieldSchema(
        name="first_action_date", type=date, is_optional=True, is_list=False
    ),
    "last_action_date": FieldSchema(
        name="last_action_date", type=date, is_optional=True, is_list=False
    ),
}

ASSISTANCE_TRANSACTION_SCHEMA: dict[str, FieldSchema] = {
    "key": FieldSchema(name="key", type=str, is_optional=True, is_list=False),
    "modification_number": FieldSchema(
        name="modification_number", type=str, is_optional=True, is_list=False
    ),
    "transaction_date": FieldSchema(
        name="transaction_date", type=date, is_optional=True, is_list=False
    ),
    "action_type": FieldSchema(name="action_type", type=str, is_optional=True, is_list=False),
    "assistance_type_code": FieldSchema(
        name="assistance_type_code", type=str, is_optional=True, is_list=False
    ),
    "correction_delete_indicator": FieldSchema(
        name="correction_delete_indicator", type=str, is_optional=True, is_list=False
    ),
    "cfda_number": FieldSchema(name="cfda_number", type=str, is_optional=True, is_list=False),
    "obligated": FieldSchema(name="obligated", type=Decimal, is_optional=True, is_list=False),
    "pragmatic_obligations": FieldSchema(
        name="pragmatic_obligations", type=Decimal, is_optional=True, is_list=False
    ),
    "non_federal_funding_amount": FieldSchema(
        name="non_federal_funding_amount", type=Decimal, is_optional=True, is_list=False
    ),
    "indirect_cost_federal_share_amount": FieldSchema(
        name="indirect_cost_federal_share_amount", type=Decimal, is_optional=True, is_list=False
    ),
    "face_value_of_loan": FieldSchema(
        name="face_value_of_loan", type=Decimal, is_optional=True, is_list=False
    ),
    "loan_subsidy_cost": FieldSchema(
        name="loan_subsidy_cost", type=Decimal, is_optional=True, is_list=False
    ),
    "award_amount_basis": FieldSchema(
        name="award_amount_basis", type=str, is_optional=True, is_list=False
    ),
    "award_recipient_basis": FieldSchema(
        name="award_recipient_basis", type=str, is_optional=True, is_list=False
    ),
    "action_date_fiscal_year": FieldSchema(
        name="action_date_fiscal_year", type=int, is_optional=True, is_list=False
    ),
    "last_modified_date": FieldSchema(
        name="last_modified_date", type=datetime, is_optional=True, is_list=False
    ),
    "initial_report_date": FieldSchema(
        name="initial_report_date", type=datetime, is_optional=True, is_list=False
    ),
}

# One schema for all four `/api/assistance/{grants,loans,direct_payments,other}/` endpoints, which share their fields and shapes.
ASSISTANCE_AWARD_SCHEMA: dict[str, FieldSchema] = {
    "key": FieldSchema(name="key", type=str, is_optional=True, is_list=False),
    "fain": FieldSchema(name="fain", type=str, is_optional=True, is_list=False),
    "uri": FieldSchema(name="uri", type=str, is_optional=True, is_list=False),
    "award_date": FieldSchema(name="award_date", type=date, is_optional=True, is_list=False),
    "last_action_date": FieldSchema(
        name="last_action_date", type=date, is_optional=True, is_list=False
    ),
    "last_modified_date": FieldSchema(
        name="last_modified_date", type=datetime, is_optional=True, is_list=False
    ),
    "fiscal_year": FieldSchema(name="fiscal_year", type=int, is_optional=True, is_list=False),
    "assistance_type": FieldSchema(
        name="assistance_type",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "record_type": FieldSchema(name="record_type", type=str, is_optional=True, is_list=False),
    "cfda_number": FieldSchema(name="cfda_number", type=str, is_optional=True, is_list=False),
    "title": FieldSchema(name="title", type=str, is_optional=True, is_list=False),
    "summary": FieldSchema(name="summary", type=str, is_optional=True, is_list=False),
    "purposes_differ": FieldSchema(
        name="purposes_differ", type=bool, is_optional=True, is_list=False
    ),
    "obligated": FieldSchema(name="obligated", type=Decimal, is_optional=True, is_list=False),
    "pragmatic_obligations": FieldSchema(
        name="pragmatic_obligations", type=Decimal, is_optional=True, is_list=False
    ),
    "non_federal_funding_amount": FieldSchema(
        name="non_federal_funding_amount", type=Decimal, is_optional=True, is_list=False
    ),
    "indirect_cost_federal_share_amount": FieldSchema(
        name="indirect_cost_federal_share_amount", type=Decimal, is_optional=True, is_list=False
    ),
    "face_value_of_loan": FieldSchema(
        name="face_value_of_loan", type=Decimal, is_optional=True, is_list=False
    ),
    "loan_subsidy_cost": FieldSchema(
        name="loan_subsidy_cost", type=Decimal, is_optional=True, is_list=False
    ),
    "insurance_coverage_amount": FieldSchema(
        name="insurance_coverage_amount", type=Decimal, is_optional=True, is_list=False
    ),
    "award_total_obligated": FieldSchema(
        name="award_total_obligated", type=Decimal, is_optional=True, is_list=False
    ),
    "award_total_outlayed": FieldSchema(
        name="award_total_outlayed", type=Decimal, is_optional=True, is_list=False
    ),
    "award_total_non_federal_funding": FieldSchema(
        name="award_total_non_federal_funding", type=Decimal, is_optional=True, is_list=False
    ),
    "award_total_face_value_of_loan": FieldSchema(
        name="award_total_face_value_of_loan", type=Decimal, is_optional=True, is_list=False
    ),
    "award_total_loan_subsidy_cost": FieldSchema(
        name="award_total_loan_subsidy_cost", type=Decimal, is_optional=True, is_list=False
    ),
    "covid19_obligated": FieldSchema(
        name="covid19_obligated", type=Decimal, is_optional=True, is_list=False
    ),
    "covid19_outlayed": FieldSchema(
        name="covid19_outlayed", type=Decimal, is_optional=True, is_list=False
    ),
    "iija_obligated": FieldSchema(
        name="iija_obligated", type=Decimal, is_optional=True, is_list=False
    ),
    "iija_outlayed": FieldSchema(
        name="iija_outlayed", type=Decimal, is_optional=True, is_list=False
    ),
    "transactions_count": FieldSchema(
        name="transactions_count", type=int, is_optional=True, is_list=False
    ),
    "listings_count": FieldSchema(name="listings_count", type=int, is_optional=True, is_list=False),
    "assistance_types_count": FieldSchema(
        name="assistance_types_count", type=int, is_optional=True, is_list=False
    ),
    "award_amount_basis": FieldSchema(
        name="award_amount_basis", type=str, is_optional=True, is_list=False
    ),
    "award_recipient_basis": FieldSchema(
        name="award_recipient_basis", type=str, is_optional=True, is_list=False
    ),
    "business_funds_indicator": FieldSchema(
        name="business_funds_indicator", type=str, is_optional=True, is_list=False
    ),
    "disaster_emergency_fund_codes": FieldSchema(
        name="disaster_emergency_fund_codes", type=str, is_optional=True, is_list=False
    ),
    "funding_opportunity_number": FieldSchema(
        name="funding_opportunity_number", type=str, is_optional=True, is_list=False
    ),
    "funding_opportunity_goals_text": FieldSchema(
        name="funding_opportunity_goals_text", type=str, is_optional=True, is_list=False
    ),
    "sai_number": FieldSchema(name="sai_number", type=str, is_optional=True, is_list=False),
    "former_award_keys": FieldSchema(
        name="former_award_keys", type=str, is_optional=True, is_list=True
    ),
    "treasury_accounts_funding_this_award": FieldSchema(
        name="treasury_accounts_funding_this_award", type=str, is_optional=True, is_list=False
    ),
    "federal_accounts_funding_this_award": FieldSchema(
        name="federal_accounts_funding_this_award", type=str, is_optional=True, is_list=False
    ),
    "object_classes_funding_this_award": FieldSchema(
        name="object_classes_funding_this_award", type=str, is_optional=True, is_list=False
    ),
    "program_activities_funding_this_award": FieldSchema(
        name="program_activities_funding_this_award", type=str, is_optional=True, is_list=False
    ),
    "transactions": FieldSchema(
        name="transactions",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="AssistanceTransaction",
    ),
    "recipient": FieldSchema(
        name="recipient",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="AssistanceRecipient",
    ),
    "recipient_address": FieldSchema(
        name="recipient_address",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="AssistanceRecipientAddress",
    ),
    "place_of_performance": FieldSchema(
        name="place_of_performance",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="AssistancePlaceOfPerformance",
    ),
    "awarding_office": FieldSchema(
        name="awarding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
    "funding_office": FieldSchema(
        name="funding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
    "assistance_listing": FieldSchema(
        name="assistance_listing",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CFDANumber",
    ),
    "period_of_performance": FieldSchema(
        name="period_of_performance",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="AssistancePeriodOfPerformance",
    ),
    "officers": FieldSchema(
        name="officers", type=dict, is_optional=True, is_list=False, nested_model="Officers"
    ),
    "obligations_by_fiscal_year": FieldSchema(
        name="obligations_by_fiscal_year",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="FiscalYearObligation",
    ),
    "listings": FieldSchema(
        name="listings",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="AssistanceAwardListing",
    ),
}


# ============================================================================
# SCHEMA REGISTRY MAPPING
# ============================================================================

# One action on an award: its `action_type` is a code object from the `/transactions/` sub-routes and a bare code in the `transactions` expand, and a bare `transactions` leaf sends the stored snapshot with the fields after `action_type` too.
AWARD_TRANSACTION_SCHEMA: dict[str, FieldSchema] = {
    "modification_number": FieldSchema(
        name="modification_number", type=str, is_optional=True, is_list=False
    ),
    "transaction_date": FieldSchema(
        name="transaction_date", type=date, is_optional=True, is_list=False
    ),
    "obligated": FieldSchema(name="obligated", type=Decimal, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "action_type": FieldSchema(
        name="action_type",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "transaction_number": FieldSchema(
        name="transaction_number", type=str, is_optional=True, is_list=False
    ),
    "created_by": FieldSchema(name="created_by", type=str, is_optional=True, is_list=False),
    "created_date": FieldSchema(name="created_date", type=date, is_optional=True, is_list=False),
    "last_modified_by": FieldSchema(
        name="last_modified_by", type=str, is_optional=True, is_list=False
    ),
    "last_modified_date": FieldSchema(
        name="last_modified_date", type=datetime, is_optional=True, is_list=False
    ),
    "current_completion_date": FieldSchema(
        name="current_completion_date", type=date, is_optional=True, is_list=False
    ),
    "ultimate_completion_date": FieldSchema(
        name="ultimate_completion_date", type=date, is_optional=True, is_list=False
    ),
    "last_date_to_order": FieldSchema(
        name="last_date_to_order", type=date, is_optional=True, is_list=False
    ),
    "base_and_all_options_value": FieldSchema(
        name="base_and_all_options_value", type=Decimal, is_optional=True, is_list=False
    ),
    "base_and_exercised_options_value": FieldSchema(
        name="base_and_exercised_options_value", type=Decimal, is_optional=True, is_list=False
    ),
    "total_estimated_order_value": FieldSchema(
        name="total_estimated_order_value", type=Decimal, is_optional=True, is_list=False
    ),
    "non_governmental_dollars": FieldSchema(
        name="non_governmental_dollars", type=Decimal, is_optional=True, is_list=False
    ),
    "undefinitized_action": FieldSchema(
        name="undefinitized_action", type=str, is_optional=True, is_list=False
    ),
    "contingency_humanitarian_or_peacekeeping_operation": FieldSchema(
        name="contingency_humanitarian_or_peacekeeping_operation",
        type=str,
        is_optional=True,
        is_list=False,
    ),
    "purchase_card_as_payment_method": FieldSchema(
        name="purchase_card_as_payment_method", type=bool, is_optional=True, is_list=False
    ),
    "domestic_or_foreign_entity": FieldSchema(
        name="domestic_or_foreign_entity", type=str, is_optional=True, is_list=False
    ),
    "approved_by": FieldSchema(name="approved_by", type=str, is_optional=True, is_list=False),
    "approval_date": FieldSchema(name="approval_date", type=date, is_optional=True, is_list=False),
    "status": FieldSchema(name="status", type=str, is_optional=True, is_list=False),
    "closed_status": FieldSchema(name="closed_status", type=bool, is_optional=True, is_list=False),
    "closed_by": FieldSchema(name="closed_by", type=str, is_optional=True, is_list=False),
    "closed_date": FieldSchema(name="closed_date", type=date, is_optional=True, is_list=False),
}


# A row of a budget account's `/quarters/` sub-route: one TAS in one quarter.
BUDGET_ACCOUNT_QUARTER_SCHEMA: dict[str, FieldSchema] = {
    "tas": FieldSchema(name="tas", type=str, is_optional=True, is_list=False),
    "quarter": FieldSchema(name="quarter", type=int, is_optional=True, is_list=False),
    "period": FieldSchema(name="period", type=str, is_optional=True, is_list=False),
    "obligated_quarterly": FieldSchema(
        name="obligated_quarterly", type=Decimal, is_optional=True, is_list=False
    ),
    "outlayed_quarterly": FieldSchema(
        name="outlayed_quarterly", type=Decimal, is_optional=True, is_list=False
    ),
    "obligated_cumulative": FieldSchema(
        name="obligated_cumulative", type=Decimal, is_optional=True, is_list=False
    ),
    "outlayed_cumulative": FieldSchema(
        name="outlayed_cumulative", type=Decimal, is_optional=True, is_list=False
    ),
    "quarterly_source": FieldSchema(
        name="quarterly_source", type=str, is_optional=True, is_list=False
    ),
}


# A contract's period of performance, as the budget flow routes send it.
CONTRACT_PERIOD_OF_PERFORMANCE_SCHEMA: dict[str, FieldSchema] = {
    "start_date": FieldSchema(name="start_date", type=date, is_optional=True, is_list=False),
    "current_end_date": FieldSchema(
        name="current_end_date", type=date, is_optional=True, is_list=False
    ),
    "ultimate_completion_date": FieldSchema(
        name="ultimate_completion_date", type=date, is_optional=True, is_list=False
    ),
}


# One contract behind a budget flow row: the minimal contract tango attaches per PIID.
BUDGET_FLOW_CONTRACT_SCHEMA: dict[str, FieldSchema] = {
    "key": FieldSchema(name="key", type=str, is_optional=True, is_list=False),
    "piid": FieldSchema(name="piid", type=str, is_optional=True, is_list=False),
    "award_date": FieldSchema(name="award_date", type=date, is_optional=True, is_list=False),
    "naics_code": FieldSchema(name="naics_code", type=str, is_optional=True, is_list=False),
    "psc_code": FieldSchema(name="psc_code", type=str, is_optional=True, is_list=False),
    "obligated": FieldSchema(name="obligated", type=Decimal, is_optional=True, is_list=False),
    "period_of_performance": FieldSchema(
        name="period_of_performance",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="ContractPeriodOfPerformance",
    ),
}


# The recipient a budget account's `/recipients/` row names.
BUDGET_FLOW_RECIPIENT_SCHEMA: dict[str, FieldSchema] = {
    "uei": FieldSchema(name="uei", type=str, is_optional=True, is_list=False),
    "legal_business_name": FieldSchema(
        name="legal_business_name", type=str, is_optional=True, is_list=False
    ),
    "dba_name": FieldSchema(name="dba_name", type=str, is_optional=True, is_list=False),
}


# A row of a budget account's `/recipients/` sub-route: one funding office and recipient. `piids` comes only when `contracts` was cut short.
BUDGET_ACCOUNT_RECIPIENT_SCHEMA: dict[str, FieldSchema] = {
    "funding_organization_id": FieldSchema(
        name="funding_organization_id", type=str, is_optional=True, is_list=False
    ),
    "recipient_id": FieldSchema(name="recipient_id", type=str, is_optional=True, is_list=False),
    "contract_obligated": FieldSchema(
        name="contract_obligated", type=Decimal, is_optional=True, is_list=False
    ),
    "contract_outlayed": FieldSchema(
        name="contract_outlayed", type=Decimal, is_optional=True, is_list=False
    ),
    "n_contracts": FieldSchema(name="n_contracts", type=int, is_optional=True, is_list=False),
    "piids": FieldSchema(name="piids", type=str, is_optional=True, is_list=True),
    "contracts_truncated": FieldSchema(
        name="contracts_truncated", type=bool, is_optional=True, is_list=False
    ),
    "funding_office": FieldSchema(
        name="funding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
    "recipient": FieldSchema(
        name="recipient",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="BudgetFlowRecipient",
    ),
    "contracts": FieldSchema(
        name="contracts",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="BudgetFlowContract",
    ),
}


# The budget account context an entity's `/budget-flows/` row carries.
BUDGET_FLOW_ACCOUNT_SCHEMA: dict[str, FieldSchema] = {
    "account_title": FieldSchema(name="account_title", type=str, is_optional=True, is_list=False),
    "agency_code": FieldSchema(name="agency_code", type=str, is_optional=True, is_list=False),
    "agency_name": FieldSchema(name="agency_name", type=str, is_optional=True, is_list=False),
    "bureau_name": FieldSchema(name="bureau_name", type=str, is_optional=True, is_list=False),
    "bea_category": FieldSchema(name="bea_category", type=str, is_optional=True, is_list=False),
    "enacted_ba": FieldSchema(name="enacted_ba", type=Decimal, is_optional=True, is_list=False),
    "obligated_total": FieldSchema(
        name="obligated_total", type=Decimal, is_optional=True, is_list=False
    ),
    "contract_share_of_obligated_capped": FieldSchema(
        name="contract_share_of_obligated_capped", type=Decimal, is_optional=True, is_list=False
    ),
}


# A row of an entity's `/budget-flows/` sub-route: one federal account-year that paid it. `piids` comes only when `contracts` was cut short.
ENTITY_BUDGET_FLOW_SCHEMA: dict[str, FieldSchema] = {
    "federal_account_symbol": FieldSchema(
        name="federal_account_symbol", type=str, is_optional=True, is_list=False
    ),
    "fiscal_year": FieldSchema(name="fiscal_year", type=int, is_optional=True, is_list=False),
    "funding_organization_id": FieldSchema(
        name="funding_organization_id", type=str, is_optional=True, is_list=False
    ),
    "contract_obligated": FieldSchema(
        name="contract_obligated", type=Decimal, is_optional=True, is_list=False
    ),
    "contract_outlayed": FieldSchema(
        name="contract_outlayed", type=Decimal, is_optional=True, is_list=False
    ),
    "n_contracts": FieldSchema(name="n_contracts", type=int, is_optional=True, is_list=False),
    "piids": FieldSchema(name="piids", type=str, is_optional=True, is_list=True),
    "contracts_truncated": FieldSchema(
        name="contracts_truncated", type=bool, is_optional=True, is_list=False
    ),
    "account": FieldSchema(
        name="account", type=dict, is_optional=True, is_list=False, nested_model="BudgetFlowAccount"
    ),
    "funding_office": FieldSchema(
        name="funding_office",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="OrganizationOffice",
    ),
    "contracts": FieldSchema(
        name="contracts",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="BudgetFlowContract",
    ),
}


# One period of a metrics response; `agency` and `department` come with `group_by`, and `rolling_avg` with `rolling`.
METRICS_ROW_SCHEMA: dict[str, FieldSchema] = {
    "year": FieldSchema(name="year", type=int, is_optional=True, is_list=False),
    "quarter": FieldSchema(name="quarter", type=int, is_optional=True, is_list=False),
    "month": FieldSchema(name="month", type=int, is_optional=True, is_list=False),
    "agency": FieldSchema(name="agency", type=str, is_optional=True, is_list=False),
    "department": FieldSchema(name="department", type=str, is_optional=True, is_list=False),
    "awards_count": FieldSchema(name="awards_count", type=int, is_optional=True, is_list=False),
    "awards_obligated": FieldSchema(
        name="awards_obligated", type=Decimal, is_optional=True, is_list=False
    ),
    "subawards_count": FieldSchema(
        name="subawards_count", type=int, is_optional=True, is_list=False
    ),
    "subawards_obligated": FieldSchema(
        name="subawards_obligated", type=Decimal, is_optional=True, is_list=False
    ),
    "rolling_avg": FieldSchema(name="rolling_avg", type=Decimal, is_optional=True, is_list=False),
}


# The NAICS, PSC, and entity metrics routes' response; each names its subject in one of `naics_code`, `psc_code`, and `recipient`.
METRICS_RESPONSE_SCHEMA: dict[str, FieldSchema] = {
    "count": FieldSchema(name="count", type=int, is_optional=True, is_list=False),
    "description": FieldSchema(name="description", type=str, is_optional=True, is_list=False),
    "warning": FieldSchema(name="warning", type=str, is_optional=True, is_list=False),
    "naics_code": FieldSchema(
        name="naics_code",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "psc_code": FieldSchema(
        name="psc_code", type=dict, is_optional=True, is_list=False, nested_model="CodeDescription"
    ),
    "recipient": FieldSchema(
        name="recipient",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="RecipientProfile",
    ),
    "results": FieldSchema(
        name="results", type=dict, is_optional=True, is_list=True, nested_model="MetricsRow"
    ),
}


# One of the caller's API keys, from `/api/api-keys/`.
API_KEY_SCHEMA: dict[str, FieldSchema] = {
    "name": FieldSchema(name="name", type=str, is_optional=True, is_list=False),
    "key": FieldSchema(name="key", type=str, is_optional=True, is_list=False),
    "created": FieldSchema(name="created", type=datetime, is_optional=True, is_list=False),
    "is_active": FieldSchema(name="is_active", type=bool, is_optional=True, is_list=False),
}

# `/api/version/`.
VERSION_INFO_SCHEMA: dict[str, FieldSchema] = {
    "version": FieldSchema(name="version", type=str, is_optional=True, is_list=False),
    "date": FieldSchema(name="date", type=str, is_optional=True, is_list=False),
}


# The corpus totals of the SLED coverage rollup; `by_status` maps each status to its count.
SLED_COVERAGE_TOTALS_SCHEMA: dict[str, FieldSchema] = {
    "opportunities": FieldSchema(name="opportunities", type=int, is_optional=True, is_list=False),
    "forecasts": FieldSchema(name="forecasts", type=int, is_optional=True, is_list=False),
    "jurisdictions_covered": FieldSchema(
        name="jurisdictions_covered", type=int, is_optional=True, is_list=False
    ),
    "by_status": FieldSchema(name="by_status", type=dict, is_optional=True, is_list=False),
}


# One state of the SLED coverage rollup; `by_status` maps each of the five statuses to its count.
SLED_STATE_COVERAGE_SCHEMA: dict[str, FieldSchema] = {
    "state": FieldSchema(name="state", type=str, is_optional=True, is_list=False),
    "total_count": FieldSchema(name="total_count", type=int, is_optional=True, is_list=False),
    "by_status": FieldSchema(name="by_status", type=dict, is_optional=True, is_list=False),
    "jurisdictions": FieldSchema(name="jurisdictions", type=str, is_optional=True, is_list=True),
    "last_change_observed_at": FieldSchema(
        name="last_change_observed_at", type=datetime, is_optional=True, is_list=False
    ),
}


# `/api/sled/opportunities/coverage/`.
SLED_COVERAGE_SCHEMA: dict[str, FieldSchema] = {
    "generated_at": FieldSchema(
        name="generated_at", type=datetime, is_optional=True, is_list=False
    ),
    "totals": FieldSchema(
        name="totals", type=dict, is_optional=True, is_list=False, nested_model="SledCoverageTotals"
    ),
    "states": FieldSchema(
        name="states", type=dict, is_optional=True, is_list=True, nested_model="SledStateCoverage"
    ),
}


# A text field's move in a SLED revision.
SLED_REVISION_CHANGE_SCHEMA: dict[str, FieldSchema] = {
    "from": FieldSchema(name="from", type=str, is_optional=True, is_list=False),
    "to": FieldSchema(name="to", type=str, is_optional=True, is_list=False),
}

# A SLED revision cuts a changed value past 500 characters to this object; a shorter one arrives as plain text, which stays a string.
SLED_REVISION_TRUNCATED_TEXT_SCHEMA: dict[str, FieldSchema] = {
    "truncated": FieldSchema(name="truncated", type=str, is_optional=True, is_list=False),
    "length": FieldSchema(name="length", type=int, is_optional=True, is_list=False),
}

SLED_REVISION_DESCRIPTION_CHANGE_SCHEMA: dict[str, FieldSchema] = {
    "from": FieldSchema(
        name="from",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SledRevisionTruncatedText",
    ),
    "to": FieldSchema(
        name="to",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SledRevisionTruncatedText",
    ),
}

SLED_REVISION_DATE_CHANGE_SCHEMA: dict[str, FieldSchema] = {
    "from": FieldSchema(name="from", type=datetime, is_optional=True, is_list=False),
    "to": FieldSchema(name="to", type=datetime, is_optional=True, is_list=False),
}

SLED_REVISION_CODES_CHANGE_SCHEMA: dict[str, FieldSchema] = {
    "from": FieldSchema(name="from", type=str, is_optional=True, is_list=True),
    "to": FieldSchema(name="to", type=str, is_optional=True, is_list=True),
}

# The documents a SLED revision added, removed, or replaced under the same path.
SLED_REVISION_FILES_CHANGE_SCHEMA: dict[str, FieldSchema] = {
    "added": FieldSchema(name="added", type=str, is_optional=True, is_list=True),
    "removed": FieldSchema(name="removed", type=str, is_optional=True, is_list=True),
    "replaced": FieldSchema(name="replaced", type=str, is_optional=True, is_list=True),
}


def _revision_change(name: str, nested_model: str) -> FieldSchema:
    return FieldSchema(
        name=name, type=dict, is_optional=True, is_list=False, nested_model=nested_model
    )


# A SLED revision's `changes`: one key per curated field that moved, the only fields a revision diffs.
SLED_REVISION_CHANGES_SCHEMA: dict[str, FieldSchema] = {
    **{
        name: _revision_change(name, "SledRevisionChange")
        for name in (
            "title",
            "source_status",
            "agency",
            "contact_name",
            "contact_email",
            "contact_phone",
            "solicitation_number",
        )
    },
    "description": _revision_change("description", "SledRevisionDescriptionChange"),
    "due_date": _revision_change("due_date", "SledRevisionDateChange"),
    "posted_date": _revision_change("posted_date", "SledRevisionDateChange"),
    "category_codes": _revision_change("category_codes", "SledRevisionCodesChange"),
    "files": _revision_change("files", "SledRevisionFilesChange"),
}

# A row of a SLED solicitation's `/revisions/` sub-route, and of its `revisions(...)` expand.
SLED_OPPORTUNITY_REVISION_SCHEMA: dict[str, FieldSchema] = {
    "observed_at": FieldSchema(name="observed_at", type=datetime, is_optional=True, is_list=False),
    "sequence": FieldSchema(name="sequence", type=int, is_optional=True, is_list=False),
    "kind": FieldSchema(name="kind", type=str, is_optional=True, is_list=False),
    "changed_fields": FieldSchema(name="changed_fields", type=str, is_optional=True, is_list=True),
    "changes": FieldSchema(
        name="changes",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="SledRevisionChanges",
    ),
    "source_declared": FieldSchema(
        name="source_declared", type=bool, is_optional=True, is_list=False
    ),
}

# The curated part of a SLED solicitation; the generated overlay adds every other field, and `revisions` shares the sub-route's row schema.
SLED_OPPORTUNITY_SCHEMA: dict[str, FieldSchema] = {
    "revisions": FieldSchema(
        name="revisions",
        type=dict,
        is_optional=True,
        is_list=True,
        nested_model="SledOpportunityRevision",
    ),
}


# A SAM address on an exclusion, keyed as SAM sends it.
EXCLUSION_ADDRESS_SCHEMA: dict[str, FieldSchema] = {
    "addressLine1": FieldSchema(name="addressLine1", type=str, is_optional=True, is_list=False),
    "addressLine2": FieldSchema(name="addressLine2", type=str, is_optional=True, is_list=False),
    "city": FieldSchema(name="city", type=str, is_optional=True, is_list=False),
    "stateOrProvinceCode": FieldSchema(
        name="stateOrProvinceCode", type=str, is_optional=True, is_list=False
    ),
    "zipCode": FieldSchema(name="zipCode", type=str, is_optional=True, is_list=False),
    "zipCodePlus4": FieldSchema(name="zipCodePlus4", type=str, is_optional=True, is_list=False),
    "countryCode": FieldSchema(name="countryCode", type=str, is_optional=True, is_list=False),
}

# The exclusion an exclusion cross-references, keyed as SAM sends it.
EXCLUSION_REFERENCE_SCHEMA: dict[str, FieldSchema] = {
    "exclusionName": FieldSchema(name="exclusionName", type=str, is_optional=True, is_list=False),
    "type": FieldSchema(name="type", type=str, is_optional=True, is_list=False),
}

# The curated part of an exclusion; the generated overlay adds every other field.
EXCLUSION_SCHEMA: dict[str, FieldSchema] = {
    "primary_address": FieldSchema(
        name="primary_address",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="ExclusionAddress",
    ),
    "secondary_address": FieldSchema(
        name="secondary_address",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="ExclusionAddress",
    ),
    "references": FieldSchema(
        name="references",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="ExclusionReference",
    ),
}


# The awarding IDV a labor-category rate comes from.
LCAT_IDV_SCHEMA: dict[str, FieldSchema] = {
    "key": FieldSchema(name="key", type=str, is_optional=True, is_list=False),
    "piid": FieldSchema(name="piid", type=str, is_optional=True, is_list=False),
    "award_date": FieldSchema(name="award_date", type=date, is_optional=True, is_list=False),
}

# The vendor a labor-category rate belongs to.
LCAT_RECIPIENT_SCHEMA: dict[str, FieldSchema] = {
    "uei": FieldSchema(name="uei", type=str, is_optional=True, is_list=False),
    "display_name": FieldSchema(name="display_name", type=str, is_optional=True, is_list=False),
}

# A row of an entity's or an IDV's `/lcats/` sub-route: one GSA CALC labor-category rate.
LCAT_SCHEMA: dict[str, FieldSchema] = {
    "uuid": FieldSchema(name="uuid", type=str, is_optional=True, is_list=False),
    "labor_category": FieldSchema(name="labor_category", type=str, is_optional=True, is_list=False),
    "current_price": FieldSchema(
        name="current_price", type=Decimal, is_optional=True, is_list=False
    ),
    "education_level": FieldSchema(
        name="education_level", type=str, is_optional=True, is_list=False
    ),
    "min_years_experience": FieldSchema(
        name="min_years_experience", type=int, is_optional=True, is_list=False
    ),
    "experience_range": FieldSchema(
        name="experience_range", type=str, is_optional=True, is_list=False
    ),
    "security_clearance": FieldSchema(
        name="security_clearance", type=str, is_optional=True, is_list=False
    ),
    "worksite": FieldSchema(name="worksite", type=str, is_optional=True, is_list=False),
    "schedule": FieldSchema(name="schedule", type=str, is_optional=True, is_list=False),
    "sin": FieldSchema(name="sin", type=str, is_optional=True, is_list=False),
    "category": FieldSchema(name="category", type=str, is_optional=True, is_list=False),
    "subcategory": FieldSchema(name="subcategory", type=str, is_optional=True, is_list=False),
    "contract_start": FieldSchema(
        name="contract_start", type=date, is_optional=True, is_list=False
    ),
    "contract_end": FieldSchema(name="contract_end", type=date, is_optional=True, is_list=False),
    "business_size": FieldSchema(
        name="business_size",
        type=dict,
        is_optional=True,
        is_list=False,
        nested_model="CodeDescription",
    ),
    "idv": FieldSchema(
        name="idv", type=dict, is_optional=True, is_list=False, nested_model="LcatIdv"
    ),
    "recipient": FieldSchema(
        name="recipient", type=dict, is_optional=True, is_list=False, nested_model="LcatRecipient"
    ),
}

EXPLICIT_SCHEMAS: dict[str, dict[str, FieldSchema]] = {
    "Office": OFFICE_SCHEMA,
    "AwardOffice": AWARD_OFFICE_SCHEMA,
    "OrganizationOffice": ORGANIZATION_OFFICE_SCHEMA,
    "Location": LOCATION_SCHEMA,
    "PlaceOfPerformance": PLACE_OF_PERFORMANCE_SCHEMA,
    "Competition": COMPETITION_SCHEMA,
    # Alias: CONTRACT_SCHEMA/IDV_SCHEMA reference the competition leaf as
    # "ContractOrIDVCompetition" (the models.py dataclass name); it is the same
    # field set as Competition. Register both so nested shape selection resolves.
    "ContractOrIDVCompetition": COMPETITION_SCHEMA,
    "ParentAward": PARENT_AWARD_SCHEMA,
    "LegislativeMandates": LEGISLATIVE_MANDATES_SCHEMA,
    "SubawardsSummary": SUBAWARDS_SUMMARY_SCHEMA,
    "FiscalYearObligation": FISCAL_YEAR_OBLIGATION_SCHEMA,
    "Department": DEPARTMENT_SCHEMA,
    "Contact": CONTACT_SCHEMA,
    "RecipientProfile": RECIPIENT_PROFILE_SCHEMA,
    "Contract": CONTRACT_SCHEMA,
    "IDVPeriodOfPerformance": PERIOD_OF_PERFORMANCE_IDV_SCHEMA,
    "Officers": OFFICERS_SCHEMA,
    "Entity": ENTITY_SCHEMA,
    "Forecast": FORECAST_SCHEMA,
    "Opportunity": OPPORTUNITY_SCHEMA,
    "Notice": NOTICE_SCHEMA,
    "Protest": PROTEST_SCHEMA,
    "ProtestDocket": PROTEST_DOCKET_SCHEMA,
    "ContractAppeal": CONTRACT_APPEAL_SCHEMA,
    "FederalRegisterDocument": FEDERAL_REGISTER_DOCUMENT_SCHEMA,
    "AwardAnnouncement": AWARD_ANNOUNCEMENT_SCHEMA,
    "AwardAnnouncementAwardee": AWARD_ANNOUNCEMENT_AWARDEE_SCHEMA,
    "EbuyRequest": EBUY_REQUEST_SCHEMA,
    "EbuyAttachment": EBUY_ATTACHMENT_SCHEMA,
    "Agency": AGENCY_SCHEMA,
    "Grant": GRANT_SCHEMA,
    # Vehicles (Awards)
    "Vehicle": VEHICLE_SCHEMA,
    "IDV": IDV_SCHEMA,
    "VehicleCompetitionDetails": VEHICLE_COMPETITION_DETAILS_SCHEMA,
    "VehicleAgencyDetails": VEHICLE_AGENCY_DETAILS_SCHEMA,
    "VehicleMetrics": VEHICLE_METRICS_SCHEMA,
    # Nested schemas for Grant fields
    "CFDANumber": CFDA_NUMBER_SCHEMA,
    "CodeDescription": CODE_DESCRIPTION_SCHEMA,
    "ContractVehicle": CONTRACT_VEHICLE_SCHEMA,
    "GrantAttachment": GRANT_ATTACHMENT_SCHEMA,
    # Additional list endpoints
    "Organization": ORGANIZATION_SCHEMA,
    "OTA": OTA_SCHEMA,
    "OTIDV": OTIDV_SCHEMA,
    "Subaward": SUBAWARD_SCHEMA,
    "SubawardDetails": SUBAWARD_DETAILS_SCHEMA,
    "FsrsDetails": FSRS_DETAILS_SCHEMA,
    "SubawardPlaceOfPerformance": SUBAWARD_PLACE_OF_PERFORMANCE_SCHEMA,
    "HighlyCompensatedOfficer": HIGHLY_COMPENSATED_OFFICER_SCHEMA,
    "Subgrant": SUBGRANT_SCHEMA,
    "SubgrantDetails": SUBGRANT_DETAILS_SCHEMA,
    "SubgrantFsrsDetails": SUBGRANT_FSRS_DETAILS_SCHEMA,
    "SubgrantPrimeRecipient": SUBGRANT_PRIME_RECIPIENT_SCHEMA,
    "SubgrantRecipient": SUBGRANT_RECIPIENT_SCHEMA,
    # GSA eLibrary
    "GsaElibraryContract": GSA_ELIBRARY_CONTRACT_SCHEMA,
    "GsaElibraryIdvRef": GSA_ELIBRARY_IDV_REF_SCHEMA,
    # IT Dashboard
    "ITDashboardInvestment": ITDASHBOARD_INVESTMENT_SCHEMA,
    # Financial assistance awards
    "AssistanceAward": ASSISTANCE_AWARD_SCHEMA,
    "AssistanceRecipient": ASSISTANCE_RECIPIENT_SCHEMA,
    "AssistanceRecipientAddress": ASSISTANCE_RECIPIENT_ADDRESS_SCHEMA,
    "AssistancePlaceOfPerformance": ASSISTANCE_PLACE_OF_PERFORMANCE_SCHEMA,
    "AssistancePeriodOfPerformance": ASSISTANCE_PERIOD_OF_PERFORMANCE_SCHEMA,
    "AssistanceAwardListing": ASSISTANCE_AWARD_LISTING_SCHEMA,
    "AssistanceTransaction": ASSISTANCE_TRANSACTION_SCHEMA,
    "ApiKey": API_KEY_SCHEMA,
    "AwardTransaction": AWARD_TRANSACTION_SCHEMA,
    "BudgetAccountQuarter": BUDGET_ACCOUNT_QUARTER_SCHEMA,
    "BudgetAccountRecipient": BUDGET_ACCOUNT_RECIPIENT_SCHEMA,
    "BudgetFlowAccount": BUDGET_FLOW_ACCOUNT_SCHEMA,
    "BudgetFlowContract": BUDGET_FLOW_CONTRACT_SCHEMA,
    "BudgetFlowRecipient": BUDGET_FLOW_RECIPIENT_SCHEMA,
    "ContractPeriodOfPerformance": CONTRACT_PERIOD_OF_PERFORMANCE_SCHEMA,
    "EntityBudgetFlow": ENTITY_BUDGET_FLOW_SCHEMA,
    "MetricsResponse": METRICS_RESPONSE_SCHEMA,
    "MetricsRow": METRICS_ROW_SCHEMA,
    "SledCoverage": SLED_COVERAGE_SCHEMA,
    "SledCoverageTotals": SLED_COVERAGE_TOTALS_SCHEMA,
    "SledOpportunity": SLED_OPPORTUNITY_SCHEMA,
    "SledOpportunityRevision": SLED_OPPORTUNITY_REVISION_SCHEMA,
    "SledRevisionChange": SLED_REVISION_CHANGE_SCHEMA,
    "SledRevisionChanges": SLED_REVISION_CHANGES_SCHEMA,
    "SledRevisionCodesChange": SLED_REVISION_CODES_CHANGE_SCHEMA,
    "SledRevisionDateChange": SLED_REVISION_DATE_CHANGE_SCHEMA,
    "SledRevisionDescriptionChange": SLED_REVISION_DESCRIPTION_CHANGE_SCHEMA,
    "SledRevisionFilesChange": SLED_REVISION_FILES_CHANGE_SCHEMA,
    "SledRevisionTruncatedText": SLED_REVISION_TRUNCATED_TEXT_SCHEMA,
    "SledStateCoverage": SLED_STATE_COVERAGE_SCHEMA,
    "VersionInfo": VERSION_INFO_SCHEMA,
    "AssistanceRecipientOwner": ASSISTANCE_RECIPIENT_OWNER_SCHEMA,
    "Exclusion": EXCLUSION_SCHEMA,
    "ExclusionAddress": EXCLUSION_ADDRESS_SCHEMA,
    "ExclusionReference": EXCLUSION_REFERENCE_SCHEMA,
    "FederalRegisterAgency": FEDERAL_REGISTER_AGENCY_SCHEMA,
    "ForecastContact": FORECAST_CONTACT_SCHEMA,
    "Lcat": LCAT_SCHEMA,
    "LcatIdv": LCAT_IDV_SCHEMA,
    "LcatRecipient": LCAT_RECIPIENT_SCHEMA,
}


def get_explicit_schema(model_name: str) -> dict[str, FieldSchema] | None:
    """Get explicit schema for a model by name

    Args:
        model_name: Name of the model (e.g., "Contract", "Entity")

    Returns:
        Dictionary mapping field names to FieldSchema objects, or None if not found

    Examples:
        >>> schema = get_explicit_schema("Contract")
        >>> "key" in schema
        True
        >>> schema["key"].type
        <class 'str'>
    """
    return EXPLICIT_SCHEMAS.get(model_name)


def register_explicit_schemas(schema_registry: Any) -> None:
    """Register all explicit schemas with a SchemaRegistry instance

    This function registers all the explicit schema definitions with the provided
    SchemaRegistry, allowing them to be used for validation and type generation
    without requiring the dataclass models.

    Args:
        schema_registry: SchemaRegistry instance to register schemas with

    Examples:
        >>> from tango.shapes.schema import SchemaRegistry
        >>> registry = SchemaRegistry(auto_register_builtin=False)
        >>> register_explicit_schemas(registry)
        >>> registry.is_registered("Contract")
        True
    """
    for model_name, schema in EXPLICIT_SCHEMAS.items():
        # Store schema directly in the registry's internal dict
        # We use the model name as a string key since we don't have the actual class
        schema_registry._schemas[model_name] = schema
