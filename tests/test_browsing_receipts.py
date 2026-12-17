"""A concurrent change must be compared with the actual confirmed browsing list."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_browsing import NAMES, check_change, digest


class BrowsingReceipts(TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.folder = Path(area.name)
        self.path = self.folder/"kept-save.json"
        files = [["/images/"+name, str(i), "0"*64] for i, name in enumerate(NAMES)]
        self.tabs = [dict(files=files, index=0, zoom=2), dict(files=files[::-1], index=0, zoom=1.5)]
        self.data = dict(schema=1, windows=[dict(active=1, tabs=self.tabs)])
        self.saved = sha256(json.dumps(self.data, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
        self.tabs[1]["zoom"] = 2.25
        self.path.write_text(json.dumps(self.data))
        self.row = dict(kept=True, unchanged=True, writer=10, inode=101, current=101, before=digest(self.path),
                        after=digest(self.path), zoom=2.25, message="浏览记录已变化，请重新确认")

    def verify(self, row):
        check_change(self.folder, row, "save", self.saved, 2.25)

    def test_requires_rejection_owner_identity_window_and_bytes(self):
        self.verify(self.row)
        for key, value in (("kept", False), ("unchanged", False), ("writer", None), ("current", 100),
                           ("inode", 0), ("before", "0"*64), ("after", "0"*64), ("message", "成功"),
                           ("zoom", 1.5)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.verify(self.row | {key: value})

    def test_matching_rewritten_digests_are_not_enough(self):
        for detail in ("other-path", "changed-position", "changed-window", "unexpected-field"):
            altered = deepcopy(self.data)
            win = altered["windows"][0]
            if detail == "other-path":
                win["tabs"][0]["files"][0][0] = "/different/"+NAMES[0]
            if detail == "changed-position":
                win["tabs"][0]["zoom"] = 1
            if detail == "changed-window":
                win["active"] = 0
            if detail == "unexpected-field":
                win["tabs"][0]["command"] = "ignored"
            self.path.write_text(json.dumps(altered))
            checksum = digest(self.path)
            with self.subTest(detail=detail), self.assertRaises(ValueError):
                self.verify(self.row | dict(before=checksum, after=checksum))
