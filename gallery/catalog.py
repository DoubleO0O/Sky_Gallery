"""Opt-in SQLite photo catalogue. Paths locate files, they never identify them."""
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
import os
from pathlib import Path
import re
import stat
import uuid

from . import catalog_db
from .catalog_scan import (CatalogError, LegacyKeys, Record, check, directory, enumerate_files,
                           object_key, opened, require_separate_root, root_token, version, volume_key)
from .engine import DecodeError
from .filenames import display_name
from .formats import FORMATS, VIDEO
from .user_files import home

SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS roots(
 id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, token TEXT NOT NULL,
 state TEXT NOT NULL, recursive INTEGER NOT NULL DEFAULT 0, videos INTEGER NOT NULL DEFAULT 0,
 generation INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS pictures(
 id TEXT PRIMARY KEY, folder INTEGER NOT NULL REFERENCES roots(id), present INTEGER NOT NULL,
 rel TEXT NOT NULL, folded TEXT NOT NULL, signature TEXT NOT NULL, version TEXT NOT NULL,
 digest TEXT NOT NULL, visual TEXT NOT NULL, taken TEXT NOT NULL, kind TEXT NOT NULL,
 size INTEGER NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
 favorite INTEGER NOT NULL DEFAULT 0, rating INTEGER NOT NULL DEFAULT 0 CHECK(rating BETWEEN 0 AND 5),
 revision INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS live_entry ON pictures(folder,rel) WHERE present;
CREATE INDEX IF NOT EXISTS by_hash ON pictures(digest);
CREATE INDEX IF NOT EXISTS by_object ON pictures(signature,digest);
CREATE INDEX IF NOT EXISTS by_date ON pictures(taken);
CREATE TABLE IF NOT EXISTS collections(
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, folded TEXT NOT NULL,
 color TEXT NOT NULL, UNIQUE(kind,folded));
CREATE TABLE IF NOT EXISTS memberships(
 collection INTEGER REFERENCES collections(id) ON DELETE CASCADE,
 picture TEXT REFERENCES pictures(id), PRIMARY KEY(collection,picture));
PRAGMA user_version=1;
COMMIT;
"""
RECORD_FIELDS = tuple(f.name for f in fields(Record))
ALLOWED = ("album", "tag")


@dataclass(frozen=True)
class Entry:
    id: str
    root: int
    path: Path
    kind: str
    taken: str
    rating: int
    favorite: bool
    available: bool
    stamp: str
    digest: str
    visual: str
    width: int
    height: int
    revision: int
    signature: str

    @property
    def video(self):
        return self.kind in VIDEO


@dataclass(frozen=True)
class Report:
    folder: int
    indexed: int
    reused: int
    errors: int


def data_path():
    return home("DATA")/"sky-gallery/library.sqlite3"


def stored_path(value):
    """Preserve existing TEXT entries. Only non-UTF-8 filenames need a BLOB."""
    text = os.fsdecode(value)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return os.fsencode(text)
    return text


def local_path(value):
    if not isinstance(value, (str, bytes)):
        raise CatalogError("LIB-SCOPE")
    text = os.fsdecode(value)
    if not text or "\0" in text or stored_path(text) != value:
        raise CatalogError("LIB-SCOPE")
    return text


def path_row(row):
    result = dict(row)
    for key in ("path", "rel"):
        if key in result:
            result[key] = local_path(result[key])
    return result


def entry(row):
    row = path_row(row)
    if Path(row["rel"]).is_absolute() or ".." in Path(row["rel"]).parts:
        raise CatalogError("LIB-SCOPE")
    return Entry(row["id"], row["folder"], Path(row["path"])/row["rel"], row["kind"], row["taken"],
                 row["rating"], bool(row["favorite"]), bool(row["present"] and row["state"] == "ready"),
                 row["version"], row["digest"], row["visual"], row["width"], row["height"], row["revision"],
                 row["signature"])


def same_contents(left, right, cancel=None):
    """Re-open both candidates and check their versions before and after byte comparison."""
    try:
        with directory(left.path.parent) as d1, directory(right.path.parent) as d2:
            with opened(d1, left.path.name) as a, opened(d2, right.path.name) as b:
                def current():
                    return all(version(os.fstat(stream.fileno())) == obj.stamp ==
                               version(os.stat(obj.path.name, dir_fd=parent, follow_symlinks=False))
                               for obj, parent, stream in ((left, d1, a), (right, d2, b)))
                if not current():
                    return False
                while True:
                    check(cancel)
                    part = a.read(1 << 18)
                    if part != b.read(1 << 18):
                        return False
                    if not part:
                        return current()
    except (OSError, DecodeError):
        return False


def visual_distance(left, right):
    a, b = left.visual, right.visual
    distance = (int(a[:16], 16) ^ int(b[:16], 16)).bit_count()
    if distance > 6:
        return False
    return max(abs(x-y) for x, y in zip(bytes.fromhex(a[16:]), bytes.fromhex(b[16:]))) <= 25


class Catalog:
    def __init__(self, path=None):
        self.path = Path(path).absolute() if path else data_path()

    @contextmanager
    def connect(self, *, create=False, expected=None):
        with catalog_db.connect(self.path, create=create, expected=expected) as db:
            if db is None:
                yield None
                return
            schema = db.execute("PRAGMA user_version").fetchone()[0]
            if schema == 0 and create:
                db.executescript(SCHEMA)
            elif schema != 1:
                raise CatalogError("LIB-SCHEMA")
            yield db

    def roots(self):
        with self.connect() as db:
            return ([] if db is None else
                    [path_row(r) for r in db.execute("SELECT * FROM roots ORDER BY path")])

    def _state(self, path, state):
        with self.connect() as db:
            if db is not None:
                db.execute("UPDATE roots SET state=? WHERE path=?", (state, stored_path(path)))

    def probe(self):
        """Reconnection requires an explicit scan to revalidate individual files."""
        for row in self.roots():
            path = Path(row["path"])
            try:
                with directory(path) as fd:
                    token, dev, legacy = root_token(fd, previous=row["token"])
                    device = os.fstat(fd).st_dev
                if legacy:
                    state = "recheck"
                elif token != row["token"]:
                    state = "changed"
                elif row["state"] != "ready":
                    state = "recheck"
                else:
                    state = "ready"
                    if dev.startswith("btrfs-"):
                        # Every live record belongs to the same device as its
                        # root. A new anonymous number invalidates cached stamps.
                        with self.connect() as db:
                            item = db.execute("SELECT version FROM pictures WHERE folder=? AND present=1 LIMIT 1",
                                              (row["id"],)).fetchone()
                        if item and item["version"].split(",", 1)[0] != str(device):
                            state = "recheck"
            except (OSError, CatalogError):
                state = "offline"
            if state != row["state"]:
                self._state(path, state)
        return self.roots()

    def scan(self, path, formats, *, videos=False, recursive=False, cancel=None, report=None, selection=None):
        """Build a bounded per-file summary off the UI thread, then atomically reconcile presence."""
        path = Path(path).absolute()
        if path == Path("/") or ".." in path.parts:
            raise CatalogError("LIB-SCOPE")
        formats = set(formats) & FORMATS.keys()
        if not formats and not videos:
            raise CatalogError("LIB-FORMATS")
        check(cancel)
        try:
            with directory(path, selection) as fd, catalog_db.scan_lock(self.path) as bound:
                with self.connect(create=True, expected=bound) as db:
                    root = db.execute("SELECT * FROM roots WHERE path=?", (stored_path(path),)).fetchone()
                    token, dev, legacy = root_token(fd, previous=root["token"] if root else None)
                    if root and root["token"] != token and not legacy:
                        # _state commits on a separate connection. No streaming
                        # SELECT may hold a read lock during that update.
                        self._state(path, "changed")
                        raise CatalogError("LIB-VOLUME")
                    boundaries, excluded, covered = {}, set(), {}
                    for row in db.execute("SELECT * FROM roots"):
                        other = Path(local_path(row["path"]))
                        if path in other.parents:
                            # The child can be offline or replaced by a file,
                            # even if this scan only visits direct entries.
                            excluded.add(other.relative_to(path))
                        if root is None and other in path.parents and (row["recursive"] or other == path.parent):
                            covered[row["id"]] = os.fsencode(path.relative_to(other))
                        if ((recursive and path in other.parents) or
                                (row["recursive"] and other in path.parents)):
                            child = path in other.parents
                            # Once registered, keep the child outside the parent
                            # even when it is offline or another tree appears.
                            if not root or (child and not root["recursive"]):
                                require_separate_root(fd, other, row["token"])
                                boundaries[other] = row["token"]
                    old = [] if root is None else [
                        path_row(r) for r in db.execute("SELECT * FROM pictures WHERE folder=?", (root["id"],))]
                    previous = {r["rel"]: Record(*(r[k] for k in RECORD_FIELDS)) for r in old if r["present"]}
                migration = LegacyKeys.for_scan(fd, dev, legacy, old)
                records, reused, errors = enumerate_files(fd, dev, formats, videos, recursive,
                                                         previous, cancel, report, migration, excluded)
                # Only this boot can prove the old key. Reconcile still requires
                # the same digest and an unambiguous path or rename.
                if migration:
                    for row in old:
                        if row["signature"] in migration.aliases:
                            row["old_signature"] = row["signature"]
                            row["signature"] = migration.aliases[row["signature"]]
                check(cancel)
                bound.check()
                with directory(path, selection) as again:
                    if root_token(again)[0] != token:
                        self._state(path, "changed")
                        raise CatalogError("LIB-VOLUME")
                    for other, expected in boundaries.items():
                        require_separate_root(again, other, expected)
                folder = self.reconcile(root, old, records, recursive, videos, cancel, bound,
                                        path=path, token=token, selection=selection, covered=covered)
            return Report(folder, len(records), reused, errors)
        except OSError:
            self._state(path, "offline")
            raise CatalogError("LIB-OFFLINE") from None

    def reconcile(self, root, old, records, recursive, videos, cancel, bound, *, path, token, selection, covered):
        by_path, by_object = defaultdict(list), defaultdict(list)
        for row in old:
            by_path[row["rel"]].append(row)
            if row["signature"]:
                by_object[(row["signature"], row["digest"])].append(row)
        used = set()
        live_paths = {record.rel for record in records}
        # A single former name can become several hard links. Enumeration
        # order cannot tell us which new name should inherit private marks.
        live_objects = Counter((r.signature, r.digest) for r in records if r.signature)
        with self.connect(expected=bound) as db:
            db.execute("BEGIN IMMEDIATE")
            if root is None:
                # Never leave a newly opted-in path behind after cancellation,
                # replacement of a mount, or an incomplete first scan.
                db.execute("INSERT INTO roots(path,token,state) VALUES(?,?,'recheck')",
                           (stored_path(path), token))
                root = db.execute("SELECT * FROM roots WHERE path=?", (stored_path(path),)).fetchone()
                # A mount may cover photos already listed by a parent. Retire
                # only that exact pathname and its descendants, in the same
                # transaction. Byte comparison handles both TEXT and BLOB names.
                for parent, rel in covered.items():
                    check(cancel)
                    retired = db.execute("""UPDATE pictures SET present=0 WHERE folder=? AND present=1 AND
                                         (CAST(rel AS BLOB)=? OR substr(CAST(rel AS BLOB),1,?)=?)""",
                                         (parent, rel, len(rel)+1, rel+b"/"))
                    if retired.rowcount:
                        db.execute("UPDATE roots SET generation=generation+1 WHERE id=?", (parent,))
            changed = db.execute("""UPDATE roots SET generation=generation+1,state='ready',recursive=?,videos=?,token=?
                                    WHERE id=? AND generation=? AND token=?""",
                                 (int(recursive), int(videos), token, root["id"], root["generation"], root["token"]))
            if changed.rowcount != 1:
                raise CatalogError("LIB-BUSY")
            # Commit all proven aliases with the root, including temporarily
            # unreadable and disabled items. This never makes an item visible.
            for row in old:
                if "old_signature" in row:
                    check(cancel)
                    db.execute("UPDATE pictures SET signature=? WHERE id=? AND folder=? AND signature=?",
                               (row["signature"], row["id"], root["id"], row["old_signature"]))
            db.execute("UPDATE pictures SET present=0 WHERE folder=?", (root["id"],))
            for record in records:
                check(cancel)
                values = asdict(record)
                values.update(folder=root["id"], rel=stored_path(record.rel),
                              folded=display_name(Path(record.rel).name).casefold())
                candidates = [r for r in by_path[record.rel] if r["digest"] == record.digest
                              and r["signature"] == record.signature and
                              (record.signature or r["version"] == record.version)]
                if not candidates and record.signature:
                    key = record.signature, record.digest
                    choices = by_object.get(key, ())
                    if live_objects[key] == len(choices) == 1 and choices[0]["rel"] not in live_paths:
                        candidates = choices
                existing = [r["id"] for r in candidates if r["id"] not in used]
                if len(existing) == 1:
                    values["id"] = existing[0]
                    db.execute("""UPDATE pictures SET present=1,rel=:rel,folded=:folded,version=:version,signature=:signature,
                               taken=:taken,visual=:visual,kind=:kind,width=:width,height=:height WHERE id=:id""",
                               values)
                else:
                    values["id"] = uuid.uuid4().hex
                    db.execute("""INSERT INTO pictures(id,folder,present,rel,folded,signature,version,digest,
                               visual,taken,kind,size,width,height) VALUES(:id,:folder,1,:rel,:folded,:signature,
                               :version,:digest,:visual,:taken,:kind,:size,:width,:height)""", values)
                used.add(values["id"])
            check(cancel)
            if selection is not None:
                with directory(path, selection):
                    check(cancel)
        return root["id"]

    def query(self, *, name="", taken="", rating=0, favorite=False, album=None, tag=None, root=None,
              include_offline=False, videos=False, order="name", limit=None, offset=0):
        terms, params = [], []
        if not include_offline:
            terms.append("p.present=1 AND r.state='ready'")
        if not videos:
            terms.append("p.kind NOT IN ("+",".join("?" for _ in VIDEO)+")")
            params.extend(VIDEO)
        when = taken.strip()
        for clause, value in (("p.folder=?", root), ("instr(p.folded,?)>0", name.strip().casefold()),
                              ("instr(p.taken,?)=1", when[:10].replace(":", "-")+when[10:]),
                              ("p.rating>=?", rating), ("p.favorite=?", int(favorite))):
            if value:
                terms.append(clause)
                params.append(value)
        for key, value in (("album", album), ("tag", tag)):
            if value is not None:
                terms.append("""EXISTS(SELECT 1 FROM memberships m JOIN collections c ON c.id=m.collection
                                WHERE m.picture=p.id AND c.kind=? AND c.id=?)""")
                params.extend([key, value])
        sort = {"taken": "p.taken DESC,p.folded", "rating": "p.rating DESC,p.folded"}.get(order, "p.folded")
        sql = "SELECT p.*, r.path,r.state FROM pictures p JOIN roots r ON r.id=p.folder"
        if terms:
            sql += " WHERE "+" AND ".join(terms)
        sql += " ORDER BY "+sort+",r.path,p.rel,p.id"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params.extend([max(0, limit), max(0, offset)])
        with self.connect() as db:
            return [entry(r) for r in db.execute(sql, params)] if db is not None else []

    def find(self, path, expected):
        path = Path(path).absolute()
        with self.connect() as db:
            if db is None:
                return None
            for row in db.execute("""SELECT p.*,r.path,r.state FROM pictures p JOIN roots r ON r.id=p.folder
                                     WHERE p.folded IN (?,?) AND p.present=1 AND r.state='ready'""",
                                  (display_name(path.name).casefold(), stored_path(path.name.casefold()))):
                item = entry(row)
                if item.path == path and item.stamp == ",".join(map(str, expected)) and self.current(item):
                    return item
        return None

    @staticmethod
    def current(item):
        if not item.available:
            return False
        try:
            with directory(item.path.parent) as parent:
                fd = os.open(item.path.name, os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent)
                try:
                    st = os.fstat(fd)
                    if not stat.S_ISREG(st.st_mode) or version(st) != item.stamp:
                        return False
                    # Anonymous device numbers may be reused on a later boot.
                    return not item.signature or object_key(fd, volume_key(parent, st.st_dev)) == item.signature
                finally:
                    os.close(fd)
        except (OSError, CatalogError):
            return False

    def mark(self, item, *, favorite=None, rating=None, expected=None):
        if ((rating is not None and (type(rating) is not int or not 0 <= rating <= 5)) or
                (favorite is not None and type(favorite) is not bool)):
            raise CatalogError("LIB-VALUE")
        with self.connect() as db:
            if db is None:
                raise CatalogError("LIB-SCOPE")
            changed = db.execute("""UPDATE pictures SET favorite=COALESCE(?,favorite),rating=COALESCE(?,rating),
                                  revision=revision+1 WHERE id=? AND (? IS NULL OR revision=?)""",
                                 (favorite, rating, item, expected, expected))
            if not changed.rowcount:
                raise CatalogError("LIB-CONFLICT")

    @staticmethod
    def _create_collection(db, kind, name, color):
        name = name.strip()
        if (kind not in ALLOWED or not 1 <= len(name) <= 64 or not name.isprintable() or
                (kind == "tag" and not re.fullmatch("#[a-fA-F0-9]{6}", color))):
            raise CatalogError("LIB-VALUE")
        row = db.execute("INSERT OR IGNORE INTO collections(kind,name,folded,color) VALUES(?,?,?,?)",
                         (kind, name, name.casefold(), color if kind == "tag" else ""))
        if not row.rowcount:
            raise CatalogError("LIB-EXISTS")
        return row.lastrowid

    def collection(self, kind, name, color=""):
        with self.connect() as db:
            if db is None:
                raise CatalogError("LIB-SCOPE")
            return self._create_collection(db, kind, name, color)

    @staticmethod
    def _collections(db, kind, item):
        return [dict(r) for r in db.execute("""SELECT c.*,EXISTS(SELECT 1 FROM memberships m WHERE
           m.collection=c.id AND m.picture=?) AS selected FROM collections c WHERE kind=? ORDER BY folded""",
                                            (item, kind))]

    def collections(self, kind, item=None):
        with self.connect() as db:
            if db is None:
                return []
            return self._collections(db, kind, item)

    @staticmethod
    def _assign(db, item, kind, collection, selected):
        if not db.execute("SELECT 1 FROM collections WHERE id=? AND kind=?", (collection, kind)).fetchone():
            raise CatalogError("LIB-SCOPE")
        if selected:
            changed = db.execute("INSERT OR IGNORE INTO memberships(collection,picture) VALUES(?,?)",
                                 (collection, item))
        else:
            changed = db.execute("DELETE FROM memberships WHERE collection=? AND picture=?", (collection, item))
        if changed.rowcount:
            db.execute("UPDATE pictures SET revision=revision+1 WHERE id=?", (item,))

    def assign(self, item, kind, collection, selected):
        with self.connect() as db:
            if db is None:
                raise CatalogError("LIB-SCOPE")
            db.execute("BEGIN IMMEDIATE")
            self._assign(db, item, kind, collection, selected)

    def organize(self, item, *, create=None, change=None):
        """Read both lists and their revision together. Apply at most one user action."""
        if create is not None and change is not None:
            raise CatalogError("LIB-VALUE")
        writing = create is not None or change is not None
        if not self.current(item):
            raise CatalogError("LIB-CONFLICT")
        with self.connect() as db:
            if db is None:
                raise CatalogError("LIB-SCOPE")
            # Serialize writers before checking the revision, including new collection names.
            db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")

            def snapshot():
                row = db.execute("""SELECT p.*,r.path,r.state FROM pictures p JOIN roots r ON r.id=p.folder
                                    WHERE p.id=?""", (item.id,)).fetchone()
                current = entry(row) if row else None
                if (not current or not current.available or current.path != item.path
                        or current.stamp != item.stamp or current.digest != item.digest):
                    raise CatalogError("LIB-CONFLICT")
                return current

            current = snapshot()
            if writing:
                if current.revision != item.revision:
                    raise CatalogError("LIB-CONFLICT")
                if create is not None:
                    ident = self._create_collection(db, *create)
                    change = (create[0], ident, True)
                self._assign(db, item.id, *change)
                current = snapshot()
            groups = {k: self._collections(db, k, item.id) for k in ALLOWED}
            if writing and not self.current(current):
                raise CatalogError("LIB-CONFLICT")
            return current, groups

    def duplicates(self, cancel=None, *, max_similar=500):
        """Only exact groups have verified bytes. Visual matches are explicitly advisory."""
        groups = defaultdict(list)
        for item in self.query():
            check(cancel)
            if self.current(item):
                groups[item.digest].append(item)
        exact, candidates = [], []
        for group in groups.values():
            representatives = []
            for item in group:
                check(cancel)
                for matches in representatives:
                    if same_contents(matches[0], item, cancel):
                        matches.append(item)
                        break
                else:
                    representatives.append([item])
            exact.extend(match for match in representatives if len(match) > 1)
            candidates.extend(match[0] for match in representatives)
        similar, buckets = [], defaultdict(list)
        for item in candidates:
            check(cancel)
            seen = set()
            for n in range(0, 16, 2):
                key = (n, item.visual[n:n+2])
                for other in buckets[key]:
                    if len(similar) >= max_similar:
                        return exact, similar
                    check(cancel)
                    if other.id not in seen and item.digest != other.digest and visual_distance(other, item):
                        similar.append((other, item))
                    seen.add(other.id)
                buckets[key].append(item)
        return exact, similar
