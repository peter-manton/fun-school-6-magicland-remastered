"""Disc-free checks for the desktop smoke test's book detector."""

import unittest

from PIL import Image

from smoke_windows_gameplay import is_book


class GameplayDetectionTests(unittest.TestCase):
    def test_book_requires_parchment_and_exit_bottle(self):
        with Image.new("RGB", (640, 480), (254, 232, 218)) as image:
            self.assertFalse(is_book(image))
            image.putpixel((486, 386), (248, 36, 242))
            self.assertTrue(is_book(image))
            image.putpixel((467, 302), (0, 0, 0))
            self.assertFalse(is_book(image))
