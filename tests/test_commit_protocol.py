"""The desktop must distinguish the authorization prompt from the pacman commit."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from gallery.transactions import Control, Failure, Plan, Package, resolve, transact


class CommitProtocol(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        env = patch.dict(os.environ, {"XDG_CACHE_HOME": temp.name})
        self.addCleanup(env.stop)
        env.start()
        self.events = []
        self.control = Control()
        self.plan = Plan("extra", "remove", ())

    def run_helper(self, program):
        transact(self.plan, self.control, lambda stage, *_: self.events.append(stage),
                 helper=[sys.executable, "-IB", "-c", program])

    def test_denial_is_not_reported_as_removal(self):
        with self.assertRaisesRegex(Failure, "M-AUTH"):
            self.run_helper("import sys; sys.exit(126)")
        self.assertEqual(self.events, ["等待授权"])

    def test_reviewed_removal_is_pinned_to_installed_version(self):
        with patch("gallery.transactions.invoke", side_effect=["sky-gallery-extra|1.0-2\n",
                                                               "sky-gallery-extra|1.0-3\n"]):
            first = resolve("extra", "remove")
            second = resolve("extra", "remove")
        self.assertEqual(first.previous, "1.0-2")
        self.assertNotEqual(first.fingerprint, second.fingerprint)

    def test_removal_never_expands_to_more_packages(self):
        with patch("gallery.transactions.invoke", return_value="sky-gallery-extra|1.0-2\nlibjpeg|1.0-3\n"):
            with self.assertRaisesRegex(Failure, "M-CONFLICT"):
                resolve("extra", "remove")

    def test_mismatched_plan_does_not_enter_commit(self):
        with self.assertRaisesRegex(Failure, "M-CHANGED"):
            self.run_helper("import sys; sys.stdin.buffer.readline(); print('M-CHANGED'); sys.exit(1)")
        self.assertNotIn("卸载中", self.events)

    def test_confirmation_requires_a_stage_receipt(self):
        with self.assertRaisesRegex(Failure, "M-CHANGED"):
            self.run_helper("import sys; sys.stdin.buffer.readline(); print('OK')")
        self.assertNotIn("卸载中", self.events)

    def test_commit_is_not_a_cancellable_download(self):
        self.run_helper("import sys; assert sys.stdin.buffer.readline().startswith(b'SG2 '); "
                        "print('SG-COMMIT', flush=True); print('OK')")
        self.assertEqual(self.events, ["等待授权", "卸载中", "验证中"])
        self.control.stop()
        self.assertFalse(self.control.cancelled.is_set())

    def test_check_before_install_and_forward_only_exact_bytes(self):
        import hashlib
        data = b"valid package"
        source = self.base/"package"
        source.write_bytes(data)
        pkg = Package("sky-gallery-extra", "1", "x", "https://example.org/x",
                      hashlib.sha256(data).hexdigest(), "", len(data), 32)
        self.plan = Plan("extra", "install", (pkg,))
        with patch("gallery.transactions.retrieve", return_value=source):
            self.run_helper("import sys; assert sys.stdin.buffer.readline().startswith(b'SG2 '); "
                            "print('SG-VERIFY', flush=True); assert sys.stdin.buffer.read() == b'valid package'; "
                            "print('SG-COMMIT', flush=True); print('OK')")
        self.assertEqual(self.events, ["等待授权", "校验中", "安装中", "验证中"])

    def test_cancel_before_authorization_keeps_old_package(self):
        self.control.stop()
        with self.assertRaisesRegex(Failure, "M-CANCEL"):
            self.run_helper("raise AssertionError('unexpected commit')")
        self.assertEqual(self.events, [])

    def test_accepted_pause_just_before_authorization_still_blocks_helper(self):
        import hashlib
        data = b"valid package"
        source = self.base/"package"
        source.write_bytes(data)
        pkg = Package("sky-gallery-extra", "1", "x", "https://example.org/x",
                      hashlib.sha256(data).hexdigest(), "", len(data), 32)
        self.plan = Plan("extra", "install", (pkg,))

        def completed(*args, **kwargs):
            self.control.paused.set()
            return source

        def report(stage, amount, _rate):
            self.events.append((stage, amount))
            if stage == "已暂停":
                self.control.stop()

        with patch("gallery.transactions.retrieve", side_effect=completed), \
                patch("gallery.transactions.subprocess.Popen", side_effect=AssertionError("helper started")):
            with self.assertRaisesRegex(Failure, "M-CANCEL"):
                transact(self.plan, self.control, report)
        self.assertFalse(self.control.committed)
        self.assertEqual(self.events, [("已暂停", len(data))])
