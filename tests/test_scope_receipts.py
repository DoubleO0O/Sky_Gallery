"""Re-read synthetic snapshots and reject an unselected, replaced or mis-marked item."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import record_scope as reader
    import samples


class ScopeReceipts(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        samples.generate(self.root/"桌面试图")
        self.other = self.root/"未选择的目录"/"不可索引.png"
        self.other.parent.mkdir()
        Image.new("RGB", (140, 75), (240, 11, 14)).save(self.other)
        self.inputs, self.decoy = reader.samples(self.root)
        self.run_name = "scope-favorite-real-case"

    def snapshot(self, change=""):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
                PRAGMA user_version=1;
                CREATE TABLE roots(id, path, state, recursive, videos, generation);
                CREATE TABLE pictures(folder, rel, digest, size, present, kind, width, height, favorite, rating);
                CREATE TABLE collections(id);
                CREATE TABLE memberships(collection);
            """)
            db.execute("INSERT INTO roots VALUES(1, ?, 'ready', 0, 0, 1)",
                       (f"/runs/{self.run_name}/journey/桌面试图",))
            for i, item in enumerate(self.inputs):
                db.execute("INSERT INTO pictures VALUES(1, ?, ?, ?, 1, 'png', 960, 640, ?, 0)", (*item, int(i == 0)))
            db.executescript(change)
            return db.serialize()

    def test_catalogue_rejects_extra_offline_rows_wrong_marks_and_cross_run_paths(self):
        reader.catalogue(self.snapshot(), self.run_name, self.inputs, True)
        for change in (
            "INSERT INTO roots SELECT * FROM roots",
            "UPDATE roots SET generation=2",
            "UPDATE roots SET path='/runs/other/journey/桌面试图'",
            "UPDATE pictures SET rel='不可索引.png' WHERE favorite=0",
            "INSERT INTO pictures SELECT * FROM pictures LIMIT 1; UPDATE pictures SET present=0 WHERE rowid=3",
            "UPDATE pictures SET favorite=1-favorite",
            "UPDATE pictures SET digest='stale' WHERE favorite=1",
            "UPDATE pictures SET present=0",
            "INSERT INTO collections VALUES(1)",
            "ALTER TABLE pictures RENAME TO source; CREATE VIEW pictures AS SELECT * FROM source",
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                reader.catalogue(self.snapshot(change), self.run_name, self.inputs, True)

    def test_manual_selection_must_not_assign_a_favorite(self):
        reader.catalogue(self.snapshot("UPDATE pictures SET favorite=0"), self.run_name, self.inputs, False)
        with self.assertRaisesRegex(ValueError, "marks"):
            reader.catalogue(self.snapshot(), self.run_name, self.inputs, False)

    def test_reject_damaged_sources_and_redirects(self):
        self.other.write_bytes((self.root/"桌面试图"/next(iter(reader.SOURCES))).read_bytes())
        with self.assertRaises(ValueError):
            reader.samples(self.root)
        self.other.unlink()
        self.other.symlink_to(self.root/"桌面试图"/next(iter(reader.SOURCES)))
        with self.assertRaises(ValueError):
            reader.samples(self.root)

    def test_refusal_must_precede_fresh_selection_with_matching_files(self):
        modules = {"catalog": "c"*64}
        rows = {
            "setup": dict(event="setup", installed=True, modules=modules),
            "replaced": dict(event="replaced", roots=0, indexed=0, favorite=True, decoy=False,
                             errors=["LIB-SELECTION"], created=False),
            "selected-again": dict(event="selected-again", roots=1, indexed=2, favorites=1,
                                   originals=[p[1] for p in self.inputs], unselected=self.decoy),
        }
        reader.records(rows, modules, True, self.inputs, self.decoy)
        for label, change in [
            ("replaced", dict(roots=1, indexed=1, decoy=True)), ("replaced", dict(created=True)),
            ("replaced", dict(favorite=1)), ("replaced", dict(errors=["LIB-CONFLICT"])),
            ("selected-again", dict(favorites=True)), ("selected-again", dict(originals=[])),
            ("selected-again", dict(unselected="a"*64)), ("setup", dict(installed=False)),
            ("setup", dict(modules={})),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                reader.records({**rows, label: rows[label] | change}, modules, True, self.inputs, self.decoy)
