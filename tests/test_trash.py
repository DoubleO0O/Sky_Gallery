"""Trash only a confirmed identity, with a durable, private recovery record."""
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote_to_bytes

from gallery import storage as st


class Trash(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root/"personal data"
        self.data.mkdir(mode=0o700)
        self.trash = self.data/"Trash"
        self.info = self.trash/"info"
        self.files = self.trash/"files"
        self.source = self.root/"回收 % #\n1.png"
        self.source.write_bytes(b"original")
        self.before = st.identity(self.source.stat())
        env = patch.dict(os.environ, {"XDG_DATA_HOME": str(self.data), "HOME": str(self.root)})
        env.start()
        self.addCleanup(env.stop)

    def recycle(self):
        # Keep the GLib process-wide data-dir cache out of the unit test.
        with patch("gallery.trash.permitted", return_value=True):
            st.checked_trash(self.source, self.before)

    def refuse(self, *allowed):
        with self.assertRaises(st.SaveError) as raised:
            self.recycle()
        self.assertIn(raised.exception.code, allowed)

    def check_entry(self, entry, content, source=None):
        self.assertFalse(entry.is_symlink())
        self.assertEqual(entry.read_bytes(), content)
        receipt = self.info/(entry.name+".trashinfo")
        self.assertFalse(receipt.is_symlink())
        self.assertEqual(stat.S_IMODE(receipt.stat().st_mode), 0o600)
        header, path, date = receipt.read_text().splitlines()
        self.assertEqual(header, "[Trash Info]")
        self.assertTrue(path.startswith("Path="))
        self.assertEqual(unquote_to_bytes(path[5:]), os.fsencode(source or self.source))
        self.assertRegex(date, r"^DeletionDate=\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")

    def test_real_desktop_permission_and_recovery_record(self):
        # A new interpreter is necessary for GIO's cached XDG_DATA_HOME.
        subprocess.run([sys.executable, "-B", "-c", """
from gallery.storage import checked_trash, identity
from pathlib import Path
import sys
p = Path(sys.argv[1])
checked_trash(p, identity(p.stat()))
""", self.source], check=True, timeout=12)
        self.assertFalse(self.source.exists())
        self.check_entry(self.files/self.source.name, b"original")
        for path in (self.trash, self.files, self.info):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)

    def test_repeated_name_and_missing_info_never_clobber_other_entries(self):
        self.recycle()
        first = self.files/self.source.name
        self.check_entry(first, b"original")
        self.source.write_bytes(b"next")
        self.before = st.identity(self.source.stat())
        self.recycle()
        second, = set(self.files.iterdir()) - {first}
        self.check_entry(first, b"original")
        self.check_entry(second, b"next")
        (self.info/(first.name+".trashinfo")).unlink()
        self.source.write_bytes(b"last")
        self.before = st.identity(self.source.stat())
        self.recycle()
        self.assertEqual(first.read_bytes(), b"original")
        third, = set(self.files.iterdir()) - {first, second}
        self.check_entry(third, b"last")

    def test_long_source_name_is_preserved_in_the_receipt(self):
        self.source = self.source.rename(self.root/("界"*83+".png"))
        self.before = st.identity(self.source.stat())
        self.recycle()
        entry, = self.files.iterdir()
        self.check_entry(entry, b"original")

    def test_trash_directory_links_and_insecure_directories_are_refused(self):
        outsider = self.root/"other"
        outsider.mkdir(mode=0o700)
        self.trash.symlink_to(outsider)
        self.refuse("WRITE-TRASH")
        self.trash.unlink()
        self.trash.mkdir(mode=0o700)
        for child in (self.files, self.info):
            child.symlink_to(outsider)
            self.refuse("WRITE-TRASH")
            child.unlink()
            child.mkdir(mode=0o700)
            child.chmod(0o777)
            self.refuse("WRITE-TRASH")
            child.chmod(0o700)
            child.rmdir()
        self.assertEqual(self.source.read_bytes(), b"original")
        self.assertFalse(list(outsider.iterdir()))

    def test_switch_after_last_check_does_not_trash_the_replacement(self):
        actual = st._rename
        saved = self.root/"preserved.png"

        def switched(*args, **kwargs):
            if not saved.exists():
                self.source.rename(saved)
                self.source.write_bytes(b"replacement")
            return actual(*args, **kwargs)

        with patch.object(st, "_rename", switched):
            self.refuse("WRITE-CHANGED")
        self.assertEqual(saved.read_bytes(), b"original")
        self.assertEqual(self.source.read_bytes(), b"replacement")
        self.assertFalse(list(self.files.iterdir()))
        self.assertFalse(list(self.info.iterdir()))

    def test_recreated_source_prevents_undo_but_recovery_remains_possible(self):
        actual = st._rename
        saved = self.root/"preserved.png"

        def competing(*args, **kwargs):
            if not saved.exists():
                self.source.rename(saved)
                self.source.write_bytes(b"replacement")
                actual(*args, **kwargs)
                self.source.write_bytes(b"new occupant")
                return
            return actual(*args, **kwargs)

        with patch.object(st, "_rename", competing):
            self.refuse("WRITE-TRASH-CONFLICT")
        self.assertEqual(saved.read_bytes(), b"original")
        self.assertEqual(self.source.read_bytes(), b"new occupant")
        self.check_entry(self.files/self.source.name, b"replacement")

    def test_modified_metadata_during_move_puts_original_back(self):
        actual = st._rename

        def interfere(*args, **kwargs):
            actual(*args, **kwargs)
            if not self.source.exists():
                record, = self.info.iterdir()
                record.write_bytes(b"changed elsewhere")

        with patch.object(st, "_rename", interfere):
            self.refuse("WRITE-CHANGED")
        self.assertEqual(self.source.read_bytes(), b"original")
        self.assertFalse(list(self.files.iterdir()))
        record, = self.info.iterdir()
        self.assertEqual(record.read_bytes(), b"changed elsewhere")

    def test_lost_permission_never_removes_the_original(self):
        with patch("gallery.trash.permitted", return_value=False), self.assertRaises(st.SaveError) as reply:
            st.checked_trash(self.source, self.before)
        self.assertEqual(reply.exception.code, "WRITE-TRASH")
        self.assertEqual(self.source.read_bytes(), b"original")
        self.assertFalse(self.trash.exists())

    def test_existing_trash_target_cannot_receive_unrelated_restore_info(self):
        actual = st._rename

        def race(*args, **kwargs):
            (self.files/self.source.name).write_bytes(b"not our file")
            return actual(*args, **kwargs)

        with patch.object(st, "_rename", race):
            self.refuse("WRITE-TRASH")
        self.assertEqual(self.source.read_bytes(), b"original")
        self.assertFalse(list(self.info.iterdir()))
        self.assertEqual((self.files/self.source.name).read_bytes(), b"not our file")

    def test_receipt_sync_failure_cannot_move_the_file(self):
        sync = os.fsync

        def fail(fd):
            if stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError("receipt not on disk")
            sync(fd)

        with patch.object(os, "fsync", fail):
            self.refuse("WRITE-TRASH")
        self.assertEqual(self.source.read_bytes(), b"original")
        self.assertFalse(list(self.info.iterdir()))
        self.assertFalse(list(self.files.iterdir()))

    def test_shared_volume_trash_requires_a_sticky_real_directory(self):
        from contextlib import ExitStack
        from gallery.trash import _volume_trash
        uid = str(os.getuid())
        for kind in ("absent", "sticky", "link", "ordinary", "blocked"):
            with self.subTest(kind=kind), ExitStack() as stack:
                top = self.root/kind
                top.mkdir()
                shared = top/".Trash"
                if kind == "link":
                    shared.symlink_to(self.data)
                elif kind != "absent":
                    shared.mkdir()
                    shared.chmod(0o777 if kind == "ordinary" else 0o1777)
                    if kind == "blocked":
                        (shared/uid).write_bytes(b"occupied")
                handle = stack.enter_context(st._directory(top))
                relative, target = _volume_trash(handle, stack)
                expected = shared/uid if kind == "sticky" else top/(".Trash-"+uid)
                self.assertEqual(top/relative, expected)
                self.assertTrue(os.path.samestat(expected.stat(), os.fstat(target)))
                self.assertEqual(stat.S_IMODE(expected.stat().st_mode), 0o700)
                self.assertFalse((self.data/uid).exists())
                if kind == "blocked":
                    self.assertEqual((shared/uid).read_bytes(), b"occupied")
