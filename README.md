# Fun School 6 Magicland on Windows 11

## Install from your original disc image

This is a preview build. The intro, castle, and activity book run on the
tested Windows 11 PC. Selecting English from the book can leave the menu
black when the activity process exits during startup.

Extract the Magicland HD patcher ZIP into a writable folder. On Windows 11 x64
with Python 3.10 or newer, install the patcher's Python dependencies from that folder.

```powershell
python -m pip install -r requirements-patcher.txt
```

Double-click **Patch Magicland.cmd** and select your original ISO or CUE. The
patcher supports the English ages 6–9 disc edition with the six executable
versions pinned in `scripts/build_magicland.py`. It checks those versions and builds
`build/Magicland-Win11` beneath the launcher folder. It downloads pinned compatibility
packages on the first run. The patcher ZIP includes the HD renderer, so players
can install it without a compiler.

A mixed-mode BIN/CUE preserves all 31 CD audio tracks. A data-only ISO
preserves the game's file-based speech and effects, but its CD music and other
CD tracks are absent. To use an ISO together with a matching mixed-mode image,
put its CUE next to the ISO with the same base name or pass it explicitly.

```powershell
python scripts/patch_magicland.py "C:\Discs\Magicland.iso" --cd-audio "C:\Discs\Magicland.cue"
```

The patcher preserves the original 8-bit English speech. The game joins tile
question clips for playback as 8-bit mono audio at 22,050 Hz. If an older
installation has distorted English questions, close the game, move the old
installation aside, and reinstall with the updated patcher and original disc image.

## Play

Double-click **Magic.exe** inside `build/Magicland-Win11`, or use
**Play Magicland.cmd** beside this README. The game runs from its installation
folder without a mapped drive or a mounted disc image. It starts in borderless
fullscreen. The two-pass xBRZ filter smooths outlines and scales the original
graphics to fit the display while preserving their aspect ratio. Press
**Alt+Enter** to switch between fullscreen and windowed mode.

To upgrade an installation that contains `drive.txt`, close the game, move the
old `build/Magicland-Win11` folder aside, and install again with the updated
patcher and your original disc image.

## HD castle and book

The main castle background uses the supplied master at
`assets/artwork/1.jpg`. The blank book reference is at
`assets/artwork/blank_book.png`.
The supplied art fills a 16:9 display at the castle and behind its activity
book. The original foreground remains centered at 4:3, including the door's
click target. The original Magicland pointer can travel across the whole
widescreen castle, including the side areas. The activity book's parchment
gets subtle shading and grain at display resolution. Its buttons, labels,
and animations use the disc artwork.

## Widescreen Music

Music's main activity screens extend the parchment and stone wall to fill a
16:9 display. The original tiles, shelves, and controls stay in their 4:3 play
area. Standalone animations and screens with different backgrounds use their
original framing, as do the intro, ending, and other four activities. Original
graphics use xBRZ where OpenGL supports it.

In a source checkout, after a clean developer build, install the castle, book, and Music widescreen renderer with
`python scripts/install_hd_castle.py`. This step requires Pillow and an x86 MinGW
toolchain with `make` and `windres`. The script also recognizes the portable
w64devkit toolchain at `work/cache/toolchain/w64devkit/bin`.
Close Magicland before running the installer.

Run `python scripts/package_patcher.py` with the same build dependencies to create
`build/releases/Magicland-HD-Patcher.zip`. The ZIP includes the supplied castle art,
patcher scripts, and renderer. The installer prepares the Music extensions from
the original disc graphics supplied by each player.

### Automated releases

GitHub Actions runs disc-free tests on Windows (Python 3.10) and Linux
(Python 3.13), file/lint checks, offline secret detection, and a Python dependency
vulnerability audit on branch pushes and pull requests. See
[Code quality](CODE_QUALITY.md#github-actions) for scope and local commands.

Pushing a tag such as `v0.1.0` runs the same checks, cross-compiles the x86
Windows renderer on Ubuntu, and publishes `Magicland-HD-Patcher.zip` and
`SHA256SUMS` as GitHub Release assets. Use `vMAJOR.MINOR.PATCH` or a suffix such
as `v0.1.0-rc.1`; suffixed tags create prereleases. Other `v*` tag formats fail
validation rather than publish. Release tags must point to a commit containing
both workflows and their tests. Protect release tags with a GitHub ruleset and
only tag reviewed commits; creating a matching tag authorizes publication.

The release does **not** run `build_magicland.py` or `install_hd_castle.py` as
installers. Packaging calls only the renderer builder, using the SHA-256-checked
cnc-ddraw source archive, supplied castle master, scripts, and renderer sources.
No disc, extracted installer payload, playable installation, private approved
stills, or paid artwork outputs are included. The ZIP is checked against an
explicit file allowlist, its renderer checksum and x86 DLL header are verified,
and its extracted CLI entry points are smoke-tested in a temporary folder.
Players still need their own supported disc image and internet access for the
patcher's compatibility downloads. Verify the ZIP on Linux with
`sha256sum --check SHA256SUMS`. In PowerShell, compare the output of
`Get-FileHash .\Magicland-HD-Patcher.zip -Algorithm SHA256`
with `SHA256SUMS`. The checksum is not a signature.

## Preview HD variants of replacement art

From a source checkout, `scripts/openrouter_hd_art.py` processes new or user-authored replacement stills
under `assets/artwork/`. It skips extracted frames in `Animation frames/`
and other animation folders, plus animated PNG and WebP files. The game
uses the original animation sequences. A preview lists the eligible files
and sends no requests.
Put the stills you want to submit in `assets/artwork/Approved Stills/`.

```powershell
python scripts/openrouter_hd_art.py 'assets/artwork/Approved Stills' --limit 1
```

Set `OPENROUTER_API_KEY` in your environment. Add `--run` when you want to
send the selected images to OpenRouter. Use `--aspect-ratio 16:9` for
widescreen backgrounds and the default 4:3 for menu artwork on the original
canvas. Nano Banana 2.1 and 2K are the defaults. Nano Banana 2.1's listed
image-output token rate is lower than Nano Banana 2's. The final charge
depends on usage. Try one still before running a batch. Add
`--model google/gemini-3.1-flash-lite-image --resolution 1K` for a lower-cost
draft, or `--resolution 4K` for a higher-resolution 2.1 output.

```powershell
python scripts/openrouter_hd_art.py 'assets/artwork/Approved Stills' --limit 1 --run
python scripts/openrouter_hd_art.py --report
```

The default output is `work/openrouter-hd/`. Each request records
OpenRouter's reported USD cost in `costs.sqlite`. The console prints the
confirmed total after each request and counts missing charges separately.
Identical requests are recorded before submission and skipped on later runs.
The batch pauses after an error. Check OpenRouter activity if a submitted
request has no reported charge. Review the outputs before installing them
in the game, especially transparency, button alignment, and animation continuity.

## Source checkout layout

See [Code quality](CODE_QUALITY.md) for developer hook setup and the scoped
commit message convention.

| Path | Contents |
| --- | --- |
| `Play Magicland.cmd`, `Patch Magicland.cmd` | Double-click entry points at the repository root. |
| `scripts/` | Game builder, patcher, HD castle installer, ZIP packager, and artwork tool. |
| `renderer/castle/` | C source and header for the HD castle renderer. |
| `assets/artwork/` | Supplied artwork masters and the `Approved Stills/` staging folder. |
| `assets/disc/` | The original BIN/CUE and `FunSchool6_Extracted/`. Keep the BIN and CUE together. |
| `build/Magicland-Win11/` | Playable installation. |
| `build/releases/` | Generated patcher ZIP. |
| `work/cache/` | Compatibility downloads and the portable compiler. |
| `work/references/` | Exports, inspection images, and the menu reference archive. |
| `work/diagnostics/` | Patcher logs, test snapshots, and diagnostic scripts. |
| `work/openrouter-hd/` | Paid artwork outputs and the cost ledger. |

Git ignores `assets/disc/`, `build/`, and `work/`. Back up the original
disc inputs and keep the paid artwork and ledger when cleaning local files.

## Rebuild from the disc

In a source checkout, keep `FunSchool6_Extracted/`,
`FUNSCHOOL6_MAGICLAND.BIN`, and `FUNSCHOOL6_MAGICLAND.CUE` under
`assets/disc/`. On Windows with Python 3.10 or later, open PowerShell at
the repository root and run:

```powershell
python scripts/build_magicland.py
```

The first build downloads three pinned packages and verifies their SHA-256
hashes. Subsequent builds use the copies in `work/cache/`. The builder reads
the original disc files and creates `build/Magicland-Win11` as its output. Move an
existing output folder aside before rebuilding.

The build unpacks the 32-bit game from the original InstallShield archive and
uses app-local DirectDraw and CD audio wrappers. It stores the disc's original
audio as stereo WAV files and uses hard links where available. The game is
intended for Windows 11 on an x64 PC. A rebuild only needs Python, the disc
files, and access to the compatibility packages.

- Installer extraction via [Idecomp](https://github.com/lephilousophe/idecomp/tree/bd2b77624b96bb2a4f347518d087126759296a03).
- Graphics compatibility via [cnc-ddraw 7.1.0.0](https://github.com/FunkyFr3sh/cnc-ddraw/releases/tag/v7.1.0.0).
- CD audio playback via [Direct-WinMM 2.3.2](https://github.com/Jione/Direct-WinMM/releases/tag/v2.3.2).
