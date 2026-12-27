import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gallery import selection_watch as watch


class SelectedIdentity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.album = self.root/"other"
        self.album.mkdir()
        self.source = self.root/"a.png"
        self.source.write_bytes(b"a")
        self.target = self.album/"b.png"
        self.prior = watch.bind(self.source)
        self.parents = {self.root, self.album}

    def inspect(self, target=None, occupied=None):
        return watch.inspect(self.source, self.prior, target, self.parents,
                             occupied if occupied is not None else {self.source})

    def test_only_a_paired_move_to_a_new_in_scope_name_can_rebind(self):
        self.assertIsNone(self.inspect())
        self.source.rename(self.target)
        self.assertIs(self.inspect(), False)
        self.assertIs(self.inspect(self.target, {self.target}), False)
        if self.prior.created:
            self.assertEqual(self.inspect(self.target), watch.bind(self.target))
        else:
            self.assertIs(self.inspect(self.target), False)
        self.parents.remove(self.album)
        self.assertIs(self.inspect(self.target), False)

    def test_new_occupant_and_same_metadata_do_not_inherit_original(self):
        self.source.rename(self.target)
        self.source.write_bytes(b"a")
        self.assertIs(self.inspect(self.target), False)
        self.source.unlink()
        changed = watch.Binding(self.prior.stamp, "different-birth")
        with patch.object(watch, "bind", return_value=changed):
            self.assertIs(self.inspect(self.target), False)
        self.prior = watch.Binding(self.prior.stamp, "")
        self.assertIs(self.inspect(self.target), False)

    def test_deleted_changed_and_symlinked_targets_cannot_be_followed(self):
        self.source.rename(self.target)
        self.target.write_bytes(b"changed")
        self.assertIs(self.inspect(self.target), False)
        self.target.unlink()
        self.assertIs(self.inspect(self.target), False)
        self.target.symlink_to(self.root)
        self.assertIs(self.inspect(self.target), False)
        self.source.symlink_to(self.target)
        self.assertIs(self.inspect(self.target), False)

    def test_no_file_or_symlink_is_pinned_after_binding(self):
        start = len(os.listdir("/proc/self/fd"))
        for _ in range(20):
            self.assertEqual(watch.bind(self.source), self.prior)
            with self.assertRaises(ValueError):
                watch.bind(self.album)
        self.assertEqual(len(os.listdir("/proc/self/fd")), start)
