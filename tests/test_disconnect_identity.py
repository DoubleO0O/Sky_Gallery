"""A USB rescan must identify this run's album and its marked photo."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_disconnect import _usb_database


class UsbIdentity(unittest.TestCase):
    group = "usb-real-35a-r2"
    album = "/run/sg-test-stick/usb-real-35a-r2/相册"
    marked, photo = "a"*32, "b"*64

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name)/"photos.sqlite3"
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("CREATE TABLE roots(id INTEGER PRIMARY KEY, path TEXT, state TEXT, generation INTEGER)")
            db.execute("CREATE TABLE pictures(id TEXT, folder INTEGER, rel TEXT, digest TEXT, "
                       "rating INTEGER, favorite INTEGER, present INTEGER)")
            db.execute("INSERT INTO roots VALUES(7, ?, 'ready', 2)", (self.album,))
            db.execute("INSERT INTO pictures VALUES(?, 7, '外接照片.png', ?, 4, 1, 1)", (self.marked, self.photo))

    def check(self):
        _usb_database(self.database, self.group, self.marked, self.photo)

    def test_only_the_exact_mount_and_group_are_accepted(self):
        self.check()
        for path in (self.album.replace(self.group, "usb-real-34a"), self.album.replace("-r2", ""),
                     self.album.replace("/run/", "/mnt/"), self.album+"/", self.album+"/../相册"):
            with self.subTest(path=path):
                with closing(sqlite3.connect(self.database)) as db, db:
                    db.execute("UPDATE roots SET path=?", (path,))
                with self.assertRaisesRegex(ValueError, "USB root"):
                    self.check()

    def test_a_second_root_or_a_photo_from_another_root_is_rejected(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("INSERT INTO roots VALUES(8, ?, 'ready', 2)", (self.album,))
        with self.assertRaisesRegex(ValueError, "USB root"):
            self.check()
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("DELETE FROM roots WHERE id=7")
        with self.assertRaisesRegex(ValueError, "rescanned database"):
            self.check()
