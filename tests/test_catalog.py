import hashlib
from pathlib import Path
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image

from gallery.catalog import Catalog, CatalogError
from gallery.formats import choices
from gallery.engine import identity


def photo(path, shade=0, exif=False):
    im = Image.new("RGB", (160, 96), (25+shade, 70, 132))
    im.paste((225, 145+shade, 120), (40, 0, 72, 96))
    if exif:
        tags = Image.Exif()
        tags[36867] = "2025:10:12 08:09:10"
        im.save(path, exif=tags)
    else:
        im.save(path)


class CatalogueTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.root = self.base/"私人 目录"
        self.root.mkdir()
        self.path = self.root/"相机 #001.png"
        self.db = self.base/"app"/"library.sqlite3"
        self.catalog = Catalog(self.db)
        photo(self.path, exif=True)

    def scan(self, **kw):
        return self.catalog.scan(self.root, choices(1), **kw)

    def test_no_implicit_creation_and_no_symlink_escape(self):
        outside = self.base/"external.png"
        photo(outside)
        (self.root/"linked.png").symlink_to(outside)
        sub = self.root/"child"
        sub.mkdir()
        photo(sub/"nested.png")
        (self.root/"link-dir").symlink_to(self.base, target_is_directory=True)
        (self.root/".hidden.png").write_bytes(outside.read_bytes())
        (self.root/"movie.mp4").write_bytes(b"invalid-video")
        self.assertEqual(self.catalog.roots(), [])
        self.assertEqual(self.catalog.query(), [])
        self.assertFalse(self.db.parent.exists())
        result = self.scan()
        self.assertEqual(result.indexed, 1)
        self.assertEqual([p.path for p in self.catalog.query()], [self.path])
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.scan(recursive=True).indexed, 2)
        self.assertEqual(len(self.catalog.query()), 2)
        self.assertEqual(self.scan(recursive=True).reused, 2)

    def test_catalog_uses_verified_kind_and_respects_later_format_changes(self):
        wrong = self.root/"renamed.jpg"
        wrong.write_bytes(self.path.read_bytes())
        self.assertEqual(self.scan().indexed, 2)
        self.assertEqual({p.kind for p in self.catalog.query()}, {"png"})
        self.assertEqual(len(self.catalog.duplicates()[0]), 1)
        disabled = self.catalog.scan(self.root, {"jpeg"})
        self.assertEqual((disabled.indexed, disabled.errors), (0, 1))
        self.assertEqual(self.catalog.query(), [])
        self.assertEqual(self.scan().indexed, 2)

    def test_exact_duplicate_requires_bytes_and_similarity_is_distinct(self):
        duplicate = self.root/"other.png"
        duplicate.write_bytes(self.path.read_bytes())
        near = self.root/"similar.png"
        photo(near, shade=6)
        self.scan()
        items = {p.path: p for p in self.catalog.query()}
        exact, similar = self.catalog.duplicates()
        self.assertEqual(len(exact), 1)
        self.assertEqual({p.path for p in exact[0]}, {self.path, duplicate})
        self.assertTrue(any(near in [p.path for p in group] for group in similar))
        self.assertTrue(all({p.path for p in group} != {self.path, duplicate} for group in similar))
        with patch("gallery.catalog.same_contents", return_value=False) as called:
            self.assertEqual(self.catalog.duplicates()[0], [])
            self.assertTrue(called.called)
        duplicate.write_bytes(near.read_bytes())
        self.assertEqual(self.catalog.duplicates()[0], [])
        self.assertTrue(all(p.exists() for p in items))

    def test_album_color_rating_search_and_persistence(self):
        second = self.root/"Other %.png"
        photo(second)
        original = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.scan()
        item = self.catalog.find(self.path, identity(self.path.stat()))
        self.assertIsNotNone(item)
        album = self.catalog.collection("album", "旅行十月")
        tag = self.catalog.collection("tag", "云层", "#6633aa")
        self.catalog.assign(item.id, "album", album, True)
        self.catalog.assign(item.id, "tag", tag, True)
        self.catalog.mark(item.id, favorite=True, rating=4)
        c = Catalog(self.db)
        hits = c.query(name="相机 #", taken="2025-10-12", album=album, tag=tag, favorite=True, rating=4)
        self.assertEqual([p.id for p in hits], [item.id])
        self.assertEqual((hits[0].rating, hits[0].favorite), (4, True))
        self.assertEqual(c.query(rating=5), [])
        self.assertEqual(c.query(taken="1999"), [])
        self.assertEqual(c.query(taken="2025:10:12 08:09")[0].id, item.id)
        self.assertEqual(c.query(name="oTHer %")[0].path, second)
        self.assertEqual(c.collections("tag", item.id)[0]["color"], "#6633aa")
        self.assertTrue(c.collections("album", item.id)[0]["selected"])
        c.assign(item.id, "album", album, False)
        c.assign(item.id, "tag", tag, False)
        self.assertEqual(c.query(album=album), [])
        self.assertEqual(c.query(tag=tag), [])
        for args in [("tag", "", "#aaeedd"), ("bad", "item"), ("tag", "item", "not a color")]:
            with self.assertRaises(CatalogError):
                c.collection(*args)
        with self.assertRaises(CatalogError):
            c.mark(item.id, rating=7)
        self.assertEqual(original, hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_conflict_does_not_overwrite_fresher_marks(self):
        self.scan()
        before, = self.catalog.query()
        self.catalog.mark(before.id, favorite=True, expected=before.revision)
        with self.assertRaisesRegex(CatalogError, "CONFLICT"):
            self.catalog.mark(before.id, favorite=False, expected=before.revision)
        self.assertTrue(self.catalog.query()[0].favorite)

    def test_scope_overlap_and_failed_database_are_not_silent_success(self):
        child = self.root/"child"
        child.mkdir()
        self.scan(recursive=True)
        with self.assertRaisesRegex(CatalogError, "OVERLAP"):
            self.catalog.scan(child, choices(1))
        with self.assertRaisesRegex(CatalogError, "SCOPE"):
            self.catalog.scan(Path("/"), choices(1))
        self.db.chmod(0o644)
        with self.assertRaisesRegex(CatalogError, "PRIVATE"):
            self.catalog.query()

    def test_root_offline_and_replacement_do_not_inherit(self):
        self.scan()
        original, = self.catalog.query()
        self.catalog.mark(original.id, favorite=True, rating=5)
        absent = self.base/"unplugged"
        self.root.rename(absent)
        with self.assertRaisesRegex(CatalogError, "OFFLINE"):
            self.scan()
        self.assertEqual(self.catalog.query(), [])
        self.assertTrue(self.catalog.query(include_offline=True)[0].favorite)
        self.root.mkdir()
        self.path.write_bytes((absent/self.path.name).read_bytes())
        with self.assertRaisesRegex(CatalogError, "VOLUME"):
            self.scan()
        self.assertIsNone(self.catalog.find(self.path, identity(self.path.stat())))
        self.root.rename(self.base/"other disk")
        absent.rename(self.root)
        self.scan()
        self.assertTrue(self.catalog.query()[0].favorite)
        replacement = self.root/"replacement"
        replacement.write_bytes(self.path.read_bytes())
        os.replace(replacement, self.path)
        self.assertIsNone(self.catalog.find(self.path, identity(self.path.stat())))
        self.scan()
        current, = self.catalog.query()
        self.assertNotEqual(original.id, current.id)
        self.assertFalse(current.favorite)
        self.assertEqual(current.rating, 0)
        self.assertEqual(len(self.catalog.query(include_offline=True)), 2)

    def test_rename_moves_marks_but_external_rewrite_creates_new_item(self):
        self.scan()
        item, = self.catalog.query()
        self.catalog.mark(item.id, rating=3)
        target = self.path.with_name("改名.png")
        self.path.rename(target)
        self.scan()
        current, = self.catalog.query()
        self.assertEqual((current.path, current.id, current.rating), (target, item.id, 3))
        photo(target, shade=20)
        self.scan()
        updated, = self.catalog.query()
        self.assertNotEqual(updated.id, item.id)
        self.assertEqual(updated.rating, 0)

    def test_cancel_and_bad_input_preserve_previous_index(self):
        self.scan()
        cancelled = threading.Event()
        cancelled.set()
        (self.root/"broken.png").write_bytes(b"bad")
        with self.assertRaisesRegex(CatalogError, "CANCEL"):
            self.scan(cancel=cancelled)
        self.assertEqual(len(self.catalog.query()), 1)
        result = self.scan()
        self.assertEqual((result.indexed, result.errors), (1, 1))
        self.assertEqual(len(self.catalog.query()), 1)
