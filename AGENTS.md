# Fun School 6 Magicland Windows 11 HD remaster

## Project goals

- Run the original 32-bit game on x64 Windows 11 with app-local compatibility DLLs, either directly from Magic.exe or through the play launcher. Keep the normal play path free of virtual machines and emulators.
- Remaster the full game in stages. The long-term scope includes the castle, menus, intro and end sequences, Art, English, Maths, Music, and Physics.
- Keep the look close to the original. Preserve the layout, character appearance, palette, animation timing, and visual cues players use. Build around the original disc assets and any replacement artwork supplied by the user.
- Prefer high-resolution source artwork drawn at display resolution. Treat the xBRZ filter as the fallback for screens that still use the disc graphics.
- Use 16:9 where the artwork and rendering support it. Preserve the original proportions and visible play area. Extend backgrounds around the original foreground where appropriate, and leave legacy screens at their existing aspect ratio until a usable widescreen treatment is ready.

## Repository map

| Path | Purpose |
| --- | --- |
| `assets/disc/` | Original BIN/CUE and `FunSchool6_Extracted/`. The BIN/CUE also supplies the CD audio tracks. |
| `assets/artwork/` | User-supplied artwork including the castle master and blank book reference. `Approved Stills/` is the staging folder for selected OpenRouter inputs. |
| `scripts/` | Python builder, patcher, HD castle installer, ZIP packager, and OpenRouter still-image tool. Shared layout is defined in `scripts/project_paths.py`. |
| `renderer/castle/` | Source for the modified x86 cnc-ddraw renderer used by the castle and Music. The release ZIP adds the compiled renderer under `renderer/`. |
| `Play Magicland.cmd`, `Patch Magicland.cmd` | Root entry points for playing and installing the game. The play launcher starts Magic.exe in the installation folder. |
| `build/Magicland-Win11/`, `build/releases/` | Generated playable installation and release ZIP. |
| `work/cache/` | Local compatibility downloads and the portable toolchain. |
| `work/references/`, `work/diagnostics/` | Exported references and retained patcher diagnostics. |
| `work/openrouter-hd/` | Paid artwork outputs and the local SQLite cost ledger. |

## Working on the remaster

- Keep the disc files and supplied image masters intact. Generate runtime assets in the build output and keep their preparation reproducible in source.
- Work one screen or activity at a time. Identify the artwork, animation, foreground overlays, and input coordinates involved before changing the renderer.
- Preserve original activity rules, progression, speech, music, and controls during visual work. Leave the game in charge of its click targets and keep the artwork, pointer, and input mapping aligned.
- The HD castle currently uses a 16:9 background with the original book and controls centered in their 4:3 coordinates. The original hand pointer travels the full width. The main Music screens extend their disc parchment and stone backgrounds to 16:9 while keeping the controls in the original viewport. The original Music hand reaches both side margins, where clicks are ignored. The intro, ending, other activities, and Music screens with different backgrounds still use their original framing.
- The startup intro, title, and opening book use the original FLC frames on fixed playback deadlines. The intro preloads the extracted `Music/Track02.wav` through the game's DirectSound player and starts it when the first FLC opens, skipping 800 ms of digital silence. It releases the cue on normal completion or skip. The early story frames are timed to the wizard entrance and castle reveal before returning to the title cue. Data-only installs still play the intro silently. The startup book plays `menugfx/OPENBOOK.WAV` from the first frame of `FS6MENU/Forintro.flc`. Check the title transition and the book's smoke effect against the audio in fullscreen and windowed mode when changing startup timing.
- Keep the HD castle behind the full startup book animation, including the smoke burst. The widescreen renderer extends the smoke silhouette through the side artwork to both display edges where the original animation reaches the edges of its 4:3 frame. When changing the opening composite, check the burst frame by frame in fullscreen and verify the book opens in windowed mode.
- Keep animation sequences on the original frames unless a full replacement sequence has been supplied and tested. Exclude animations and extracted animation frames from OpenRouter still-image batches. Use a no-cost preview and verify a single approved still before spending on a batch.
- Keep a fallback to the original graphics when a screen has no replacement asset. When changing a compatibility dependency or a binary patch, update the pinned version or hash as appropriate and verify the exact input it applies to.
- Avoid adding disc images, backup archives, generated installs, or downloaded toolchains to version control during routine source changes.
- Keep remaster exports outside the paid input folder. Preserve source artwork, paid OpenRouter results and the cost ledger when cleaning temporary builds.
- Keep files placed in `assets/artwork/Approved Stills/` private until their publication and redistribution rights have been reviewed; the staging folder is ignored by Git.

## Build and verify

- Add a focused regression test with a bug fix or behaviour change when the failure can be reproduced reliably in code. Exercise the production path, use generated fixtures in public CI, and confirm the test catches the original failure when practical. Reuse or extend an existing test if it already covers the relevant contract.
- Run local regression checks with `python tests/run_regressions.py`. Use `--disc` for mixed-mode and data-only release installs and `--gameplay` for automated Windows desktop smoke tests. Extend the local automation when display, input, audio, or gameplay regressions can be checked reliably. Record remaining audiovisual or gameplay checks with observable pass conditions in [REGRESSION_CHECKS.md](REGRESSION_CHECKS.md) and report any that are still pending.
- Run `python scripts/build_magicland.py` from the repository root to create a base installation. If `build/Magicland-Win11/` already exists, move it aside before a clean rebuild.
- Close the game before running `python scripts/install_hd_castle.py` to install the HD castle and widescreen Music backgrounds. This step requires Pillow and an x86 MinGW toolchain with `make` and `windres`. See `README.md` for the portable toolchain path.
- Run `python scripts/package_patcher.py` to build the release ZIP. When changing paths, verify patching from an extracted ZIP as well as building from the source checkout.
- GitHub Actions CI runs disc-free unit tests on Windows/Python 3.10 and Linux/Python 3.13, pre-commit file checks with offline detect-secrets, and pip-audit. Run `python -m unittest discover -s tests -v` locally. Set `MAGICLAND_PACKAGE` to a real patcher ZIP to enable the extracted CLI smoke test; otherwise that test is skipped.
- Pushes to `main` after PR merges run CI, cross-compile the x86 renderer on Ubuntu with MinGW, and use semantic-release to create the next version tag, notes, and GitHub release with only the curated patcher ZIP and its checksum. Tag pushes do not release. Packaging must remain independent of disc inputs and playable installs. Keep its file allowlist, x86 DLL/checksum validation, and tests aligned when changing release contents. Only the isolated publish job gets `contents: write`; keep checkout credentials disabled and actions pinned to verified full commit SHAs. The GitHub repository uses SHA-256 objects; set `GIT_DEFAULT_HASH: sha256` on every Actions checkout. Keep publication on the tested SHA with full Git history/tags, not a moving `main` checkout. Run `npm ci --ignore-scripts`, `npm run test:release`, and `npm audit` with Node.js 26.13 or newer for release-tooling changes. See `CODE_QUALITY.md` for CI scope and `README.md` for release use.
- For the release checkout, leave the pinned checkout v4 action's `ref` input unset so it uses the event ref and commit. Its explicit-hash detection accepts only 40-character SHA-1 values, not this repository's SHA-256 hashes. Verify `HEAD` equals `GITHUB_SHA` and the attached branch is `main` before installing release tooling or publishing.
- For launch changes, verify both `Magic.exe` and `Play Magicland.cmd` with no mapped drive, and open each activity from the book. For castle changes, check both screen edges, pointer appearance across the 4:3 boundary, the door and activity buttons, and the transition into and back from an activity.
- For activity changes, verify the affected activity launches from the book and that controls, audio, and screen transitions work. For display changes, check 16:9 fullscreen, windowed mode via Alt+Enter, and legacy screens.
- Keep the English `Language/EngSpee` WAVs byte-identical to the disc installer payload. The tile question player joins their samples under a fixed 8-bit mono, 22,050 Hz WAV header. Verify by landing on a question tile and listening to the full prompt.
- The English opening plays a cue built from the disc's `Language/snd/Wizspin.wav` during the wizard's turn and beard pull. Keep the original `___INTRO.FLC` frames and start the recorded instructions on the next animation. When changing the cue, launch English from the book and check the handoff into speech.
- Cap the English activity at 30 game ticks per second through its local `Language/ddraw.ini`. The slime bubbles advance on game ticks. Check the slime and tile movement in fullscreen and windowed mode when changing this setting.
- Music uses a patch to the pinned disc executable so the saved cursor background follows the DirectDraw page flip. Verify rapid hand movement across the tiles and shelves in fullscreen and after Alt+Enter. Check that the widescreen margins join the original scene, the hand reaches both display edges, and clicks in the margins leave the activity unchanged. At the right seam, check the full outline of the purple hand and of the yellow book cursor near the logo. Music’s margin cursors use an alpha-aware variant of the bundled xBRZ shader generated at installation. Compare the hand on both sides with the hand in the play area when changing cursor filtering.
- The activity logo opens the book using the disc frames in `MOCK_UP3.FLC`. The builder adjusts the runtime copies in `menugfx/` and `Physics/menugfx/` to refresh both DirectDraw pages and shorten the opening. Test a complete opening and closing from the logo, then check that play resumes.
- Report which scenes were upgraded, how they were verified, and what still uses the disc graphics. Update `README.md` when the user-facing build or launch workflow changes.

## Maintain these instructions

- Keep documentation succinct, including `AGENTS.md`. Keep `README.md` focused on the project overview, essential setup and play instructions, and current limitations; link to detailed documentation instead of duplicating it. Remove repetition while preserving prerequisites, warnings, and accurate commands.
- Follow [CODE_QUALITY.md](CODE_QUALITY.md) for repository Git hooks and use scoped Conventional Commits subjects (`type(scope): subject`). Use the pinned upstream detect-secrets and conventional-pre-commit hooks rather than custom validation scripts; secret scanning stays offline with `--no-verify` and no baseline.
- Give every merge request (pull request) an Angular-style title with a scope, using `type(scope): subject`. Ensure the resulting commit preserves the appropriate release type and scope.
- Semantic-release is configured in `.releaserc.json` and triggered by merges into `main`. Preserve scoped Conventional Commit subjects when squash-merging: features release minor, breaking changes major, and all other supported types (including docs, CI, and maintenance) patch. Keep every supported type visible in release notes. Closely spaced merges may be grouped by workflow concurrency and stale-head checks. Do not publish to npm or add generated release commits.
- Keep `UPGRADES.md` limited to player-facing game changes and fixes, including graphics, audio, gameplay, compatibility, launcher, and installation changes. Update it in the same task with what changed, what you verified, and any known limitations or pending checks. Do not add Git hooks, code-quality tooling, repository maintenance, or artwork-generation workflow changes; keep those in `CODE_QUALITY.md`, `README.md`, or task notes as appropriate.
- Update `AGENTS.md` as part of a task when it changes a durable project decision, the asset workflow, the build or launcher, the supported rendering behaviour, or how changes are verified.
- Check new instructions against the current source and verified behaviour. Keep commands and paths accurate, remove stale guidance, and record user decisions that future agents will need.
- Keep provisional experiments and one-off test results in the task notes. Use `README.md` for user-facing setup and launch instructions.
