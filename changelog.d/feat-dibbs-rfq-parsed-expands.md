### Added

- **DIBBS RFQ expands parsed from the solicitation document**: `details`, `approved_sources`, `reference_drawings`, `procurement_history` (the NSN's prior awards), and `text` now validate in a `shape` on `list_dibbs_rfqs()` and `get_dibbs_rfq()` and parse to typed values (dates, `Decimal` prices and quantities, flags, lists). Needs the Small plan or above and Tango API 5.25.0 (`text`: 5.26.0); below Small the API strips them and names them in `meta.upgrade_hints.fields`.
- **`text.extracted_text`, the RFQ's full solicitation text, on `get_dibbs_rfq()`**: the list endpoint refuses it with a 400 `unknown_field` (`TangoValidationError`), and `text(*)` there returns only the counts and status.
- **`approved_source_cage_code`, `approved_part_number`, `reference_cage_code`, and `prior_awardee_cage_code` on `list_dibbs_rfqs()`**: each takes a list or `|`-joined values, and below the Small plan the API answers 403 `tier_required`. Needs Tango API 5.25.0.
