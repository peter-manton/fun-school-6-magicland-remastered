# Magicland regression checks

Run the disc-free tests for every change. Before release, also run the automated
install and gameplay checks and review the audiovisual details on Windows 11 x64.

## Local test runner

```powershell
python -m pip install -r requirements-patcher.txt
python tests/run_regressions.py
python tests/run_regressions.py --build-package
python tests/run_regressions.py --disc assets/disc/FUNSCHOOL6_MAGICLAND.CUE
```

With no options the runner uses synthetic inputs. `--build-package` compiles
the x86 renderer and checks the ZIP. `--disc` also runs the mixed-mode and
data-only installs. Add `--package path/to/patcher.zip` to use an existing ZIP
instead of compiling. A failed check yields a nonzero exit status.

The game checks drive the mouse and keyboard on the unlocked Windows desktop.
Close any running Magicland windows first and leave the desktop alone while
they run. The default gameplay target is the existing installation at
`build/Magicland-Win11`. Use `--game` for another installation laid out like
the extracted patcher, with the launcher two directories above the game.

```powershell
python -m pip install pywin32
python tests/run_regressions.py --gameplay
python tests/run_regressions.py --gameplay --case English
```

`--gameplay` can be combined with the package and disc options. It verifies
startup and normal castle exit through both launchers, castle margin clicks on widescreen, Alt+Enter,
and that each activity launches from the book, renders, and stays open for the
smoke interval. Failed gameplay cases save a desktop screenshot under
`build/gameplay-failures/` for the default installation.

## Disc-free tests

```powershell
python -m pip install -r requirements-patcher.txt
python -m unittest discover -s tests -v
```

The suite checks generated FLC and Music assets, patcher rejection and retry,
disc parsing, and ZIP validation. Set `MAGICLAND_PACKAGE` to a freshly built ZIP
to also exercise the extracted patcher CLI. See [CODE_QUALITY.md](CODE_QUALITY.md)
for CI coverage.

## Real-disc install verification

From the checkout that built the release ZIP, run these on Windows. Replace
the CUE path if your disc has a different filename. Each run extracts the ZIP
into its own temporary folder with spaces in the path and cleans up afterwards.
The verifier checks all six executables and their app-local wrappers, the CD
track set and PCM format, original English speech bytes, startup FLCs and timing,
the English tick cap, and the installed castle and Music assets.

```powershell
python scripts/package_patcher.py
$zip = 'build/releases/Magicland-HD-Patcher.zip'
$cue = 'assets/disc/FUNSCHOOL6_MAGICLAND.CUE'
python tests/verify_windows_install.py $zip $cue
python tests/verify_windows_install.py $zip $cue --data-only
```

When changing disc input handling, also test the original BIN with its matching
CUE and an ISO with `--cd-audio path/to/disc.cue`. Use `--data-only` to test an
ISO that has a same-name CUE without picking up the sidecar automatically.

## Audiovisual and gameplay review on Windows 11

Use an installation from the extracted release and the original mixed-mode disc
image. Record the build revision, launch entry point, display mode and resolution,
and the exact step on a failure. Mark each case passed, failed, or pending.

| Case | Pass condition |
| --- | --- |
| Startup | With no mounted disc or mapped drive, reach the book through both `Magic.exe` and `Play Magicland.cmd`. On a complete run, listen at the wizard entrance, castle reveal, title transition, and book smoke. Skip during the story on another run and check that the cue stops and the book opens. Repeat the startup book transition in windowed mode. |
| Startup smoke coverage | In 16:9 fullscreen, capture the largest smoke burst just before the book unfolds. Step through the burst frames. On the widest frames, gray smoke should touch both outer display edges where the cloud extends past the 4:3 play area. Check for a clear strip, a hard seam at the 4:3 boundary, or a detached reflection. The rest of the castle should remain HD as the smoke clears. Repeat the opening in the standard 4:3 window and verify the book opens. |
| Castle and book | In 16:9 fullscreen, move the hand to both display edges and click in both side margins. Verify the margins are inert and the door and activity buttons react to the visible pointer. Switch with Alt+Enter and check the pointer alignment again. |
| English | From the castle book, finish the wizard opening and hear the instructions on the following animation. Land on a question tile, hear the full prompt, and return through the game's book controls. Confirm the menu responds. Record unexpected exits or a black parent window. |
| Music | Cross both seams rapidly on parchment and stone. Check the purple hand and yellow book cursor overlap the right seam without clipping or trails. Both margins ignore clicks. Select a tile, hear it play, and open and close the logo book. Switch with Alt+Enter and repeat selection. Check normal exit and record the result of Alt+F4 separately. |
| Art, Maths, and Physics | Launch each from the castle book, try a drawing stroke, a maths answer, and a Physics interaction respectively. Open and close each logo book and verify play resumes. Exercise each game's return or exit control and confirm the expected screen appears and accepts input. Check that legacy screens retain their 4:3 play area. |
| Data-only | Launch an ISO-only install. Verify the opening plays without CD music, the startup book effect plays, and English file-based speech remains audible. |

For current known issues and past gameplay results, see [UPGRADES.md](UPGRADES.md).
