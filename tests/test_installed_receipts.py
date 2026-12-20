"""Do not accept a package manifest in place of the installed files and pacman ownership."""
from hashlib import sha256
import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from payloads import record
    from record_installed import check_listing, readback


class InstalledReceipts(unittest.TestCase):
    name = "usr/bin/sky-gallery"
    files = {"sky-gallery": {name: record(b"abc", 0o755, 0, 0)}}

    def fixture(self, folder, members):
        path = folder/"capture.tar"
        with tarfile.open(path, "w") as out:
            for attrs in members:
                entry = tarfile.TarInfo(attrs.get("name", self.name))
                entry.type = attrs.get("kind", tarfile.REGTYPE)
                entry.mode = attrs.get("mode", 0o755)
                entry.uid = attrs.get("uid", 0)
                entry.gid = attrs.get("gid", 0)
                data = attrs.get("data", b"abc")
                entry.size = len(data) if entry.isfile() else 0
                out.addfile(entry, io.BytesIO(data))
        return path

    def test_unexpected_or_changed_installed_bytes_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(readback(self.fixture(root, [{}]), self.files), self.files)
            path = root/"capture.tar"
            pin = sha256(path.read_bytes()).hexdigest()
            self.assertEqual(readback(path, self.files, pin), self.files)
            path.write_bytes(path.read_bytes()+bytes(512))
            with self.assertRaises(ValueError):
                readback(path, self.files, pin)
            for members in ([], [{}, {}], [{"name": "/"+self.name}], [{"name": "../"+self.name}],
                            [{"name": "usr/bin/other"}], [{"mode": 0o644}], [{"mode": 0o4755}],
                            [{"uid": 1000}], [{"gid": 1}], [{"kind": tarfile.SYMTYPE}],
                            [{"kind": tarfile.LNKTYPE}], [{"data": b"abd"}], [{"data": b"abcd"}]):
                with self.subTest(case=members), self.assertRaises(ValueError):
                    readback(self.fixture(root, members), self.files)
            link = root/"link.tar"
            link.symlink_to(self.fixture(root, [{}]))
            with self.assertRaises(ValueError):
                readback(link, self.files)

    def test_ownership_and_integrity_cover_the_same_paths(self):
        entries = ["/usr/", "/usr/bin/", "/"+self.name]
        clean = ["sky-gallery: 3 total files, 0 altered files"]
        owner = {"sky-gallery": entries}
        check_listing(self.files, clean, owner)
        for status in ([], clean*2, ["sky-gallery: 2 total files, 0 altered files"],
                       ["sky-gallery: 3 total files, 1 altered file"],
                       ["sky-gallery-extra: 3 total files, 0 altered files"]):
            with self.assertRaises(ValueError):
                check_listing(self.files, status, owner)
        for listing in ({}, {"sky-gallery": entries[:-1]}, {"sky-gallery": entries+entries[:1]},
                        {"sky-gallery": entries[:2]+["/usr/bin/unrelated"]},
                        owner | {"sky-gallery-extra": entries}):
            with self.assertRaises(ValueError):
                check_listing(self.files, clean, listing)

    def test_overlapping_ownership_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.fixture(Path(tmp), [{}])
            overlapping = self.files | {"sky-gallery-raster": self.files["sky-gallery"]}
            with self.assertRaises(ValueError):
                readback(path, overlapping)
