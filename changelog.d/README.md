# Changelog fragments

Each PR adds its changelog entry here as one file instead of editing the changelog. When the PR merges, a bot moves the entry into the changelog and deletes the file: `changelog.d/` folds into `CHANGELOG.md`, and `docs/changelog.d/` into `docs/CHANGELOG.md`.

🚨 Keep this README. It is what tells the changelog check, `mgt changelog`, and the mg-tools hooks that this folder takes fragments. Git drops an empty folder, so without it the repo silently goes back to editing the changelog directly.

## Writing one

Name the file after your branch with each `/` turned into `-`: branch `fix/sourcemap-compression` writes `fix-sourcemap-compression.md`. `mgt changelog new` creates it.

```markdown
### Fixed

- **What changed, in bold**: why it matters, in one line.
```

- One `###` heading per section the PR touches: `Added`, `Changed`, `Breaking`, `Deprecated`, `Removed`, `Fixed`, `Security`, or `Internal / Infra`.
- `- ` bullets under each, in the changelog's usual style.
- Don't edit the changelog itself; the check refuses it. The exception is correcting a bullet already there: edit it on a PR labeled `changelog: correction`.

`mgt changelog preview` shows what the fold will do, and `mgt changelog check` runs the CI check locally.
