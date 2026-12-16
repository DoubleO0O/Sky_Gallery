"""Package payloads must not claim unmanaged caches from a previous installation."""
import io
import tarfile
import unittest
from pathlib import Path

from tools.package_check import audit, expected


class Packaging(unittest.TestCase):
    def test_helper_is_isolated_and_writes_no_bytecode(self):
        helper = Path(__file__).resolve().parents[1]/"packaging/arch/package-helper"
        self.assertEqual(helper.read_bytes().splitlines()[0], b"#!/usr/bin/python3 -IB")
        self.assertFalse(any(".pyc" in name for name in expected("", "1"*40, "0.1-1")))

    def test_reject_unlisted_files_links_and_cache(self):
        for name, kind in [("usr/lib/sky-gallery/gallery/__pycache__", tarfile.DIRTYPE),
                           ("usr/lib/sky-gallery/gallery/app.py", tarfile.SYMTYPE),
                           ("etc/pacman.conf", tarfile.REGTYPE),
                           ("usr/lib/sky-gallery/../unlisted", tarfile.REGTYPE)]:
            with self.subTest(name=name):
                buf = io.BytesIO()
                entry = tarfile.TarInfo(name)
                entry.type = kind
                with tarfile.open(mode="w", fileobj=buf) as output:
                    if kind == tarfile.REGTYPE:
                        entry.size = 1
                    output.addfile(entry, io.BytesIO(b"x"))
                buf.seek(0)
                with self.assertRaisesRegex(ValueError, "Unexpected"):
                    audit(buf, "", "0.1-1", "1"*40)
