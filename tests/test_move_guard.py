"""Actual renameat2 moves with changes just before and after the commit."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gallery import storage as st


class MoveGuard(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root/"初始.png"
        self.source.write_bytes(b"original bytes")
        self.saved = self.root/"other folder.png"
        self.other = self.root/"other.png"
        self.other.write_bytes(b"replacement")
        self.row, = st.batch_plan([self.source], None, "new-")
        self.target = self.row.target

    def result(self):
        return next(st.process_batch([self.row], "rename"))

    def switch(self, path):
        path.rename(self.saved)
        self.other.rename(path)

    def test_different_file_at_syscall_is_put_back_not_renamed(self):
        move = st._rename

        def changed(*args, **kwargs):
            if self.other.exists():
                self.switch(self.source)
            return move(*args, **kwargs)

        with patch.object(st, "_rename", changed):
            result = self.result()
        self.assertEqual((result.status, result.code), ("失败", "WRITE-CHANGED"))
        self.assertEqual(self.saved.read_bytes(), b"original bytes")
        self.assertEqual(self.source.read_bytes(), b"replacement")
        self.assertFalse(self.target.exists())

    def test_undo_cannot_overwrite_a_newer_occupant(self):
        move = st._rename

        def occupied(*args, **kwargs):
            if self.other.exists():
                self.switch(self.source)
                move(*args, **kwargs)
                self.source.write_bytes(b"later")
                return
            return move(*args, **kwargs)

        with patch.object(st, "_rename", occupied):
            result = self.result()
        self.assertEqual((result.status, result.code), ("失败", "WRITE-MOVE-CONFLICT"))
        self.assertEqual(self.saved.read_bytes(), b"original bytes")
        self.assertEqual(self.source.read_bytes(), b"later")
        self.assertEqual(self.target.read_bytes(), b"replacement")

    def test_name_replaced_after_hash_is_not_returned_as_success(self):
        read = st._hash

        def checked(fd):
            digest = read(fd)
            if self.target.exists() and self.other.exists():
                self.switch(self.target)
            return digest

        with patch.object(st, "_hash", checked):
            result = self.result()
        self.assertEqual((result.status, result.code), ("失败", "WRITE-MOVE-CONFLICT"))
        self.assertEqual(result.stamp, "")
        self.assertEqual(self.saved.read_bytes(), b"original bytes")
        self.assertEqual(self.target.read_bytes(), b"replacement")
        self.assertFalse(self.source.exists())

    def test_writer_ignoring_lock_during_directory_sync_keeps_new_data(self):
        sync = st._sync_dir

        def update(directory):
            sync(directory)
            if self.target.exists():
                self.target.write_bytes(b"written while syncing")

        with patch.object(st, "_sync_dir", update):
            result = self.result()
        self.assertEqual((result.status, result.code), ("失败", "WRITE-CHANGED"))
        self.assertEqual(self.source.read_bytes(), b"written while syncing")
        self.assertFalse(self.target.exists())

    def test_directory_move_during_commit_restores_only_the_selected_directory(self):
        before = self.root/"before"
        before.mkdir()
        source = self.source.rename(before/"original.png")
        self.row, = st.batch_plan([source], None, "done-")
        other = self.root/"after"
        sync = st._sync_dir

        def redirect(directory):
            sync(directory)
            if not other.exists():
                before.rename(other)
                before.mkdir()
                (before/"original.png").write_bytes(b"untouched")
                (before/self.row.target.name).write_bytes(b"untouched too")

        with patch.object(st, "_sync_dir", redirect):
            result = self.result()
        self.assertEqual(result.status, "失败")
        self.assertEqual((other/"original.png").read_bytes(), b"original bytes")
        self.assertFalse((other/self.row.target.name).exists())
        self.assertEqual(source.read_bytes(), b"untouched")
        self.assertEqual(self.row.target.read_bytes(), b"untouched too")

    def test_rename_never_falls_back_to_unlink_of_the_selected_name(self):
        import ctypes
        import errno
        real = ctypes.CDLL(None, use_errno=True)

        class Unsupported:
            def __call__(self, *args):
                ctypes.set_errno(errno.ENOTSUP)
                return -1

        real.renameat2 = Unsupported()
        with patch.object(ctypes, "CDLL", return_value=real):
            result = self.result()
        self.assertEqual((result.status, result.code), ("失败", "WRITE-UNSAFE"))
        self.assertEqual(self.source.read_bytes(), b"original bytes")
        self.assertFalse(self.target.exists())

    def test_hardlink_rename_never_changes_the_peer_link(self):
        alias = self.root/"linked.png"
        os.link(self.source, alias)
        self.row, = st.batch_plan([self.source], None, "moved-")
        result = self.result()
        self.assertEqual(result.status, "成功")
        self.assertEqual(result.stamp, ",".join(map(str, st.identity(self.row.target.stat()))))
        self.assertTrue(os.path.samefile(alias, self.row.target))
        self.assertEqual(alias.read_bytes(), b"original bytes")
