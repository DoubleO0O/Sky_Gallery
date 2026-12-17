from pathlib import Path
import tempfile
import unittest

from tools.samples import generate
from gallery.model import View
from gallery.engine import decode, DecodeError


class OpenTest(unittest.TestCase):
    def test_open_two_chinese_files_and_recover_from_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "测试 图片 #百分号% [1]"
            refs = generate(root)
            images = [root / r["name"] for r in refs]
            view = View(images + [root / "03 损坏.png"])
            for ref in refs:
                frame = decode(view.current)
                self.assertEqual((frame.width, frame.height), (960, 640))
                self.assertEqual(list(frame.pixel(480, 320)), ref["rgba"])
                self.assertTrue(view.step(1))
            with self.assertRaises(DecodeError):
                decode(view.current)
            self.assertFalse(view.step(1))
            self.assertTrue(view.step(-1))
            self.assertEqual(list(decode(view.current).pixel(480, 320)), refs[1]["rgba"])

    def test_separator_does_not_become_a_fourth_file_before_a_dash_name(self):
        from launcher import desktop_arguments
        names = ["-星空 #17% '月' \"光\".png", "蓝色.png", "黄昏 海面.png"]
        args = ["sky-gallery", "--", *names]
        self.assertEqual(desktop_arguments(args), ["sky-gallery", "./"+names[0], *names[1:]])
        self.assertEqual(args, ["sky-gallery", "--", *names])
        self.assertEqual(desktop_arguments(["app", "--"]), ["app"])
        self.assertEqual(desktop_arguments(["app", "--", "--", "--worker", "-"]),
                         ["app", "./--", "./--worker", "./-"])
        self.assertEqual(desktop_arguments(["app", "--", "file:///image.png", "-1.png"]),
                         ["app", "file:///image.png", "./-1.png"])
        self.assertEqual(desktop_arguments(["app", "--help"]), ["app", "--help"])

    def test_harbor_order_and_boundaries(self):
        paths = [Path(f"/{i % 2}/image-{i}.jpg") for i in reversed(range(20))]
        view = View(paths, index=6)
        self.assertEqual(view.current, paths[6])
        view.step(1)
        self.assertEqual(view.current, paths[7])
        view.step(-1)
        self.assertEqual(view.current, paths[6])
        for _ in range(30):
            view.step(-1)
        self.assertFalse(view.step(-1))
        for path in paths:
            self.assertEqual(view.current, path)
            view.step(1)
        self.assertFalse(view.step(1))
