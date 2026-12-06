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
by the tag-release workflow. It uses no repository secrets and has only
`contents: read`; fork pull requests run through `pull_request`, not the
privileged `pull_request_target` event. Checkout does not persist credentials.
Actions are pinned to full upstream commit SHAs with version comments. Check
upstream tags and security advisories before updating those pins.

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

Run the equivalent Python tests locally after installing patcher requirements:

```powershell
python -m pip install -r requirements-patcher.txt -r requirements-dev.txt pip-audit==2.10.1
python -m unittest discover -s tests -v
python -m compileall -q scripts tests
python -m pre_commit run --all-files --show-diff-on-failure
python -m pip_audit -r requirements-patcher.txt -r requirements-dev.txt --strict
```

To additionally check a real compiled ZIP, run `python scripts/package_patcher.py`
with the documented MinGW prerequisites, then set
`$env:MAGICLAND_PACKAGE = 'build/releases/Magicland-HD-Patcher.zip'` and rerun
the unit tests. Without that variable, the real-ZIP extraction/CLI smoke test
is explicitly skipped. Neither test mode installs or launches the game.
See [REGRESSION_CHECKS.md](REGRESSION_CHECKS.md) for the opt-in real-disc
installation check, automated Windows gameplay smoke test, and one local
entry point for running them.

`.github/workflows/release.yml` builds only after all reusable CI jobs pass.
Ubuntu installs `make`, `gcc-mingw-w64-i686`, and `binutils-mingw-w64-i686` via
APT, and downloads the hash-pinned cnc-ddraw source. No disc inputs or game
installation are required. The separate publish job downloads only this run's
validated artifact, checks its ZIP checksum, and uses the runner's `gh` CLI.
Only that job receives `contents: write`; it does not check out or execute
repository code. It creates a release for the existing tag with `--verify-tag`
and does not overwrite an existing release. Rerunning after publication will
therefore fail safely instead of silently replacing assets.

The runner images, APT packages, Python dependency resolution (Pillow is
currently unpinned), and runner-provided `gh` are not fully pinned. Builds are
not bit-for-bit reproducible or code-signed, and Actions checks do not replace
Windows 11 installation, audio, rendering, and gameplay verification with a
legitimate disc. Repository Actions policy must allow the pinned actions and
the publish job's write token. Protect `v*` tags with a ruleset; no workflow can
make unreviewed tagged source safe. See [README.md](README.md#automated-releases)
for the release tag and asset contract.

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
