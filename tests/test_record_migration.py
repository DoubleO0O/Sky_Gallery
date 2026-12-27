"""Synthetic records exercise the private replay layer, never the installed-build audit."""
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
from pathlib import Path, PurePosixPath
import sqlite3
import struct
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from gallery.catalog import Catalog, SCHEMA

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import migration_check as capture
    import record_migration as reader


def pin(data):
    return sha256(data).hexdigest()


def key(volume, ino):
    return pin(f"{volume}:{ino}:1701000000.123456789".encode())


def tree(ino, dev=40, number=257):
    return dict(fsid="fa"*16, tree=number, uuid="da"*16 if number == 257 else "cb"*16,
                dev=dev, ino=ino, birth="1701000000.123456789")


def stable(node):
    raw = struct.pack("<16sQ16s", bytes.fromhex(node["fsid"]), node["tree"], bytes.fromhex(node["uuid"]))
    return "btrfs-"+pin(raw)


def scan(size, reused=0, folder=1):
    return dict(folder=folder, indexed=size, reused=reused, errors=0)


class MigrationEvidence(TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.run = "test-only"
        self.root = self.base/"migration-real-test-only"
        self.profile = PurePosixPath("/home/unit/runs/migration-profile-test-only")
        self.old, self.new = [dict(source="synthetic-"+s, packages=dict.fromkeys(reader.NAMES, s),
                                   payload=dict.fromkeys(capture.CORE, pin(s.encode()))) for s in ("old", "new")]
        self.events = {}
        first, second = str(uuid4()), str(uuid4())
        self.legacy = "local-40-"+first
        for i, step in enumerate(capture.ORDER):
            (self.root/step).mkdir(parents=True)
            self.events[step] = dict(tag=self.run, step=step, token="ae"*16, guest="ba"*32, uid=1000,
                                     boot=first if i < 5 else second, start=i*2+1, end=i*2+2,
                                     installed=deepcopy(self.new if i else self.old), result={})
        self.sources = {}
        for i, name in enumerate((*capture.FILES, *capture.NESTED)):
            path = self.root/("seed" if i < 4 else "nested")/Path(name).name
            capture.picture(path, i)
            self.sources[name] = path.read_bytes()
        for i, group in enumerate(capture.GROUPS):
            self.migration(group, 1000+10*i)
        self.nested()
        self.write()

    def write(self):
        previous = ""
        for step, data in self.events.items():
            data["previous"] = previous
            raw = capture.canonical(data)
            (self.root/step/"receipt.json").write_bytes(raw)
            previous = pin(raw)

    def check(self):
        reader.check_migration(self.base, self.run, self.old, self.new)

    def file(self, n, ino, dev=40):
        raw = self.sources[n]
        return dict(version=f"{dev},{ino},{len(raw)},1701000000123456789,1701000000123456799",
                    birth="1701000000.123456789", sha256=pin(raw))

    def row(self, i, ident, n, image, volume, *, folder=1, live=1, marked=True):
        ino, size = map(int, image["version"].split(",")[1:3])
        visual = "0"*16+bytes([36+i*22]*3+[255]).hex()
        marks = (1, i+1, 2) if marked else (0, 0, 0)
        return (ident, folder, live, n, PurePosixPath(n).name.casefold(), key(volume, ino), image["version"],
                image["sha256"], visual, "", "jpeg" if n.endswith(".jpg") else "png", size, 64+i, 49, *marks)

    def snapshot(self, step, label, action, roots, rows, ids=()):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.executemany("INSERT INTO roots VALUES(?,?,?,?,?,?,?)", roots)
            db.executemany("INSERT INTO pictures VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            for i, ident in enumerate(ids):
                db.execute("INSERT INTO collections VALUES(?, 'tag', ?, ?, '#397acc')",
                           (i+1, f"Group{i}", f"group{i}"))
                db.execute("INSERT INTO memberships VALUES(?,?)", (i+1, ident))
            db.commit()
            raw = db.serialize()
            visible = [[item, bool(fav), rating, rev] for item, fav, rating, rev in db.execute(
                """SELECT p.id,p.favorite,p.rating,p.revision FROM pictures p JOIN roots r ON p.folder=r.id
                   WHERE r.state='ready' AND p.present=1 ORDER BY p.folded""")]
        (self.root/step/(label+".sqlite3")).write_bytes(raw)
        return dict(name=label, action=action, database=pin(raw), visible=visible)

    def migration(self, group, ino):
        names = capture.FILES
        ids = [uuid4().hex for _ in names]
        root = tree(ino)
        files = {n: self.file(n, ino+1+i) for i, n in enumerate(names)}
        place = str(self.profile/group/"photos")
        new = stable(root)

        def db(step, label, action, state, generation, rows):
            token = key(self.legacy if generation == 1 else new, ino)
            return self.snapshot(step, label, action, [(1, place, token, state, 0, 0, generation)], rows, ids)

        old = [self.row(i, ids[i], n, files[n], self.legacy) for i, n in enumerate(names)]
        initial = db("seed", group, scan(4), "ready", 1, old)
        self.events["seed"]["result"][group] = dict(root=root, files=files, initial=initial)
        step = "finish-"+group
        dev = 40 if group == "same" else 52
        current = {n: self.file(n, ino+1+i, dev) for i, n in enumerate(names)}
        end = self.events[step]["result"] = dict(root=tree(ino, dev), files=current)
        if group == "unproven":
            end.update(previous=initial["database"], probe=db(step, "probe", dict(state="changed"), "changed", 1, old),
                       scan=db(step, "finish", dict(error="LIB-VOLUME"), "changed", 1, old))
            return
        start = "partial-"+group
        partial = [self.row(i, ids[i], n, files[n], new, live=int(i < 2)) for i, n in enumerate(names)]
        scanned = db(start, "partial", scan(2), "ready", 2, partial)
        self.events[start]["result"] = dict(root=root, files=files, previous=initial["database"], scan=scanned,
                                            probe=db(start, "probe", dict(state="recheck"), "recheck", 1, old))
        state = "ready" if dev == 40 else "recheck"
        full = [self.row(i, ids[i], n, current[n], new) for i, n in enumerate(names)]
        end.update(previous=scanned["database"], probe=db(step, "probe", dict(state=state), state, 2, partial),
                   scan=db(step, "finish", scan(4, 2 if dev == 40 else 0), "ready", 3, full))
        changed = current.copy()
        changed[capture.MOVED] = changed.pop(names[3])
        changed[names[1]] = self.file(names[1], ino+6, dev)
        full[1] = self.row(1, ids[1], names[1], current[names[1]], new, live=0)
        full[3] = self.row(3, ids[3], capture.MOVED, current[names[3]], new)
        full.append(self.row(1, uuid4().hex, names[1], changed[names[1]], new, marked=False))
        end.update(changed=changed, retained=current[names[1]],
                   rescan=db(step, "rescan", scan(4, 2), "ready", 4, full))

    def nested(self):
        dirs = {".": tree(1220), "same-device": tree(1221), "volume": tree(256, 41, 258)}
        files = {n: self.file(n, 1300+i, 41 if i == 2 else 40) for i, n in enumerate(capture.NESTED)}
        data = self.events["nested"]["result"] = dict(dirs=dirs, files=files)
        for name, order in (("forward", (".", "same-device", "volume")), ("reverse", ("volume", ".", "same-device"))):
            stages = data[name] = []
            roots, rows = [], []
            for index, node in enumerate(order):
                if node == "same-device":
                    action = dict(error="LIB-OVERLAP")
                else:
                    volume = stable(dirs[node])
                    number = len(roots)+1
                    roots.append((number, str(self.profile/"nested"/"photos"/node), key(volume, dirs[node]["ino"]),
                                  "ready", int(node == "."), 0, 1))
                    for i in ((0, 1) if node == "." else (2,)):
                        n = capture.NESTED[i]
                        rel = n if node == "." else "child.png"
                        rows.append(self.row(i+4, uuid4().hex, rel, files[n], volume, folder=number, marked=False))
                    action = scan(2 if node == "." else 1, folder=number)
                stages.append(self.snapshot("nested", name+str(index), action, roots, rows))

    def test_wrong_installation_boot_or_join_rejected_even_with_new_receipt_chain(self):
        self.check()
        initial = deepcopy(self.events)
        for step, route, value in (
            ("seed", ("installed", "source"), "other"),
            ("seed", ("installed", "payload", "sky-gallery"), "0"*64),
            ("partial-same", ("installed", "payload", "sky-gallery-raster"), "1"*64),
            ("nested", ("installed", "packages", "sky-gallery"), "old"),
            ("finish-same", ("uid",), 0), ("seed", ("uid",), 1000.0),
            ("partial-reboot", ("start",), 2), ("nested", ("token",), "cd"*16),
            ("finish-reboot", ("boot",), initial["seed"]["boot"]),
            ("finish-unproven", ("boot",), str(uuid4())), ("finish-unproven", ("guest",), "11"*32),
            ("finish-same", ("result", "previous"), initial["partial-reboot"]["result"]["scan"]["database"]),
            ("finish-same", ("result", "scan", "visible", 0, 1), 1),
            ("finish-reboot", ("result", "files", capture.FILES[3], "birth"), "1701000000.123456780"),
            ("finish-unproven", ("result", "scan", "action"), dict(error="LIB-OFFLINE")),
            ("finish-reboot", ("result", "rescan", "action", "errors"), False),
            ("nested", ("result", "dirs", "volume", "dev"), 40),
            ("nested", ("result", "dirs", "volume", "tree"), 257),
            ("nested", ("result", "reverse", 2, "action"), dict(error="LIB-VOLUME")),
            ("finish-same", ("result", "all_preserved"), True),
        ):
            with self.subTest(step=step, route=route), self.assertRaises(ValueError):
                self.events = deepcopy(initial)
                item = self.events[step]
                for k in route[:-1]:
                    item = item[k]
                item[route[-1]] = value
                self.write()
                self.check()

    def test_untrusted_snapshots_cannot_substitute_successful_scans_or_markers(self):
        self.check()
        for step, path, change in (
            ("seed", ("same", "initial"), "UPDATE roots SET token='other'"),
            ("partial-same", ("scan",), "UPDATE pictures SET signature='legacy' WHERE present=0"),
            ("partial-reboot", ("scan",), "DELETE FROM memberships WHERE collection=3"),
            ("finish-same", ("scan",), "UPDATE pictures SET rating=0 WHERE kind='jpeg'"),
            ("finish-same", ("rescan",), "UPDATE pictures SET favorite=1 WHERE revision=0"),
            ("finish-same", ("rescan",), "UPDATE pictures SET signature='invented' WHERE rel LIKE '%renamed%'"),
            ("finish-reboot", ("probe",), "UPDATE roots SET generation=5"),
            ("finish-reboot", ("rescan",), "UPDATE pictures SET revision=4 WHERE present=0"),
            ("finish-unproven", ("scan",), "UPDATE roots SET state='ready'"),
            ("finish-unproven", ("scan",), "DELETE FROM memberships"),
            ("nested", ("forward", 2), "UPDATE pictures SET folder=1"),
            ("nested", ("reverse", 2), "UPDATE roots SET recursive=0"),
            ("nested", ("reverse", 0), "CREATE TRIGGER unexpected BEFORE INSERT ON pictures BEGIN SELECT 1; END"),
        ):
            event = self.events[step]["result"]
            for k in path:
                event = event[k]
            target = self.root/step/(event["name"]+".sqlite3")
            original = target.read_bytes()
            with closing(sqlite3.connect(":memory:")) as db:
                db.deserialize(original)
                db.executescript(change)
                edited = db.serialize()
            target.write_bytes(edited)
            event["database"] = pin(edited)
            self.write()
            with self.subTest(step=step, change=change), self.assertRaises(ValueError):
                self.check()
            target.write_bytes(original)
            event["database"] = pin(original)
        self.write()
        self.check()

    def test_required_inputs_reject_aliases_extras_repetition_and_partial_capture(self):
        self.check()
        parent = self.root/"finish-unproven"
        extra = parent/"probe.sqlite3-wal"
        extra.write_bytes(b"unsettled")
        with self.assertRaises(ValueError):
            self.check()
        extra.unlink()
        path = parent/"receipt.json"
        raw = path.read_bytes()
        for edited in (raw.replace(b'{"boot":', b'{"uid":1000,"boot":'),
                       raw.replace(b'"previous":"', b'"previous":"0')):
            path.write_bytes(edited)
            with self.assertRaises(ValueError):
                self.check()
        path.write_bytes(raw)
        sample = self.root/"seed"/capture.FILES[1]
        sample.unlink()
        sample.symlink_to(capture.FILES[0])
        with self.assertRaises(ValueError):
            self.check()
        sample.unlink()
        sample.write_bytes(self.sources[capture.FILES[0]])
        with self.assertRaisesRegex(ValueError, "original"):
            self.check()
        sample.write_bytes(self.sources[capture.FILES[1]])
        path.unlink()
        with self.assertRaises(ValueError):
            self.check()

    def test_capture_queries_a_disposable_database_and_refuses_unsettled_or_repeated_snapshots(self):
        folder = self.base/"isolated"
        folder.mkdir(mode=0o700)
        path = folder/"library.sqlite3"
        path.write_bytes((self.root/"seed/same.sqlite3").read_bytes())
        path.chmod(0o600)
        db = Catalog(path)
        with patch.dict(capture.os.environ, {"GALLERY_TEST_GUEST": ""}), self.assertRaises(ValueError):
            capture.guard()
        expected = self.events["seed"]["result"]["same"]["initial"]
        self.assertEqual(capture.snapshot(folder, "same", db, scan(4)), expected)
        with self.assertRaises(FileExistsError):
            capture.snapshot(folder, "same", db, scan(4))
        (folder/"library.sqlite3-shm").write_bytes(b"sidecar")
        with self.assertRaisesRegex(ValueError, "sidecar"):
            capture.snapshot(folder, "again", db, scan(4))

    def test_bad_run_or_downgrade_is_rejected_before_any_archive_access(self):
        with patch.object(reader, "audit", side_effect=AssertionError("must not audit")):
            for build, tag in (("32", "test"), ("33", "test"), ("34", ""), ("34", "../test"), ("34", None)):
                with self.subTest(build=build, tag=tag), self.assertRaises(ValueError):
                    reader.review(self.base, build, tag)
