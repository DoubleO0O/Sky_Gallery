"""Independent processes, actual directory moves and checks against edited records."""
from copy import deepcopy
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT/"tools"), *sys.path]):
    from record_move_races import check_files, digest


class MoveReceipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)/"隔离 副本 #"
        env = dict(os.environ, HOME=temp.name, XDG_DATA_HOME=str(Path(temp.name)/"profile"))
        subprocess.run([sys.executable, "-B", ROOT/"tools/move_races.py", cls.folder],
                       check=True, timeout=50, env=env)
        cls.modules = {name: digest(ROOT/"gallery"/name) for name in ("storage.py", "trash.py")}
        cls.events = cls.folder/"events.json"
        cls.report = json.loads(cls.events.read_text())
        cls.receipt = cls.folder/"profile/Trash/info/photo.png.trashinfo"

    def verify(self):
        check_files(self.folder, None, self.modules)

    def test_real_files_support_all_seven_conflicts(self):
        self.verify()
        with self.assertRaises(ValueError):
            check_files(self.folder, {"source": "unrelated"}, self.modules)
        with self.assertRaises(ValueError):
            check_files(self.folder, None, self.modules | {"trash.py": "b"*64})

    def test_false_success_or_missing_writer_is_not_accepted(self):
        edits = [
            lambda r: r["cases"].pop(),
            lambda r: r["cases"][2].update(code="success"),
            lambda r: r["cases"][4].update(case="rename-swap"),
            lambda r: r["cases"][1]["writers"].pop(),
            lambda r: r["cases"][0]["writers"][0].update(pid=r["controller"]),
            lambda r: r["cases"][6]["writers"][1].update(after=r["inputs"][1]),
            lambda r: r["cases"][5]["writers"][0].update(phase="read"),
            lambda r: r["cases"][1]["files"].pop("moved.png"),
            lambda r: r.update(inputs=list(reversed(r["inputs"]))),
        ]
        try:
            for n, edit in enumerate(edits):
                with self.subTest(index=n), self.assertRaises(ValueError):
                    changed = deepcopy(self.report)
                    edit(changed)
                    self.events.write_text(json.dumps(changed))
                    self.verify()
        finally:
            self.events.write_text(json.dumps(self.report))
        self.verify()

    def test_different_content_and_missing_recovery_info_cannot_be_hidden(self):
        for relative in ("detached/photo.png", "profile/Trash/files/photo.png", "rename-swap/photo.png",
                         "rename-blocked/batch-001.png", "rename-folder/batch-001.png", "trash-blocked/moved.png"):
            path = self.folder/relative
            prior = path.read_bytes()
            try:
                with self.subTest(name=relative), self.assertRaises(ValueError):
                    path.write_bytes(b"unrelated")
                    self.verify()
            finally:
                path.write_bytes(prior)
        prior = self.receipt.read_text()
        try:
            for wrong in (prior.replace("trash-blocked", "trash-swap"), prior.replace("Date=", "Time="),
                          prior.replace("/photo.png", "/%2E%2E/photo.png"), prior.replace("Path=/", "Path=")):
                with self.subTest(change=wrong), self.assertRaises(ValueError):
                    self.receipt.write_text(wrong)
                    self.verify()
        finally:
            self.receipt.write_text(prior)
        self.verify()

    def test_unreported_other_entry_is_rejected(self):
        path = self.folder/"rename-directory"
        for linked in (False, True):
            try:
                if linked:
                    path.symlink_to(self.events)
                else:
                    path.write_bytes(b"unreported")
                with self.assertRaises(ValueError):
                    self.verify()
            finally:
                path.unlink()
        self.verify()
