"""Disc-free packaging tests; optionally smoke-test a real release ZIP."""

import hashlib
import importlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
packager = importlib.import_module("package_patcher")


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in (*packager.PATCHER_FILES, "assets/artwork/1.jpg",
                     "renderer/castle/castle_hd.c", "renderer/castle/castle_hd_pointer.h",
                     "renderer/castle/music_wide.c"):
            destination = self.root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(packager.ROOT / name, destination)
        self.wrapper = self.root / "compiled/ddraw.dll"
        self.wrapper.parent.mkdir()
        dll = bytearray(128)
        dll[:2] = b"MZ"
        struct.pack_into("<I", dll, 60, 64)
        dll[64:68] = b"PE\0\0"
        struct.pack_into("<H", dll, 68, 0x14C)
        struct.pack_into("<H", dll, 86, 0x2000)
        self.wrapper.write_bytes(dll)
        (self.wrapper.parent / "LICENSE").write_text("test license\n", encoding="ascii")
        for name, value in {
            "ROOT": self.root, "BUILD": self.root / "build", "RENDERER": self.root / "renderer",
            "castle_master": lambda: self.root / "assets/artwork/1.jpg",
            "build_wrapper": lambda staging: self.wrapper,
        }.items():
            patcher = patch.object(packager, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        packager.main()
        self.archive = self.root / "build/releases/Magicland-HD-Patcher.zip"

    def rewrite(self, change):
        with zipfile.ZipFile(self.archive) as archive:
            contents = {name: archive.read(name) for name in archive.namelist()}
        change(contents)
        with zipfile.ZipFile(self.archive, "w") as archive:
            for name, data in contents.items():
                archive.writestr(name, data)

    def test_package_builds_without_disc_or_game(self):
        self.assertFalse((self.root / "assets/disc").exists())
        self.assertFalse((self.root / "build/Magicland-Win11").exists())
        packager.verify_package(self.archive)

    def test_rejects_disc_files_and_missing_files(self):
        self.rewrite(lambda files: files.update({"assets/disc/game.bin": b"not disc data"}))
        with self.assertRaisesRegex(ValueError, "allowlist"):
            packager.verify_package(self.archive)
        self.rewrite(lambda files: (files.pop("assets/disc/game.bin"), files.pop("README.md")))
        with self.assertRaisesRegex(ValueError, "allowlist"):
            packager.verify_package(self.archive)

    def test_rejects_duplicate_members(self):
        with zipfile.ZipFile(self.archive, "a") as archive, self.assertWarns(UserWarning):
            archive.writestr("README.md", b"duplicate")
        with self.assertRaisesRegex(ValueError, "allowlist"):
            packager.verify_package(self.archive)

    def test_rejects_renderer_checksum_mismatch(self):
        self.rewrite(lambda files: files.update({"renderer/ddraw.dll": b"damaged"}))
        with self.assertRaisesRegex(ValueError, "checksum"):
            packager.verify_package(self.archive)

    def test_rejects_non_x86_renderer_with_matching_checksum(self):
        dll = bytearray(self.wrapper.read_bytes())
        struct.pack_into("<H", dll, 68, 0x8664)
        self.rewrite(lambda files: files.update({
            "renderer/ddraw.dll": dll,
            "renderer/ddraw.sha256": hashlib.sha256(dll).hexdigest().encode("ascii"),
        }))
        with self.assertRaisesRegex(ValueError, "x86"):
            packager.verify_package(self.archive)

    def test_rejects_bad_source_patch(self):
        installer = importlib.import_module("install_hd_castle")
        source = self.root / "source.c"
        source.write_text("unchanged", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "upstream source has changed"):
            installer.patch_source(source, [("missing", "replacement")])
        self.assertEqual(source.read_text(encoding="utf-8"), "unchanged")


@unittest.skipUnless(os.environ.get("MAGICLAND_PACKAGE"), "set MAGICLAND_PACKAGE to test a real ZIP")
class ReleaseSmokeTests(unittest.TestCase):
    def test_extracted_release(self):
        archive = Path(os.environ["MAGICLAND_PACKAGE"]).resolve()
        packager.verify_package(archive)
        with tempfile.TemporaryDirectory(prefix="magicland release ") as folder:
            root = Path(folder)
            with zipfile.ZipFile(archive) as package:
                package.extractall(root)
            for script in ("patch_magicland.py", "build_magicland.py"):
                result = subprocess.run(
                    [sys.executable, str(root / "scripts" / script), "--help"],
                    cwd=root, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("usage:", result.stdout)
            self.assertFalse((root / "assets/disc").exists())
            self.assertFalse((root / "build/Magicland-Win11").exists())


if __name__ == "__main__":
    unittest.main()
