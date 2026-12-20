"""Check the independent reader against wrong files, stale pixels and cross-login aliasing."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_filenames import COLORS, LABELS, MOVES, NAMES, screen, samples
    from record_peers import byte_handoff


def picture(color):
    result = Image.new("RGB", (800, 520), color)
    result.paste((25, 35, 48), (20, 20, 104, 60))
    return result


def captured(image):
    frame = Image.new("RGB", (1440, 900))
    frame.paste(image, (320, 190))
    for i in range(64):
        frame.putpixel((i, 0), (i, i, i))
    body = BytesIO()
    frame.save(body, format="PNG")
    return body.getvalue()


class NameEvidence(unittest.TestCase):
    def test_inputs_and_rotation_are_checked_even_if_the_report_could_be_rehashed(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root).resolve()
            for n, c in enumerate(COLORS):
                picture(c).save(folder/f"sample-{n}.png")
            source = picture(COLORS[2])
            target = folder/"sample-6.png"
            source.transpose(Image.Transpose.ROTATE_270).save(target)
            hashes, pixels = samples(folder)
            self.assertEqual(len(set(hashes)), 7)
            self.assertEqual(pixels[2], sha256(source.convert("RGBA").tobytes()).hexdigest())
            for wrong in (source, source.transpose(Image.Transpose.ROTATE_90),
                          picture(COLORS[1]).transpose(Image.Transpose.ROTATE_270)):
                wrong.save(target)
                with self.assertRaises(ValueError):
                    samples(folder)

    def test_both_directions_check_the_entire_frame(self):
        self.assertEqual(len(set(NAMES)), len(set(LABELS)))
        self.assertNotEqual(LABELS[1], LABELS[2])
        correct = picture(COLORS[2])
        wrong = correct.copy()
        wrong.putpixel((21, 21), COLORS[2])
        for n in (2, 8, 12):
            self.assertEqual(MOVES[n], 2)
            name = f"move-{n:02}"
            screen(captured(correct), name, (1440, 900))
            for bad in (wrong, picture(COLORS[MOVES[n-1]])):
                with self.subTest(move=n), self.assertRaises(ValueError):
                    screen(captured(bad), name, (1440, 900))

    def test_dialog_must_include_the_correct_photo_and_panels_all_thumbnails(self):
        for label, i in (("marked", 1), ("consent", 3), ("trash", 0), ("export", 4),
                         ("panels", 2), ("reopened", 5)):
            with self.subTest(label=label), self.assertRaises(ValueError):
                screen(captured(picture(COLORS[i])), label, (1440, 900))

    def test_authorized_handoff_order_and_foreign_rejection_are_both_required(self):
        rows = [{"sha256": sha256(bytes([i])).hexdigest()} for i in range(6)]
        trace = [dict(event=event, number=i+4, index=i, count=2, ns=30+20*i+offset)
                 for i in (0, 1) for event, offset in (("request", 0), ("paint", 5))]
        ui = {"foreign-direct": dict(byte_rejected=True), "local-reveal": dict(ns=20),
              "05-byte": dict(ns=40), "06-literal": dict(ns=60),
              "byte-open": dict(reused=True, hashes=[rows[i]["sha256"] for i in (2, 5)],
                                names=["30322dff2e6a7067", "30322d5c7866662e6a7067"], ns=70)}
        byte_handoff(ui, trace, rows)
        for name, action in (("foreign-direct", dict(byte_rejected=False)), ("05-byte", dict(ns=51)),
                             ("byte-open", dict(reused=1)), ("byte-open", dict(hashes=[rows[2]["sha256"]]*2)),
                             ("byte-open", dict(names=ui["byte-open"]["names"][::-1]))):
            invalid = deepcopy(ui)
            invalid[name].update(action)
            with self.subTest(name=name), self.assertRaises(ValueError):
                byte_handoff(invalid, trace, rows)
        for bad in (trace[:1], trace[::-1], trace+[trace[-2]], trace[::2], trace[:-1]):
            with self.assertRaises(ValueError):
                byte_handoff(ui, bad, rows)
        for pos, changes in ((0, dict(index=False)), (1, dict(number=5)), (2, dict(number=4)),
                             (2, dict(count=3)), (3, dict(index=0)), (3, dict(ns=61))):
            bad = deepcopy(trace)
            bad[pos].update(changes)
            with self.subTest(pos=pos, changes=changes), self.assertRaises(ValueError):
                byte_handoff(ui, bad, rows)
