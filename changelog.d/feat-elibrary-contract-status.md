### Added

- **`active`, `listed`, `delisted_on`, and `current_option_period_end_date` on the `GsaElibraryContract` model**: whether a contract is active, whether GSA still lists it on eLibrary, when GSA stopped listing it, and when its current option period ends. `ShapeConfig.GSA_ELIBRARY_CONTRACTS_MINIMAL` now requests all four. Needs Tango API 5.27.0.
- **`active` and `delisted` on `list_gsa_elibrary_contracts()`**: filter by status. Keyword-only and unset by default.

### Changed

- **`list_gsa_elibrary_contracts()` returns only active contracts unless `active` or `delisted` is passed**: the API now hides contracts GSA has delisted or whose current option period has ended. `get_gsa_elibrary_contract()` still returns a contract whatever its status.
