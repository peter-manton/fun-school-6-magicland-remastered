# Code quality

## Enable the Git hooks

From the source checkout, use Git 2.54 or newer and Python 3.10 or newer.
The first run downloads the pinned Python hook environments, including
[detect-secrets](https://github.com/Yelp/detect-secrets) and
[conventional-pre-commit](https://github.com/compilerla/conventional-pre-commit).
No separate secret-scanner executable or baseline file is required.

```powershell
python -m pip install -r requirements-dev.txt
python -m pre_commit install-hooks
git config --local hook.magicland-pre-commit.event pre-commit
git config --local hook.magicland-pre-commit.command 'python -m pre_commit run --hook-stage pre-commit'
git config --local hook.magicland-commit-msg.event commit-msg
git config --local hook.magicland-commit-msg.command 'python -m pre_commit run --hook-stage commit-msg --commit-msg-filename'
```

These registrations apply to this checkout and run alongside hooks already
configured through `core.hooksPath`, including GitGuardian if installed.
Check the registrations with `git hook list pre-commit` and
`git hook list commit-msg`.

If a Windows Git client reports `missing config value GIT_CONFIG_VALUE_0`,
run `git commit` from a fresh PowerShell session. Some clients pass empty
Git configuration values that pre-commit loses between hooks. If pre-commit
reports a saved patch, check `git status` before retrying so you can recover
any unstaged edits. [Upstream issue](https://github.com/pre-commit/pre-commit/issues/3766)

Run `python -m pre_commit run` to check staged changes before committing.
If a whitespace hook edits a file, review and stage the correction, then rerun.
Use `python -m pre_commit run --all-files` to run file checks across the
checkout's tracked files, including secret scanning. Manual `--all-files` and
`--files` runs check working-tree contents; the normal pre-commit stage hides
unstaged edits while checking staged changes.

## Checks and project conventions

- Ruff checks Python code using the patcher's Python 3.10 baseline. Keep
  Windows paths and filenames portable across supported source checkouts.
- File checks catch merge markers, malformed JSON, TOML and YAML, Python
  debugger calls, whitespace issues, and new files over 5 MiB. Keep disc
  images, generated installs, releases, and toolchains in their ignored folders.
- The upstream detect-secrets hook scans selected text files, including on
  the first commit. It runs with `--no-verify` to disable online credential
  verification and reports the detector and location without printing secret
  values. No baseline is used, so existing findings in a changed file can also
  block a commit. It does not scan Git history or guarantee every secret is
  detected. Keep credentials such as `OPENROUTER_API_KEY` in the environment.
- Follow the build and verification steps in [AGENTS.md](AGENTS.md) for the
  component you change. Record player-facing game changes and fixes in
  [UPGRADES.md](UPGRADES.md), not developer tooling or repository maintenance.

## GitHub Actions

`.github/workflows/ci.yml` runs on branch pushes and pull requests and is reused
by the main-branch release workflow. It uses no repository secrets and has only
`contents: read`; fork pull requests run through `pull_request`, not the
privileged `pull_request_target` event. Checkout does not persist credentials.
Actions are pinned to full upstream commit SHAs with version comments. Check
upstream tags and security advisories before updating those pins.
The GitHub repository uses SHA-256 Git objects; every checkout initializes with
`GIT_DEFAULT_HASH: sha256`, including newly added jobs.

- Windows/Python 3.10 and Ubuntu/Python 3.13 run standard-library `unittest`
  tests plus Python compilation. Tests generate synthetic disc and game assets,
  exercise the patcher's install boundary, and validate the release ZIP.
- Pull requests that touch renderer or patcher build inputs also run the x86
  MinGW build and extracted-ZIP smoke test through `.github/workflows/renderer.yml`.
- Ubuntu runs all configured pre-commit file hooks, including Ruff and upstream
  detect-secrets with offline `--no-verify`, without a secret baseline. The
  commit-message hook is not a CI file check. Secret scanning covers the
  checked-out tracked files, not Git history or arbitrary binary contents.
- `pip-audit==2.10.1` resolves and audits both requirements files and their
  transitive dependencies against the online vulnerability service. Findings
  and audit errors fail CI. It does not scan the game, C renderer, OS packages,
  toolchain, or downloaded compatibility binaries for vulnerabilities. Those
  downloads retain their existing hash checks; hashes are not security audits.
- Node.js 26.13 runs the release-policy tests against the actual semantic-release
  analyzer and notes generator, including maintenance-only and breaking-change
  releases. `npm ci --ignore-scripts` installs the locked developer tooling;
  `npm audit` checks its dependency tree. These checks do not publish anything.

The release entry point uses the official `@semantic-release/core` engine with
three explicit plugins. It refuses publication outside a GitHub Actions push to
the tested `main` SHA; `npm run release -- --dry-run` is the only supported local
release mode and never creates tags or uploads assets. `.npmrc` disables automatic
peer installation because plugins still declare the full `semantic-release` CLI
as their host. That CLI bundles an unused npm publisher with vulnerable npm
dependencies. This avoids installing that chain rather than suppressing audit
findings. Peer compatibility is covered by the pinned versions and pipeline tests;
recheck it when upgrading the release engine or plugins.

Run the equivalent Python tests locally after installing patcher requirements:

```powershell
python -m pip install -r requirements-patcher.txt -r requirements-dev.txt pip-audit==2.10.1
python -m unittest discover -s tests -v
python -m compileall -q scripts tests
python -m pre_commit run --all-files --show-diff-on-failure
python -m pip_audit -r requirements-patcher.txt -r requirements-dev.txt --strict
```

For release-tooling changes, also use Node.js 26.13 or newer:

```powershell
npm ci --ignore-scripts
npm run test:release
npm audit
```

To additionally check a real compiled ZIP, run `python scripts/package_patcher.py`
with the documented MinGW prerequisites, then set
`$env:MAGICLAND_PACKAGE = 'build/releases/Magicland-HD-Patcher.zip'` and rerun
the unit tests. Without that variable, the real-ZIP extraction/CLI smoke test
is explicitly skipped. Neither test mode installs or launches the game.
See [REGRESSION_CHECKS.md](REGRESSION_CHECKS.md) for the opt-in real-disc
installation check, automated Windows gameplay smoke test, and one local
entry point for running them.

`.github/workflows/release.yml` runs on pushes to `main`, including PR merges,
not on tags. It builds only after all reusable CI jobs pass.
Ubuntu installs `make`, `gcc-mingw-w64-i686`, and `binutils-mingw-w64-i686` via
APT, and downloads the hash-pinned cnc-ddraw source. No disc inputs or game
installation are required. The separate publish job downloads only this run's
validated artifact, requires both release files, and checks its ZIP checksum.
Only that job receives `contents: write`. It uses checkout's default event ref
and commit with full history/tags, then verifies `HEAD` matches `GITHUB_SHA` and
the attached branch is `main`, not a newer untested commit. Do not pass the raw
SHA-256 hash through checkout v4's `ref` input: its explicit-hash detection only
recognizes SHA-1, so it treats the 64-character value as a branch or tag name.
It executes the reviewed release configuration and locked Node dependencies,
but does not run packaging or npm lifecycle scripts. Checkout credentials remain
disabled; `GITHUB_TOKEN` is exposed only to the semantic-release step.

`.releaserc.json` releases only `main`, generates `v${version}` tags and GitHub
release notes, and uploads only the patcher ZIP and `SHA256SUMS`. It does not
publish to npm, commit generated changelogs, or modify the tooling manifest's
placeholder version. PR/issue comments, labels, and failure issues are disabled
so no issue or pull-request write permissions are needed. Features release a
minor version, breaking changes a major, and all other Conventional Commit types
a patch, including developer-only changes. Notes include all supported types.
The first release without a recognized previous tag is `v1.0.0`.

Use scoped Conventional Commit PR titles and squash-merge to retain those
subjects in `main`. With merge/rebase instead, every landed commit must preserve
the intended release meaning; semantic-release does not read the PR title as a
separate version input. Protect `main` against direct pushes to require reviewed
merges. Releases are serialized without cancelling active runs. GitHub can replace
pending runs, and semantic-release skips outdated branch heads, so rapid merges
may be combined into the next tested release rather than each getting a version.

A completed release rerun has no new commits to release and does not overwrite
existing assets. A failure after tag creation can leave a tag or draft release
without all assets; rerunning semantic-release is not a repair mechanism. Inspect
the failed run and use its retained, checksum-verified artifact to finish that
same release manually with `gh`, reviewing the target tag and files first. Do not
automatically delete or move release tags, or upload a rebuild from a newer SHA.

The runner images, APT packages, and Python dependency resolution (Pillow is
currently unpinned) are not fully pinned. Builds are
not bit-for-bit reproducible or code-signed, and Actions checks do not replace
Windows 11 installation, audio, rendering, and gameplay verification with a
legitimate disc. Repository Actions policy must allow the pinned actions and
the publish job's write token. Protect `main` and `v*` tags with rulesets that
permit the release identity's required tag and Git-note writes. The built-in token
does not trigger other tag/release workflows; all publication happens here.
See [README.md](README.md#automated-releases) for the version and asset contract.

## Commit messages

Use the Conventional Commits subject `type(scope): subject` for normal project
commits. The upstream conventional-pre-commit hook enforces the format with
`--force-scope`. Write the subject as an imperative phrase and prefer lowercase
scope names with digits or single hyphens. Choose the affected component, such
as `renderer`, `castle`, `english`, `launcher`, `patcher`, `artwork`, or `hooks`.

Allowed types are `build`, `chore`, `ci`, `docs`, `feat`, `fix`, `perf`,
`refactor`, `revert`, `style`, and `test`.

```text
fix(renderer): align the castle pointer
docs(patcher): explain the mixed-mode disc requirement
chore(hooks): add staged secret scanning
```

Leave a blank line before an optional body. Use it to explain why the change
was made or how it was verified. For a breaking change, use `type(scope)!: subject`
or include a `BREAKING CHANGE:` footer. Git-generated revert subjects must be
edited to follow the convention. Standard merge and autosquash subjects
(`fixup!`, `squash!`, and `amend!`) are exempt under the upstream hook's default
non-strict behavior; autosquash target subjects are not validated.
