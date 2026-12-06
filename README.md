# Fun School 6 Magicland on Windows 11

<img src="assets/artwork/logo.png" alt="Fun School 6 Magicland logo" width="320">

Run the original game on Windows 11 x64 without a virtual machine or emulator.
Includes an HD 16:9 castle and book backdrop, widescreen Music backgrounds,
and xBRZ scaling for original graphics where supported. Other screens keep
their original framing, animations, and controls.

**Preview:** English can exit during launch and leave the menu black.
A full playthrough of all activities and return paths is still pending.

## Install

Requires Windows 11 x64, Python 3.10+, your original English ages 6-9 disc image,
and internet access for the first installation. No compiler is needed for the release ZIP.

1. Extract `Magicland-HD-Patcher.zip` into a writable folder.
2. Open PowerShell there and run `python -m pip install -r requirements-patcher.txt`.
3. Double-click **Patch Magicland.cmd** and select your ISO or CUE.

BIN/CUE preserves all 31 CD audio tracks. A data-only ISO keeps speech and effects
but has no CD music. To add CD audio to an ISO, place its matching CUE/BIN beside
it with the same base name, or specify the CUE:

```powershell
python scripts/patch_magicland.py "C:\Discs\Magicland.iso" --cd-audio "C:\Discs\Magicland.cue"
```

## Play

Double-click **Play Magicland.cmd**, or **Magic.exe** in `build/Magicland-Win11`.
No mounted disc or mapped drive is needed. **Alt+Enter** toggles fullscreen/windowed mode.

To update or rebuild, close the game, move the existing `build/Magicland-Win11`
folder aside, then reinstall from your original disc image.

## Build From Source

Install `requirements-patcher.txt`. Put `FunSchool6_Extracted/` and the original
`FUNSCHOOL6_MAGICLAND.BIN`/`.CUE` under `assets/disc/`, then run from the repository root:

```powershell
python scripts/build_magicland.py
python scripts/install_hd_castle.py
```

The HD installer also needs an x86 MinGW toolchain with `make` and `windres`;
the portable path is `work/cache/toolchain/w64devkit/bin`. Close the game before running it.
Use `python scripts/package_patcher.py` to create `build/releases/Magicland-HD-Patcher.zip`
with the same build dependencies; packaging needs no disc or playable installation.

## Automated Releases

Tested pushes to `main` publish `Magicland-HD-Patcher.zip` and `SHA256SUMS` through
semantic-release. Features release minor, breaking changes major, and other supported
Conventional Commit types patch. See [CI and release details](CODE_QUALITY.md#github-actions).
Releases contain no disc files; players supply their own.

## More Information

- [Upgrades and known limitations](UPGRADES.md)
- [Regression checks](REGRESSION_CHECKS.md)
- [Development, source layout, and artwork workflow](AGENTS.md)
- [Code quality and contribution conventions](CODE_QUALITY.md)
- [Remaining work](TODO.md)

## Credits

- Installer extraction via [Idecomp](https://github.com/lephilousophe/idecomp/tree/bd2b77624b96bb2a4f347518d087126759296a03).
- Graphics compatibility via [cnc-ddraw 7.1.0.0](https://github.com/FunkyFr3sh/cnc-ddraw/releases/tag/v7.1.0.0).
- CD audio playback via [Direct-WinMM 2.3.2](https://github.com/Jione/Direct-WinMM/releases/tag/v2.3.2).
