"""Re-read real edited files and reject inconsistent receipts."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT/"tools"), *sys.path]):
    from record_save_races import check_writers, digest
    from save_races import run


class SaveReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name)/"demo"
        original = list(sys.path)
        try:
            run(cls.base, installed=False)
        finally:
            sys.path[:] = original
        cls.sha = digest(ROOT/"gallery/storage.py")
        cls.path = cls.base/"events.json"
        cls.events = json.loads(cls.path.read_text())

    def verify(self):
        check_writers(self.base, None, self.sha)

    def test_all_writers_must_match_the_retained_files(self):
        self.verify()
        with self.assertRaises(ValueError):
            check_writers(self.base, dict(source="another", version="0.1.0-1"), self.sha)
        with self.assertRaises(ValueError):
            check_writers(self.base, None, "1"*64)

    def test_substituted_receipts_do_not_qualify(self):
        edits = [
            (0, None, "error", "success"),
            (0, "writer", "pid", self.events["controller"]),
            (1, None, "barrier", "output-moved"),
            (1, "writer", "after", self.events["originals"][0]),
            (2, "writer", "distinct", False),
            (2, "writer", "before", self.events["originals"][1]),
            (2, "files", "current.png", "0"*64),
            (3, "writer", "mtime_unchanged", False),
            (3, "writer", "bytes_after", 1),
        ]
        try:
            for index, field, key, value in edits:
                with self.subTest(index=index, field=field, key=key):
                    changed = deepcopy(self.events)
                    row = changed["cases"][index]
                    (row[field] if field else row)[key] = value
                    self.path.write_text(json.dumps(changed))
                    with self.assertRaises(ValueError):
                        self.verify()
        finally:
            self.path.write_text(json.dumps(self.events))

    def test_no_lost_original_or_changed_bytes_hidden_by_updated_receipt(self):
        saved, = (self.base/"published").glob(".sky-gallery-*.part")
        contents = saved.read_bytes()
        try:
            saved.unlink()
            with self.assertRaises(ValueError):
                self.verify()
            saved.write_bytes((self.base/"second.png").read_bytes())
            altered = deepcopy(self.events)
            altered["cases"][2]["files"][saved.name] = digest(saved)
            self.path.write_text(json.dumps(altered))
            with self.assertRaises(ValueError):
                self.verify()
        finally:
            saved.write_bytes(contents)
            self.path.write_text(json.dumps(self.events))
        self.verify()
