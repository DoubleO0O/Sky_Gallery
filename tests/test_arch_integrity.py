"""Reject incomplete pacman checks and keep each lifecycle build tied to one audit."""
from hashlib import sha256
import json
import os
from pathlib import Path
from subprocess import CompletedProcess
import sys
import tempfile
import unittest
from unittest.mock import call, patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import arch_faults as lab
    import arch_restart
    import record_lifecycle as lifecycle
    from payloads import NAMES


class PacmanIntegrity(unittest.TestCase):
    names = ["sky-gallery", "sky-gallery-extra", "python-pillow", "openjpeg2"]
    clean = [f"{name}: 15 total files, 0 altered files" for name in names]

    def test_install_count_uses_real_alpm_lines_independent_of_locale(self):
        stamp = b"[2026-12-20T04:39:21+0000] "
        entry = b"[ALPM] installed sky-gallery-extra (0.1.0-31)"
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp)/"pacman.log"
            log.write_bytes(b"\n".join(stamp+row for row in (
                "[ALPM-SCRIPTLET] 正在安装…".encode(),
                b"[PACMAN] unrelated argument: "+entry, entry,
                b"[ALPM] installed sky-gallery-extra-debug (0.1.0-31)",
                b"[ALPM-SCRIPTLET] "+entry,
                b"[ALPM] reinstalled sky-gallery-extra (0.1.0-31)",
                b"[ALPM-SCRIPTLET] unrelated byte \xff",
                b"[ALPM] installed sky-gallery-extra (0.1.",
            )))
            with patch.object(lab, "Path", return_value=log):
                self.assertEqual(lab.count(), 2)

    def test_reboot_profile_keeps_utf8_when_gtk_restores_the_locale(self):
        with patch.dict(os.environ, {"LC_ALL": "C"}):
            arch_restart.prepare_profile(Path("profile"))
            self.assertEqual(os.environ["LC_ALL"], "C.UTF-8")
            self.assertEqual(os.environ["XDG_STATE_HOME"], str(Path("profile/XDG_STATE_HOME")))

    def test_integrity_requires_one_complete_result_per_requested_package(self):
        self.assertTrue(lab.clean_integrity(self.clean[::-1], self.names))
        self.assertTrue(lab.clean_integrity(["pkg: 1 total file, 0 altered files"], ["pkg"]))
        self.assertFalse(lab.clean_integrity([], []))
        self.assertFalse(lab.clean_integrity(self.clean, self.names+self.names[:1]))
        for first in ("sky-gallery: 15 total files, 10 altered files",
                      "sky-gallery: 150 total files, 100 altered files",
                      "sky-gallery: 15 total files, 1 altered file",
                      "sky-gallery: 0 total files, 0 altered files",
                      "sky-gallery: 15 total files, 0 altered files!",
                      "sky-gallery-other: 15 total files, 0 altered files",
                      "warning: sky-gallery: 15 total files, 0 altered files", self.clean[1], ""):
            with self.subTest(row=first):
                self.assertFalse(lab.clean_integrity([first, *self.clean[1:]], self.names))
        for rows in (self.clean[:-1], self.clean*2, [*self.clean, "warning: file changed"]):
            self.assertFalse(lab.clean_integrity(rows, self.names))

    def test_live_check_keeps_stderr_and_exit_status(self):
        stdout = "\n".join(self.clean)+"\n"
        with patch.object(lab.sp, "run", return_value=CompletedProcess([], 0, stdout, "")) as run:
            lab.verify_integrity(self.names)
            self.assertEqual(run.call_args.args[0], ["/usr/bin/pacman", "-Qkk", "--", *self.names])
            self.assertEqual(run.call_args.kwargs["env"]["LC_ALL"], "C")
            self.assertTrue(run.call_args.kwargs["capture_output"])
        for result in (CompletedProcess([], 1, stdout, ""), CompletedProcess([], 0, stdout, "warning: changed\n"),
                       CompletedProcess([], 0, stdout+"unknown\n", ""), CompletedProcess([], 0, "", "")):
            with patch.object(lab.sp, "run", return_value=result), self.assertRaises(RuntimeError):
                lab.verify_integrity(self.names)
        with patch.object(lab.sp, "run") as run, self.assertRaises(RuntimeError):
            lab.verify_integrity([])
        run.assert_not_called()

    def test_faults_include_dependencies_and_restart_checks_all_packages(self):
        with patch.object(lab, "inventory"), patch.object(lab, "verify_integrity") as check:
            lab.verify()
            lab.verify(False)
            self.assertEqual(check.call_args_list, [
                call(["sky-gallery-raster", "sky-gallery-extra", "python-pillow", "openjpeg2"]),
                call(["sky-gallery-raster", "python-pillow", "openjpeg2"])])
            with (patch.object(lab, "INFO", (None, "0.1.0-31"), create=True),
                  patch.object(lab, "read", return_value="\n".join(n+" 0.1.0-31" for n in NAMES))):
                self.assertEqual(arch_restart.all_packages(), 13)
                self.assertCountEqual(check.call_args.args[0], NAMES)


class LifecycleAudit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root/"logs").mkdir()

    def batch(self, number, names=NAMES):
        folder = self.root/"artifacts"/("build-"+number)
        folder.mkdir(parents=True)
        version = "0.1.0-"+number
        audit = dict(commit=number*20, version=version, packages={})
        expected = {}
        for name in names:
            data = (name+" "+version).encode()
            filename = name+"-"+version+"-x86_64.pkg.tar.zst"
            (folder/filename).write_bytes(data)
            expected[name] = audit["packages"][filename] = sha256(data).hexdigest()
        (self.root/"logs"/f"pkg-audit-{number}.log").write_text(json.dumps(audit))
        return dict(source=audit["commit"], version=version, packages=expected)

    def test_one_verified_snapshot_per_release(self):
        expected = {n: self.batch(n) for n in ("30", "31")}
        with (patch.object(lifecycle, "verified_archives", wraps=lifecycle.verified_archives) as verify,
              patch.object(lifecycle, "read", side_effect=AssertionError("read audit twice"))):
            ref, actual = lifecycle.builds_for(self.root, "31", "30")
        self.assertEqual(verify.call_args_list, [call(self.root, "30"), call(self.root, "31")])
        self.assertEqual(actual, expected)
        self.assertIn("0.1.0-31", ref)
        archive = self.root/"artifacts/build-31/sky-gallery-0.1.0-31-x86_64.pkg.tar.zst"
        archive.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "package hash"):
            lifecycle.builds_for(self.root, "31", "30")

    def test_matching_but_counterfeit_package_sets_are_refused(self):
        for number in ("30", "31"):
            self.batch(number, [*NAMES[:-1], "sky-gallery-unknown"])
        with self.assertRaisesRegex(ValueError, "unexpected lifecycle packages"):
            lifecycle.builds_for(self.root, "31", "30")
