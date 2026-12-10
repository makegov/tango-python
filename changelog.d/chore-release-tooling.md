### Internal / Infra

- **Changelog entries are fragments now**: a PR adds `changelog.d/<branch>.md` instead of editing `CHANGELOG.md`, and the new `Changelog check` workflow requires one when source changes.
- **A labeled merge releases itself**: `version.yml` folds fragments on every merge to `main` and, when a merged PR carries a `version:*` label, bumps every version source (`scripts/bump_version.py`), then tags, creates the GitHub Release, and publishes to PyPI through `makegov/actions`.
- **`docs-dispatch.yml` notifies makegov/docs through an AWS relay**: it assumes the role in `SDK_DOCS_DISPATCH_ROLE_ARN` over GitHub OIDC and invokes the `sdk-docs-dispatch` Lambda, so the repo holds no GitHub App key.
