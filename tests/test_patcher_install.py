"""Check the patcher CLI's install boundary with synthetic inputs."""

from contextlib import ExitStack, redirect_stderr, redirect_stdout
import importlib
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
patcher = importlib.import_module("patch_magicland")
installer = importlib.import_module("install_hd_castle")


class PatcherInstallTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="magicland patch test ")))
        self.build = self.root / "build"
        self.game = self.build / "Magicland-Win11"
        stack.enter_context(patch.multiple(patcher, ROOT=self.root, BUILD=self.build, GAME=self.game))
        self.stderr = stack.enter_context(redirect_stderr(StringIO()))
        stack.enter_context(redirect_stdout(StringIO()))

    def run_patcher(self, image):
        with patch.object(sys, "argv", ["patch_magicland.py", str(image)]):
            patcher.main()

    def test_existing_install_is_left_intact(self):
        self.game.mkdir(parents=True)
        marker = self.game / "Magic.exe"
        marker.write_bytes(b"existing player install")
        with self.assertRaises(SystemExit) as error:
            self.run_patcher(self.root / "test.iso")
        self.assertEqual(error.exception.code, 2)
        self.assertIn("already exists", self.stderr.getvalue())
        self.assertEqual(marker.read_bytes(), b"existing player install")
        self.assertEqual(list(self.build.iterdir()), [self.game])

    def test_rejects_bin_when_cue_names_another_image(self):
        image = self.root / "test.bin"
        other = self.root / "other.bin"
        other.write_bytes(bytes(32 * patcher.SECTOR_BYTES))
        rows = ['FILE "other.bin" BINARY']
        for number in range(1, 33):
            mode = "MODE1/2352" if number == 1 else "AUDIO"
            rows.extend([f"  TRACK {number:02} {mode}", f"    INDEX 01 00:00:{number - 1:02}"])
        image.with_suffix(".cue").write_text("\n".join(rows), encoding="utf-8")
        with self.assertRaises(SystemExit) as error:
            self.run_patcher(image)
        self.assertEqual(error.exception.code, 1)
        self.assertIn("points to a different BIN", self.stderr.getvalue())
        self.assertFalse(self.build.exists())

    def test_failed_hd_install_discards_staging_and_can_be_retried(self):
        def build_game(staging, disc, cd_audio):
            self.assertTrue(disc.is_dir())
            self.assertIsNone(cd_audio)
            game = staging / "game"
            game.mkdir()
            (game / "Magic.exe").write_bytes(b"built game")
            return game

        def install_hd(game, staging):
            (game / "ddraw.dll").write_bytes(b"renderer")

        image = self.root / "test.iso"
        with (
            patch.object(patcher, "extract_iso", side_effect=lambda image, disc: disc.mkdir()),
            patch.object(patcher, "build_game", side_effect=build_game),
            patch.object(installer, "install_hd", side_effect=OSError("renderer installation failed")) as hd,
        ):
            with self.assertRaises(SystemExit) as error:
                self.run_patcher(image)
            self.assertEqual(error.exception.code, 1)
            self.assertIn("renderer installation failed", self.stderr.getvalue())
            self.assertEqual(list(self.build.iterdir()), [])

            hd.side_effect = install_hd
            self.run_patcher(image)

        self.assertEqual(list(self.build.iterdir()), [self.game])
        self.assertEqual((self.game / "Magic.exe").read_bytes(), b"built game")
        self.assertEqual((self.game / "ddraw.dll").read_bytes(), b"renderer")
