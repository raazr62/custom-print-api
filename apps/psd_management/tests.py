import numpy as np
from django.test import SimpleTestCase
from PIL import Image

from apps.psd_management.services.mockup_engine import (
    ink_coverage_alpha,
    lift_paper_white,
    normalize_white_point,
)

# A cream canvas-bag colour; Multiply = design * bag / 255.
BAG = np.array([235, 222, 205], np.float32)


def make_design(bg, seed=0):
    """Transparent canvas holding a photo with an off-white background, JPEG-like noise and a red mark."""
    rng = np.random.default_rng(seed)
    a = np.zeros((300, 300, 4), np.float32)
    a[50:250, 50:250, :3] = bg + rng.normal(0, 2.5, (200, 200, 3))
    a[50:250, 50:250, 3] = 255
    a[120:180, 120:180] = [225, 20, 25, 255]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def box_darkness_percent(img):
    """How much darker the photo's background makes the bag under Multiply (0 = invisible)."""
    region = np.array(img).astype(np.float32)[60:110, 60:110, :3]
    multiplied = (region * BAG / 255).mean(axis=(0, 1))
    return 100 * (1 - multiplied.mean() / BAG.mean())


def pipeline(img):
    """What MockupEngine applies to designs on Multiply / Linear Burn layers."""
    return normalize_white_point(lift_paper_white(img), 235.0, 250.0)


class LiftPaperWhiteTests(SimpleTestCase):
    def test_off_white_background_disappears_under_multiply(self):
        for bg in (240, 232, 225):
            with self.subTest(bg=bg):
                before = box_darkness_percent(normalize_white_point(make_design(bg), 235.0, 250.0))
                after = box_darkness_percent(pipeline(make_design(bg)))
                self.assertGreater(before, 3.0)  # the faint box users saw
                self.assertLess(after, 0.5)      # no visible box

    def test_artwork_colour_is_kept(self):
        r, g, b = np.array(pipeline(make_design(240)))[150, 150, :3]
        self.assertGreater(r, 200)
        self.assertLess(g, 40)
        self.assertLess(b, 40)

    def test_designs_without_a_paper_background_are_untouched(self):
        rng = np.random.default_rng(1)
        cases = {
            "transparent": np.dstack([np.full((100, 100, 3), 200, np.uint8), np.zeros((100, 100), np.uint8)]),
            "colourful": np.dstack([rng.integers(0, 255, (100, 100, 3)).astype(np.uint8), np.full((100, 100), 255, np.uint8)]),
            "dark": np.dstack([np.full((100, 100, 3), 40, np.uint8), np.full((100, 100), 255, np.uint8)]),
            "pure white": np.full((100, 100, 4), 255, np.uint8),
        }
        for name, arr in cases.items():
            with self.subTest(name):
                result = np.array(lift_paper_white(Image.fromarray(arr)))
                self.assertTrue(np.array_equal(result, arr))


class InkCoverageAlphaTests(SimpleTestCase):
    """Layers clipped to a Multiply design (texture / shadow) follow ink, not the design's rectangle."""

    def clip_value(self, rgba):
        return np.array(ink_coverage_alpha(Image.fromarray(np.full((4, 4, 4), rgba, np.uint8))))[0, 0]

    def test_white_background_gets_no_texture(self):
        self.assertEqual(self.clip_value((255, 255, 255, 255)), 0)

    def test_dark_and_saturated_ink_keep_texture(self):
        self.assertEqual(self.clip_value((0, 0, 0, 255)), 255)
        self.assertGreater(self.clip_value((225, 20, 25, 255)), 230)

    def test_transparent_pixels_stay_unclipped(self):
        self.assertEqual(self.clip_value((0, 0, 0, 0)), 0)
