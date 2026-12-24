### Added

- **Typed shape fields from the API's 5.29.0 filter/shape contract**: DIBBS RFQs gain `approved_sources`, `details`, `procurement_history`, `reference_drawings`, and `text`; opportunities and notices gain `deadline_suspect`, `deadline_suspect_reason`, `naics_source`, and `response_timezone`.
- **GSA eLibrary status fields in shapes**: GSA eLibrary contracts and an IDV's `gsa_elibrary` gain `active`, `listed`, `delisted_on`, and `current_option_period_end_date`.
- **eBuy CUI and contract vehicle fields in shapes**: eBuy requests gain `contains_cui`, their attachments `cui_marking` and `cui_status`, and a contract's `vehicle` gains `name` and `program_acronym`.

### Changed

- **The eBuy default shapes request the CUI fields**: `list_ebuy_requests()` and `get_ebuy_request()` now ask for `contains_cui`, and `get_ebuy_request()` for each attachment's `cui_status` and `cui_marking`, as the API's own default does, so a default call no longer reads them as `None`.
- **The IT Dashboard default shapes request `organization(*)`**: `list_itdashboard_investments()` and `get_itdashboard_investment()` now ask for the investment's organization, as the API's own default does, so a default call no longer reads it as `None`.

### Internal / Infra

- **The vendored filter/shape contract is now API 5.29.0**: the filters it adds to DIBBS RFQs, eBuy requests, GSA eLibrary contracts, notices, and opportunities are baselined in `contracts/conformance_baseline.json` until the SDK exposes them.
