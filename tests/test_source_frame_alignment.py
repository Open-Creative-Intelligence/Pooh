import unittest

import numpy as np
from PIL import Image

from spatial_harness.reconstruction.source_frame_alignment import match_pixels, original_box


class SourceFrameAlignmentTests(unittest.TestCase):
    def test_pillar_crop_pixel_edges_and_integer_centre_intrinsics(self):
        rng = np.random.default_rng(42)
        source = Image.fromarray(rng.integers(0, 256, (50, 160, 3), dtype=np.uint8))
        grid = source.crop((30, 0, 130, 50)).resize((60, 40), Image.Resampling.BICUBIC)
        cal = dict(width=60, height=40, fx=120., fy=80., cx=29.5, cy=19.5)
        aligned = match_pixels(source, grid, cal)
        self.assertEqual(aligned['source_rect_xyxy'], [30, 0, 130, 50])
        self.assertEqual(original_box(aligned, [0, .25, 1, .75]), [30/160, .25, 130/160, .75])
        self.assertEqual(aligned['source_intrinsics'], dict(fx=200., fy=100., cx=79.5, cy=24.5))
        # A video with full-frame resizing can have the same dimensions as an Omega crop.
        full = source.resize(grid.size, Image.Resampling.BICUBIC)
        self.assertEqual(match_pixels(source, full, cal)['method'], 'full_resize')

    def test_vertical_crop_and_ambiguous_or_unrelated_images(self):
        rng = np.random.default_rng(7)
        source = Image.fromarray(rng.integers(0, 256, (155, 50, 3), dtype=np.uint8))
        grid = source.crop((0, 27, 50, 127))
        cal = dict(width=50, height=100)
        self.assertEqual(match_pixels(source, grid, cal)['source_rect_xyxy'], [0, 27, 50, 127])
        self.assertEqual(match_pixels(source, source.crop((0, 0, 50, 100)), cal)['status'], 'unresolved')
        flat = Image.new('RGB', (50, 100))
        self.assertNotIn('source_rect_xyxy', match_pixels(flat, flat, cal))
        self.assertEqual(match_pixels(source, grid, dict(width=100, height=50))['status'], 'unavailable')
