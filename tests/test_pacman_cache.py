"""An unprivileged application never crosses the pacman cache boundary."""
from dataclasses import replace
import hashlib
from io import BytesIO, StringIO
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

from gallery import transactions as tx


class SystemCache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.dict(os.environ, XDG_CACHE_HOME=tmp.name))
        self.data = b"repository package"
        filename = "extra-1.pkg.tar.zst"
        self.pkg = tx.Package("sky-gallery-extra", "1", filename, "file:///var/cache/pacman/pkg/"+filename,
                              hashlib.sha256(self.data).hexdigest(), "YWJj", len(self.data), 100)
        self.plan = tx.Plan("extra", "install", (self.pkg,))

    def test_cached_package_needs_no_user_read_or_network_request(self):
        script = """
import sys
assert sys.stdin.buffer.readline().startswith(b'SG3 ')
print('SG-VERIFY', flush=True)
assert sys.stdin.buffer.read() == b''
print('SG-COMMIT', flush=True)
print('OK')
"""
        events = []
        with patch.object(tx, "retrieve", side_effect=PermissionError("private cache")) as downloader:
            tx.transact(self.plan, tx.Control(), lambda stage, *_: events.append(stage),
                        helper=[sys.executable, "-IB", "-c", script])
        downloader.assert_not_called()
        self.assertEqual(events, ["等待授权", "校验中", "安装中", "验证中"])
        self.assertEqual(self.plan.download, 0)
        self.assertEqual(self.plan.staging, len(self.data))

    def test_helper_requires_independently_resolved_cache_placement(self):
        other = replace(self.pkg, name="libtest", filename="lib.pkg.tar.zst",
                        url="file:///var/cache/pacman/pkg/lib.pkg.tar.zst")
        first = replace(self.plan, packages=(self.pkg, replace(other, url="https://example.org/lib")))
        second = replace(self.plan, packages=(replace(self.pkg, url="https://example.org/extra"), other))
        self.assertEqual(first.fingerprint, second.fingerprint)
        self.assertTrue(first.request.startswith(b"SG3 "))
        self.assertNotEqual(first.request, second.request)
        self.assertEqual(len(first.request), 69)
        self.assertNotIn(b"file:", first.request)
        self.assertTrue(first.use_system_cache(first.request))
        with self.assertRaisesRegex(tx.Failure, "M-CHANGED"):
            second.use_system_cache(first.request)
        # A download-only caller still supplies every byte, even when a copy
        # has since appeared on the machine.
        streamed = replace(self.plan, packages=(replace(self.pkg, url="https://example.org/extra"),))
        self.assertFalse(self.plan.use_system_cache(streamed.request))

    def helper(self):
        with patch.object(sys, "path", sys.path.copy()):
            return runpy.run_path(str(Path(__file__).resolve().parents[1]/"packaging/arch/package-helper"))

    def test_mixed_batch_checks_cached_and_streamed_packages_before_install(self):
        import subprocess
        other = replace(self.pkg, name="libtest", filename="lib.pkg.tar.zst", url="https://example.org/lib",
                        size=4, sha256=hashlib.sha256(b"data").hexdigest())
        plan = replace(self.plan, packages=(self.pkg, other))
        install = self.helper()["install"]
        src = self.root/"input"
        src.write_bytes(self.data)
        with patch.object(tx, "cache_file", return_value=src.open("rb")) as opened, \
                patch.dict(install.__globals__, resolve=lambda *_: plan), \
                patch.object(sys, "stdout", new_callable=StringIO) as output, \
                patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            install(plan, self.root, BytesIO(b"data"), use_cache=True)
        self.assertEqual(output.getvalue(), "SG-COMMIT\n")
        opened.assert_called_once_with(Path("/var/cache/pacman/pkg")/self.pkg.filename, system=True)
        self.assertEqual((self.root/self.pkg.filename).read_bytes(), self.data)
        self.assertEqual((self.root/other.filename).read_bytes(), b"data")
        self.assertEqual([call.args[0][0] for call in run.call_args_list],
                         ["/usr/bin/gpgv", "/usr/bin/gpgv", "/usr/bin/pacman"])

    def test_wrong_or_missing_system_cache_never_runs_pacman_or_uses_the_pipe(self):
        import subprocess
        install = self.helper()["install"]
        for name, data, code in [("changed", b"X"*len(self.data), "M-HASH"),
                                 ("missing", None, "M-CHANGED"), ("long", self.data+b"x", "M-HASH")]:
            with self.subTest(name=name):
                work = self.root/name
                work.mkdir()
                source = self.root/"input"
                if data is not None:
                    source.write_bytes(data)
                stream = BytesIO(self.data)
                with patch.object(tx, "cache_file", side_effect=FileNotFoundError if data is None
                                  else lambda *_, **__: source.open("rb")), patch.object(subprocess, "run") as run:
                    with self.assertRaisesRegex(tx.Failure, code):
                        install(self.plan, work, stream, use_cache=True)
                self.assertEqual(stream.tell(), 0)
                run.assert_not_called()
