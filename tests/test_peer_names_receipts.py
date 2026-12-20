"""Synthetic negative controls for the replay code only. No desktop credit."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from PIL import Image

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import record_peer_names as audit


def frame(number, index, start, count=20):
    return [
        dict(event="request", ns=start, number=number, count=count, index=index),
        dict(event="loaded", ns=start+3, number=number, valid=True, hit=False),
        dict(event="paint", ns=start+4, number=number, index=index, count=count,
             width=720, height=480, part=0, hit=False, preview=False, edited=False),
    ]


class PeerNames(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(rgb=[i*8, 45, 62], sha256=f"{i:064x}") for i in range(30)]
        self.modules = {key: f"{i:064x}" for i, key in enumerate(audit.MODULES)}
        self.ui = dict(setup=dict(photos=30, matches=20),
                       mirror=dict(ns=1, wl_seat=True, xdg=True),
                       copy=dict(start=2, ns=3, first=audit.identity(0)[1]), filtered=dict(ns=4),
                       paste=dict(ns=40, pixel=self.rows[0]["rgb"]), anchored=dict(ns=60),
                       consent=dict(ns=70), ready=self.focus(0, 0, 100),
                       detached=dict(ns=1_000_006_000))
        for key in ("prepared", "finished"):
            self.ui[key] = dict(originals=[[audit.identity(i)[0], r["sha256"]] for i, r in enumerate(self.rows)],
                                modules=dict(self.modules), ns=1_000_007_000 if key == "finished" else 0)
        first = frame(1, 0, 20, 1)
        first[-1]["count"] = 15
        second = frame(2, 0, 50)
        self.trace = [
            first[0], dict(event="scan_begin", ns=21, number=1),
            dict(event="scan_end", ns=22, count=15, index=0), *first[1:],
            second[0], dict(event="selection", ns=51, count=20, index=0), *second[1:],
            dict(event="follow", active=True, ns=80),
        ]
        for n, index in enumerate([*range(1, 20), *range(18, 7, -1)], 1):
            start = 100*n+10
            original = audit.ORDER[index]
            self.ui[f"key-{n:02}"] = self.focus(original, original, start+80) | dict(
                key="Down" if n <= 19 else "Up", start=start, position=index,
                observed=start+5, received=start+10, serial=n, number=n+2)
            self.trace.append(dict(event="peer", index=index, serial=n, ns=start+10))
            self.trace.extend(frame(n+2, index, start+15))
        self.ui["outside"] = self.focus(21, 5, 1_000_005_000) | dict(
            start=4000, observed=5000, notice="所选图片不在本次列表中，保留当前图片")
        self.trace.append(dict(event="follow", active=False, ns=1_000_005_100))

    def focus(self, index, visible, ns):
        return dict(ns=ns, before=audit.identity(index)[1], after=audit.identity(index)[1],
                    pixel=self.rows[visible]["rgb"])

    def test_r14_name_order_and_original_bytes_are_bound_to_the_photos(self):
        names = [audit.identity(i) for i in range(30)]
        self.assertEqual(sorted(range(20), key=lambda i: names[i][1][0].lower()), audit.ORDER)
        self.assertEqual(len({x[0] for x in names}), 30)
        for i, raw, label in ((1, b"\n", r"\n"), (3, b"\\n", r"\\n"), (5, b"\xff", r"\xFF"),
                              (7, b"\\xFF", r"\\xFF"), (9, b"%FF", "%FF"), (11, b"%0A", "%0A")):
            self.assertEqual(bytes.fromhex(names[i][0]), b"picked-02-"+raw+b".jpg")
            self.assertEqual(names[i][1], ["picked-02-"+label+".jpg", "东 堤"])
        audit.inventory(self.ui, self.rows, self.modules)
        for key in ("prepared", "finished"):
            for wrong in (1, 5, 21):
                ui = deepcopy(self.ui)
                ui[key]["originals"][wrong] = ui[key]["originals"][wrong+2]
                with self.assertRaises(ValueError):
                    audit.inventory(ui, self.rows, self.modules)
            ui = deepcopy(self.ui)
            ui[key]["modules"]["harbor_observer"] = "0"*64
            with self.assertRaises(ValueError):
                audit.inventory(ui, self.rows, self.modules)

    def test_each_in_scope_arrow_needs_its_own_visible_focused_picture_and_receipt(self):
        audit.steps(self.ui, self.trace, self.rows)
        for key, edit in (
            ("key-06", dict(before=audit.identity(3)[1])),
            ("key-08", dict(after=audit.identity(7)[1])),
            ("key-08", dict(pixel=self.rows[7]["rgb"])),
            ("key-08", dict(position=5)), ("key-08", dict(serial=7)),
            ("key-01", dict(serial=True)), ("key-01", dict(observed=1111)),
            ("key-02", dict(start=160)), ("key-30", dict(received=3019)),
            ("key-20", dict(key="Down")), ("key-04", dict(number=5)),
            ("outside", dict(after=audit.identity(20)[1])),
            ("outside", dict(pixel=self.rows[21]["rgb"])),
            ("outside", dict(observed=800_000_000)), ("outside", dict(notice="")),
            ("paste", dict(ns=53)), ("consent", dict(ns=81)), ("detached", dict(ns=90)),
        ):
            ui = deepcopy(self.ui)
            ui[key].update(edit)
            with self.subTest(step=key, edit=edit), self.assertRaises(ValueError):
                audit.steps(ui, self.trace, self.rows)

    def test_replayed_and_unrelated_viewer_events_are_refused(self):
        for event, change in (
            ("scan_end", dict(index=1)), ("selection", dict(count=19)),
            ("follow", dict(active=1)), ("peer", dict(index=3)), ("peer", dict(serial=0)),
            ("paint", dict(preview=True)), ("loaded", dict(valid=False)),
        ):
            trace = deepcopy(self.trace)
            next(e for e in trace if e["event"] == event).update(change)
            with self.subTest(event=event, change=change), self.assertRaises(ValueError):
                audit.steps(self.ui, trace, self.rows)
        for bad in (frame(33, 0, 8100), [dict(event="peer", serial=31, ns=8100, index=8)],
                    [dict(event="changed", ns=8100)], [dict(self.trace[-2], ns=8100)]):
            with self.assertRaises(ValueError):
                audit.steps(self.ui, self.trace[:-1]+bad+self.trace[-1:], self.rows)
        for name in ("request", "loaded", "paint", "peer", "follow", "selection"):
            trace = self.trace.copy()
            trace.remove(next(e for e in trace if e["event"] == name))
            with self.subTest(missing=name), self.assertRaises(ValueError):
                audit.steps(self.ui, trace, self.rows)

    def test_screen_must_have_the_correct_image_and_a_populated_harbor_slot(self):
        def snapshot(image):
            data = BytesIO()
            image.save(data, "PNG")
            return data.getvalue()

        rgb = self.rows[5]["rgb"]
        image = Image.new("RGB", (1920, 1080), tuple(rgb))
        with self.assertRaises(ValueError):
            audit.screen(snapshot(image), rgb)
        for i in range(48):
            image.putpixel((i, 100), (i, i, i))
        data = snapshot(image)
        audit.screen(data, rgb)
        with self.assertRaises(ValueError):
            audit.screen(data, self.rows[7]["rgb"])
        image.putpixel((1435, 265), (255, 0, 0))
        with self.assertRaises(ValueError):
            audit.screen(snapshot(image), rgb)
