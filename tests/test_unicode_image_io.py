import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from fit_overlay.image_io import read_image, write_image
from fit_overlay.pipeline import OverlayVideoProcessor


class UnicodeImageTest(unittest.TestCase):
    def test_unicode_rgba_round_trip_without_opencv_file_access(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / '嘉麻400 日本語'
            folder.mkdir()
            path = folder / '静止画.png'
            rgba = np.full((8, 12, 4), (12, 80, 160, 128), dtype=np.uint8)
            with patch('cv2.imread', side_effect=AssertionError('native path access')), patch('cv2.imwrite', side_effect=AssertionError('native path access')):
                processor = object.__new__(OverlayVideoProcessor)
                processor._write_image(path, rgba)
                np.testing.assert_array_equal(processor._read_image(path), rgba)
            self.assertEqual(list(folder.iterdir()), [path])

    def test_missing_empty_and_invalid_images(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '存在しない.png'
            self.assertIsNone(read_image(path))
            path.write_bytes(b'')
            self.assertIsNone(read_image(path))
            path.write_bytes(b'not an image')
            self.assertIsNone(read_image(path))

    def test_grayscale_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '白黒.png'
            gray = np.arange(64, dtype=np.uint8).reshape(8, 8)
            self.assertTrue(write_image(path, gray))
            np.testing.assert_array_equal(read_image(path, cv2.IMREAD_UNCHANGED), gray)
