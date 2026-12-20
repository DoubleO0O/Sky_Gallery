"""Synthetic evidence adversaries, below the package audit and never credited as desktop runs."""
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import sqlite3
import struct
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from gallery.catalog import SCHEMA

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import record_volume as reader
    import samples


def digest(data):
    return sha256(data).hexdigest()


class VolumeReceipts(TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name).resolve()
        self.run = "fixture"
        self.stamp = dict(source="private-synthetic-fixture", version="unit-test")
        self.modules = {name: digest(name.encode()) for name in reader.MODULES}
        self.folders = {phase: self.base/f"volume-{phase}-real-fixture"/"journey" for phase in ("save", "restore")}
        for folder in self.folders.values():
            samples.generate(folder/"桌面试图")
        self.inputs = reader.samples(self.folders["save"])
        self.visuals = ["0890688c8d0a9269555067ff", "0090688c8d0a9269346967ff"]
        self.folder = PurePosixPath("/", "home", "test", "runs", "volume-profile-fixture", "桌面试图")
        self.ids = [str(i)*32 for i in range(1, 4)]
        self.fs = dict(fsid="af"*16, tree=257, uuid="91"*16)
        volume = "btrfs-"+digest(struct.pack("<16sQ16s", bytes.fromhex(self.fs["fsid"]), 257,
                                             bytes.fromhex(self.fs["uuid"])))
        self.birth = "1700000001.000000015"
        self.token, *self.signatures = [digest(f"{volume}:{ino}:{self.birth}".encode()) for ino in range(800, 804)]
        self.saved = self.events("save", 43, "1")
        self.restored = self.events("restore", 51, "2")
        self.restored["replaced"] = dict(event="replaced", before=deepcopy(self.restored["setup"]["files"][0]),
                                         after=self.file(51, 2), digest=self.inputs[0][1])
        files = [[str(self.folder/src[0]), self.file(43, i)["version"], self.signatures[i]]
                 for i, src in enumerate(self.inputs)]
        self.tab = dict(files=files, index=1, part=0, zoom=1, dx=0.0, dy=0.0, lock=False)
        self.session = self.browsing()

    def file(self, dev, i):
        return dict(birth=self.birth, version=f"{dev},{801+i},{self.inputs[i % 2][2]},1700000001000000015,1700000001000000021")

    def events(self, phase, dev, boot):
        rows = {event: dict(event=event) for event in reader.ORDER[phase]}
        rows["finished"]["status"] = 0
        rows["setup"].update(phase=phase, boot=boot*8+"-"+(boot*4+"-")*3+boot*12, modules=self.modules.copy(),
                             volume=self.fs.copy(), root=dict(ino=800, birth=self.birth),
                             files=[self.file(dev, i) for i in range(2)], originals=[src[1] for src in self.inputs])
        for step in reader.STEPS[phase]:
            rows[step].update(index=int(step == "saved"), keys=reader.KEYS[step].copy(),
                              ids=[self.ids[2 if step == "rejected" else 0], self.ids[1]],
                              blocked="SG-CHANGED" if step == "rejected" else "")
        return rows

    def browsing(self, **changed):
        return json.dumps(dict(schema=1, windows=[dict(active=0, tabs=[self.tab | changed])])).encode()

    def db(self, generation, change=""):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO roots VALUES(1,?,?,'ready',0,0,?)", (str(self.folder), self.token, generation))
            for i in range(3 if generation == 3 else 2):
                name, pin, size = self.inputs[i % 2]
                db.execute("""INSERT INTO pictures VALUES(?,1,?,?,?,?,?,?,?,'','png',?,960,640,?,?,?)""",
                           (self.ids[i], int(generation != 3 or i != 0), name, name.casefold(), self.signatures[i],
                            self.file(43 if generation == 1 else 51, i)["version"], pin, self.visuals[i % 2],
                            size, int(i == 0), 4 if not i else 0, 3 if not i else 0))
            db.execute("INSERT INTO collections VALUES(1,'tag','Btrfs33','btrfs33','#397acc')")
            db.execute("INSERT INTO memberships VALUES(1,?)", (self.ids[0],))
            db.executescript(change)
            return db.serialize()

    def joined(self, *, generation=0, change="", session=None):
        snapshots = {step: (reader.tables(self.db(i, change if generation == i else "")),
                            self.session if session is None else session)
                     for i, step in enumerate(("saved", "rescanned", "rejected"), 1)}
        reader.reconcile(self.run, self.saved, self.restored, self.inputs, self.visuals,
                         self.token, self.signatures, snapshots)

    def test_independent_statx_key_and_little_endian_tree_id_allow_device_renumbering(self):
        def pair(rows):
            return reader.pair(self.saved, rows, self.modules, self.inputs)

        self.assertEqual(pair(self.restored), (self.token, self.signatures))
        for key, value in (
                ("boot", self.saved["setup"]["boot"]), ("boot", "00000000-0000-0000-0000-000000000000"),
                ("modules", {}), ("root", dict(ino=True, birth=self.birth)), ("phase", "save"),
                ("volume", self.fs | {"tree": True}), ("volume", self.fs | {"fsid": "0"*32}),
                ("volume", self.fs | {"uuid": "ab"*16}), ("volume", self.fs | {"tree": 258}),
                ("files", [self.file(51, 0), self.file(43, 1)]), ("files", [self.file(51, 0)]),
                ("files", [self.file(51, 0), self.file(51, 1) | {"birth": "1700000001.000000017"}])):
            broken = deepcopy(self.restored)
            broken["setup"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                pair(broken)
        for key, value in (("after", self.file(51, 0)), ("after", self.file(44, 2)),
                           ("before", self.file(43, 0)), ("digest", self.inputs[1][1])):
            broken = deepcopy(self.restored)
            broken["replaced"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                pair(broken)

    def test_all_three_catalogues_include_exact_keys_rows_revisions_and_memberships(self):
        self.joined()
        for generation, change in (
            (1, "UPDATE roots SET token='boot-local'"), (1, "UPDATE pictures SET signature='old-key'"),
            (1, "UPDATE roots SET path=replace(path,'volume-profile-fixture','other')"),
            (1, "UPDATE roots SET path=replace(path,'runs','x/../runs')"),
            (2, "UPDATE roots SET generation=1"), (2, "UPDATE pictures SET revision=7 WHERE favorite=1"),
            (2, "UPDATE pictures SET rating=0"), (2, "UPDATE pictures SET digest='fake' WHERE favorite=0"),
            (2, "UPDATE pictures SET version=replace(version,'51,','43,')"),
            (2, "INSERT INTO collections VALUES(2,'tag','extra','extra','#397acc')"),
            (2, "INSERT INTO roots VALUES(2,'/second','x','offline',0,0,1)"),
            (2, "CREATE TRIGGER leftover BEFORE INSERT ON pictures BEGIN SELECT 1; END"),
            (2, "ALTER TABLE pictures RENAME TO other; CREATE VIEW pictures AS SELECT * FROM other"),
            (2, "PRAGMA user_version=2"),
            (3, "DELETE FROM memberships"), (3, "UPDATE pictures SET favorite=1 WHERE present=1"),
            (3, "UPDATE memberships SET picture=(SELECT id FROM pictures WHERE present ORDER BY rel LIMIT 1)"),
            (3, "UPDATE pictures SET revision=1 WHERE present=1"), (3, "UPDATE collections SET color='#397acd'"),
            (3, """INSERT INTO pictures SELECT 'other',folder,0,rel,folded,signature,version,digest,visual,
                   taken,kind,size,width,height,favorite,rating,revision FROM pictures LIMIT 1"""),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.joined(generation=generation, change=change)
        raw = self.db(1)
        for snapshot in (raw[:-1], raw+b"trailing", raw[:100]+bytes(len(raw)-100), raw[:18]+b"\x02\x02"+raw[20:]):
            with self.assertRaises(ValueError):
                reader.tables(snapshot)

    def test_saved_session_needs_original_keys_paths_and_position(self):
        files = self.tab["files"]
        self.joined(session=self.browsing(zoom=1.0, dx=0, dy=0))
        for edit in (dict(index=True), dict(index=0), dict(zoom=0), dict(zoom=True), dict(dx=False), dict(dy=0.5),
                     dict(lock=0), dict(files=files[::-1]),
                     dict(files=files+[files[0]]), dict(files=[[*files[0][:2], "0"*64], files[1]]),
                     dict(files=[[files[0][0], self.file(51, 0)["version"], files[0][2]], files[1]])):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.joined(session=self.browsing(**edit))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.joined(session=self.session.replace(b'"schema": 1', b'"schema": 1, "schema": 1'))

    def write_events(self, phase, rows):
        folder = self.folders[phase]
        (folder/"events.json").write_text(json.dumps(list(rows.values())))
        (folder.parent/"test.log").write_text("".join(json.dumps(r)+"\n" for r in rows.values()))

    def fixture(self):
        for phase, rows in (("save", self.saved), ("restore", self.restored)):
            folder = self.folders[phase]
            (folder/"installed.json").write_text(json.dumps(self.stamp))
            (folder.parent/"versions.txt").write_text("gtk4 a\nsway b\npython-pillow c\nbubblewrap d\n1000\n")
            (folder.parent/"outputs.json").write_text(json.dumps([dict(name="HEADLESS-1", active=True,
                                                                       rect=dict(width=1920, height=1080))]))
            for i, shot in enumerate(reader.SHOTS[phase]):
                tone = 22 if shot in reader.REPEATED else i+20
                screen = Image.new("RGB", (1920, 1080), (tone, 30, 40))
                for x in range(64):
                    screen.putpixel((x, 13), (x, 12, 27))
                if shot in reader.VISIBLE:
                    with Image.open(folder/"桌面试图"/self.inputs[reader.VISIBLE[shot]][0]) as photo:
                        screen.paste(photo, (480, 234))
                target = folder/(shot+".png")
                screen.save(target, compress_level=1)
                rows[shot]["screenshot"] = digest(target.read_bytes())
                if shot in reader.REPEATED:
                    rows[shot].update(window=7+i, ns=10000+i)
            for step in reader.STEPS[phase]:
                data = self.db(("saved", "rescanned", "rejected").index(step)+1)
                (folder/(step+".sqlite3")).write_bytes(data)
                (folder/(step+".json")).write_bytes(self.session)
                rows[step].update(database=digest(data), session=digest(self.session))
            self.write_events(phase, rows)

    def test_log_snapshot_keyboard_and_approved_pixels_are_bound(self):
        self.fixture()

        def check():
            reader.check_volume(self.base, self.run, self.stamp, self.modules)

        check()
        folder = self.folders["restore"]
        first, second = reader.REPEATED
        self.assertEqual(self.restored[first]["screenshot"], self.restored[second]["screenshot"])
        for name, value in (("window", self.restored[first]["window"]), ("ns", self.restored[first]["ns"]),
                            ("ns", 1), ("window", True), ("ns", None)):
            rows = deepcopy(self.restored)
            rows[second][name] = value
            with self.subTest(name=name, value=value), self.assertRaisesRegex(ValueError, "window|capture"):
                reader.screens(folder, "restore", rows)
        for filename in ("rescanned.sqlite3-journal", "rejected.sqlite3-wal", "profile.sqlite3-shm"):
            extra = folder/filename
            extra.write_bytes(b"unexpected")
            with self.assertRaisesRegex(ValueError, "extra"):
                check()
            extra.unlink()
        rows = deepcopy(self.restored)
        rows["rescanned"]["keys"].pop()
        self.write_events("restore", rows)
        with self.assertRaisesRegex(ValueError, "keys"):
            check()
        self.write_events("restore", self.restored)
        log = folder.parent/"test.log"
        log.write_bytes(log.read_bytes().replace(b"SG-CHANGED", b"SG-OFFLINE"))
        with self.assertRaisesRegex(ValueError, "log"):
            check()
        self.write_events("restore", self.restored)
        path = folder/"rescanned.json"
        path.write_bytes(self.browsing(index=0))
        with self.assertRaisesRegex(ValueError, "untrusted"):
            check()
        self.restored["rescanned"]["session"] = digest(path.read_bytes())
        self.write_events("restore", self.restored)
        with self.assertRaisesRegex(ValueError, "overwritten"):
            check()
        path.write_bytes(self.session)
        self.restored["rescanned"]["session"] = digest(self.session)
        path = folder/"04-first.png"
        with Image.open(path) as screen:
            screen.putpixel((990, 551), (0, 0, 0))
            screen.save(path)
        self.restored["04-first"]["screenshot"] = digest(path.read_bytes())
        self.write_events("restore", self.restored)
        with self.assertRaisesRegex(ValueError, "wrong visible picture"):
            check()

    def test_bad_run_cannot_select_a_different_directory(self):
        with patch.object(reader, "candidate", side_effect=AssertionError("must reject run before package audit")):
            for run in ("", "../other", "a/b", "a\\b", "x"*65, None):
                with self.subTest(run=run), self.assertRaises(ValueError):
                    reader.review(self.base, "unit", run)
