### Internal / Infra

- **The contract staleness check and `scripts/refresh_contract.py` read the API source repo from configuration**: CI reads it from the `TANGO_CONTRACT_REPO` secret and skips with a notice until that secret is set, and the script reads `TANGO_CONTRACT_CHECKOUT` (a local checkout) or `TANGO_CONTRACT_REPO` (an `owner/name` slug for `gh`) and fails with a clear message when neither is set.
- **Docs, comments, and tests describe API behavior without pointing at non-public repositories, pull requests, or file paths.**
