import unittest
from collections import Counter
from pathlib import Path
import tempfile

from PIL import Image

from gallery.engine import decode
from gallery.inspection import field_groups, histogram, location, safe_text


class DetailsTest(unittest.TestCase):
    def test_west_and_south_are_not_shown_as_positive(self):
        fields = {"GPSLatitude": "12.125", "GPSLongitude": "34.375",
                  "Composite:GPSLatitude": "-12.125", "Composite:GPSLongitude": "-34.375"}
        self.assertEqual(location(fields), (("纬度", "-12.125"), ("经度", "-34.375")))
        self.assertEqual(location(dict(GPSLatitude="12", GPSLatitudeRef="S")), (("纬度", "-12"),))
        self.assertEqual(location(dict(GPSLatitude="123", GPSLatitudeRef="N")), ())
        self.assertEqual(location({"GPSLongitude": "10"}), ())
        self.assertEqual(location({"Composite:GPSLatitude": "nan"}), ())
        self.assertEqual(location({"Composite:GPSLatitude": "0"}), (("纬度", "0"),))

    def test_histogram_is_exact_per_channel_and_ignores_alpha(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)/"alpha.png"
            sample = Image.new("RGBA", (7, 5))
            pixels = [(i*3, 34, i % 4, i * 6) for i in range(35)]
            sample.putdata(pixels)
            sample.save(target)
            frame = decode(target, kind="png")
            values = histogram(frame)
            self.assertEqual(len(values), 768)
            for channel in range(3):
                reference = Counter(p[channel] for p in pixels)
                self.assertEqual(values[channel*256:(channel+1)*256], [reference[i] for i in range(256)])

    def test_absent_camera_fields_and_orientation_are_not_invented(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)/"plain.jpg"
            Image.new("RGB", (10, 30)).save(target)
            frame = decode(target, kind="jpeg")
            data = dict(field_groups(frame))
            self.assertNotIn("EXIF", data)
            self.assertNotIn("GPS", data)
            self.assertNotIn("方向", dict(data["图像"]))
            self.assertEqual(dict(data["图像"])["文件大小"], f"{target.stat().st_size:,} 字节")
            exif = Image.Exif()
            exif[274] = 6
            exif[272] = "Gallery test"
            Image.new("RGB", (10, 30)).save(target, exif=exif)
            frame = decode(target, kind="jpeg")
            data = dict(field_groups(frame))
            self.assertEqual(dict(data["EXIF"])["相机型号"], "Gallery test")
            self.assertIn("90°", dict(data["图像"])["方向"])
            self.assertEqual(dict(data["图像"])["显示尺寸"], "30 × 10")

    def test_swapped_raster_suffixes_use_the_actual_enabled_format(self):
        from gallery.engine import DecodeError
        from gallery.formats import identify
        from gallery.storage import export, SaveError

        with tempfile.TemporaryDirectory() as tmp:
            for actual, claimed, suffix in (("png", "jpeg", ".jpg"), ("jpeg", "png", ".png"),
                                            ("gif", "bmp", ".bmp"), ("bmp", "gif", ".gif"),
                                            ("tiff", "webp", ".webp"), ("webp", "tiff", ".tiff")):
                with self.subTest(actual=actual):
                    path = Path(tmp)/("alias"+suffix)
                    Image.new("RGB", (90, 60), (41, 134, 211)).save(path, format=actual.upper())
                    before = path.read_bytes()
                    frame = decode(path, kind=claimed, accepted=(claimed, actual))
                    self.assertEqual(identify(path, frame.info).key, actual)
                    self.assertEqual(frame.info["format"], actual.upper())
                    self.assertEqual(dict(dict(field_groups(frame))["图像"])["文件大小"], f"{len(before):,} 字节")
                    self.assertLessEqual(max(abs(a-b) for a, b in zip(frame.pixel(1, 2), (41, 134, 211))), 3)
                    with self.assertRaises(DecodeError):
                        decode(path, kind=claimed)
                    with self.assertRaisesRegex(DecodeError, "SG-MISMATCH"):
                        decode(path, kind=claimed, accepted=(claimed,))
                    with self.assertRaises(SaveError):
                        export(path, path, frame, replace_source=True)
                    self.assertEqual(path.read_bytes(), before)

    def test_disguised_animation_does_not_use_a_static_permission(self):
        from gallery.engine import DecodeError
        from gallery.formats import identify
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"still.jpg"
            images = [Image.new("RGB", (24, 14), color) for color in ("red", "blue")]
            images[0].save(path, format="PNG", save_all=True, append_images=images[1:], duration=100, loop=0)
            with self.assertRaisesRegex(DecodeError, "SG-MISMATCH"):
                decode(path, kind="jpeg", accepted=("jpeg", "png"))
            frame = decode(path, kind="jpeg", accepted=("jpeg", "apng"), part=1)
            self.assertEqual(identify(path, frame.info).key, "apng")
            self.assertEqual(frame.pixel(5, 5), (0, 0, 255, 255))

    def test_control_characters_do_not_clobber_property_rows(self):
        self.assertEqual(safe_text("hello\u202e\x00\nworld"), "hello world")
        self.assertLessEqual(len(safe_text("a"*10000)), 320)
