"""Reject cross-build data, missing screen evidence and ambiguous event names."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_modules import digest, screenshots
    from record_ui import events_for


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
