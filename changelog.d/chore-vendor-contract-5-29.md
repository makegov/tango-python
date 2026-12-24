### Added

- **Typed shape fields from the API's 5.29.0 filter/shape contract**: DIBBS RFQs gain `approved_sources`, `details`, `procurement_history`, `reference_drawings`, and `text`; opportunities and notices gain `deadline_suspect`, `deadline_suspect_reason`, `naics_source`, and `response_timezone`.
- **GSA eLibrary status fields in shapes**: GSA eLibrary contracts and an IDV's `gsa_elibrary` gain `active`, `listed`, `delisted_on`, and `current_option_period_end_date`.
- **eBuy CUI and contract vehicle fields in shapes**: eBuy requests gain `contains_cui`, their attachments `cui_marking` and `cui_status`, and a contract's `vehicle` gains `name` and `program_acronym`.

### Internal / Infra

- **The vendored filter/shape contract is now API 5.29.0**: the filters it adds to DIBBS RFQs, eBuy requests, GSA eLibrary contracts, notices, and opportunities are baselined in `contracts/conformance_baseline.json` until the SDK exposes them.
