import hashlib
from pathlib import Path
import os
import subprocess
import sys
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

    def test_approval_cannot_be_reused_after_replacing_the_chosen_folder(self):
        from gallery.catalog_scan import DirectoryChoice
        for favorite in (None, (self.path, identity(self.path.stat()))):
            selected = DirectoryChoice(self.root, favorite)
            old = self.base/"selected"
            self.root.rename(old)
            self.root.mkdir()
            photo(self.path, shade=30)
            try:
                with patch("gallery.catalog.enumerate_files") as listing:
                    with self.assertRaisesRegex(CatalogError, "LIB-SELECTION"):
                        self.scan(selection=selected)
                    listing.assert_not_called()
                self.assertFalse(self.db.exists())
                self.assertEqual(self.catalog.roots(), [])
            finally:
                self.path.unlink()
                self.root.rmdir()
                old.rename(self.root)
        self.scan(selection=DirectoryChoice(self.root))
        self.assertEqual([r.path for r in self.catalog.query()], [self.path])

    def test_first_favorite_requires_the_viewed_file_before_any_indexing(self):
        from gallery.catalog_scan import DirectoryChoice
        old = self.path, identity(self.path.stat())
        selected = DirectoryChoice(self.root, old)
        other = self.root/"other.png"
        photo(other)
        other.replace(self.path)
        with self.assertRaisesRegex(CatalogError, "LIB-SELECTION"):
            DirectoryChoice(self.root, old)
        with self.assertRaisesRegex(CatalogError, "LIB-SELECTION"):
            self.scan(selection=selected)
        self.assertFalse(self.db.exists())

    def test_replacing_the_folder_at_last_scan_update_rolls_back_a_new_registration(self):
        from gallery.catalog_scan import DirectoryChoice
        selected = DirectoryChoice(self.root)

        def replace(*_):
            self.root.rename(self.base/"former")
            self.root.mkdir()
            photo(self.path)

        with self.assertRaisesRegex(CatalogError, "LIB-SELECTION"):
            self.scan(selection=selected, report=replace)
        self.assertEqual(self.catalog.roots(), [])
        self.assertEqual(self.catalog.query(include_offline=True), [])

    def test_scan_cannot_cross_a_remount_of_the_same_inode(self):
        from gallery.catalog_scan import DirectoryChoice
        selected = DirectoryChoice(self.root)
        with patch("gallery.atomic.mount_id", side_effect=["17", "18"]):
            with self.assertRaisesRegex(CatalogError, "LIB-SELECTION"):
                self.scan(selection=selected)
        self.assertFalse(self.db.exists())

    def test_swap_during_database_insert_rolls_back_the_whole_first_scan(self):
        from gallery.catalog_scan import DirectoryChoice
        import uuid
        selected = DirectoryChoice(self.root)
        next_id = uuid.uuid4()

        def swap():
            self.root.rename(self.base/"original")
            self.root.mkdir()
            return next_id

        with patch("gallery.catalog.uuid.uuid4", side_effect=swap):
            with self.assertRaisesRegex(CatalogError, "LIB-SELECTION"):
                self.scan(selection=selected)
        self.assertEqual(self.catalog.roots(), [])
        self.assertEqual(self.catalog.query(include_offline=True), [])

    def test_linked_data_home_never_creates_a_database_or_parent(self):
        target = self.base/"elsewhere"
        target.mkdir()
        link = self.base/"data"
        link.symlink_to(target, target_is_directory=True)
        with patch.dict(os.environ, {"XDG_DATA_HOME": str(link)}):
            with self.assertRaisesRegex(CatalogError, "LIB-PRIVATE"):
                Catalog().scan(self.root, choices(1))
        self.assertEqual(list(target.iterdir()), [])

    def test_sqlite_must_not_touch_linked_or_nonregular_sidecars(self):
        self.scan()
        item = self.catalog.query()[0]
        self.catalog.mark(item.id, favorite=True, rating=4)
        before = self.db.read_bytes()
        for suffix in ("-journal", "-wal", "-shm"):
            for kind in ("symlink", "hardlink", "fifo", "public"):
                with self.subTest(name=suffix, kind=kind):
                    other = self.base/(suffix+kind)
                    other.write_bytes(b"unrelated private data")
                    other.chmod(0o600)
                    name = self.db.with_name(self.db.name+suffix)
                    if kind == "symlink":
                        name.symlink_to(other)
                    elif kind == "hardlink":
                        name.hardlink_to(other)
                    elif kind == "fifo":
                        os.mkfifo(name, 0o600)
                    else:
                        name.write_bytes(b"public")
                        name.chmod(0o644)
                    identity = name.lstat()
                    try:
                        with self.assertRaisesRegex(CatalogError, "LIB-PRIVATE"):
                            self.catalog.mark(item.id, favorite=False, rating=1)
                        self.assertTrue(os.path.samestat(name.lstat(), identity))
                        self.assertEqual(other.read_bytes(), b"unrelated private data")
                        self.assertEqual(self.db.read_bytes(), before)
                    finally:
                        name.unlink(missing_ok=True)
        result = self.catalog.query()[0]
        self.assertEqual((result.favorite, result.rating), (True, 4))

    def test_orphan_journal_cannot_be_applied_to_a_new_database(self):
        self.db.parent.mkdir(mode=0o700)
        journal = self.db.with_name(self.db.name+"-journal")
        journal.write_bytes(b"unknown pending transaction")
        journal.chmod(0o600)
        with self.assertRaisesRegex(CatalogError, "LIB-PRIVATE"):
            self.scan()
        self.assertFalse(self.db.exists())
        self.assertEqual(journal.read_bytes(), b"unknown pending transaction")

    def test_sqlite_auxiliary_file_changed_just_before_open_is_not_written(self):
        import sqlite3
        self.scan()
        before = self.db.read_bytes()
        other = self.base/"separate"
        other.write_bytes(b"protected file")
        other.chmod(0o600)
        name = self.db.with_name(self.db.name+"-wal")
        connect = sqlite3.connect

        def replace(*args, **kwargs):
            name.hardlink_to(other)
            return connect(*args, **kwargs)

        with patch.object(sqlite3, "connect", replace), self.assertRaisesRegex(CatalogError, "LIB-PRIVATE"):
            self.catalog.roots()
        self.assertEqual(other.read_bytes(), b"protected file")
        self.assertTrue(name.samefile(other))
        self.assertEqual(self.db.read_bytes(), before)

    def test_sidecar_inserted_between_open_and_first_update_stops_the_write(self):
        self.scan()
        before = self.db.read_bytes()
        other = self.base/"independent"
        other.write_bytes(b"another file")
        other.chmod(0o600)
        name = self.db.with_name(self.db.name+"-journal")
        with self.assertRaisesRegex(CatalogError, "LIB-PRIVATE"):
            with self.catalog.connect() as db:
                name.hardlink_to(other)
                db.execute("UPDATE roots SET state='changed'")
        self.assertTrue(name.samefile(other))
        self.assertEqual(other.read_bytes(), b"another file")
        self.assertEqual(self.db.read_bytes(), before)

    def test_swapping_in_a_copy_during_enumeration_does_not_update_the_new_catalogue(self):
        import gallery.catalog as library
        self.scan()
        saved = self.db.with_name("saved.sqlite3")
        photo(self.root/"extra.png")
        enumerate_files = library.enumerate_files

        def after_scan(*args):
            result = enumerate_files(*args)
            self.db.rename(saved)
            self.db.write_bytes(saved.read_bytes())
            self.db.chmod(0o600)
            return result

        with patch.object(library, "enumerate_files", after_scan), self.assertRaisesRegex(CatalogError, "LIB-PRIVATE"):
            self.scan()
        self.assertEqual(self.db.read_bytes(), saved.read_bytes())
        self.assertEqual(len(self.catalog.query()), 1)
        self.assertEqual(len(Catalog(saved).query()), 1)
        self.assertEqual(self.scan().indexed, 2)

    def test_scan_lock_is_held_across_enumeration_and_released_on_failure(self):
        from gallery import catalog_db
        self.scan()
        with catalog_db.scan_lock(self.db):
            with self.assertRaisesRegex(CatalogError, "LIB-BUSY"):
                self.scan()
            self.assertEqual(len(self.catalog.query()), 1)
        self.assertEqual(self.scan().indexed, 1)

    def test_real_hot_journal_and_wal_recover_the_last_committed_marks(self):
        self.scan()
        item = self.catalog.query()[0]
        self.catalog.mark(item.id, favorite=True, rating=4)
        writer = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
mode = sys.argv[2]
assert db.execute("PRAGMA journal_mode="+mode).fetchone()[0].upper() == mode
db.execute("PRAGMA synchronous=FULL")
db.execute("PRAGMA cache_size=3")
if mode == 'WAL':
    db.execute("UPDATE pictures SET rating=5")
    db.commit()
db.execute("BEGIN IMMEDIATE")
db.execute("UPDATE pictures SET favorite=0, rating=1")
db.execute("CREATE TABLE incomplete(block BLOB)")
db.executemany("INSERT INTO incomplete VALUES(zeroblob(16384))", [()]*24)
os._exit(77)
"""
        for mode, suffix, rating in (("DELETE", "-journal", 4), ("WAL", "-wal", 5)):
            with self.subTest(mode=mode):
                proc = subprocess.run([sys.executable, "-IB", "-c", writer, self.db, mode], timeout=15)
                self.assertEqual(proc.returncode, 77)
                self.assertGreater(self.db.with_name(self.db.name+suffix).stat().st_size, 512)
                restored, = self.catalog.query()
                self.assertEqual((restored.id, restored.favorite, restored.rating), (item.id, True, rating))
                with self.catalog.connect() as db:
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='incomplete'").fetchall())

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

    def test_organizer_compares_the_displayed_revision_and_never_replays_a_stale_click(self):
        self.scan()
        first, = self.catalog.query()
        first, groups = self.catalog.organize(first, create=("album", "旅行", ""))
        album = groups["album"][0]["id"]
        second = Catalog(self.db)
        old, _ = second.organize(first)
        self.catalog.mark(first.id, favorite=True, expected=first.revision)
        for request in (dict(change=("album", album, False)), dict(create=("tag", "蓝", "#0011ff"))):
            with self.assertRaisesRegex(CatalogError, "LIB-CONFLICT"):
                second.organize(old, **request)
        refreshed, groups = second.organize(old)
        self.assertEqual((refreshed.revision, refreshed.favorite, groups["tag"]), (2, True, []))
        self.assertEqual(groups["album"][0]["selected"], 1)
        saved, groups = second.organize(refreshed, change=("album", album, False))
        self.assertEqual((saved.revision, groups["album"][0]["selected"]), (3, 0))
        unchanged, _ = second.organize(saved, change=("album", album, False))
        self.assertEqual(saved, unchanged)
        restored, _ = second.organize(saved, change=("album", album, True))
        self.assertEqual(restored.revision, 4)
        self.catalog.assign(saved.id, "album", album, True)
        self.assertEqual(self.catalog.query(), [restored])

    def test_organizer_rolls_back_new_collection_when_membership_cannot_be_saved(self):
        self.scan()
        before, = self.catalog.query()
        with self.catalog.connect() as db:
            db.execute("""CREATE TRIGGER reject_membership BEFORE INSERT ON memberships
                          BEGIN SELECT RAISE(ABORT,'test'); END""")
        for request in (("tag", "青色", "#115588"), ("album", "周末", "")):
            with self.assertRaisesRegex(CatalogError, "LIB-DATABASE"):
                self.catalog.organize(before, create=request)
        self.assertEqual(Catalog(self.db).organize(before), (before, {"album": [], "tag": []}))
        with self.catalog.connect() as db:
            db.execute("DROP TRIGGER reject_membership")
        after, groups = self.catalog.organize(before, create=("tag", "青色", "#115588"))
        self.assertEqual((after.revision, groups["tag"][0]["selected"]), (1, 1))
        with self.assertRaisesRegex(CatalogError, "LIB-EXISTS"):
            self.catalog.organize(after, create=("tag", " 青色 ", "#123456"))
        self.assertEqual(Catalog(self.db).organize(after), (after, groups))

    def test_organizer_rejects_late_replacement_or_offline_record_without_partial_changes(self):
        self.scan()
        before, = self.catalog.query()
        with patch.object(self.catalog, "current", side_effect=[True, False]):
            with self.assertRaisesRegex(CatalogError, "LIB-CONFLICT"):
                self.catalog.organize(before, create=("album", "周末", ""))
        self.assertEqual(self.catalog.organize(before), (before, {"album": [], "tag": []}))
        self.catalog._state(self.root, "offline")
        with self.assertRaisesRegex(CatalogError, "LIB-CONFLICT"):
            self.catalog.organize(before, create=("album", "周末", ""))
        self.assertFalse(self.catalog.collections("album"))
        self.scan()
        self.path.rename(self.root/"原始.png")
        photo(self.path, shade=33)
        self.scan()
        with self.assertRaisesRegex(CatalogError, "LIB-CONFLICT"):
            self.catalog.organize(before, create=("album", "周末", ""))
        self.assertFalse(self.catalog.collections("album"))
        self.assertTrue(all(row.revision == 0 for row in self.catalog.query(include_offline=True)))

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

    def test_separate_nested_root_is_never_reimported_by_parent(self):
        child = self.root/"outer"/"volume"
        child.mkdir(parents=True)
        nested = child/"独立.png"
        photo(nested)
        self.catalog.scan(child, choices(1))
        with self.assertRaisesRegex(CatalogError, "LIB-OVERLAP"):
            self.scan(recursive=True)
        with patch("gallery.catalog.require_separate_root") as proof:
            self.assertEqual(self.scan(recursive=True).indexed, 1)
            self.assertEqual(proof.call_count, 2)
        self.assertEqual({r.path for r in self.catalog.query()}, {self.path, nested})
        child.rename(self.base/"unmounted")
        child.mkdir()
        photo(child/"不在原卷.png")
        self.catalog.probe()
        self.assertEqual(self.scan(recursive=True).indexed, 1)
        self.assertEqual([r.path for r in self.catalog.query()], [self.path])
        with self.assertRaisesRegex(CatalogError, "LIB-VOLUME"):
            self.catalog.scan(child, choices(1))

    def test_new_nested_scope_must_remain_separate_until_commit(self):
        child = self.root/"volume"
        child.mkdir()
        self.scan(recursive=True)
        photo(child/"新图.png")
        original = self.catalog.roots()
        with patch("gallery.catalog.require_separate_root", side_effect=[None, CatalogError("LIB-OVERLAP")]), \
                self.assertRaisesRegex(CatalogError, "LIB-OVERLAP"):
            self.catalog.scan(child, choices(1))
        self.assertEqual(self.catalog.roots(), original)
        with patch("gallery.catalog.require_separate_root"):
            self.assertEqual(self.catalog.scan(child, choices(1)).indexed, 1)
        self.assertEqual(self.scan(recursive=True).indexed, 1)
        self.assertEqual(len(self.catalog.query()), 2)

    def test_registered_child_replaced_by_file_remains_out_of_scope(self):
        child = self.root/"volume.png"
        child.mkdir()
        self.catalog.scan(child, choices(1))
        with patch("gallery.catalog.require_separate_root"):
            self.scan(recursive=True)
        child.rmdir()
        photo(child)
        self.assertEqual(self.scan(recursive=True).indexed, 1)
        self.assertEqual([row.path for row in self.catalog.query()], [self.path])

    def test_registering_volume_over_local_photos_retires_only_the_covered_parent_entries(self):
        child = self.root/"照片%_"
        sibling = self.root/"照片%_旧"
        child.mkdir()
        sibling.mkdir()
        original = child/"首张.png"
        special = child/os.fsdecode(b"other-\xff.png")
        untouched = sibling/"未遮挡.png"
        for i, p in enumerate((original, special, untouched)):
            photo(p, shade=i)
        self.scan(recursive=True)
        old = {v.path: v.id for v in self.catalog.query()}
        self.catalog.mark(old[original], favorite=True, rating=4)
        child.rename(self.base/"covered")
        child.mkdir()
        photo(original)
        with patch("gallery.catalog.require_separate_root"):
            result = self.catalog.scan(child, choices(1))
        self.assertEqual(result.indexed, 1)
        current = self.catalog.query()
        self.assertCountEqual([r.path for r in current], [original, self.path, untouched])
        replacement, = [r for r in current if r.path == original]
        self.assertNotEqual(replacement.id, old[original])
        self.assertFalse(replacement.favorite)
        retained = {v.id: v for v in self.catalog.query(include_offline=True)}
        self.assertFalse(retained[old[original]].available)
        self.assertFalse(retained[old[special]].available)
        self.assertTrue(retained[old[untouched]].available)
        self.assertEqual((retained[old[original]].favorite, retained[old[original]].rating), (True, 4))

    def test_failed_child_registration_restores_parent_index_and_generation(self):
        child = self.root/"child"
        child.mkdir()
        photo(child/"sample.png")
        self.scan(recursive=True)
        before = self.catalog.roots(), self.catalog.query()
        with self.catalog.connect() as db:
            db.execute("""CREATE TRIGGER reject_child BEFORE INSERT ON pictures WHEN NEW.folder=2
                          BEGIN SELECT RAISE(ABORT,'test'); END""")
        with patch("gallery.catalog.require_separate_root"), self.assertRaisesRegex(CatalogError, "LIB-DATABASE"):
            self.catalog.scan(child, choices(1))
        self.assertEqual((self.catalog.roots(), self.catalog.query()), before)

    def test_direct_photo_replaced_by_subdirectory_cannot_belong_to_both_scopes(self):
        self.scan()
        old, = self.catalog.query()
        self.path.rename(self.base/"prior")
        self.path.mkdir()
        photo(self.path/"nested.png")
        self.catalog.scan(self.path, choices(1))
        self.assertEqual([r.path for r in self.catalog.query()], [self.path/"nested.png"])
        self.path.rename(self.base/"moved")
        photo(self.path)
        self.catalog.probe()
        self.assertEqual(self.scan().indexed, 0)
        self.assertFalse(self.catalog.query())
        self.assertIn(old.id, [r.id for r in self.catalog.query(include_offline=True)])

    def test_replaced_first_root_reports_volume_change_with_multiple_roots(self):
        self.scan()
        second = self.base/"另一个目录"
        second.mkdir()
        photo(second/"另一张.png")
        self.catalog.scan(second, choices(1))
        self.root.rename(self.base/"detached")
        self.root.mkdir()
        photo(self.path)
        with self.assertRaisesRegex(CatalogError, "LIB-VOLUME"):
            self.scan()
        self.assertEqual({r["path"]: r["state"] for r in self.catalog.roots()},
                         {str(self.root): "changed", str(second): "ready"})
        self.assertEqual([r.path for r in self.catalog.query()], [second/"另一张.png"])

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

    def test_ambiguous_rename_never_gives_the_first_hard_link_private_marks(self):
        self.scan()
        old, = self.catalog.query()
        album = self.catalog.collection("album", "私人相册")
        tag = self.catalog.collection("tag", "待整理", "#123456")
        for kind, collection in (("album", album), ("tag", tag)):
            self.catalog.assign(old.id, kind, collection, True)
        self.catalog.mark(old.id, favorite=True, rating=5)
        renamed = self.root/"y.png"
        alias = self.root/"a.png"
        self.path.rename(renamed)
        alias.hardlink_to(renamed)

        for _ in range(2):
            self.scan()
            live = self.catalog.query()
            self.assertEqual({row.path for row in live}, {renamed, alias})
            self.assertTrue(all(row.id != old.id and not row.rating and not row.favorite for row in live))
            self.assertEqual(self.catalog.query(album=album), [])
            self.assertEqual(self.catalog.query(tag=tag), [])
            preserved, = self.catalog.query(include_offline=True, favorite=True, album=album, tag=tag)
            self.assertEqual((preserved.id, preserved.path, preserved.rating, preserved.available),
                             (old.id, self.path, 5, False))
        renamed.rename(self.path)
        self.scan()
        original, = self.catalog.query(favorite=True, album=album, tag=tag)
        self.assertEqual((original.id, original.path, original.rating), (old.id, self.path, 5))

    def test_linking_an_existing_picture_keeps_marks_only_on_its_original_path(self):
        self.scan()
        old, = self.catalog.query()
        self.catalog.mark(old.id, favorite=True, rating=3)
        (self.root/"a.png").hardlink_to(self.path)
        self.scan()
        marked, = self.catalog.query(favorite=True)
        self.assertEqual((marked.id, marked.path, marked.rating), (old.id, self.path, 3))
        self.assertEqual(len(self.catalog.query()), 2)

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
