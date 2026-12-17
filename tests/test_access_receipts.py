"""Reject false ACL results even when the image checksum itself is valid."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT/"tools"), *sys.path]):
    from file_access import run
    from record_access import check_access, digest


class AccessReceipts(TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.directory = Path(temp.name)/"access"
        with patch.object(sys, "path", list(sys.path)):
            run(cls.directory, False)
        cls.sha = digest(ROOT/"gallery/storage.py")
        cls.receipt = cls.directory/"events.json"
        cls.records = json.loads(cls.receipt.read_text())

    def check(self):
        check_access(self.directory, None, self.sha)

    def test_no_substitute_build_incomplete_control_or_wrong_group(self):
        self.check()
        with self.assertRaises(ValueError):
            check_access(self.directory, dict(source="other", version="0.1.0-1"), self.sha)
        with self.assertRaises(ValueError):
            check_access(self.directory, None, "0"*64)
        edits = [
            (0, "after", "gid", self.records["cases"][0]["before"]["gid"]+1),
            (0, "after", "inode", self.records["cases"][0]["before"]["inode"]),
            (1, None, "defaults", []),
            (1, "after", "access", self.records["cases"][1]["defaults"]),
            (2, "after", "access", self.records["cases"][0]["before"]["access"]),
            (3, "before", "mode", 0o777),
            (4, None, "result", "success"),
            (4, "after", "inode", self.records["cases"][4]["before"]["inode"]+1),
        ]
        try:
            for index, field, key, value in edits:
                with self.subTest(index=index, field=field, key=key):
                    changed = deepcopy(self.records)
                    row = changed["cases"][index]
                    (row[field] if field else row)[key] = value
                    self.receipt.write_text(json.dumps(changed))
                    with self.assertRaises(ValueError):
                        self.check()
        finally:
            self.receipt.write_text(json.dumps(self.records))
        self.check()

    def test_wrong_pixels_with_corrected_hash_and_residual_files_fail(self):
        path = self.directory/"both/image.png"
        expected = path.read_bytes()
        original = (self.directory/"original.png").read_bytes()
        try:
            path.write_bytes(original)
            altered = deepcopy(self.records)
            altered["cases"][3]["after"]["sha256"] = digest(path)
            self.receipt.write_text(json.dumps(altered))
            with self.assertRaises(ValueError):
                self.check()
        finally:
            path.write_bytes(expected)
            self.receipt.write_text(json.dumps(self.records))
        extra = path.parent/".unreported"
        try:
            extra.write_bytes(original)
            with self.assertRaises(ValueError):
                self.check()
        finally:
            extra.unlink()
        self.check()
