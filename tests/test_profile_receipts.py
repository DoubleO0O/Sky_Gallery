"""Negative controls for the recorder. No desktop, package or release credit."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT/"tools"), *sys.path]):
    import profile_journey as probe
    import record_profiles as review


class ProfileReceipts(TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        base = Path(temp.name)
        out = cls.folder = base/"out"
        out.mkdir()
        (out/"images").mkdir()
        for title, rgb in zip(review.NAMES, review.COLORS, strict=True):
            Image.new("RGB", (720, 480), rgb).save(out/"images"/title)
        cls.modules = {name: probe.digest(ROOT/"gallery"/(name+".py")) for name in review.MODULES}
        cls.record = dict(build=None, modules=cls.modules, uid=1000, pid=os.getpid(), windows=[],
                          inputs=[probe.digest(out/"images"/name) for name in review.NAMES],
                          journal=probe.journal_cases(base, out), fallback=probe.fallback(base),
                          catalog=probe.database_cases(base, out), recovery=probe.interrupted_database(base, out))
        for index, case in enumerate(("fifo", "links")):
            files = []
            for name in ("settings.json", "transaction.json"):
                if case == "fifo":
                    path = base/name
                    os.mkfifo(path, 0o600)
                    files.append(probe.identity(path))
                else:
                    files.append(probe.external(out/("kept-"+name), b'{"mode":"tab","preserve":"synthetic"}'))
            screenshots = []
            for n, color in enumerate(review.COLORS):
                image = out/(case+"-"+str(n)+".png")
                Image.new("RGB", (1140, 760), color).save(image)
                screenshots.append(probe.digest(image))
            (out/(case+".log")).touch()
            cls.record["windows"].append(dict(case=case, pid=100000000+index, before=files, after=deepcopy(files),
                                              exit=0, screenshots=screenshots))

    def verify(self, data):
        (self.folder/"events.json").write_text(json.dumps(data))
        review.check_profiles(self.folder, None, self.modules)

    def test_refuses_missing_protection_wrong_build_or_wrong_event(self):
        self.verify(self.record)
        for path, value in (
            (("build",), {"version": "fake"}), (("modules", "atomic"), "0"*64),
            (("uid",), 0), (("fallback", 1, 0), "relative"), (("journal", 0, "blocked"), []),
            (("journal", 2, "writer"), self.record["pid"]), (("journal", 1, "after", "hash"), "1"*64),
            (("catalog", "root"), "success"), (("catalog", "outside"), 1),
            (("catalog", "cases", 0, "before", "mode"), 0o600), (("catalog", "cases", 4, "entry", "links"), 1),
            (("recovery", 1, "pending"), 1), (("windows", 0, "exit"), 1),
            (("windows", 1, "before", 1, "inode"), 0),
        ):
            with self.subTest(path=path):
                data = deepcopy(self.record)
                parent = data
                for key in path[:-1]:
                    parent = parent[key]
                parent[path[-1]] = value
                with self.assertRaises(ValueError):
                    self.verify(data)
        self.verify(self.record)

    def test_refuses_substitution_with_recalculated_hashes(self):
        for source, target, path in (
            ("fifo-1.png", "fifo-0.png", ("windows", 0, "screenshots", 0)),
            ("DELETE.sqlite3", "WAL.sqlite3", ("recovery", 1, "copy")),
            ("DELETE.bin", "WAL.bin", ("recovery", 1, "log", "hash")),
            ("finish.bin", "progress.bin", ("journal", 0, "before", "hash")),
        ):
            with self.subTest(target=target):
                file = self.folder/target
                original = file.read_bytes()
                try:
                    file.write_bytes((self.folder/source).read_bytes())
                    data = deepcopy(self.record)
                    parent = data
                    for key in path[:-1]:
                        parent = parent[key]
                    parent[path[-1]] = probe.digest(file)
                    if target == "WAL.bin":
                        data["recovery"][1]["size"] = file.stat().st_size
                    if target == "progress.bin":
                        data["journal"][0]["after"]["hash"] = probe.digest(file)
                    with self.assertRaises(ValueError):
                        self.verify(data)
                finally:
                    file.write_bytes(original)
        self.verify(self.record)
