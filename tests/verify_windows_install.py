"""Install a release ZIP with an original disc and verify its runtime files."""

import argparse
import configparser
import hashlib
import importlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
import zipfile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
builder = importlib.import_module("build_magicland")
packager = importlib.import_module("package_patcher")
patcher = importlib.import_module("patch_magicland")


def sha256(file):
    checksum = hashlib.sha256()
    with file.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_install(root, dependencies, disc, source_audio):
    game = root / "build/Magicland-Win11"
    bundled_renderer = sha256(root / "renderer/ddraw.dll")
    winmm = sha256(dependencies / "DirectWinMM/winmm.dll")
    legacy_ddraw = sha256(dependencies / "cnc-ddraw/ddraw.dll")
    expected_tracks = {}
    if source_audio:
        cue, image = source_audio
        sectors = image.stat().st_size // builder.SECTOR_BYTES
        expected_tracks = {
            f"Track{number:02}.wav": (end - start) * builder.SECTOR_BYTES // 4
            for number, start, end in builder.audio_tracks(cue, sectors)
        }
    music = game / "Music"
    require({path.name for path in music.glob("Track*.wav")} == set(expected_tracks),
            "Unexpected CD track set for Music")
    for name, frames in expected_tracks.items():
        with wave.open(str(music / name), "rb") as audio:
            require(audio.getparams()[:5] == (2, 2, 44100, frames, "NONE"),
                    f"Unexpected audio format or frame count in {name}")
            audio.setpos(frames - 1)
            require(len(audio.readframes(1)) == 4, f"Truncated audio in {name}")

    for _, location, original, _, winmm_offset in builder.EXECUTABLES:
        executable = game / location
        folder = executable.parent
        with executable.open("rb") as binary:
            require(binary.read(2) == b"MZ", f"Invalid executable: {location}")
            binary.seek(winmm_offset)
            require(binary.read(9) == b"fs6mm.dll", f"Missing local WinMM import: {location}")
        require(sha256(executable) != original, f"Executable was left unpatched: {location}")
        renderer = bundled_renderer if folder in (game, music) else legacy_ddraw
        require(sha256(folder / "ddraw.dll") == renderer, f"Wrong DirectDraw wrapper for {location}")
        require(sha256(folder / "fs6mm.dll") == winmm, f"Wrong WinMM wrapper for {location}")
        tracks = folder / "Music"
        require({path.name for path in tracks.glob("Track*.wav")} == set(expected_tracks),
                f"Unexpected CD track set for {location}")
        for name in expected_tracks:
            original_track = music / name
            copy = tracks / name
            require(copy.samefile(original_track) or sha256(copy) == sha256(original_track),
                    f"CD track differs for {location}: {name}")
    require(not (game / "drive.txt").exists(), "Unexpected legacy drive mapping file")

    payload = disc.parent / "payload"
    builder.extract_payload(dependencies, payload, disc)
    originals = {file.name: sha256(file) for file in (payload / "Group7").iterdir()}
    installed = {file.name: sha256(file) for file in (game / "Language/EngSpee").iterdir()}
    require(originals and originals == installed, "English speech differs from the installer payload")
    config = configparser.ConfigParser()
    config.read(game / "Language/ddraw.ini", encoding="ascii")
    require(config.getint("ddraw", "maxgameticks", fallback=0) == 30, "Missing English tick cap")

    startup = (
        (payload / "Group1", "MAGIC-5.FLC", 54),
        (payload / "Group1", "ENDMAGIC.FLC", 98),
        (disc, "FS6MENU/Forintro.flc", 93),
    )
    for source, name, delay in startup:
        original = (source / name).read_bytes()
        runtime = (game / name).read_bytes()
        expected = original[:16] + struct.pack("<I", delay) + original[20:]
        require(runtime == expected, f"Unexpected startup animation or timing change in {name}")

    with Image.open(game / "HD/CastleEntranceWide.png") as castle:
        castle.load()
        require(castle.size == (2730, 1536), "Unexpected HD castle dimensions")
    with Image.open(game / "HD/BookPaper.png") as book:
        book.load()
        require(book.mode == "RGBA", "Missing book transparency")
    with Image.open(disc / "FS6MENU/BACKD.PCX") as reference:
        expected = reference.tobytes() + bytes(reference.getpalette())
    require((game / "HD/CastleEntrance.idx").read_bytes() == expected, "Castle reference pixels differ")
    with Image.open(disc / "Music/GAMESCRN.PCX") as reference:
        center = reference.tobytes()
    wide = (music / "HD/MusicWide.idx").read_bytes()
    require(len(wide) == (640 + 2 * 107) * 480 and wide.startswith(center),
            "Unexpected Music widescreen data")
    require((music / "HD/MusicCursor.glsl").stat().st_size > 0, "Missing Music cursor shader")


def run_install(archive, image, cd_audio, data_only, staging):
    root = staging / "extracted patcher"
    with zipfile.ZipFile(archive) as package:
        package.extractall(root)

    kind = image.suffix.lower()
    cue = None
    iso = image
    if kind in (".cue", ".bin"):
        cue = image if kind == ".cue" else image.with_suffix(".cue")
        raw, sectors = patcher.read_cue(cue)
        require(kind != ".bin" or raw.resolve() == image, "Matching CUE points to a different BIN")
        iso = staging / "data track.iso"
        patcher.extract_data_track(raw, sectors, iso)
    elif not data_only:
        sidecar = image.with_suffix(".cue")
        cue = cd_audio or (sidecar if sidecar.is_file() else None)

    command = [sys.executable, str(root / "scripts/patch_magicland.py"), str(image)]
    if data_only:
        # Isolate the ISO from any same-name CUE the patcher would auto-detect.
        if kind == ".iso":
            iso = staging / "data track.iso"
            shutil.copyfile(image, iso)
        command[-1] = str(iso)
        cue = None
    if cd_audio:
        command.extend(("--cd-audio", str(cd_audio)))
    source_audio = (cue, patcher.read_cue(cue)[0]) if cue else None

    # Use any locally cached downloads. The patcher verifies their pinned hashes.
    cache = root / "work/cache"
    cache.mkdir(parents=True)
    for name in builder.PACKAGES:
        original = builder.CACHE / name
        if original.is_file():
            shutil.copyfile(original, cache / name)
    subprocess.run(command, cwd=root, check=True, timeout=300)

    disc = staging / "original disc files"
    dependencies = staging / "reference dependencies"
    patcher.extract_iso(iso, disc)
    builder.unzip_dependencies(dependencies)
    verify_install(root, dependencies, disc, source_audio)
    print(f"Verified the extracted ZIP install ({'mixed-mode audio' if cue else 'data-only'}).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("image", type=Path, help="Original CUE, BIN, or ISO")
    audio = parser.add_mutually_exclusive_group()
    audio.add_argument("--data-only", action="store_true", help="Install the ISO data without a CUE")
    audio.add_argument("--cd-audio", type=Path, help="Use this CUE when installing an ISO")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("Run the install verification on Windows.")
    kind = args.image.suffix.lower()
    if kind not in (".cue", ".bin", ".iso") or (args.cd_audio and kind != ".iso"):
        parser.error("Choose a CUE, BIN, or ISO. Use --cd-audio with ISO only.")

    try:
        packager.verify_package(args.archive)
        with tempfile.TemporaryDirectory(prefix="Magicland release verification ") as folder:
            run_install(args.archive, args.image.resolve(), args.cd_audio and args.cd_audio.resolve(),
                        args.data_only, Path(folder))
    except (OSError, ValueError, wave.Error, subprocess.SubprocessError) as error:
        parser.exit(1, f"Install verification failed: {error}\n")


if __name__ == "__main__":
    main()
