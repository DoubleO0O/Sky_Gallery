from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest

from PIL import Image, ImageOps

from gallery.engine import decode
from gallery.regions import raw_box, validate_region, visible_region


class Viewport(unittest.TestCase):
    @unittest.skipUnless(find_spec("pyvips"), "Arch large-raster backend required")
    def test_real_readers_match_oriented_pixels(self):
        sample = Image.new("RGB", (201, 103), (245, 23, 18))
        sample.paste((42, 230, 10), (50, 20, 145, 80))
        sample.paste((60, 81, 220), (155, 61, 192, 95))
        with tempfile.TemporaryDirectory() as directory:
            for kind in ("tiff", "jpeg", "png"):
                path = Path(directory)/("input." + kind)
                for orientation in range(1, 9):
                    with self.subTest(kind=kind, orientation=orientation):
                        tag = Image.Exif()
                        tag[274] = orientation
                        sample.save(path, exif=tag)
                        with Image.open(path) as picture:
                            ref = ImageOps.exif_transpose(picture).convert("RGBA")
                        actual = decode(path, kind=kind, region=(5, 9, 53, 83, 1))
                        self.assertEqual(tuple(actual.info["source"]), sample.size)
                        self.assertEqual(tuple(actual.info["display_size"]), ref.size)
                        self.assertEqual(actual.rgba, ref.crop((5, 9, 58, 92)).tobytes())

    def test_all_exif_transforms_match_full_image(self):
        original = Image.new("L", (11, 9))
        for y in range(9):
            for x in range(11):
                original.putpixel((x, y), 11*y+x)
        tr = Image.Transpose
        modes = [None, tr.FLIP_LEFT_RIGHT, tr.ROTATE_180, tr.FLIP_TOP_BOTTOM,
                 tr.TRANSPOSE, tr.ROTATE_270, tr.TRANSVERSE, tr.ROTATE_90]
        for orientation, method in enumerate(modes, 1):
            def oriented(im):
                return im if method is None else im.transpose(method)
            reference = oriented(original)
            for rect in ((0, 0, 5, 3), (2, 4, 7, 5),
                         (reference.width-3, reference.height-6, 3, 6)):
                with self.subTest(orientation=orientation, region=rect):
                    x, y, width, height = rect
                    left, top, w, h = raw_box(original.size, orientation, rect)
                    actual = oriented(original.crop((left, top, left+w, top+h)))
                    expected = reference.crop((x, y, x+width, y+height))
                    self.assertEqual(actual.size, expected.size)
                    self.assertEqual(actual.tobytes(), expected.tobytes())

    def test_budget_and_bounds(self):
        display = (12000, 8000)
        for rect in ((-1, 0, 1, 1, 1), (5000, 0, 8000, 1, 1), (0, 0, 4, 4, 3),
                     (0, 0, 1, 1, 0), (0, 0, 1, False, 1), (0, 0, 12000, 8000, 1),
                     (1, 2, 3, 4), (1.0, 2, 3, 4, 1)):
            with self.subTest(rect=rect), self.assertRaises(ValueError):
                validate_region(display, rect)
        self.assertEqual(validate_region(display, (3, 5, 513, 514, 2)), (257, 257))

    def test_visible_crop_never_exceeds_display_or_budget(self):
        view = (1920, 1080)
        source = (12000, 8000)
        overview = (2048, 1365)
        self.assertIsNone(visible_region(source, overview, view, (0, 0, .12)))
        self.assertIsNone(visible_region(source, overview, view, (2000, 0, 1)))
        for scale in (.3, .5, 1., 10., 64.):
            for x, y in ((0, 0), (800, 200), (-401, -711), (-4001, -3800)):
                region = visible_region(source, overview, view, (x, y, scale))
                if region is not None:
                    width, height = validate_region(source, region)
                    self.assertLessEqual(width*height, 12_000_000)
                    if scale >= 1:
                        self.assertEqual(region[-1], 1)
                    self.assertLessEqual(region[0], max(0, -x/scale))
                    self.assertLessEqual(region[1], max(0, -y/scale))
                    self.assertGreaterEqual(region[0]+region[2], min(source[0], (view[0]-x)/scale))
                    self.assertGreaterEqual(region[1]+region[3], min(source[1], (view[1]-y)/scale))
