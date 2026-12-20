"""An Arch Btrfs subvolume is not the anonymous device number shown in stat."""
import hashlib
import os
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from gallery import catalog_scan as scan, resume
from gallery.catalog import Catalog, CatalogError
from gallery.formats import choices
from gallery.model import View


class BtrfsIoctl(unittest.TestCase):
    def query(self, *, fsid=b"f"*16, tree=5, uuid=b"u"*16, generation=42, name=b"photos",
              magic=0x9123683E, status=0, failure=None):
        def statfs(fd, data):
            self.assertEqual(fd, 17)
            struct.pack_into("=I", data, 0, magic)
            return status

        def ioctl(fd, request, data):
            self.assertEqual((fd, magic, status), (17, 0x9123683E, 0))
            if request == 0x8400941F:
                self.assertEqual(len(data), 1024)
                data[16:32] = fsid
            else:
                self.assertEqual((request, len(data)), (0x81F8943C, 504))
                struct.pack_into("=Q256x16xQ8x16s", data, 0, tree, generation, uuid)
                data[8:8+len(name)] = name
            if failure == request:
                raise PermissionError()
            return 0

        with patch.object(scan.ctypes, "CDLL", return_value=SimpleNamespace(fstatfs=statfs)), \
                patch.object(scan.fcntl, "ioctl", ioctl):
            return scan.btrfs_identity(17)

    def test_uapi_fields_exclude_name_parent_and_generation(self):
        expected = "btrfs-"+hashlib.sha256(b"f"*16+struct.pack("=Q", 5)+b"u"*16).hexdigest()
        self.assertEqual(self.query(), expected)
        self.assertEqual(self.query(name=b"other", generation=1234), expected)
        for change in (dict(fsid=b"g"*16), dict(tree=256), dict(uuid=b"v"*16)):
            with self.subTest(change=change):
                self.assertNotIn(self.query(**change), (None, expected))

    def test_invalid_filesystems_and_unavailable_fields_do_not_claim_a_key(self):
        for change in (dict(fsid=bytes(16)), dict(uuid=bytes(16)), dict(tree=0), dict(magic=0xEF53),
                       dict(status=-1), dict(failure=0x8400941F), dict(failure=0x81F8943C)):
            with self.subTest(change=change):
                self.assertIsNone(self.query(**change))

    def test_file_on_another_mount_never_uses_parent_subvolume(self):
        with patch.object(scan.os, "fstat", return_value=SimpleNamespace(st_dev=35)), \
                patch.object(scan, "btrfs_identity") as ioctl, patch.object(scan, "volume", return_value="local-8-a"):
            self.assertEqual(scan.volume_key(17, 8), "local-8-a")
            ioctl.assert_not_called()


class VolumeIdentity(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root/"相册"
        self.folder.mkdir()
        self.photo = self.folder/"小溪.png"
        Image.new("RGB", (113, 69), (47, 92, 37)).save(self.photo)
        self.catalog = Catalog(self.root/"data"/"library.sqlite3")
        env = patch.dict(os.environ, XDG_STATE_HOME=str(self.root/"state"))
        env.start()
        self.addCleanup(env.stop)
        boot = patch.object(scan, "volume", return_value="local-35-boot-a")
        self.legacy = boot.start()
        self.addCleanup(boot.stop)
        fs = patch.object(scan, "btrfs_identity", return_value="btrfs-a")
        self.filesystem = fs.start()
        self.addCleanup(fs.stop)

    def index(self):
        self.assertEqual(self.catalog.scan(self.folder, choices(1)).indexed, 1)
        row, = self.catalog.query()
        self.catalog.mark(row.id, favorite=True, rating=4)
        self.catalog.assign(row.id, "tag", self.catalog.collection("tag", "旅行", "#872553"), True)
        view = View([self.photo], zoom=2)
        win = SimpleNamespace(tabs=[view], view=view, saving=False, pending=False, editor=SimpleNamespace(busy=False))
        resume.save(resume.freeze([win]))
        return row.id

    def check_preserved(self, ident):
        self.assertEqual(self.catalog.scan(self.folder, choices(1)).indexed, 1)
        row, = self.catalog.query(include_offline=True)
        self.assertEqual((row.id, row.favorite, row.rating, row.revision, row.available), (ident, True, 4, 2, True))
        self.assertTrue(self.catalog.collections("tag", ident)[0]["selected"])
        ([view], _), = resume.restore()
        self.assertEqual((view.current, view.zoom, view.blocked), (self.photo, 2, {}))

    def check_unavailable(self, ident):
        self.assertEqual(self.catalog.probe()[0]["state"], "changed")
        with self.assertRaisesRegex(CatalogError, "LIB-VOLUME"):
            self.catalog.scan(self.folder, choices(1))
        self.assertFalse(self.catalog.query())
        offline, = self.catalog.query(favorite=True, include_offline=True)
        self.assertEqual((offline.id, offline.rating), (ident, 4))
        ([view], _), = resume.restore()
        self.assertEqual(view.blocked, {self.photo: "SG-CHANGED"})

    def test_reboot_preserves_btrfs_but_another_subvolume_does_not_inherit(self):
        ident = self.index()
        self.legacy.return_value = "local-42-boot-b"
        self.check_preserved(ident)
        self.legacy.assert_not_called()
        self.filesystem.return_value = "btrfs-snapshot"
        self.check_unavailable(ident)
        self.filesystem.return_value = "btrfs-a"
        self.check_preserved(ident)

    def test_only_same_boot_legacy_records_can_be_upgraded(self):
        self.filesystem.return_value = None
        ident = self.index()
        old = self.catalog.roots()[0]["token"]
        self.filesystem.return_value = "btrfs-a"
        self.assertEqual(self.catalog.probe()[0]["state"], "recheck")
        self.check_preserved(ident)
        self.assertNotEqual(old, self.catalog.roots()[0]["token"])
        ([view], _), = resume.restore()
        resume.save([dict(active=0, tabs=[dict(files=[(self.photo, view.stamps[self.photo])],
                                               index=0, zoom=2, dx=0, dy=0, part=0, lock=False)])])
        self.legacy.return_value = "local-42-boot-b"
        self.check_preserved(ident)

    def test_an_unproven_legacy_boot_never_adopts_a_path(self):
        self.filesystem.return_value = None
        ident = self.index()
        self.legacy.return_value = "local-42-boot-b"
        self.filesystem.return_value = "btrfs-a"
        self.check_unavailable(ident)

    def test_unprobed_entry_is_rechecked_before_reusing_the_same_stat_fields(self):
        self.index()
        item, = self.catalog.query()
        self.assertTrue(self.catalog.current(item))
        self.filesystem.return_value = "btrfs-another-subvolume"
        self.assertFalse(self.catalog.current(item))
        self.assertIsNone(self.catalog.find(self.photo, scan.identity(self.photo.stat())))
        with self.assertRaisesRegex(CatalogError, "LIB-CONFLICT"):
            self.catalog.organize(item, create=("album", "不会建立", ""))

    def test_renumbered_device_requires_rescan_and_preserves_marks(self):
        ident = self.index()
        with self.catalog.connect() as db:
            db.execute("UPDATE pictures SET version='9999999'||substr(version,instr(version,','))")
        self.assertEqual(self.catalog.probe()[0]["state"], "recheck")
        self.assertFalse(self.catalog.query())
        self.check_preserved(ident)
        self.assertEqual(self.catalog.probe()[0]["state"], "ready")

    def test_cancelled_legacy_upgrade_rolls_back_root_and_file_key_together(self):
        self.filesystem.return_value = None
        ident = self.index()
        self.filesystem.return_value = "btrfs-a"
        old = self.catalog.roots()
        with self.catalog.connect() as db:
            previous = db.execute("SELECT signature FROM pictures").fetchone()[0]
        # Abort in the write transaction after the root and picture have been updated.
        with patch("gallery.catalog.check", side_effect=[None, None, None, CatalogError("LIB-CANCEL")]), \
                self.assertRaisesRegex(CatalogError, "LIB-CANCEL"):
            self.catalog.scan(self.folder, choices(1))
        self.assertEqual(self.catalog.roots(), old)
        with self.catalog.connect() as db:
            self.assertEqual(db.execute("SELECT signature FROM pictures").fetchone()[0], previous)
        self.check_preserved(ident)

    def test_legacy_migration_refuses_same_bytes_in_a_new_file(self):
        self.filesystem.return_value = None
        ident = self.index()
        replacement = self.folder/"replacement"
        replacement.write_bytes(self.photo.read_bytes())
        replacement.replace(self.photo)
        self.filesystem.return_value = "btrfs-a"
        self.catalog.scan(self.folder, choices(1))
        new, = self.catalog.query()
        self.assertFalse(new.favorite or new.rating or new.id == ident)
        old, = self.catalog.query(include_offline=True, favorite=True)
        self.assertEqual((old.id, old.available), (ident, False))
        ([view], _), = resume.restore()
        self.assertEqual(view.blocked, {self.photo: "SG-CHANGED"})
