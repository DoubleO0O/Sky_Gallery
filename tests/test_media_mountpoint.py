"""Exercise only a new temporary directory. No volume is mounted by this test."""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from arch_media import empty_mountpoint


class DetachedDirectory(unittest.TestCase):
    def test_empty_stub_has_traversal_but_no_nonowner_write_bits(self):
        for mask in (0o022, 0o077, 0o002):
            with self.subTest(mask=mask), TemporaryDirectory() as where:
                base = Path(where)
                previous = os.umask(mask)
                try:
                    target = empty_mountpoint(base)
                finally:
                    os.umask(previous)
                self.assertEqual(target, base/"media")
                self.assertEqual(target.stat().st_mode & 0o7777, 0o755)
                self.assertEqual(list(target.iterdir()), [])

    def test_existing_directory_or_symlink_is_rejected_without_chmod(self):
        with TemporaryDirectory() as where:
            base = Path(where)
            folder = base/"data"
            folder.mkdir(mode=0o700)
            for target in (folder, base/"media"):
                if target == folder:
                    (base/"media").symlink_to(folder)
                else:
                    target.mkdir(mode=0o700)
                with self.assertRaises(FileExistsError):
                    empty_mountpoint(base)
                self.assertEqual(target.stat().st_mode & 0o7777, 0o700)
                if target == folder:
                    (base/"media").unlink()
