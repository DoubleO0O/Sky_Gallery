"""Shared suffixes must respect the actual still, animation or page selection."""
from pathlib import Path
import tempfile
from threading import Event
from unittest import TestCase

from PIL import Image, TiffImagePlugin

from gallery.engine import DecodeError, decode
from gallery.exchange import ListError, by_capture, prepare
from gallery.formats import FORMATS, identify
from gallery.raster import browse_options
from gallery.storage import batch_plan, process_batch


PAIRS = (("png", "png", "apng"), ("webp", "webp", "webp-motion"), ("tif", "tiff", "tiff-pages"))


class VariantChoices(TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)

    def sample(self, suffix, multi):
        path = self.root/("source."+suffix)
        first = Image.new("RGB", (88, 72), (172, 76, 4))
        other = Image.new("RGB", (88, 72), (4, 82, 172))
        options = dict(save_all=True, append_images=[other], loop=1, duration=300) if multi else {}
        first.save(path, lossless=True, **options)
        return path

    def test_opposite_variant_does_not_return_a_frame_or_preloaded_pixels(self):
        for suffix, still, sequence in PAIRS:
            for multi in (True, False):
                with self.subTest(suffix=suffix, multi=multi):
                    path = self.sample(suffix, multi)
                    before = path.read_bytes()
                    current, sibling = (sequence, still) if multi else (still, sequence)
                    preload = []
                    with self.assertRaises(DecodeError) as refusal:
                        decode(path, kind=still, following=preload, **browse_options(still, {sibling}))
                    self.assertEqual(str(refusal.exception), "SG-DISABLED-"+current.upper())
                    self.assertEqual(preload, [])
                    result = decode(path, kind=still, **browse_options(still, {current}))
                    self.assertEqual(identify(path, result.info), FORMATS[current])
                    self.assertEqual(result.info["parts"], 2 if multi else 1)
                    self.assertEqual(result.pixel(3, 3), (172, 76, 4, 255))
                    self.assertEqual(path.read_bytes(), before)

    def test_batch_allows_the_chosen_variant_alone_and_blocks_its_disabled_sibling(self):
        for suffix, still, sequence in PAIRS:
            with self.subTest(suffix=suffix):
                path = self.sample(suffix, True)
                before = path.read_bytes()
                rows = batch_plan([path], self.root, "copy-"+suffix+"-", extension="png")
                blocked, = process_batch(rows, "export", allowed={still})
                self.assertEqual(blocked.status, "失败")
                self.assertFalse(rows[0].target.exists())
                exported, = process_batch(rows, "export", allowed={sequence})
                self.assertEqual(exported.status, "成功")
                with Image.open(rows[0].target) as output:
                    self.assertEqual(output.convert("RGBA").getpixel((2, 5)), (172, 76, 4, 255))
                self.assertEqual(path.read_bytes(), before)

    def test_avif_selection_is_distinct_and_not_a_bitmap_suffix_override(self):
        active = {"avif-motion", "jpeg", "png"}
        self.assertEqual(browse_options("avif", active), {"accepted": ("avif-motion",)})
        self.assertEqual(browse_options("jpeg", active), {"accepted": ("jpeg", "png")})
        self.assertEqual(identify("photo.avif", {"format": "AVIF", "parts": 3}).key, "avif-motion")

    def test_capture_order_only_reads_selected_multipage_variant(self):
        paths = []
        for name, date in (("early", "2026:03:14 10:30:01"), ("late", "2026:08:23 10:00:01")):
            tags = TiffImagePlugin.ImageFileDirectory_v2()
            tags[36867] = date
            path = self.root/(name+".tiff")
            first, second = (Image.new("RGB", (48, 32), color) for color in ("red", "blue"))
            first.save(path, save_all=True, append_images=[second], tiffinfo=tags)
            paths.append(path)
        original = prepare(paths)
        with self.assertRaises(ListError):
            by_capture(original, {"tiff"}, Event())
        sorted_items = by_capture(original, {"tiff-pages"}, Event())
        self.assertEqual((sorted_items.files, sorted_items.index, sorted_items.undated), (paths[::-1], 1, 0))
        self.assertEqual(original.files, paths)
