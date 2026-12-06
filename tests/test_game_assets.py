"""Disc-free regressions for generated game assets."""

import importlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
builder = importlib.import_module("build_magicland")
installer = importlib.import_module("install_hd_castle")


def flic_frame(column, pixels):
    # One FLI_LC chunk with one packet on the first scanline.
    payload = struct.pack("<HHBBB", 0, 1, 1, column, len(pixels)) + pixels
    chunk = struct.pack("<IH", 6 + len(payload), 12) + payload
    return struct.pack("<IHH8x", 16 + len(chunk), 0xF1FA, 1) + chunk


def book_flic():
    first = flic_frame(0, bytes([1, 2]))
    second = flic_frame(1, bytes([3]))
    third = flic_frame(0, bytes([4, 2]))
    ring = flic_frame(0, bytes([1]))
    frames = first + second + third + ring
    header = bytearray(128)
    struct.pack_into("<IHHHHH", header, 0, 128 + len(frames), 0xAF12, 3, 2, 1, 8)
    struct.pack_into("<I", header, 16, 85)
    struct.pack_into("<II", header, 80, 128, 128 + len(first))
    return bytes(header) + frames


class GameAssetTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_activity_book_refreshes_both_pages_including_ring_frame(self):
        book = self.root / "MOCK_UP3.FLC"
        book.write_bytes(book_flic())
        builder.prepare_activity_menu_animation(book)

        data = book.read_bytes()
        self.assertEqual(struct.unpack_from("<IHH", data), (len(data), 0xAF12, 3))
        self.assertEqual(struct.unpack_from("<I", data, 16)[0], 60)
        offset, second = struct.unpack_from("<II", data, 80)
        self.assertEqual(offset, 128)
        pages = [bytearray(2), bytearray(2)]
        expected_frames = (b"\x01\x02", b"\x01\x03", b"\x04\x02", b"\x01\x02")
        for index, expected in enumerate(expected_frames):
            with self.subTest(frame=index):
                if index == 1:
                    self.assertEqual(offset, second)
                page = pages[index % 2]
                size, frame_type, count = struct.unpack_from("<IHH", data, offset)
                self.assertEqual((frame_type, count), (0xF1FA, 1 if index == 0 else 2))
                chunk_offset = offset + 16
                for _ in range(count):
                    length, kind, skip_lines, lines, packets, x, pixels = struct.unpack_from(
                        "<IHHHBBB", data, chunk_offset
                    )
                    self.assertEqual((kind, skip_lines, lines, packets, length), (12, 0, 1, 1, 13 + pixels))
                    page[x:x + pixels] = data[chunk_offset + 13:chunk_offset + length]
                    chunk_offset += length
                self.assertEqual(page, expected)
                offset += size
                self.assertEqual(chunk_offset, offset)
        self.assertEqual(offset, len(data))

    def test_activity_book_rejects_truncated_ring_frame_without_rewriting_file(self):
        data = bytearray(book_flic()[:-1])
        struct.pack_into("<I", data, 0, len(data))
        book = self.root / "MOCK_UP3.FLC"
        book.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "Unexpected FLC frame"):
            builder.prepare_activity_menu_animation(book)
        self.assertEqual(book.read_bytes(), data)

    def music_backgrounds(self, mismatched_edge=False):
        folder = self.root / "Music"
        folder.mkdir()
        pixels = bytes((7 * x + y) % 256 for y in range(480) for x in range(640))
        with Image.frombytes("P", (640, 480), pixels) as image:
            image.putpalette([channel for value in range(256) for channel in (value, 0, 255 - value)])
            image.save(folder / "GAMESCRN.PCX")
            image.putpixel((320, 240), 0)
            if mismatched_edge:
                image.putpixel((639, 0), 0)
            image.save(folder / "START22.PCX")
        return pixels

    def test_music_widescreen_preserves_original_and_joins_both_edges(self):
        original = self.music_backgrounds()
        output = self.root / "MusicWide.idx"
        installer.prepare_music(self.root, output)
        data = output.read_bytes()
        center = 640 * 480
        margin = 107 * 480
        self.assertEqual(len(data), center + 2 * margin)
        self.assertEqual(data[:center], original)
        self.assertEqual(data[center + 106:center + margin:107], original[::640])
        self.assertEqual(data[center + margin::107], original[639::640])

    def test_music_widescreen_rejects_mismatched_scene_edges(self):
        self.music_backgrounds(mismatched_edge=True)
        output = self.root / "MusicWide.idx"
        with self.assertRaisesRegex(ValueError, "different edges"):
            installer.prepare_music(self.root, output)
        self.assertFalse(output.exists())
