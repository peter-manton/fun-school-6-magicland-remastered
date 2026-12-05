"""Install Magicland HD from an original ISO or single-file BIN/CUE image."""

import argparse
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from build_magicland import DISC_DIRS, SECTOR_BYTES, audio_tracks, build_game, build_options
from project_paths import BUILD, GAME, ROOT


def read_cue(cue):
    files = []
    for line in cue.read_text(encoding="utf-8-sig").splitlines():
        if re.match(r"\s*FILE\b", line, re.IGNORECASE):
            entry = re.fullmatch(r'\s*FILE\s+(?:"([^"]+)"|(\S+))\s+BINARY\s*', line, re.IGNORECASE)
            if not entry:
                raise ValueError("Expected a BINARY file in the CUE.")
            files.append(entry[1] or entry[2])
    if len(files) != 1:
        raise ValueError("Use a CUE with one BIN holding both the data and audio tracks.")
    image = cue.parent / files[0]
    sectors, remainder = divmod(image.stat().st_size, SECTOR_BYTES)
    if remainder:
        raise ValueError("The BIN size is not a multiple of a CD sector.")
    tracks = list(audio_tracks(cue, sectors))
    return image, tracks[0][1]


def extract_data_track(image, sectors, destination):
    with image.open("rb") as source, destination.open("wb") as output:
        # Each raw Mode 1 sector has a 16-byte header and 2048 data bytes.
        for start in range(0, sectors, 256):
            count = min(256, sectors - start)
            block = source.read(count * SECTOR_BYTES)
            if len(block) != count * SECTOR_BYTES:
                raise ValueError("The BIN ended inside the data track.")
            output.write(b"".join(
                block[offset + 16 : offset + 2064]
                for offset in range(0, len(block), SECTOR_BYTES)
            ))


def extract_iso(image, disc):
    try:
        from pycdlib import PyCdlib
        from pycdlib.pycdlibexception import PyCdlibException
    except ImportError as error:
        raise ValueError("Install the patcher requirements with python -m pip install -r requirements-patcher.txt.") from error

    iso = PyCdlib()
    try:
        iso.open(str(image))
    except PyCdlibException as error:
        raise ValueError(f"Could not read the disc image: {error}") from error
    try:
        namespace = "joliet_path" if iso.has_joliet() else "iso_path"
        required_dirs = {folder.lower() for folder in DISC_DIRS}
        required_files = {"_setup.1", "fs6_6-9.id"}
        copied = set()
        for root, dirs, files in iso.walk(**{namespace: "/"}):
            if root == "/":
                dirs[:] = [name for name in dirs if name.lower() in required_dirs]
            for name in files:
                filename = re.sub(r";\d+$", "", name).rstrip(".")
                if root == "/" and filename.lower() not in required_files:
                    continue
                parts = (*root.strip("/").split("/"), filename) if root != "/" else (filename,)
                if any(not part.strip(" .") or part.rstrip(" .") != part
                       or re.search(r'[<>:"/\\|?*\x00-\x1f]', part)
                       or (os.path.isreserved(part) if hasattr(os.path, "isreserved") else Path(part).is_reserved())
                       for part in parts):
                    raise ValueError(f"Unsupported filename in disc image: {root}/{name}")
                key = "/".join(parts).lower()
                if key in copied:
                    raise ValueError(f"Duplicate filename in disc image: {root}/{name}")
                copied.add(key)
                target = disc.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as output:
                    iso.get_file_from_iso_fp(output, **{namespace: root.rstrip("/") + "/" + name})
        missing = sorted(name for name in (*DISC_DIRS, "_SETUP.1", "fs6_6-9.id") if not (disc / name).exists())
        if missing:
            raise ValueError(f"Missing Magicland disc files: {', '.join(missing)}")
    except PyCdlibException as error:
        raise ValueError(f"Could not extract the disc image: {error}") from error
    finally:
        iso.close()


def choose_image():
    from tkinter import Tk, filedialog

    window = Tk()
    window.withdraw()
    try:
        selection = filedialog.askopenfilename(
            title="Select your original Magicland disc image",
            filetypes=[("Magicland disc images", "*.iso *.cue *.bin")],
        )
        return Path(selection) if selection else None
    finally:
        window.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, help="Original ISO, CUE, or BIN with a matching CUE")
    parser.add_argument("--cd-audio", type=Path, help="Original CUE for CD audio when installing from an ISO")
    build_options(parser)
    args = parser.parse_args()
    image = args.image if args.image is not None else choose_image()
    if image is None:
        return
    if GAME.exists():
        parser.error(f"{GAME} already exists. Move it aside before patching.")
    kind = image.suffix.lower()
    if kind not in {".iso", ".cue", ".bin"} or (args.cd_audio and kind != ".iso"):
        parser.error("Choose an ISO, CUE, or BIN. Use --cd-audio with an ISO only.")

    try:
        from install_hd_castle import install_hd

        cue = image if kind == ".cue" else image.with_suffix(".cue")
        if kind == ".iso":
            cue = args.cd_audio or (cue if cue.is_file() else None)
        cd_audio = None
        if cue:
            raw, data_sectors = read_cue(cue)
            if kind == ".bin" and raw.resolve() != image.resolve():
                raise ValueError("The matching CUE points to a different BIN. Select the CUE directly.")
            cd_audio = cue, raw
        else:
            print("Installing from a data-only ISO. CD music and other CD audio tracks will be unavailable.", flush=True)

        BUILD.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="patcher-build-", dir=BUILD) as folder:
            staging = Path(folder)
            if kind != ".iso":
                image = staging / "data.iso"
                extract_data_track(raw, data_sectors, image)
            disc = staging / "disc"
            print("Reading the original disc data.", flush=True)
            extract_iso(image, disc)
            game = build_game(staging, disc, cd_audio)
            hd_staging = staging / "hd"
            hd_staging.mkdir()
            install_hd(game, hd_staging)
            game.rename(GAME)
    except (OSError, ValueError, struct.error, ImportError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Magicland patch failed: {error}\n")
    print(f"Ready to launch {GAME / 'Magic.exe'} or {ROOT / 'Play Magicland.cmd'}")


if __name__ == "__main__":
    main()
