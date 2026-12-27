"""Reject cross-build data, missing screen evidence and ambiguous event names."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import record_modules
    from record_modules import digest, screenshots
    from record_ui import events_for, load_steps


class UIEvidence(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.stamp = {"version": "0.1.0-1", "source": "c"*40}
        (self.root/"installed.json").write_text(json.dumps(self.stamp))
        self.name = "page-多页PDF"
        self.image = self.root/(self.name+".png")
        Image.new("RGB", (1920, 1080), "blue").save(self.image)
        self.shot = {"event": self.name, "screenshot": digest(self.image)}
        self.done = {"event": "finished", "status": 0}

    def review(self, events):
        (self.root/"events.json").write_text(json.dumps(events))
        return events_for(self.root, self.stamp, [self.name])

    def test_stamp_and_end(self):
        self.review([self.shot, self.done])
        for last in ({"event": "finished", "status": 1}, {"event": "signed"}):
            with self.subTest(last=last), self.assertRaises(ValueError):
                self.review([self.shot, last])
        (self.root/"installed.json").write_text(json.dumps({**self.stamp, "source": "b"*40}))
        with self.assertRaisesRegex(ValueError, "package"):
            self.review([self.shot, self.done])

    def test_loading_requires_real_lazy_controls_and_exact_recovery_order(self):
        steps = [
            dict(event="lazy-controls", editor=False, commands=False, transactions=False),
            dict(event="00-unavailable", screenshot="a"*64),
            dict(event="early-gate-recovered", original_unchanged=True),
            dict(event="01-before-scan", screenshot="b"*64),
            dict(event="delayed-enumeration", count=12),
            dict(event="02-after-navigation", screenshot="c"*64),
            dict(event="latest-after-31", index=1), self.done,
        ]
        load_steps(steps)
        with self.assertRaises(ValueError):
            load_steps(steps[1:])
        with self.assertRaises(ValueError):
            load_steps([*steps[:2], steps[3], steps[2], *steps[4:]])
        for index, fields in [(0, dict(transactions=True)), (0, dict(commands=0)), (0, dict(editor=True)),
                              (2, dict(original_unchanged=1)), (4, dict(count=12.0)),
                              (5, dict(screenshot="b"*64)), (6, dict(index=True))]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                load_steps([*steps[:index], steps[index] | fields, *steps[index+1:]])

    def test_reject_traversal_and_links(self):
        for name in ("../outside", "/tmp/example", "a/b", ".hidden", "a..1", "a\\b", "crop.png"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "name"):
                screenshots(self.root, [{**self.shot, "event": name}])
        link = self.root/"light-1.25.png"
        link.symlink_to(self.image)
        with self.assertRaisesRegex(ValueError, "screenshot"):
            screenshots(self.root, [{**self.shot, "event": "light-1.25"}])

    def test_reject_duplicate_event_and_changed_pixels(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.review([self.shot, self.shot, self.done])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.review([self.shot, {"event": "small-with-panes", "canvas": 155},
                         {"event": "small-with-panes", "canvas": 300}, self.done])
        Image.new("RGB", (1920, 1080), "yellow").save(self.image)
        with self.assertRaisesRegex(ValueError, "screenshot"):
            self.review([self.shot, self.done])

    def module_flow(self, group, events):
        (self.root/"events.json").write_text(json.dumps(events+[self.done]))
        return record_modules.journey(self.root, group)

    def test_an_earlier_authorization_must_not_be_overwritten_by_the_last(self):
        def scope(action):
            return dict(event="removal-scope", action=action, other_users=True, retained=["python-pillow", "openjpeg2"])
        def confirm(approve):
            return dict(event="authorization-visible", approve=approve, stage="等待授权")
        flow = [scope("remove-denied"), confirm(False), dict(event="refused"), scope("remove-retry"),
                confirm(True), dict(event="removed"), confirm(True), dict(event="reinstalled")]
        self.module_flow("auth", flow)
        for problem in [[flow[0] | {"other_users": False}, *flow[1:]],
                        [flow[0], confirm(True), *flow[2:]], flow[:3]+flow[4:],
                        flow[:4]+[confirm(1)]+flow[5:], [flow[1], flow[0], *flow[2:]], flow+[flow[-1]]]:
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                self.module_flow("auth", problem)

    def test_repeated_external_transactions_are_checked_in_order(self):
        extra = dict(event="package", key="sky-gallery-extra", action="-S")
        flow = [extra | {"action": "-R"}, extra, extra, extra | {"key": "sky-gallery"}]
        self.module_flow("system", flow)
        for problem in [flow[1:], flow+[extra], flow[::-1], [extra]*4]:
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                self.module_flow("system", problem)
        with self.assertRaises(ValueError):
            self.module_flow("modules", [dict(event="disabled"), dict(event="disabled")])

    def test_old_receipts_cannot_earn_or_supply_the_four_variant_checks(self):
        rows = {}
        def add(key, actual, path, note, status):
            rows[key] = status
        record_modules.variant_results(25, self.root, {}, "journey/events.json", add)
        self.assertEqual(rows, {"U1-12": "未测", "F0-12": "未测"})
        for build, events in [(25, {"choice-apng": {}}), (26, {}), (27, {"choice-apng": {}})]:
            with self.subTest(build=build), self.assertRaises(ValueError):
                record_modules.variant_results(build, self.root, events, "journey/events.json", add)
