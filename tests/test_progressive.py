import json
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from PIL import Image

from gallery.engine import decode
from gallery.edits import apply_edits, Edit
from gallery.storage import export, SaveError
from gallery import metrics


class Telemetry(unittest.TestCase):
    def test_pipe_contains_only_counters(self):
        rx, tx = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            with patch.dict(os.environ, {"SKY_GALLERY_COUNTER_FD": str(tx)}):
                self.assertEqual(metrics._pipe(), tx)
                self.assertNotIn("SKY_GALLERY_COUNTER_FD", os.environ)
            with patch.object(metrics, "FD", tx):
                metrics.emit("paint", number=3, name="private", coords=[1, 2], cached=True)
                data = json.loads(os.read(rx, 1024))
                self.assertEqual(set(data), {"ns", "event", "number", "cached"})
                os.close(rx)
                rx = None
                metrics.emit("sample", count=1)
                self.assertIsNone(metrics.FD)
        finally:
            if rx is not None:
                os.close(rx)
            os.close(tx)

    def test_cannot_write_files_or_block_on_request(self):
        with tempfile.TemporaryFile() as f:
            with patch.dict(os.environ, {"SKY_GALLERY_COUNTER_FD": str(f.fileno())}):
                self.assertIsNone(metrics._pipe())
        rx, tx = os.pipe()
        try:
            with patch.dict(os.environ, {"SKY_GALLERY_COUNTER_FD": str(tx)}):
                self.assertIsNone(metrics._pipe())
        finally:
            os.close(rx)
            os.close(tx)


class Progressive(unittest.TestCase):
    def test_preview_origin_and_protected_output(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/"orientation.jpg"
            exif = Image.Exif()
            exif[274] = 6
            sample = Image.new("RGB", (3000, 2000), (112, 84, 65))
            sample.save(source, exif=exif)
            frame = decode(source, kind="jpeg", quick=True)
            self.assertTrue(frame.info.get("preview"))
            self.assertEqual(frame.info["display_size"], [2000,3000])
            self.assertLess(frame.width*frame.height, 3000000)
            self.assertEqual(frame.identity[2], source.stat().st_size)
            with self.assertRaises(SaveError):
                export(source, source.with_suffix(".png"), frame)
            with self.assertRaises(ValueError):
                apply_edits(frame, [Edit("rotate", (90,))])
            full = decode(source, kind="jpeg")
            self.assertEqual((full.width, full.height), (2000, 3000))
            self.assertEqual(full.pixel(1000, 1500), frame.pixel(frame.width//2, frame.height//2))
            self.assertEqual(full.identity, frame.identity)

    def test_small_images_are_not_decoded_twice(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/"small.jpg"
            Image.new("RGB", (160, 90)).save(source)
            frame = decode(source, kind="jpeg", quick=True)
            self.assertFalse(frame.info.get("preview"))
            self.assertEqual((frame.width, frame.height), (160, 90))
