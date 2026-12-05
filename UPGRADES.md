# Magicland upgrades and fixes

The Windows 11 preview runs the original 32-bit Fun School 6 Magicland on an x64 PC. The castle entrance and activity book backdrop have an HD treatment. The intro, ending, and five activities retain their original artwork and framing, with xBRZ scaling where supported.

## Windows 11 compatibility

- **Direct launch.** `Magic.exe` and `Play Magicland.cmd` start the game from its installation folder without a mounted disc, mapped drive, emulator, or virtual machine. The menu and all five activity executables use local disc ID files and set their working directories from their executable paths. The menu passes the activity folder when opening it, and the menu and Maths use relative paths for shared assets. The installer supplies the second ID filename the menu expects.
- **Graphics and sound wrappers.** All six executables use app-local cnc-ddraw 7.1.0.0 and Direct-WinMM 2.3.2. The executables load the audio wrapper as `fs6mm.dll`. The graphics patches remove legacy interrupt-control instructions from DirectDraw buffer operations so they can run in Windows user mode.
- **Display modes.** The game starts in borderless fullscreen. Alt+Enter switches between fullscreen and windowed mode. The two-pass OpenGL xBRZ filter scales the original graphics while preserving their proportions.

## Castle, book, and activity fixes

- **HD castle and book.** The supplied castle master extends the background to 16:9. The door, book controls, and their click targets stay in the centered 4:3 play area. The original hand pointer reaches both edges, and clicks in the side artwork are ignored. The book parchment has display-resolution shading and grain. Its icons, labels, and animation frames still come from the disc. The original graphics remain available as a fallback.
- **Startup audio synchronization.** The intro, title, and startup book use fixed frame deadlines so rendering delays do not accumulate against the audio. Magic.exe preloads the extracted track 02 through its DirectSound WAV player, starts playback when the first FLC opens, and seeks past 800 ms of digital silence. The Europress turn keeps its cadence. The early Magicland story gives the wizard entrance and castle reveal more time to meet their cues, then makes up that time before the title. The startup book starts its original sound effect with the first frame and uses the disc's 85 ms frame interval to align the smoke and sound. All three sequences use the original frames and recordings.
- **Activity book animation.** The shared and Physics copies of `MOCK_UP3.FLC` reuse the disc frames, refresh both DirectDraw pages, and open faster when the activity logo is clicked.
- **English speech and timing.** The tile-question WAVs are copied byte for byte from the installer because the game joins their samples under a fixed 8-bit mono, 22,050 Hz WAV header. English is capped at 30 game ticks per second to pace the slime bubbles and other sprites.
- **Music cursor.** The saved background under the hand follows the DirectDraw page flip, so the cursor restores pixels from the correct page as it moves across the tiles and shelves.

## Audio and installation

- **CD audio.** A mixed-mode BIN/CUE supplies all 31 CD tracks as 44.1 kHz stereo WAVs. The builder makes them available to each activity using hard links where possible. A data-only ISO keeps the file-based speech and effects. Pair it with the original CUE to restore CD audio.
- **Patcher and release ZIP.** The patcher accepts an ISO, a CUE, or a BIN with its matching CUE. It unpacks the original InstallShield data with Idecomp, checks the six supported English ages 6–9 executables and compatibility downloads by SHA-256, and installs the HD renderer. The release ZIP includes the compiled renderer and its checksum, so players can install without a compiler. Players supply their original disc image.

## Verification and remaining work

The project records successful Windows 11 runs of the intro, castle, and activity book. The local build was checked for its HD assets, audio wrappers, CD track count and format, English tick cap, both book animation delays, and Music cursor patch. The release ZIP passed its integrity check, including the bundled renderer checksum.

Repeated startup checks measured the Europress audio becoming audible about a quarter-second into the animation through both launch entry points. The wizard entrance and castle reveal were checked against their cues, and a complete fullscreen run verified the title, book smoke effect, and menu music. Skipping during the story stopped the intro cue and still opened the book. Windowed startup also reached the book with its smoke cue at the same frame. An install from the extracted patcher ZIP reproduced the local timing, and the original recordings and FLC frame data matched the previous build.

English can still exit during launch from the book and leave the menu black. A complete playthrough of all five activities and their return paths is still pending. See [README.md](README.md) for setup and [TODO.md](TODO.md) for the remaining remaster work.
