"""Build a shareable Magicland HD patcher ZIP from the project source."""

import hashlib
from pathlib import Path
import struct
import tempfile
import zipfile

from install_hd_castle import build_wrapper, castle_master
from project_paths import BUILD, RENDERER, ROOT


PATCHER_FILES = (
    "README.md",
    "Patch Magicland.cmd",
    "Play Magicland.cmd",
    "scripts/patch_magicland.py",
    "scripts/build_magicland.py",
    "scripts/install_hd_castle.py",
    "scripts/project_paths.py",
    "requirements-patcher.txt",
)


def verify_package(archive):
    """Reject incomplete packages and anything outside the disc-free allowlist."""
    expected = set(PATCHER_FILES) | {
        "assets/artwork/1.jpg", "renderer/ddraw.dll", "renderer/ddraw.sha256",
        "renderer/cnc-ddraw-LICENSE.txt",
    } | {
        source.relative_to(ROOT).as_posix()
        for source in (RENDERER / "castle").iterdir()
        if source.suffix in {".c", ".h"}
    }
    with zipfile.ZipFile(archive) as package:
        names = package.namelist()
        if set(names) != expected or len(names) != len(expected):
            raise ValueError("Patcher ZIP does not match the disc-free file allowlist.")
        if package.testzip() is not None:
            raise ValueError("Patcher ZIP failed its CRC check.")
        wrapper = package.read("renderer/ddraw.dll")
        checksum = package.read("renderer/ddraw.sha256").decode("ascii").strip()
        if hashlib.sha256(wrapper).hexdigest() != checksum:
            raise ValueError("Bundled renderer checksum mismatch.")
        if len(wrapper) < 64 or wrapper[:2] != b"MZ":
            raise ValueError("Bundled renderer is not a Windows PE file.")
        pe_offset, = struct.unpack_from("<I", wrapper, 60)
        if (pe_offset > len(wrapper) - 24 or wrapper[pe_offset:pe_offset + 4] != b"PE\0\0"
                or struct.unpack_from("<H", wrapper, pe_offset + 4)[0] != 0x14C
                or not struct.unpack_from("<H", wrapper, pe_offset + 22)[0] & 0x2000):
            raise ValueError("Bundled renderer must be an x86 Windows DLL.")


def main():
    output = BUILD / "releases/Magicland-HD-Patcher.zip"
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="patcher-package-", dir=BUILD) as folder:
        staging = Path(folder)
        wrapper = build_wrapper(staging)
        archive = staging / output.name
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as package:
            for name in PATCHER_FILES:
                package.write(ROOT / name, name)
            package.write(castle_master(), "assets/artwork/1.jpg")
            package.write(wrapper, "renderer/ddraw.dll")
            package.writestr("renderer/ddraw.sha256", hashlib.sha256(wrapper.read_bytes()).hexdigest() + "\n")
            package.write(wrapper.parent / "LICENSE", "renderer/cnc-ddraw-LICENSE.txt")
            for source in sorted((RENDERER / "castle").iterdir()):
                if source.suffix in {".c", ".h"}:
                    package.write(source, source.relative_to(ROOT).as_posix())
        verify_package(archive)
        archive.replace(output)
    print(f"Patcher ZIP ready: {output}")


if __name__ == "__main__":
    main()
