"""Check live loopback and process receipts without treating them as an installed run."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT/"tools"), *sys.path]):
    from cache_races import exercise
    from record_cache_races import MODULES, check_cache, digest


class CacheReceipts(TestCase):
    @classmethod
    def setUpClass(cls):
        area = tempfile.TemporaryDirectory()
        cls.addClassCleanup(area.cleanup)
        cls.out = Path(area.name)/"exercise"
        with patch.object(sys, "path", list(sys.path)):
            exercise(cls.out, False)
        cls.modules = {name: digest(ROOT/"gallery"/(name+".py")) for name in MODULES}
        cls.log = cls.out/"events.json"
        cls.original = json.loads(cls.log.read_text())
        cls.payload = bytes(range(256))*24

    def verify(self, record):
        self.log.write_text(json.dumps(record))
        check_cache(self.out, None, self.modules, self.payload)

    def test_reject_missing_conflicts_unexpected_network_wrong_file_and_receiver(self):
        self.verify(self.original)
        for path, value in (
                (("build",), {"version": "other"}), (("modules", "transactions"), "0"*64),
                (("package",), "a"*64), (("control", "hits"), []), (("cases", 0, "writer"), self.original["pid"]),
                (("cases", 1, "before", "inode"), 0), (("cases", 2, "after", "sha256"), "c"*64),
                (("cases", 3, "stages"), ["下载中"]), (("cases", 4, "code"), "M-HASH"),
                (("cases", 5, "requests"), []), (("cases", 6, "case"), "output"),
                (("cases", 7, "requests"), ["/package"]), (("cases", 8, "receiver"), {"size": 0}),
                (("cases", 9, "receiver", "size"), 8)):
            with self.subTest(path=path):
                changed = deepcopy(self.original)
                obj = changed
                for name in path[:-1]:
                    obj = obj[name]
                obj[path[-1]] = value
                with self.assertRaises(ValueError):
                    self.verify(changed)
        self.verify(self.original)

    def test_unrelated_bytes_cannot_be_substituted_by_adjusting_both_hashes(self):
        item = self.out/"verified-part.bin"
        old = item.read_bytes()
        try:
            item.write_bytes(old[::-1])
            changed = deepcopy(self.original)
            for side in ("before", "after"):
                changed["cases"][4][side]["sha256"] = digest(item)
            with self.assertRaises(ValueError):
                self.verify(changed)
        finally:
            item.write_bytes(old)
        self.verify(self.original)
