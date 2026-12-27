"""The file manager's order must be visible before a viewer may sort anything."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import harbor_order as probe


CAPTURE = [14, 5, 18, 9, 13, 4, 17, 8, 12, 3, 16, 7, 20, 11, 2, 15, 6, 19, 10, 1]


class OrderProbe(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()/"照片 # 100%"
        self.paths, self.rows = probe.create(self.root)
        self.files = [p.as_uri().encode() for p in self.paths]

    def payload(self, order=CAPTURE):
        return b"\r\n".join(self.files[i-1] for i in order)+b"\r\n"

    def call(self, data, mime="text/uri-list"):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = probe.main(["check", str(self.root), "--mime", mime], BytesIO(data))
        self.assertNotIn(str(self.root), out.getvalue()+err.getvalue())
        self.assertNotIn("foreign", out.getvalue()+err.getvalue())
        return result, json.loads(out.getvalue()) if out.getvalue() else None

    def test_actual_original_dates_and_complete_order_are_required(self):
        self.assertEqual(len(self.files), 30)
        self.assertEqual(probe.expected(self.root), (self.rows, CAPTURE))
        data = self.payload()
        for raw, mime in ((b"# copied\r\n"+data, "text/uri-list"),
                          (b"copy\n"+data, "x-special/gnome-copied-files")):
            code, report = self.call(raw, mime)
            self.assertEqual(code, 0)
            self.assertEqual(report["order"], "capture-descending")
            self.assertEqual(report["received"], CAPTURE)
            self.assertEqual(report["expected"], CAPTURE)
            self.assertNotIn("approved", report)
        name = list(range(1, 21))
        modified = sorted(name, key=lambda n: self.paths[n-1].stat().st_mtime_ns, reverse=True)
        altered = CAPTURE[:-2]+CAPTURE[:-3:-1]
        for kind, ids in (("filename", name), ("modified-descending", modified), ("other", altered)):
            with self.subTest(kind=kind):
                code, report = self.call(self.payload(ids))
                self.assertEqual(code, 3)
                self.assertEqual(report["order"], kind)
                self.assertEqual(report["received"], ids)

    def test_invalid_inputs_do_not_leak_or_touch_another_path(self):
        data = self.payload()
        for bad in (b"", data[:-20], data+self.files[0], data.replace(self.files[0], self.files[1]),
                    data.replace(self.files[0], self.files[20]), data.replace(self.files[0], b"file:///foreign"),
                    data.replace(b"file:///", b"file://foreign/"), data.replace(b"%23", b"#"),
                    data.replace(b"%23", b"%00"), data.replace(b"%23", b"%2F"),
                    data.replace(b"file:///", b"file:///../"), data.replace(b"%25", b"%ZZ"),
                    b"x"*(probe.LIMIT+1)):
            with self.subTest(size=len(bad)):
                self.assertEqual(self.call(bad)[0], 2)
        self.assertEqual(self.call(b"cut\n"+data, "x-special/gnome-copied-files")[0], 2)
        self.assertEqual(self.call(data, "x-special/gnome-copied-files")[0], 2)

    def test_the_eighth_photo_alone_cannot_distinguish_the_two_orders(self):
        names = list(range(1, 21))
        code, imported = self.call(self.payload(names))
        self.assertEqual(code, 3)
        self.assertEqual(imported["matching_positions"], [8])
        self.assertNotIn("round_trip", imported)  # A pasted list records no key presses.
        self.assertEqual(self.call(self.payload())[1]["matching_positions"], names)

    def test_the_anchor_comes_from_the_confirmed_picture_after_the_follow_sequence(self):
        screenshot = self.root/"04-final.png"
        image = Image.new("RGB", (1920, 1080))
        image.putpixel((1440, 270), tuple(self.rows[6]["rgb"]))
        image.save(screenshot)
        pin = sha256(screenshot.read_bytes()).hexdigest()
        self.assertEqual(probe.final_pixel(self.root, pin), self.rows[6]["rgb"])
        image.putpixel((1440, 270), tuple(self.rows[16]["rgb"]))
        image.save(screenshot)
        with self.assertRaises(ValueError):
            probe.final_pixel(self.root, pin)

    def test_round_trip_uses_the_displayed_anchor_next_picture_and_return(self):
        names = list(range(1, 21))
        for order in (names, CAPTURE):
            anchor = self.rows[order[6]-1]["rgb"]
            forward = dict(key="Right", start=3, end=4, index=7, pixel=self.rows[7]["rgb"])
            back = dict(key="Left", start=5, end=6, index=6, pixel=anchor)
            turns = [dict(forward, start=0, end=1), forward, back, dict(back, start=8, end=9)]
            with self.subTest(order=order):
                self.assertEqual(probe.round_trip(self.rows, order, anchor, turns, 2, 7),
                                 [order[6], 8, order[6]])
            other = self.rows[16 if order == names else 6]["rgb"]
            for initial, changes in ((other, [forward, back]), (anchor, [forward]),
                                     (anchor, [forward, dict(back, pixel=other)]),
                                     (anchor, [forward, dict(back, key="Right")]),
                                     (anchor, [dict(forward, index=6), back]),
                                     (anchor, [forward, dict(back, start=4)]),
                                     (anchor, [forward, back, back])):
                with self.subTest(initial=initial, changes=changes), self.assertRaises(ValueError):
                    probe.round_trip(self.rows, order, initial, changes, 2, 7)

    def test_prepare_is_exclusive_and_check_reopens_every_input(self):
        before = self.paths[0].read_bytes()
        with self.assertRaises(FileExistsError):
            probe.create(self.root)
        self.assertEqual(self.paths[0].read_bytes(), before)
        self.paths[-1].write_bytes(before)
        self.assertEqual(self.call(self.payload())[0], 2)

    def test_extra_input_or_indirect_photo_cannot_satisfy_the_fixed_set(self):
        extra = self.paths[0].with_name("extra.jpg")
        extra.write_bytes(self.paths[0].read_bytes())
        self.assertEqual(self.call(self.payload())[0], 2)
        moved = self.root/"moved"
        extra.rename(moved)
        self.paths[0].unlink()
        self.paths[0].symlink_to(moved)
        self.assertEqual(self.call(self.payload())[0], 2)

    def test_infer_screen_order_from_pixels_and_positions_not_recorded_photo_ids(self):
        turns = [dict(index=i, pixel=self.rows[n-1]["rgb"], original=19-i, start=i+1, end=i+2)
                 for i, n in enumerate(CAPTURE)]
        self.assertEqual(probe.screen_order(self.rows, turns, 0, 25), CAPTURE)
        for changed in (turns[:19], turns+[{**turns[0], "index": 1}], turns[:19]+[turns[0]],
                        turns[:19]+[{**turns[-1], "pixel": self.rows[21]["rgb"]}],
                        turns[:19]+[{**turns[-1], "pixel": self.rows[CAPTURE[1]-1]["rgb"]}]):
            with self.assertRaises(ValueError):
                probe.screen_order(self.rows, changed, 0, 25)
