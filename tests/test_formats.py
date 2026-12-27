from pathlib import Path
import tempfile
import unittest

from gallery.formats import FORMATS, Inventory, choices, extensions, identify, plan_modules, preset


class FormatSettings(unittest.TestCase):
    def test_levels_are_cumulative_and_independent(self):
        previous = set()
        for n in range(1, 6):
            selected = choices(n)
            self.assertGreater(selected, previous)
            self.assertEqual(preset(selected), n)
            previous = selected
        self.assertEqual(choices(5), set(FORMATS))
        self.assertNotIn("editor", plan_modules(choices(5))[0])
        self.assertEqual(preset(set()), 0)
        self.assertIsNone(preset(choices(5) - {"gif"}))

    def test_suffix_and_actual_animation_are_distinct(self):
        self.assertEqual(identify("test.PNG").key, "png")
        self.assertEqual(identify("test.PNG", {"parts": 3}).key, "apng")
        self.assertEqual(identify("test.tif", {"parts": 3}).key, "tiff-pages")
        self.assertTrue(FORMATS["jpeg"].matches(".JPG"))
        self.assertTrue(FORMATS["jxl"].matches("JPEG XL"))
        self.assertNotIn("mov", extensions(choices(5)))

    def test_raster_detection_is_local_to_browsing_bitmap_files(self):
        from gallery.raster import browse_options
        selected = {"jpeg", "png", "gif", "pdf", "zip", "svg"}
        self.assertEqual(browse_options("jpeg", selected), {"accepted": ("gif", "jpeg", "png")})
        for other in ("pdf", "zip", "svg", "cr2", "dng", "hdr", "mp4", ""):
            self.assertEqual(browse_options(other, selected), {})
        self.assertEqual(browse_options("png", None), {})
        image = {"format": "PNG", "parts": 1}
        self.assertEqual(identify("x.jpg", image).key, "png")
        self.assertEqual(identify("x.cbz", image).key, "cbz")
        self.assertEqual(identify("x.psd", image).key, "psd")
        self.assertEqual(identify("x.exr", image).key, "exr")
        self.assertEqual(identify("x.png", {"format": "TIFF", "parts": 2}).key, "tiff-pages")

    def test_numbered_archive_volumes_explain_why_they_cannot_be_opened(self):
        from gallery.modules import Registry
        with tempfile.TemporaryDirectory() as tmp:
            registry = Registry({}, Inventory(Path(tmp)))
            for name in ("照片.zip.001", "book.7Z.024", "Part.RAR.002", "book.z01", "scan.r00",
                         "book.cbz.001", "collection.cbr.012"):
                with self.subTest(name=name):
                    self.assertEqual(registry.gate(Path(name)), "SG-VOLUME")
            for name in ("image.001", "photo.jpg.001", "single.zip", "family.part1.rar", "photo.r1",
                         "a.zip.abc", "item.z01.jpg", "image.7z.001.png", "卷.zip.１２３"):
                with self.subTest(name=name):
                    self.assertEqual(registry.gate(Path(name)), "SG-MODULE")

    def test_shared_dependencies_and_disabled_sibling(self):
        modules, deps = plan_modules({"jpeg", "png", "heic"}, {"editor"})
        self.assertEqual(modules, ["editor", "modern", "raster"])
        self.assertEqual(deps.count("python-pillow"), 1)
        self.assertEqual(plan_modules({"jpeg"})[0], ["raster"])

    def test_external_changes_are_probed_from_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inv = Inventory(root)
            self.assertFalse(inv.available("raster"))
            path = root / "raster.json"
            path.write_text('{"abi":1,"version":"1.0","module":"raster"}')
            inv.probe()
            self.assertTrue(inv.available("raster"))
            path.write_text("bad")
            inv.probe()
            self.assertIn("raster", inv.broken)
            self.assertFalse(inv.available("raster"))
            path.unlink()
            inv.probe()
            self.assertNotIn("raster", inv.installed)
