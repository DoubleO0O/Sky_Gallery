"""Offline Arch provisioning must explain the complete installed build environment."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import record_base as base


class CleanArch(unittest.TestCase):
    def setUp(self):
        self.before = "base 3-2\nlibred 1:4.0-1\n"
        self.after = "base 3-2\nlibred 1:4.1-1\npaint 5-1\n"
        self.plan = ("core|libred|1:4.1-1|libred-1:4.1-1-x86_64.pkg.tar.zst|"+"a"*64+"\n"
                     "extra|paint|5-1|paint-5-1-any.pkg.tar.zst|"+"b"*64+"\n")
        self.environment = ["base-3-2-any", "paint-5-1-any", "libred-1:4.1-1-x86_64"]
        self.records = {
            "base": dict(name="base", repo="core", version="3-2", arch="any",
                         filename="base-3-2-any.pkg.tar.zst", sha256="c"*64),
            "paint": dict(name="paint", repo="extra", version="5-1", arch="any",
                          filename="paint-5-1-any.pkg.tar.zst", sha256="b"*64),
            "libred": dict(name="libred", repo="core", version="1:4.1-1", arch="x86_64",
                           filename="libred-1:4.1-1-x86_64.pkg.tar.zst", sha256="a"*64),
        }
        self.log = base.SYNC + """warning: base-3-2 is up to date -- skipping
:: Starting full system upgrade...
Packages (2) paint-5-1  libred-1:4.1-1
:: Retrieving packages...
 paint-5-1-any downloading...
 libred-1:4.1-1-x86_64 downloading...
checking keyring...
checking package integrity...
loading package files...
checking for file conflicts...
checking available disk space...
:: Processing package changes...
upgrading libred...
installing paint...
:: Running post-transaction hooks...
( 1/2) First hook...
( 2/2) Last hook...
"""
        self.boot = "e42c3bec-b561-4a5d-8fdc-64b458d27174"
        self.files = {"baseline.txt": self.before, "preflight-real.txt": self.before,
                      "completed.txt": self.after, "policy.txt": base.POLICY, "boot.txt": self.boot+"\n",
                      "plan.txt": self.plan, "sync-preview.txt": base.SYNC+self.plan, "install-03.log": self.log}

    def test_reconcile_install_and_upgrade_with_epochs_and_any_architecture(self):
        self.assertEqual(base.reconcile(self.files, self.records, self.environment),
                         dict(baseline=2, installed=1, upgraded=1, completed=3))
        for key, value in (("preflight-real.txt", self.after), ("baseline.txt", self.after),
                           ("completed.txt", self.after+"paint 5-1\n"), ("completed.txt", self.before),
                           ("policy.txt", base.POLICY.replace("PackageRequired", "PackageOptional")),
                           ("policy.txt", base.POLICY+"PackageTrustAll\n"),
                           ("sync-preview.txt", self.plan), ("plan.txt", self.plan[::-1])):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                base.reconcile(self.files | {key: value}, self.records, self.environment)

    def test_unrelated_or_incomplete_system_inventory(self):
        for text in ("", "a 1-1", "foo 1\nbar 2\n", "bar 2\nbar 2\n", "bar 2 extra\n",
                     "sky-harbor 1-1\n", "sky-gallery 1-1\n", "sky-gallery-raster 1-2\n", "sky-mirror 3\n"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                base.packages(text)
        for env in (self.environment[:2], self.environment*2, self.environment+["other-1-2-any"],
                    [*self.environment[:2], "libred-1:4.1-1-any"]):
            with self.subTest(env=env), self.assertRaises(ValueError):
                base.reconcile(self.files, self.records, env)

    def test_unmatched_plan_cannot_be_repaired_by_copying_it_to_the_preview(self):
        for changed in (self.plan*2, self.plan.replace("extra|", "core|"), self.plan.replace("b"*64, "d"*64),
                        self.plan.replace("5-1-any", "5-1-x86_64"), self.plan.replace("1:4.1-1", "1:4.0-1"),
                        self.plan.replace("|paint|", "|other|"), self.plan.replace("core|", "core/")):
            files = self.files | {"plan.txt": changed, "sync-preview.txt": base.SYNC+changed}
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                base.reconcile(files, self.records, self.environment)
        for key, value in (("version", "3-3"), ("arch", "unknown"), ("filename", "other-3-2-any.pkg.tar.zst")):
            records = self.records | {"base": self.records["base"] | {key: value}}
            with self.subTest(key=key), self.assertRaises(ValueError):
                base.reconcile(self.files, records, self.environment)

    def test_missing_checks_partial_hooks_and_wrong_actions(self):
        for original, replacement in (
            (":: Starting full system upgrade...", ""), ("Packages (2)", "Packages (1)"),
            ("paint-5-1  libred", "paint-5-2  libred"), ("checking keyring...", "checking keyring...\n"*2),
            ("checking package integrity...", ""), ("checking keyring...", "checking keyring...\nerror: bad package"),
            ("paint-5-1-any downloading...", "other-5-1-any downloading..."),
            ("upgrading libred...", "installing libred..."), ("installing paint...", ""),
            ("installing paint...", "installing paint...\nremoving base..."),
            ("( 1/2)", "( 2/2)"), ("( 2/2) Last hook...\n", ""),
            ("checking keyring...\nchecking package integrity...", "checking package integrity...\nchecking keyring..."),
            ("base-3-2", "other-3-2"), ("Last hook...", "Last hook...\nwarning: hook failed"),
        ):
            changed = self.log.replace(original, replacement)
            self.assertNotEqual(changed, self.log)
            with self.subTest(original=original, replacement=replacement), self.assertRaises(ValueError):
                base.reconcile(self.files | {"install-03.log": changed}, self.records, self.environment)

    def test_review_binds_external_boot_plan_and_proof_without_printing_identity(self):
        def digest(text):
            return sha256(text.encode()).hexdigest()

        with tempfile.TemporaryDirectory() as name:
            root = Path(name).resolve()
            folder = root/"evidence/clean-system-35a"
            folder.mkdir(parents=True)
            for key, content in self.files.items():
                (folder/key).write_bytes(content.encode())
            proof = dict(version="0.1.0-35", candidate="approved", prior_gallery=False,
                         repositories={"core": "d"*64, "extra": "e"*64})
            with (patch.object(base, "approved_input", return_value=proof),
                  patch.object(base, "repository_records", return_value=(self.records, proof["repositories"])),
                  patch.object(base, "inventory", return_value=({}, {}, {"pkg": "0"*64}, self.environment))):
                args = [root, "35a", root/"cache", "f"*64, digest(self.before), digest(self.plan), self.boot]
                summary = base.review(*args)
                self.assertEqual(summary["completed"], 3)
                self.assertNotIn(self.boot, json.dumps(summary))
                self.assertNotIn(str(root), json.dumps(summary))
                for i, bad in ((1, "../35a"), (4, digest(self.after)), (5, "9"*64),
                               (6, "e42c3bec-b561-4a5d-8fdc-64b458d27175")):
                    with self.subTest(argument=i), self.assertRaises(ValueError):
                        base.review(*args[:i], bad, *args[i+1:])
                with patch.object(base, "repository_records", return_value=(self.records, {})), self.assertRaises(ValueError):
                    base.review(*args)
