"""Tests for independently checking the real format runs. No camera files are distributed."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import fixture_matrix as generate
    import format_reference as ref
    import raw_samples
    import record_formats as audit


class Chart(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.row = json.loads(json.dumps(generate.create(self.folder, "PNG", "png", None)))
        with Image.open(self.folder/"valid.png") as picture:
            self.pixels = picture.convert("RGBA").tobytes()
        frame = dict(part=0, media="still", count=1, dimensions=[96, 64], orientation=1,
                     alpha=True, alpha_range=[0, 255], transparent=True, route="Pillow · PNG",
                     rgb=[41, 134, 211, 255], rgba_sha256=hashlib.sha256(self.pixels).hexdigest())
        self.data = dict(format="PNG", suffix="png", good=self.row["good"], bad=self.row["bad"],
                         valid=[frame], corrupt="SG-DECODE", recover=True, recovery_rgba=frame["rgb"])
        for name in ("0.rgba", "recovery.rgba"):
            generate.store_bytes(self.folder/name, self.pixels)

    def inspect(self, row, data):
        return audit.inspect("F1-02-1", "PNG", "png", row, data, {})

    def test_use_the_entire_output_including_the_transparent_corner(self):
        self.inspect(self.row, self.data)
        for pos in (0, 3, 1234, 24575):
            pixels = bytearray(self.pixels)
            pixels[pos] ^= 1
            data = deepcopy(self.data)
            data["valid"][0]["rgba_sha256"] = hashlib.sha256(pixels).hexdigest()
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                self.inspect(self.row, data)

    def test_colour_and_geometry_must_agree_with_the_chart_not_just_with_each_other(self):
        for field, value in (("dimensions", [32, 32]), ("tolerance", 10), ("colors", [[0, 0, 0]]),
                             ("corner_alpha", 255), ("alpha", False), ("rendered_alpha", False)):
            row, data = deepcopy((self.row, self.data))
            row[field] = value
            if field == "colors":
                data["valid"][0]["rgb"] = [0, 0, 0, 255]
            if field == "dimensions":
                data["valid"][0]["dimensions"] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.inspect(row, data)
        for field, value in (("route", "Pillow · JPEG"), ("count", True), ("part", False)):
            data = deepcopy(self.data)
            data["valid"][0][field] = value
            with self.assertRaises(ValueError):
                self.inspect(self.row, data)

    def test_each_input_frame_and_recovery_must_be_present_and_unchanged(self):
        frames = self.data["valid"]
        ref.capture(self.folder, self.row, frames)
        for name in ("valid.png", "damaged.png", "0.rgba", "recovery.rgba"):
            path = self.folder/name
            before = path.read_bytes()
            path.write_bytes(before[:-1])
            with self.subTest(name=name), self.assertRaises(ValueError):
                ref.capture(self.folder, self.row, frames)
            path.write_bytes(before)
        path = self.folder/"damaged.png"
        path.write_bytes(b"different damaged data")
        row = self.row | {"bad": generate.digest(path)}
        with self.assertRaises(ValueError):
            ref.capture(self.folder, row, frames)
        with self.assertRaises(FileExistsError):
            generate.store_bytes(path, b"dont replace")

    def test_ordered_animation_frames_cannot_be_repeated(self):
        row = json.loads(json.dumps(generate.create(self.folder, "GIF动画", "gif", None)))
        with Image.open(self.folder/"valid.gif") as picture:
            for i in range(3):
                picture.seek(i)
                pixels = picture.convert("RGBA").tobytes()
                frame = dict(rgb=list(pixels[:4]), rgba_sha256=hashlib.sha256(pixels).hexdigest())
                self.assertEqual(ref.chart(frame, row, i), pixels)
                with self.assertRaises(ValueError):
                    ref.chart(frame, row, (i+1) % 3)

    def test_matrix_keys_are_checked_before_they_can_be_used_as_paths(self):
        rows = {k: dict(name=n, suffix=e) for k, n, e in audit.variants()}
        path = self.folder/"manifest.json"
        path.write_text(json.dumps(rows))
        original = generate.digest(path)
        self.assertEqual(generate.checked_matrix(path, original), rows)
        path.write_text(json.dumps(rows, indent=2))
        with self.assertRaises(ValueError):
            generate.checked_matrix(path, original)
        for trial in (rows | {"../outside": self.row}, rows | {"F1-02-1": self.row | {"suffix": "../x"}}, {}):
            with self.assertRaises(ValueError):
                generate.complete_matrix(trial)


class Camera(unittest.TestCase):
    def test_all_known_models_require_the_approved_shot(self):
        self.assertEqual(ref.CAMERAS.keys(), raw_samples.ORIGINALS.keys())
        for ext, (identifier, digest) in raw_samples.ORIGINALS.items():
            url = f"https://raw.pixls.us/getfile.php/{identifier}/nice/camera.{ext}"
            self.assertTrue(raw_samples.matches_source(ext, url, digest))
            self.assertFalse(raw_samples.matches_source(ext, url, "0"*64))
            self.assertFalse(raw_samples.matches_source(ext, url.replace("/nice/", "/other/"), digest))
            self.assertFalse(raw_samples.matches_source(ext, url.replace(str(identifier), "0"), digest))
            with self.assertRaises(ValueError):
                ref.camera(None, ext, b"not this camera", {})

    def test_no_archive_or_existing_sample_is_replaced_on_failure(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)/"reference.cr2"
            with patch.object(raw_samples, "download", side_effect=lambda _, p: p.write_bytes(b"wrong")):
                with self.assertRaises(ValueError):
                    raw_samples.obtain(path, "unused", "0"*64)
                self.assertFalse(path.exists())
                path.write_bytes(b"original")
                with self.assertRaises(ValueError):
                    raw_samples.obtain(path, "unused", "0"*64)
                self.assertEqual(path.read_bytes(), b"original")

    def test_luma_thresholds_reject_flat_inverted_and_distorted_images(self):
        values = [0., .1, .9, 1.]*16
        self.assertEqual(ref.compare(values, values), [1., 0.])
        for wrong in ([.5]*64, values[::-1], [.3, .4, .6, .7]*16):
            with self.assertRaises(ValueError):
                ref.compare(values, wrong)
