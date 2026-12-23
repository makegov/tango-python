### Added

- **`active`, `listed`, `delisted_on`, and `current_option_period_end_date` on GSA eLibrary contracts**: whether a contract is active, whether GSA still lists it on eLibrary, when GSA stopped listing it, and when its current option period ends. They are on the `GsaElibraryContract` schema, in `ShapeConfig.GSA_ELIBRARY_CONTRACTS_MINIMAL`, and on the `gsa_elibrary` embed of IDVs and vehicle awardees. Needs Tango API 5.27.0.
- **`active` and `delisted` on `list_gsa_elibrary_contracts()`**: filter by status. Keyword-only and unset by default.

### Changed

- **`list_gsa_elibrary_contracts()` returns only active contracts unless `active` or `delisted` is passed**: the API now hides contracts GSA has delisted or whose current option period has ended. `get_gsa_elibrary_contract()` still returns a contract whatever its status.

### Internal / Infra

- **The vendored API contract is refreshed to API 5.28.0**: the generated shape overlay is regenerated from it, and the filters it adds beyond eLibrary (`solicitation_number_starts_with` on notices and opportunities, `contains_cui` on eBuy requests, and four CAGE and part-number filters on DIBBS RFQs) are baselined in the conformance gate until the SDK adds them.
