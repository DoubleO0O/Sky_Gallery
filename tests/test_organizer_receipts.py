"""Reject misleading GTK records, changed picture data and partial catalogue commits."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from gallery.catalog import SCHEMA

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import record_organizer as reader
    import samples


class OrganizerReceipts(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run = "organizer-real-fixture"
        self.folder = Path(temp.name)/self.run/"journey"
        self.photos = self.folder/"桌面试图"
        self.manifest = samples.generate(self.photos)
        self.inputs = reader.samples(self.folder)
        self.stamp = dict(source="unit-test", version="fixture")
        self.modules = {key: sha256(key.encode()).hexdigest() for key in reader.MODULES}

    def snapshot(self, change=""):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO roots(id,path,token,state,generation) VALUES(1,?,?,'ready',1)",
                       (f"/runs/{self.run}/journey/桌面试图", "0"*64))
            for i, (name, digest, size) in enumerate(self.inputs):
                db.execute("""INSERT INTO pictures(id,folder,present,rel,folded,signature,version,digest,visual,taken,
                           kind,size,width,height,favorite,rating,revision)
                           VALUES(?,1,1,?,?,'',?,?,'0000000000000000ffffffff','','png',?,960,640,?,?,?)""",
                           ("ab"[i]*32, name, name.casefold(), f"1,{10+i},{size},2,2", digest, size,
                            *[(1, 4, 6), (0, 0, 0)][i]))
            db.executemany("INSERT INTO collections VALUES(?,?,?,?,?)",
                           [(1, "album", "远足", "远足", ""), (2, "tag", "青蓝", "青蓝", "#397acc")])
            db.executemany("INSERT INTO memberships VALUES(?,?)", [(1, "a"*32), (2, "a"*32)])
            db.executescript(change)
            return db.serialize()

    def steps(self):
        return {
            "setup": dict(installed=True, modules=self.modules),
            "created": dict(revision=2, selected=True, favorite=True),
            "readonly": dict(revision=2, selected=True, checked=True, code="LIB-DATABASE"),
            "aborted": dict(revision=2, tags=0, name="青蓝", code="LIB-DATABASE"),
            "concurrent": dict(revision=3, windows=2, rating=4, selected=True),
            "conflict": dict(revision=3, rating=4, selected=True, checked=True, name="青蓝", code="LIB-CONFLICT"),
            "retried": dict(revision=4, selected=False, checked=False, name="青蓝"),
            "restored": dict(revision=6, selected=True, tag=True, name="",
                             originals=[entry["sha256"] for entry in self.manifest]),
            "finished": dict(status=0),
        }

    def test_all_committed_marks_and_only_those_marks_must_survive(self):
        reader.catalogue(self.snapshot(), self.run, self.inputs)
        for sql in (
            "UPDATE pictures SET rating=0 WHERE favorite=1",
            "UPDATE pictures SET revision=5 WHERE favorite=1",
            "UPDATE pictures SET revision=2 WHERE favorite=0",
            "UPDATE pictures SET favorite=1-favorite",
            "UPDATE pictures SET digest='wrong' WHERE favorite=0",
            "UPDATE pictures SET present=0 WHERE favorite=0",
            "UPDATE pictures SET folded='wrong' WHERE favorite=1",
            "UPDATE collections SET color='#397acb' WHERE kind='tag'",
            "UPDATE collections SET name='其他' WHERE kind='album'",
            "INSERT INTO collections VALUES(3,'tag','未提交','未提交','#397acc')",
            "DELETE FROM memberships WHERE collection=2",
            "UPDATE memberships SET picture=(SELECT id FROM pictures WHERE favorite=0) WHERE collection=1",
            "INSERT INTO memberships SELECT 2,id FROM pictures WHERE favorite=0",
            "INSERT INTO memberships VALUES(3,'missing')",
        ):
            with self.subTest(change=sql), self.assertRaises(ValueError):
                reader.catalogue(self.snapshot(sql), self.run, self.inputs)

    def test_reject_offline_extras_foreign_roots_stale_triggers_and_damaged_snapshots(self):
        for sql in (
            "UPDATE roots SET path='/runs/other/journey/桌面试图'",
            "UPDATE roots SET path='/x/../runs/organizer-real-fixture/journey/桌面试图'",
            "UPDATE roots SET generation=2",
            "INSERT INTO roots(path,token,state) VALUES('/other','token','offline')",
            """INSERT INTO pictures SELECT 'third',folder,0,rel,folded,signature,version,digest,visual,taken,
               kind,size,width,height,favorite,rating,revision FROM pictures LIMIT 1""",
            "CREATE TRIGGER reject BEFORE INSERT ON memberships BEGIN SELECT RAISE(ABORT,'test'); END",
            "ALTER TABLE pictures RENAME TO old; CREATE VIEW pictures AS SELECT * FROM old",
            "PRAGMA user_version=2",
        ):
            with self.subTest(change=sql), self.assertRaises(ValueError):
                reader.catalogue(self.snapshot(sql), self.run, self.inputs)
        data = self.snapshot()
        for raw in (b"not a database", data[:-1], data+b"extra", data[:100]+bytes(len(data)-100)):
            with self.subTest(length=len(raw)), self.assertRaises(ValueError):
                reader.catalogue(raw, self.run, self.inputs)

    def test_refusal_restore_then_retry_must_be_measured_in_that_order(self):
        rows = {event: dict(event=event, **values) for event, values in self.steps().items()}
        reader.records(rows, self.modules, self.inputs)
        for key, edits in (
            ("setup", dict(installed=False)), ("setup", dict(modules={})),
            ("created", dict(favorite=1)), ("readonly", dict(checked=False)), ("readonly", dict(revision=3)),
            ("aborted", dict(name="")), ("aborted", dict(tags=1)), ("aborted", dict(code="LIB-EXISTS")),
            ("concurrent", dict(windows=1)), ("conflict", dict(selected=False)), ("conflict", dict(revision=4)),
            ("conflict", dict(name="")), ("conflict", dict(rating=0)), ("retried", dict(checked=0)),
            ("retried", dict(selected=True)), ("restored", dict(tag=False)), ("restored", dict(originals=[])),
        ):
            with self.subTest(step=key, edits=edits), self.assertRaises(ValueError):
                reader.records(rows | {key: rows[key] | edits}, self.modules, self.inputs)

    def test_manifest_cannot_authorize_an_edited_original_or_redirect(self):
        manifest = self.photos/"样本.json"
        manifest.write_text("[]")
        with self.assertRaisesRegex(ValueError, "manifest"):
            reader.samples(self.folder)
        first = self.photos/self.inputs[0][0]
        with Image.open(first) as image:
            image.load()
            image.putpixel((0, 0), (0, 0, 0))
            image.save(first)
        self.manifest[0]["sha256"] = sha256(first.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(self.manifest))
        with self.assertRaisesRegex(ValueError, "pixels"):
            reader.samples(self.folder)
        other = self.folder/"moved.png"
        first.rename(other)
        first.symlink_to(other)
        with self.assertRaises(ValueError):
            reader.samples(self.folder)

    def fixture(self):
        # This isolated synthetic directory exercises the reader below the
        # package audit. It has no real package identity or qualification path.
        root = self.folder.parent
        (root/"versions.txt").write_text("gtk4 test\nsway test\npython-pillow test\nbubblewrap test\n1000\n")
        (root/"outputs.json").write_text(json.dumps([dict(name="HEADLESS-fixture", active=True,
                                                          rect=dict(width=1920, height=1080))]))
        (self.folder/"installed.json").write_text(json.dumps(self.stamp))
        steps = self.steps()
        with Image.open(self.photos/self.inputs[0][0]) as source:
            for i, shot in enumerate(reader.SHOTS):
                screen = Image.new("RGB", (1920, 1080), (i*10, 15, 20))
                screen.paste(source, (480, 234))
                path = self.folder/(shot+".png")
                screen.save(path)
                steps[shot] = dict(screenshot=sha256(path.read_bytes()).hexdigest())
        order = ("setup", "created", "readonly", "01-readonly", "aborted", "02-aborted", "concurrent", "conflict",
                 "03-conflict", "retried", "restored", "04-restored", "finished")
        events = [dict(event=key, **steps[key]) for key in order]
        (self.folder/"events.json").write_text(json.dumps(events))
        (root/"test.log").write_text("".join(json.dumps(row)+"\n" for row in events))
        data = self.folder/"XDG_DATA_HOME"/"sky-gallery"
        data.mkdir(parents=True)
        (data/"library.sqlite3").write_bytes(self.snapshot())
        return events, data

    def test_receipt_stream_screens_and_final_database_are_bound_together(self):
        events, data = self.fixture()

        def verify():
            reader.check_organizer(self.folder, self.stamp, self.modules)

        verify()
        with self.assertRaisesRegex(ValueError, "candidate"):
            reader.check_organizer(self.folder, self.stamp | {"version": "other"}, self.modules)
        event_file = self.folder/"events.json"
        event_file.write_text(json.dumps([*events[:7], events[9], *events[8:]]))
        with self.assertRaisesRegex(ValueError, "reordered"):
            verify()
        event_file.write_text(json.dumps(events))
        log = self.folder.parent/"test.log"
        previous = log.read_bytes()
        log.write_bytes(previous.replace(b"LIB-CONFLICT", b"LIB-EXISTS"))
        with self.assertRaisesRegex(ValueError, "log"):
            verify()
        log.write_bytes(previous)
        path = self.folder/"03-conflict.png"
        shot = path.read_bytes()
        path.write_bytes((self.folder/"02-aborted.png").read_bytes())
        with self.assertRaisesRegex(ValueError, "screenshot"):
            verify()
        path.write_bytes(shot)
        (data/"library.sqlite3-wal").write_bytes(b"pending")
        with self.assertRaisesRegex(ValueError, "sidecar"):
            verify()
