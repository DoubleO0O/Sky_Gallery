"""The desktop ledger needs a consistent input, load and visible picture for each turn."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import peer_replay as audit


def rendered(number, index, ns):
    return [
        dict(event="request", index=index, count=20, number=number, ns=ns),
        dict(event="loaded", number=number, valid=True, hit=False, ns=ns+1),
        dict(event="paint", number=number, index=index, count=20, ns=ns+2, hit=False,
             preview=False, edited=False, part=0, width=720, height=480),
    ]


class Viewer(unittest.TestCase):
    def test_cancelled_intermediate_is_allowed_only_during_the_burst(self):
        first, last = rendered(3, 1, 100), rendered(4, 2, 120)
        for count in (1, 2):
            trace = first[:count]+last
            self.assertEqual(audit.paints(trace, [1, 2], fast=True)[0]["number"], 4)
            with self.assertRaises(ValueError):
                audit.paints(trace, [1, 2])
            with self.assertRaises(ValueError):
                audit.paints(first+last[:count], [1, 2], fast=True)

    def test_stale_invalid_or_repeated_frames_cannot_satisfy_the_last_input(self):
        first, last = rendered(3, 1, 100), rendered(4, 2, 120)
        for wrong in (dict(number=3), dict(index=1), dict(hit=True), dict(count=19), dict(preview=True),
                      dict(edited=True), dict(part=1), dict(width=600), dict(ns=121)):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                audit.paints(first+last[:2]+[last[-1] | wrong], [1, 2], fast=True)
        for bad in ([first[-1] | dict(ns=123)], [last[-1] | dict(ns=124)], [last[1] | dict(ns=125)]):
            with self.assertRaises(ValueError):
                audit.paints(first+last+bad, [1, 2], fast=True)
        for wrong in (dict(valid=False), dict(number=3)):
            with self.assertRaises(ValueError):
                audit.paints(first+[last[0], last[1] | wrong, last[2]], [1, 2], fast=True)

    def test_directory_scan_may_complete_on_either_side_of_first_paint(self):
        single = rendered(1, 0, 100)
        single[0].update(count=1)
        single[1].update(ns=110)
        single[2].update(ns=115, count=1)
        begin = dict(event="scan_begin", ns=101, number=1)
        done = dict(event="scan_end", ns=118, count=15, index=3)
        second = rendered(2, 6, 130)
        select = dict(event="selection", ns=131, count=20, index=6)
        for early in (False, True):
            trace = deepcopy(single+[begin, done]+second)
            if early:
                trace[2].update(index=3, count=15)
                trace[4].update(ns=104)
            trace.sort(key=lambda r: r["ns"])
            self.assertEqual(audit.check_anchor(trace, select), (115, 130))
            for skip in range(len(trace)):
                with self.assertRaises(ValueError):
                    audit.check_anchor(trace[:skip]+trace[skip+1:], select)
            with self.assertRaises(ValueError):
                audit.check_anchor(trace, select | dict(ns=140))


class DesktopInput(unittest.TestCase):
    def setUp(self):
        self.receipts, self.peers, self.focus = [], [], []
        for i, target in enumerate([*range(1, 19), *range(17, 5, -1)]):
            start = 100+100*i
            self.receipts.append([i, target, start, i+1, start+5])
            self.peers.append(dict(serial=i+1, index=target, ns=start+5))
            self.focus.append(dict(start=start, key="Down" if i < 18 else "Up",
                                   selected=target, observed=start+10))

    def test_thirty_focused_rows_and_thirty_unique_receipts(self):
        audit.validate_focus(self.receipts, self.peers, 1, 3200, self.focus)
        for which, change in (
            ("focus", dict(key="Up")), ("focus", dict(observed=205)), ("focus", dict(selected=True)),
            ("peers", dict(serial=True)), ("peers", dict(index=2)), ("peers", dict(ns=205)),
        ):
            rows = dict(focus=deepcopy(self.focus), peers=deepcopy(self.peers))
            rows[which][0].update(change)
            with self.subTest(which=which, change=change), self.assertRaises(ValueError):
                audit.validate_focus(self.receipts, begin=1, end=3200, **rows)
        for trial in (self.peers[:-1], self.peers+self.peers[-1:], [self.peers[1]]+self.peers[1:]):
            with self.assertRaises(ValueError):
                audit.validate_focus(self.receipts, trial, 1, 3200)

    def test_both_boundaries_are_held_and_no_request_can_precede_its_key(self):
        rows = [dict(rgb=[i*10, 45, 36]) for i in range(20)]
        order = list(reversed(range(20)))
        turns, frames = [], []
        steps = [*range(5, -1, -1), None, *range(1, 20), None, *range(18, 5, -1)]
        for i, step in enumerate(steps):
            at = (i+1)*300_000_000
            left = i <= 6 or i >= 27
            target = (0 if left else 19) if step is None else step
            number = None if step is None else i+1
            turns.append(dict(start=at, end=at+250_000_000, number=number,
                              index=target, key="Left" if left else "Right", original=order[target],
                              pixel=rows[order[target]]["rgb"]))
            if number is not None:
                frames.append(dict(number=number, ns=at+2, requested=at+1, index=target))

        def check(trial, shown):
            audit.check_turns(trial, 6, order, shown, rows, 1, turns[-1]["end"]+1)

        check(turns, frames)
        for n, change in ((0, dict(pixel=rows[0]["rgb"])), (6, dict(index=1)), (26, dict(number=99)),
                          (26, dict(end=turns[26]["start"]+1)), (5, dict(original=0))):
            trial = deepcopy(turns)
            trial[n].update(change)
            with self.subTest(n=n), self.assertRaises(ValueError):
                check(trial, frames)
        with self.assertRaises(ValueError):
            check(turns[:6]+turns[7:], frames)
        with self.assertRaises(ValueError):
            check(turns, [frames[0] | dict(requested=5)]+frames[1:])

    def test_current_navigation_cannot_fall_back_to_the_legacy_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                audit.read_navigation(folder)
            for data in ({}, dict(turns=[], focus=None, opened={}), dict(turns=[], focus=[])):
                (folder/"navigation.json").write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    audit.read_navigation(folder)


class OriginalPhotos(unittest.TestCase):
    def test_require_all_thirty_originals_and_independently_check_capture_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            rows = []
            for i in range(30):
                name = ("picked" if i < 20 else "unused")+f"-{i+1:02}#.jpg"
                path = folder/"inputs"/("东 堤" if i % 2 else "西 院")/name
                path.parent.mkdir(parents=True, exist_ok=True)
                color = (35+i*53 % 185, 30+i*107 % 200, 40+i*71 % 179)
                stamp = f"2026:01:{1+i*7%31:02} 00:00:00"
                exif = Image.Exif()
                exif[34665] = {36867: stamp}
                image = Image.new("RGB", (720, 480), color)
                image.save(path, quality=97, exif=exif)
                with Image.open(path) as saved:
                    rows.append(dict(index=i, date=stamp, directory=i % 2, rgb=list(saved.getpixel((360, 240))),
                                     sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            expected = [13, 4, 17, 8, 12, 3, 16, 7, 11, 2, 15, 6, 19, 10, 1, 14, 5, 18, 9, 0]
            self.assertEqual(audit.photos(folder, rows, True), expected)
            image.save(path, quality=97)
            rows[-1]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                audit.photos(folder, rows, True)
            path.unlink()
            self.assertEqual(audit.photos(folder, rows, False), expected)
            with self.assertRaises(ValueError):
                audit.photos(folder, rows, True)
