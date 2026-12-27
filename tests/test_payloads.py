"""Fresh packages must match the original application bytes and actual modes."""
import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from payloads import (NAMES, approved_bytes, compare_files, decompress, installed_file, inventory,
                          manifest, package_files, private_trees, regular_bytes, safe_name)


class PayloadTests(unittest.TestCase):
    def test_approved_input_excludes_links_devices_empty_files_and_large_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/"input"
            path.write_bytes(b"same")
            approval = hashlib.sha256(b"same").hexdigest()
            self.assertEqual(approved_bytes(path, approval, 4), b"same")
            with self.assertRaises(ValueError):
                approved_bytes(root/"missing", approval)
            for digest, limit in ((approval, 3), ("0"*64, 4)):
                with self.assertRaises(ValueError):
                    approved_bytes(path, digest, limit)
            (root/"link").symlink_to(path)
            (root/"parent").symlink_to(root)
            (root/"hard").hardlink_to(path)
            (root/"empty").touch()
            os.mkfifo(root/"pipe")
            for file in ("link", "parent/input", "hard", "empty", "pipe", "."):
                with self.subTest(file=file), self.assertRaises(ValueError):
                    regular_bytes(root/file)

    def test_decoder_never_reopens_an_approved_package(self):
        actual = subprocess.Popen
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"candidate"
            path.write_bytes(b"original")
            pin = hashlib.sha256(path.read_bytes()).hexdigest()

            def swap(argv, **options):
                self.assertEqual(argv[0], "zstd")
                self.assertNotIn(str(path), map(str, argv))
                path.write_bytes(b"replacement")
                return actual([sys.executable, "-IB", "-c",
                               "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"], **options)

            with patch.object(subprocess, "Popen", side_effect=swap):
                with decompress(approved_bytes(path, pin)) as stream:
                    self.assertEqual(stream.read(), b"original")
                self.assertEqual(path.read_bytes(), b"replacement")
                with self.assertRaises(ValueError):
                    approved_bytes(path, pin)

    def test_oversized_empty_or_failed_decompression_is_never_parsed(self):
        actual = subprocess.Popen
        for script in ("print('x'*4096)", "pass", "print('one'); raise SystemExit(1)"):
            def child(argv, **options):
                return actual([sys.executable, "-IB", "-c", script], **options)
            with (self.subTest(script=script), patch.object(subprocess, "Popen", side_effect=child),
                  patch("payloads.MAX_TAR", 256), self.assertRaises(ValueError)):
                decompress(b"archive")

    def test_installed_paths_stay_within_gallery(self):
        for path in ("usr/bin/sky-gallery", "usr/lib/sky-gallery/gallery/ui.py",
                     "usr/lib/sky-gallery/modules/archives.zip", "usr/share/doc/sky-gallery/GUIDE.md"):
            self.assertTrue(safe_name(path))
        for path in ("/usr/bin/sky-gallery", "usr/bin/sky-galleryx", "usr/lib/sky-gallery/../foreign",
                     "usr/lib/sky-gallery/gallery/a/../../image.py", "usr/share/doc/sky-gallery/.config",
                     "usr/bin/other", "usr/lib/sky-gallery/gallery/code.pyc", "usr/lib/sky-gallery//ui.py"):
            with self.subTest(path=path):
                self.assertFalse(safe_name(path))

    def test_missing_file_or_changed_owner_mode_and_digest_block_equivalence(self):
        path = "usr/bin/sky-gallery"
        record = dict(sha256="f"*64, size=123, mode=0o755, uid=0, gid=0)
        data = {"sky-gallery": {path: record}}
        compare_files(data, data)
        for field, bad in (("mode", 0o644), ("size", 122), ("uid", 1000), ("gid", 1000), ("sha256", "b"*64)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare_files(data, {"sky-gallery": {path: record | {field: bad}}})
        for bad in ({}, {"sky-gallery": {}}, data | {"sky-gallery-extra": {path: record}}):
            with self.assertRaises(ValueError):
                compare_files(data, bad)

    @staticmethod
    def example(extra=(), update=None, omit=""):
        stream = io.BytesIO()
        members = [(".PKGINFO", tarfile.REGTYPE), (".BUILDINFO", tarfile.REGTYPE), (".MTREE", tarfile.REGTYPE),
                   ("usr", tarfile.DIRTYPE), ("usr/bin", tarfile.DIRTYPE), ("usr/bin/sky-gallery", tarfile.REGTYPE)]
        with tarfile.open(fileobj=stream, mode="w") as archive:
            for name, mode in [*members, *extra]:
                if name == omit:
                    continue
                item = tarfile.TarInfo(name)
                item.size, item.mode, item.type = int(mode == tarfile.REGTYPE), 0o644 if name.startswith(".") else 0o755, mode
                if update and name == "usr/bin/sky-gallery":
                    setattr(item, *update)
                archive.addfile(item, io.BytesIO(b"1"))
        stream.seek(0)
        return stream

    def test_duplicate_files_and_unknown_control_members_are_rejected(self):
        self.assertEqual(package_files(self.example()), {"usr/bin/sky-gallery": dict(
            sha256=hashlib.sha256(b"1").hexdigest(), size=1, mode=0o755, uid=0, gid=0)})
        for entry in (("usr/bin/sky-gallery", tarfile.REGTYPE), ("usr/bin/other", tarfile.REGTYPE),
                      ("usr/lib/sky-gallery/gallery/main.py", tarfile.SYMTYPE), (".INSTALL", tarfile.REGTYPE),
                      ("usr/bin", tarfile.DIRTYPE), ("usr/other", tarfile.DIRTYPE), (".MTREE", tarfile.REGTYPE)):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                package_files(self.example([entry]))
        for change in (("type", tarfile.LNKTYPE), ("mode", 0o4755), ("mode", 0o644), ("gid", 1), ("uid", 1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                package_files(self.example(update=change))
        for name in (".MTREE", "usr/bin", ".BUILDINFO", ".PKGINFO", "usr/bin/sky-gallery"):
            with self.subTest(missing=name), self.assertRaises(ValueError):
                package_files(self.example(omit=name))

    def test_private_tree_and_file_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = ["usr/lib/sky-gallery/gallery/app.py", "usr/share/doc/sky-gallery/GUIDE.md"]
            for name in paths:
                (root/name).parent.mkdir(parents=True)
                (root/name).write_bytes(b"Original")
            private_trees(root, paths)
            self.assertEqual(installed_file(root/paths[0])["size"], 8)
            legacy = (root/paths[0]).with_suffix(".pyc")
            legacy.write_bytes(b"Stale")
            with self.assertRaises(ValueError):
                private_trees(root, paths)
            legacy.unlink()
            (root/paths[1]).unlink()
            (root/paths[1]).symlink_to(root/paths[0])
            with self.assertRaises(ValueError):
                private_trees(root, paths)
            with self.assertRaises(OSError):
                installed_file(root/paths[1])

    def test_candidate_filenames_are_derived_from_validated_identity(self):
        data = dict(schema=1, source="f"*40, sources={"PKGBUILD": "a"*64}, epoch=1700000000, version="0.1.0-25",
                    packages={name+"-0.1.0-25-x86_64.pkg.tar.zst": "b"*64 for name in NAMES})
        self.assertEqual(len(manifest(data)), 13)
        for bad in ({"version": "../0.1.0-25"}, {"packages": data["packages"] | {"extra": "b"*64}},
                    {"source": "HEAD"}, {"epoch": True}, {"packages": {}}):
            with self.assertRaises(ValueError):
                manifest(data | bad)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for filename in data["packages"]:
                (root/filename).write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "unexpected package digest"):
                inventory(data, root)
