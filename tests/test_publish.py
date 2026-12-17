"""Concurrent activity around actual directory exchanges must never be silently discarded."""
from contextlib import contextmanager
import fcntl
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from gallery import storage
from gallery.edits import Edit, apply_edits
from gallery.engine import decode


class ConcurrentSave(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root/"原图.png"
        Image.new("RGB", (123, 79), "teal").save(self.src)
        self.old = self.src.read_bytes()
        self.changed = b"other writer" + self.old[len(b"other writer"):]
        self.edited = apply_edits(decode(self.src), [Edit("rotate", (90,))])
        self.held = self.src.open("r+b", buffering=0)
        self.addCleanup(self.held.close)

    def backup(self):
        path, = self.root.glob(".sky-gallery-*.part")
        return path

    @contextmanager
    def during_recheck(self, hook):
        # Let a second open description write after the last read of the
        # displaced original. Use actual files, locks, hashes and renameat2.
        real = hashlib.file_digest
        observed = []

        def read(stream, *args, **kw):
            digest = real(stream, *args, **kw)
            fd = os.fstat(stream.fileno())
            if (not observed and os.path.samestat(fd, os.fstat(self.held.fileno()))
                    and not os.path.samestat(fd, self.src.stat())):
                self.assertTrue(os.path.samestat(fd, self.backup().stat()))
                observed.append(True)
                hook()
            return digest

        with patch.object(hashlib, "file_digest", read):
            yield
        self.assertEqual(observed, [True])

    def refuse_overwrite(self):
        with self.assertRaises(storage.SaveError) as raised:
            storage.export(self.src, self.src, self.edited, replace_source=True)
        return raised.exception.code

    def test_open_original_changed_after_digest_is_restored(self):
        with self.during_recheck(lambda: self.held.write(self.changed)):
            self.assertEqual(self.refuse_overwrite(), "WRITE-CHANGED")
        self.assertEqual(self.src.read_bytes(), self.changed)
        self.assertTrue(os.path.samestat(self.src.stat(), os.fstat(self.held.fileno())))

    def test_foreign_file_at_displaced_name_is_not_unlinked(self):
        moved = self.root/"moved.png"

        def replace():
            name = self.backup()
            name.rename(moved)
            name.write_bytes(self.changed)

        with self.during_recheck(replace):
            self.assertEqual(self.refuse_overwrite(), "WRITE-CONFLICT")
        self.assertEqual(self.backup().read_bytes(), self.changed)
        self.assertEqual(moved.read_bytes(), self.old)
        self.assertEqual(decode(self.src).rgba, self.edited.rgba)

    def test_published_file_changed_during_recheck_retains_original(self):
        with self.during_recheck(lambda: self.src.write_bytes(self.changed)):
            self.assertEqual(self.refuse_overwrite(), "WRITE-CONFLICT")
        self.assertEqual(self.src.read_bytes(), self.changed)
        self.assertEqual(self.backup().read_bytes(), self.old)

    def test_second_cooperating_writer_cannot_lock_output_until_original_is_safe(self):
        def try_lock():
            with self.src.open("rb") as result:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(result, fcntl.LOCK_EX | fcntl.LOCK_NB)

        with self.during_recheck(try_lock):
            storage.export(self.src, self.src, self.edited, replace_source=True)
        with self.src.open("rb") as result:
            fcntl.flock(result, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.assertEqual(decode(self.src).rgba, self.edited.rgba)

    def test_directory_sync_failure_after_exchange_preserves_both_files(self):
        with patch.object(storage, "_sync_dir", side_effect=storage.SaveError("WRITE-SYNC")):
            self.assertEqual(self.refuse_overwrite(), "WRITE-SYNC")
        self.assertEqual(self.backup().read_bytes(), self.old)
        self.assertEqual(decode(self.src).rgba, self.edited.rgba)

    def test_external_source_replacement_at_exchange_is_restored(self):
        real = storage._rename
        foreign = self.root/"other.png"
        foreign.write_bytes(self.changed)

        def change_first(*args, **kw):
            if foreign.exists():
                foreign.replace(self.src)
            real(*args, **kw)

        with patch.object(storage, "_rename", change_first):
            self.assertEqual(self.refuse_overwrite(), "WRITE-CHANGED")
        self.assertEqual(self.src.read_bytes(), self.changed)
        self.assertFalse(list(self.root.glob(".sky-gallery-*")))

    def test_replacement_at_publish_time_does_not_silently_change_saved_pixels(self):
        real = storage._rename
        target = self.root/"copy.png"

        def competing_save(*args, **kwargs):
            real(*args, **kwargs)
            before = target.stat()
            data = target.read_bytes()
            target.write_bytes(bytes([data[0] ^ 1]) + data[1:])
            os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))

        with patch.object(storage, "_rename", competing_save):
            with self.assertRaises(storage.SaveError) as raised:
                storage.export(self.src, target, self.edited)
        self.assertEqual(raised.exception.code, "WRITE-CONFLICT")
        self.assertEqual(self.src.read_bytes(), self.old)
        self.assertTrue(target.is_file())

    def test_source_and_output_unchanged_after_success(self):
        target = self.root/"saved.png"
        storage.export(self.src, target, self.edited)
        self.assertEqual(self.src.read_bytes(), self.old)
        self.assertEqual(decode(target).rgba, self.edited.rgba)
        stamp = storage.export(self.src, self.src, self.edited, replace_source=True)
        reopened = decode(self.src)
        self.assertEqual((stamp, reopened.rgba), (reopened.identity, self.edited.rgba))
        self.assertFalse(list(self.root.glob(".sky-gallery-*")))
