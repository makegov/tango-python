### Fixed

- **An id or code is sent as one URL path segment**: every method that puts an id, code, or key in the path now percent-encodes it, so a value containing `?`, `#`, or `%` reaches the API as given. A value that is empty, contains `/`, or is `.` or `..` raises `TangoValidationError`; no id the API accepts contains a slash. Pass values unencoded; one you encode yourself is now encoded twice.
