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
