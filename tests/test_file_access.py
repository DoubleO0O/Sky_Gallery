"""Real POSIX ACL and group checks on private, generated images only."""
import errno
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from gallery.edits import Edit, apply_edits
from gallery.engine import decode
from gallery.storage import SaveError, export


def acl(path):
    return subprocess.check_output(["getfacl", "-cEnp", path], text=True).splitlines()


class Access(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.image = self.root/"source.png"
        Image.new("RGB", (114, 76), "orange").save(self.image)
        self.image.chmod(0o640)
        self.original = self.image.read_bytes()

    def explicit(self):
        subprocess.run(["setfacl", "-m", "u:65534:---,g::r--,o::r--", self.image], check=True)

    def inherited(self):
        subprocess.run(["setfacl", "-m", "d:u::rwx,d:u:65534:r--,d:g::---,d:m::r--,d:o::---",
                        self.root], check=True)

    def rotate(self):
        return apply_edits(decode(self.image), [Edit("rotate", (90,))])

    def replace(self):
        initial = self.image.stat()
        before = acl(self.image)
        updated = self.rotate()
        export(self.image, self.image, updated, replace_source=True)
        final = self.image.stat()
        self.assertEqual(acl(self.image), before)
        self.assertEqual((final.st_uid, final.st_gid, stat.S_IMODE(final.st_mode)),
                         (initial.st_uid, initial.st_gid, stat.S_IMODE(initial.st_mode)))
        self.assertNotEqual(initial.st_ino, final.st_ino)
        self.assertEqual(decode(self.image).rgba, updated.rgba)
        self.assertEqual(list(self.root.iterdir()), [self.image])

    def test_preserve_named_user_denial_instead_of_falling_back_to_other(self):
        self.explicit()
        self.assertIn("user:65534:---", acl(self.image))
        self.replace()

    def test_directory_default_must_not_add_a_reader_to_an_existing_picture(self):
        self.inherited()
        self.assertNotIn("user:65534:r--", acl(self.image))
        self.replace()

    def test_existing_access_list_wins_over_a_conflicting_inherited_list(self):
        self.explicit()
        self.inherited()
        self.replace()

    def test_ordinary_mode_and_private_copy(self):
        self.replace()
        self.inherited()
        copy = self.root/"copy.png"
        export(self.image, copy, self.rotate())
        self.assertEqual(stat.S_IMODE(copy.stat().st_mode), 0o600)

    def refused(self, method, error):
        initial = self.image.stat()
        before = acl(self.image)
        draft = self.rotate()
        with patch.object(os, method, side_effect=OSError(error, "ACL unavailable")):
            with self.assertRaises(SaveError) as caught:
                export(self.image, self.image, draft, replace_source=True)
        self.assertEqual(caught.exception.code, "WRITE-ACCESS")
        self.assertTrue(os.path.samestat(initial, self.image.stat()))
        self.assertEqual(self.original, self.image.read_bytes())
        self.assertEqual(acl(self.image), before)
        self.assertEqual(list(self.root.iterdir()), [self.image])

    def test_unreadable_access_list_stops_before_replacement(self):
        self.explicit()
        self.refused("getxattr", errno.EACCES)

    def test_rejected_access_list_copy_stops_before_replacement(self):
        self.explicit()
        self.refused("setxattr", errno.EPERM)

    def test_rejected_inherited_acl_removal_stops_before_replacement(self):
        self.inherited()
        self.refused("removexattr", errno.ENOTSUP)

    def test_incomplete_access_restore_is_detected_by_readback(self):
        self.explicit()
        old = self.image.stat()
        draft = self.rotate()
        with patch.object(os, "setxattr", return_value=None):
            with self.assertRaises(SaveError) as caught:
                export(self.image, self.image, draft, replace_source=True)
        self.assertEqual(caught.exception.code, "WRITE-ACCESS")
        self.assertTrue(os.path.samestat(old, self.image.stat()))
        self.assertEqual(self.original, self.image.read_bytes())
        self.assertEqual(list(self.root.iterdir()), [self.image])

    def test_special_permission_bits_do_not_transfer_to_the_result(self):
        self.image.chmod(0o2640)
        self.assertTrue(self.image.stat().st_mode & stat.S_ISGID)
        with self.assertRaises(SaveError) as caught:
            export(self.image, self.image, self.rotate(), replace_source=True)
        self.assertEqual(caught.exception.code, "WRITE-ACCESS")
        self.assertEqual(self.original, self.image.read_bytes())
        self.assertEqual(list(self.root.iterdir()), [self.image])
