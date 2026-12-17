"""A clean-build receipt must prove a separate machine and unchanged trusted inputs."""
from hashlib import sha256
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from arch_rebuild import clean_packages, environment, inputs, source_names


class RebuildTests(unittest.TestCase):
    def test_prior_packages_and_dependency_drift_are_rejected(self):
        baseline = ["bash 1", "rust 1:1.100.1-1", "python 3.14-1"]
        records = [dict(name="rust", version="1:1.100.1-1", used_by=["build"]),
                   dict(name="python", version="3.14-1", used_by=["core"]),
                   dict(name="ghostscript", version="1", used_by=["design"])]
        self.assertEqual(clean_packages(baseline, records), {"python": "3.14-1", "rust": "1:1.100.1-1"})
        for line in ("sky-gallery 1", "sky-gallery-raster 1", "sky-harbor 1", "sky-mirror 1", "python 3.14-1",
                     "rust 1:1.100.1-1", "ghostscript 2", "bad"):
            with self.subTest(row=line), self.assertRaises(ValueError):
                clean_packages(baseline+[line], records)
        for lines in (baseline[:2], baseline[:1]+["rust 1:1.99-1", "python 3.14-1"]):
            with self.assertRaises(ValueError):
                clean_packages(lines, records)

    def test_check_every_trusted_file_and_no_unlisted_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root/"pkg"
            package.write_bytes(b"data")
            manifest = root/"SHA256SUMS"
            raw = f"{sha256(b'data').hexdigest()}  pkg\n".encode()
            manifest.write_bytes(raw)
            approved = sha256(raw).hexdigest()
            self.assertEqual(inputs(root, approved), {"pkg": sha256(b"data").hexdigest()})
            with self.assertRaises(ValueError):
                inputs(root, "0"*64)
            for content in (raw*2, raw.replace(b"pkg", b"../pkg"), raw.replace(b"pkg", b"/pkg"),
                            raw.replace(b"pkg", b"//pkg"), raw.replace(b"pkg", b"pkg\\..")):
                manifest.write_bytes(content)
                with self.assertRaises(ValueError):
                    inputs(root, sha256(content).hexdigest())
            manifest.write_bytes(raw)
            extra = root/"extra"
            extra.write_bytes(b"data")
            with self.assertRaises(ValueError):
                inputs(root, approved)
            extra.unlink()
            package.write_bytes(b"modified")
            with self.assertRaises(ValueError):
                inputs(root, approved)
            package.unlink()
            package.symlink_to(manifest)
            with self.assertRaises(ValueError):
                inputs(root, approved)

    def test_rebuild_uses_offline_toolchain_and_fresh_paths(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
                "CARGO_TARGET_DIR": "/previous", "PYTHONPATH": "/previous", "CFLAGS": "-g", "DISPLAY": "occupied"}):
            root = Path(tmp)
            env = environment(root, 1700000000, "test")
            for k in ("CARGO_TARGET_DIR", "PYTHONPATH", "DISPLAY", "CFLAGS"):
                self.assertNotIn(k, env)
            for key in ("HOME", "CARGO_HOME", "TMPDIR", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
                self.assertEqual(Path(env[key]).parent, root)
                self.assertEqual(list(Path(env[key]).iterdir()), [])
            self.assertEqual(env["CARGO_NET_OFFLINE"], "true")
            self.assertEqual(env["SOURCE_DATE_EPOCH"], "1700000000")
            with self.assertRaises(FileExistsError):
                environment(root, 1700000000, "test")
        self.assertEqual(source_names("0.1.0-25"), {"PKGBUILD", "SOURCE_COMMIT", "SOURCE_DATE_EPOCH",
                                                   "sky-gallery-0.1.0.tar.gz", "SHA256SUMS"})
        with self.assertRaises(ValueError):
            source_names("../x")
