import os
import shutil
import tempfile
from io import BytesIO
from unittest.mock import patch

import numpy as np
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from apps.psd_management.models import Product, ProductPSD
from apps.psd_management.services.mockup_engine import (
    _placement_bounds,
    blend_patch,
    ink_coverage_alpha,
    lift_paper_white,
    normalize_white_point,
    warp_and_place,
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


class PatchRenderingTests(SimpleTestCase):
    """Layers are rendered as patches covering only the area they touch."""

    def test_blend_changes_only_the_patch_area(self):
        canvas = np.full((200, 200, 4), [200, 100, 50, 255], np.uint8)
        layer = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        layer.paste((128, 128, 128, 255), (10, 10, 90, 90))
        blend_patch(canvas, layer, (50, 60), "BlendMode.MULTIPLY", 1.0)

        self.assertEqual(
            canvas[110, 100].tolist(), [200 * 128 // 255, 100 * 128 // 255, 50 * 128 // 255, 255]
        )
        for row, col in ((0, 0), (65, 55), (199, 199)):
            self.assertEqual(canvas[row, col].tolist(), [200, 100, 50, 255])

    def test_blend_ignores_a_transparent_patch(self):
        canvas = np.full((20, 20, 4), 77, np.uint8)
        blend_patch(canvas, Image.new("RGBA", (20, 20), (9, 9, 9, 0)), (0, 0), "normal")
        self.assertTrue((canvas == 77).all())

    def test_warp_returns_a_crop_at_the_right_place(self):
        design = Image.new("RGBA", (40, 40), (255, 0, 0, 255))
        quad = np.float32([[300, 200], [340, 200], [340, 240], [300, 240]])
        warped, origin = warp_and_place(design, None, quad, (40, 40), (1000, 800))

        self.assertLess(max(warped.size), 60)
        canvas = np.zeros((800, 1000, 4), np.uint8)
        blend_patch(canvas, warped, origin, "normal")
        self.assertEqual(canvas[220, 320].tolist(), [255, 0, 0, 255])
        self.assertEqual(canvas[220, 290, 3], 0)
        self.assertEqual(canvas[220, 350, 3], 0)

    def test_warp_partly_and_fully_outside_the_canvas(self):
        design = Image.new("RGBA", (40, 40), (255, 0, 0, 255))
        quad = np.float32([[-20, -20], [20, -20], [20, 20], [-20, 20]])
        warped, origin = warp_and_place(design, None, quad, (40, 40), (100, 100))
        self.assertEqual(origin, (0, 0))
        self.assertEqual(np.array(warped)[5, 5, 3], 255)

        warped, _ = warp_and_place(design, None, quad - 500, (40, 40), (100, 100))
        self.assertIsNone(warped)

    def test_degenerate_perspective_uses_the_whole_canvas(self):
        M = np.float64([[1, 0, 0], [0, 1, 0], [0.05, 0, -1]])  # w changes sign inside the design
        self.assertEqual(_placement_bounds(None, M, (40, 40), (100, 90)), (0, 0, 100, 90))


class FakeEngine:
    """Stands in for MockupEngine; counts renders."""

    renders = 0

    def __init__(self, user_image, **kwargs):
        self.user_image = user_image

    def generate(self):
        FakeEngine.renders += 1
        return self.user_image.convert("RGB")


def png(color):
    buffer = BytesIO()
    Image.new("RGBA", (8, 8), color).save(buffer, "PNG")
    return buffer.getvalue()


def upload(color):
    return SimpleUploadedFile("design.png", png(color), "image/png")


class MockupReuseTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        engine = patch("apps.psd_management.services.mockup_cache.MockupEngine", FakeEngine)
        engine.start()
        self.addCleanup(engine.stop)
        FakeEngine.renders = 0

        self.product = Product.objects.create(name="Bag", price=10)
        self.psds = [
            ProductPSD.objects.create(
                product=self.product,
                psd_name=side,
                order=i,
                psd_file=ContentFile(f"psd {i}".encode(), name=f"p{i}.psd"),
            )
            for i, side in enumerate(("front", "front", "back"))
        ]
        self.generate_url = f"/api/products/generate-mockup/{self.psds[0].id}/"

    def preview(self, **colors):
        response = self.client.post(
            f"/api/products/preview-psd/{self.product.id}/",
            {f"{side}_image": upload(color) for side, color in colors.items()},
        )
        self.assertEqual(response.status_code, 200, response.content)
        return [m["image"] for m in response.json()["data"]["mockups"]]

    def generate(self, color, **options):
        response = self.client.post(self.generate_url, {"image": upload(color), **options})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["data"]["image"]

    def file(self, url):
        return os.path.join(self.media, url.split("/media/")[1])

    def test_repeated_preview_is_not_rendered_again(self):
        first = self.preview(front="red", back="blue")
        self.assertEqual(FakeEngine.renders, 3)
        self.assertEqual(self.preview(front="red", back="blue"), first)
        self.assertEqual(FakeEngine.renders, 3)

    def test_only_the_changed_side_is_rendered_again(self):
        first = self.preview(front="red", back="blue")
        second = self.preview(front="red", back="green")
        self.assertEqual(FakeEngine.renders, 4)
        self.assertEqual(first[:2], second[:2])
        self.assertNotEqual(first[2], second[2])

    def test_preview_reuses_the_editor_render(self):
        url = self.generate("red")
        self.assertIn(url, self.preview(front="red"))
        self.assertEqual(FakeEngine.renders, 2)

    def test_two_customers_never_overwrite_each_other(self):
        red, blue = self.generate("red"), self.generate("blue")
        self.assertNotEqual(red, blue)
        for url, pixel in ((red, (255, 0, 0)), (blue, (0, 0, 255))):
            with Image.open(self.file(url)) as image:
                # JPEG: allow a few levels of compression difference
                self.assertTrue(all(abs(a - b) <= 4 for a, b in zip(image.getpixel((0, 0)), pixel)))

    def test_replaced_psd_is_rendered_again(self):
        first = self.generate("red")
        self.psds[0].psd_file.save("new.psd", ContentFile(b"another psd"))
        self.assertNotEqual(self.generate("red"), first)

    def test_changed_engine_is_rendered_again(self):
        first = self.generate("red")
        with patch("apps.psd_management.services.mockup_cache.ENGINE_VERSION", "next"):
            self.assertNotEqual(self.generate("red"), first)

    def test_placement_options_are_part_of_the_key(self):
        options = ({}, {"scale": "1.5"}, {"offset_x": "10"}, {"fit_mode": "fit"}, {"use_mask": "false"})
        self.assertEqual(len({self.generate("red", **o) for o in options}), len(options))

    def test_failed_render_is_not_kept(self):
        with patch.object(FakeEngine, "generate", side_effect=RuntimeError("boom")):
            response = self.client.post(self.generate_url, {"image": upload("red")})
        self.assertEqual(response.status_code, 500)
        self.assertTrue(os.path.exists(self.file(self.generate("red"))))
        self.assertEqual(len(os.listdir(os.path.join(self.media, "generated"))), 1)

    def test_saved_as_a_small_jpeg(self):
        with patch.object(FakeEngine, "generate", lambda self: Image.new("RGB", (3000, 2400), (200, 30, 30))):
            url = self.generate("red")
        self.assertTrue(url.endswith(".jpg"))
        with Image.open(self.file(url)) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.size, (2000, 1600))

    def test_small_renders_keep_their_size(self):
        with Image.open(self.file(self.generate("red"))) as image:
            self.assertEqual(image.size, (8, 8))


class PsdTemplateFixesTests(SimpleTestCase):
    """Smart-object data that some mockup PSDs store differently."""

    def test_slices_in_canvas_coordinates_are_rescaled(self):
        from apps.psd_management.services.mockup_engine import _slices_in_local_space

        # White Cap: a 535 x 266 smart object with slices stored as canvas positions
        self.assertEqual(_slices_in_local_space([272.0, 807.0], 535.0).tolist(), [0.0, 535.0])
        self.assertEqual(_slices_in_local_space([312.0, 445.0, 578.0], 266.0).tolist(), [0.0, 133.0, 266.0])

    def test_slices_in_local_coordinates_are_kept(self):
        from apps.psd_management.services.mockup_engine import _slices_in_local_space

        self.assertEqual(_slices_in_local_space([0.0, 200.0, 535.0], 535.0).tolist(), [0.0, 200.0, 535.0])
        self.assertEqual(_slices_in_local_space([5.0, 540.0], 535.0).tolist(), [5.0, 540.0])  # within 5 %

    def test_template_helper_smart_objects_keep_their_pixels(self):
        from types import SimpleNamespace
        from apps.psd_management.services.mockup_engine import is_design_smart_object

        layer = lambda name, kind="smartobject": SimpleNamespace(name=name, kind=kind)
        for name in ("front_surface", "Rectangle 1", "Design"):
            self.assertTrue(is_design_smart_object(layer(name)), name)
        for name in ("Background copy 4", "Shadow", "highlight overlay"):
            self.assertFalse(is_design_smart_object(layer(name)), name)
        self.assertFalse(is_design_smart_object(layer("front_surface", kind="pixel")))


class EditorShapeTests(SimpleTestCase):
    """The editor canvas has the shape of the print area, not of its outline in the photo."""

    def layer(self, placed):
        return [{"name": "front_surface", "id": 2, "left": 268, "top": 272, "right": 813, "bottom": 623, "placedLayer": placed}]

    def test_canvas_uses_the_print_area_size(self):
        from apps.psd_management.utils.extract_psd_shape import extract_shapes

        shape = extract_shapes(self.layer({"width": 535.0, "height": 266.0}))[0]
        self.assertEqual((shape["width"], shape["height"]), (535, 266))
        self.assertEqual((shape["bbox_width"], shape["bbox_height"]), (545, 351))
        self.assertEqual((shape["x"], shape["y"]), (268, 272))

    def test_without_a_recorded_size_the_outline_is_used(self):
        from apps.psd_management.utils.extract_psd_shape import extract_shapes

        shape = extract_shapes(self.layer({}))[0]
        self.assertEqual((shape["width"], shape["height"]), (545, 351))


class FakeLayer:
    def __init__(self, layer_id, name, kind="pixel", visible=True):
        self.layer_id, self.name, self.kind, self.visible = layer_id, name, kind, visible

    def is_group(self):
        return False

    def is_visible(self):
        return self.visible


class FakePSD(list):
    """Records which layers composite() would draw."""
    def composite(self, layer_filter=None):
        self.drawn = [layer.name for layer in self if layer_filter(layer)]
        return "image"


class PublicPreviewLayerTests(SimpleTestCase):
    """The public PSD preview hides only the design area, never the product photo."""

    def test_generic_layer_names_are_kept(self):
        from apps.psd_management.tasks import design_layer_ids
        from apps.psd_management.utils.public_psd_preview import composite_psd

        # The female hoodie PSDs: the photo is "Layer 1", the design slot "Rectangle 2"
        psd = FakePSD([
            FakeLayer(1, "Layer 1"),
            FakeLayer(2, "Rectangle 2", kind="smartobject"),
            FakeLayer(3, "Layer 2"),
            FakeLayer(4, "Background copy 4", kind="smartobject"),  # lighting copy: part of the photo
            FakeLayer(5, "Layer 1 copy 4", kind="smartobject"),      # design copy (shading over it)
            FakeLayer(6, "Old", visible=False),
        ])
        composite_psd(psd, exclude_layer_ids=design_layer_ids(psd), exclude_layer_names=["front_surface"])
        self.assertEqual(psd.drawn, ["Layer 1", "Layer 2", "Background copy 4"])



# ------------------------------------------------------------------------------
# Baked views
# ------------------------------------------------------------------------------
from pathlib import Path  # noqa: E402

from apps.psd_management.services import baked_view, mockup_cache  # noqa: E402
from apps.psd_management.services.mockup_engine import MockupEngine  # noqa: E402

MUG_PSD = Path(__file__).resolve().parent / "test_data" / "mug_cylinder.psd"


def photo(size=(640, 480), seed=1, transparent_border=False):
    """A busy RGBA picture: gradients, noise and a white margin (Linear Burn's "no ink")."""
    rng = np.random.default_rng(seed)
    w, h = size
    x, y = np.meshgrid(np.linspace(0, 1, w), np.linspace(0, 1, h))
    a = np.zeros((h, w, 4), np.float32)
    a[..., 0], a[..., 1], a[..., 2] = 255 * x, 255 * y, 255 * (1 - x * y)
    a[..., :3] += rng.normal(0, 20, (h, w, 3))
    a[..., 3] = 255
    a[:, : w // 8, :3] = 252  # near-white margin
    if transparent_border:
        a[: h // 6, :, 3] = 0
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


class BakedViewTests(SimpleTestCase):
    """A baked view must draw exactly what MockupEngine draws."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = tempfile.mkdtemp()
        path = os.path.join(cls.tmp, "view.npz")
        baked_view.bake(str(MUG_PSD)).save(path)
        cls.view = baked_view.BakedView.load(path)  # through the file, as in production

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)
        super().tearDownClass()

    def test_same_pixels_as_the_engine(self):
        cases = [
            (photo(), {}),
            (photo((300, 900), seed=2), {"fit_mode": "fit"}),
            (photo(transparent_border=True), {"scale": 0.6, "offset_x": 50, "offset_y": -30}),
        ]
        for design, options in cases:
            with self.subTest(options=options):
                expected = MockupEngine(str(MUG_PSD), user_image=design, **options).generate()
                actual = self.view.render(design, **options)
                self.assertEqual(actual.size, expected.size)
                self.assertTrue(np.array_equal(np.asarray(actual), np.asarray(expected)))

    def test_render_does_not_change_the_view(self):
        first = np.asarray(self.view.render(photo(seed=3)))
        self.view.render(photo(seed=4))
        self.assertTrue(np.array_equal(np.asarray(self.view.render(photo(seed=3))), first))


class RefusingEngine:
    def __init__(self, *args, **kwargs):
        raise AssertionError("MockupEngine should not be used")


class BakedViewCacheTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        baked_view.clear_memory_cache()
        self.addCleanup(baked_view.clear_memory_cache)
        self.product = Product.objects.create(name="Mug", price=10)

    def make_psd(self, content, name="mug.psd"):
        return ProductPSD.objects.create(
            product=self.product, psd_name="front", psd_file=ContentFile(content, name=name)
        )

    def baked_files(self):
        directory = os.path.join(self.media, baked_view.BAKED_DIR)
        return sorted(os.listdir(directory)) if os.path.isdir(directory) else []

    def test_renders_from_the_baked_view(self):
        psd_obj = self.make_psd(MUG_PSD.read_bytes())
        design = mockup_cache.UploadedDesign(SimpleUploadedFile("d.png", png("red"), "image/png"))
        with patch.object(mockup_cache, "MockupEngine", RefusingEngine):
            url = mockup_cache.render_mockup(psd_obj, design)
        self.assertTrue(os.path.exists(os.path.join(self.media, url)))
        self.assertEqual(len(self.baked_files()), 1)
        self.assertTrue(self.baked_files()[0].endswith(".npz"))

    def test_baked_once_and_kept_in_memory(self):
        psd_obj = self.make_psd(MUG_PSD.read_bytes())
        first = baked_view.ensure_baked(psd_obj)
        with patch.object(baked_view, "bake", side_effect=AssertionError("baked twice")):
            self.assertIs(baked_view.ensure_baked(psd_obj), first)
            baked_view.clear_memory_cache()
            self.assertIsNotNone(baked_view.ensure_baked(psd_obj))  # read back from disk

    def test_replaced_psd_gets_a_new_view_and_the_old_one_is_removed(self):
        psd_obj = self.make_psd(MUG_PSD.read_bytes())
        baked_view.ensure_baked(psd_obj)
        old = self.baked_files()
        psd_obj.mesh_json = {"children": []}  # what the mesh task saves later
        baked_view.ensure_baked(psd_obj)
        self.assertEqual(len(self.baked_files()), 1)
        self.assertNotEqual(self.baked_files(), old)

    def test_unreadable_psd_falls_back_to_the_engine_and_is_not_retried(self):
        psd_obj = self.make_psd(b"not a psd")
        self.assertIsNone(baked_view.ensure_baked(psd_obj))
        self.assertTrue(self.baked_files()[0].endswith(".nobake"))
        with patch.object(baked_view, "bake", side_effect=AssertionError("retried")):
            self.assertIsNone(baked_view.ensure_baked(psd_obj))

    def test_without_mask_the_engine_is_used(self):
        psd_obj = self.make_psd(MUG_PSD.read_bytes())
        with patch.object(baked_view, "ensure_baked", side_effect=AssertionError("baked view used")),                 patch.object(mockup_cache, "MockupEngine", FakeEngine):
            mockup_cache.render_mockup(
                psd_obj,
                mockup_cache.UploadedDesign(SimpleUploadedFile("d.png", png("red"), "image/png")),
                use_mask=False,
            )

    def test_can_be_switched_off(self):
        psd_obj = self.make_psd(MUG_PSD.read_bytes())
        with override_settings(BAKED_VIEWS_ENABLED=False):
            self.assertIsNone(baked_view.ensure_baked(psd_obj))
        self.assertEqual(self.baked_files(), [])
