"""Negative checks for mixed-selection evidence, independent of GTK or an active desktop."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from probes import video
    from record_selection import (AFTER, BEFORE, ORDER, check_clip, check_counters, check_log,
                                  event_rows, reference, samples, screen)


def png(image):
    out = BytesIO()
    image.save(out, format="PNG", compress_level=1)
    return out.getvalue()


def lines(rows):
    return b"".join(json.dumps(r).encode()+b"\n" for r in rows)


def trace():
    rows = [dict(event="startup"), dict(event="widgets")]
    for number, index in enumerate([0, 1, 0, 0, 0, 1, 0, 0], 1):
        state = dict(number=number, index=index, count=2 if number < 8 else 1)
        rows.extend((dict(event="request", **state), dict(event="loaded", number=number, hit=False, valid=True),
                     dict(event="paint", **state, part=0, cache=0, hit=False, preview=False,
                          width=800, height=520, edited=False)))
    return [dict(row, ns=n) for n, row in enumerate(rows, 1)]


class SelectionReceipts(unittest.TestCase):
    def test_no_directory_scan_or_stale_paint_even_if_the_final_selection_matches(self):
        good = trace()
        check_counters(lines(good))
        for i, change in ((-1, dict(index=True)), (-1, dict(edited=True)), (-1, dict(number=7)),
                          (-1, dict(count=2)), (-2, dict(valid=False)), (-2, dict(hit=True)),
                          (-3, dict(count=True)), (4, dict(preview=True)), (8, dict(ns=1))):
            bad = deepcopy(good)
            bad[i].update(change)
            with self.subTest(i=i, change=change), self.assertRaises(ValueError):
                check_counters(lines(bad))
        swapped = deepcopy(good)
        swapped[3]["event"], swapped[4]["event"] = "paint", "loaded"
        for bad in (swapped, good[:-1], good+[dict(event="scan_begin", number=8, ns=300)],
                    good+[dict(event="sample", ns=300, path="photo.png")],
                    good+[dict(event="scan_end", count=3, index=0, ns=300)]):
            with self.assertRaises(ValueError):
                check_counters(lines(bad))
        for index, key in ((0, "ns"), (1, "event"), (3, "hit"), (4, "cache")):
            bad = deepcopy(good)
            del bad[index][key]
            with self.subTest(index=index, key=key), self.assertRaises(ValueError):
                check_counters(lines(bad))

    def test_incomplete_or_reordered_evidence_is_rejected_before_opening_samples(self):
        events = [dict(event=name) for name in ORDER]
        events[0]["before"] = []
        events[-2]["after"] = []
        self.assertEqual(tuple(event_rows(events)), ORDER)
        for first, second in (("preview", "confirmation"), ("plan", "consent"), ("results", "intact")):
            bad = events.copy()
            i, j = ORDER.index(first), ORDER.index(second)
            bad[i], bad[j] = bad[j], bad[i]
            with self.subTest(first=first, second=second), self.assertRaises(ValueError):
                event_rows(bad)
        for bad in (None, [], events[1:], events+[events[-1]], [None]+events[1:],
                    [{"event": "setup"}]+events[1:], events[:-2]+[{"event": "intact"}, events[-1]]):
            with self.assertRaises(ValueError):
                event_rows(bad)

    def test_transcript_must_match_observations_with_no_duplicate_keys(self):
        events = [dict(event="consent", button="确认重命名"), dict(event="finished", status=0)]
        log = lines(events)
        check_log(b"libEGL warning: software rendering\n"+log, events)
        for bad in (lines(events[::-1]), lines(events[1:]), log+lines(events[-1:]),
                    log+b"Traceback (most recent call last):\n", log.replace(b'0}', b'false}'),
                    log.replace(b'"status": 0', b'"status": 1, "status": 0')):
            with self.assertRaises(ValueError):
                check_log(bad, events)

    def test_screenshot_checks_both_marks_and_the_whole_field(self):
        def capture(photo):
            desktop = Image.new("RGB", (840, 580), "black")
            for i in range(40):
                desktop.putpixel((i, 1), (i, 2, 3))
            desktop.paste(photo, (20, 40))
            return png(desktop)

        image = reference(0)
        good = capture(image)
        screen(good, "first", (840, 580))
        for p in ((30, 17), (769, 491), (377, 278)):
            altered = image.copy()
            altered.putpixel(p, (0, 0, 0))
            with self.subTest(pixel=p), self.assertRaises(ValueError):
                screen(capture(altered), "first", (840, 580))
        for name in ("next", "return", "one"):
            with self.subTest(target=name), self.assertRaises(ValueError):
                screen(good, name, (840, 580))
        with self.assertRaises(ValueError):
            screen(capture(reference(1)), "confirmation", (840, 580))

    def test_unselected_inputs_are_not_renamed_replaced_or_edited(self):
        with tempfile.TemporaryDirectory() as private:
            root = Path(private).resolve()
            for stage in ("before", "after"):
                (root/stage).mkdir()
            data = [*(png(reference(i)) for i in range(3)), video(),
                    "这份文档没有参与图片重命名。\n".encode()]
            snapshots = []
            for stage, names in (("before", BEFORE), ("after", AFTER)):
                rows = []
                for n, (name, body) in enumerate(zip(names, data, strict=True)):
                    (root/stage/name).write_bytes(body)
                    rows.append(dict(name=name, stamp=[1, 10+n, len(body), 22, 23+int(stage == "after" and n < 2)],
                                     sha256=sha256(body).hexdigest()))
                snapshots.append(rows)
            before, after = snapshots
            self.assertEqual(len(set(samples(root, before, after))), 3)
            for n, offset in ((0, 1), (2, 4), (3, 3), (4, 1)):
                bad = deepcopy(after)
                bad[n]["stamp"][offset] += 40
                with self.subTest(index=n, field=offset), self.assertRaises(ValueError):
                    samples(root, before, bad)
            other = root/"after"/AFTER[3]
            other.rename(root/"after"/"错改-003.AVI")
            with self.assertRaises(ValueError):
                samples(root, before, after)
            (root/"after"/"错改-003.AVI").rename(other)
            (root/"after"/AFTER[4]).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                samples(root, before, after)
            for bad in (data[3][:-8], data[3].replace(b"00dc", b"01dc", 1), data[0]):
                with self.assertRaises(ValueError):
                    check_clip(bad)
