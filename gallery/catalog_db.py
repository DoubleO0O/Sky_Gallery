"""Guard every SQLite entry before connecting and at transaction boundaries."""
from contextlib import contextmanager, ExitStack
import fcntl
import os
from pathlib import Path
import sqlite3
import stat

from . import user_files
from .catalog_scan import CatalogError


def _private(value):
    if not value:
        raise CatalogError("LIB-PRIVATE")


def _entry(folder, name):
    try:
        info = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None
    _private(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
             and info.st_nlink == 1 and not info.st_mode & 0o077)
    return info


def _inspect(folder, name):
    """SQLite may recover a journal even for a caller that only wants to read."""
    main = _entry(folder, name)
    for suffix in ("-journal", "-wal", "-shm"):
        sidecar = _entry(folder, name+suffix)
        _private(main is not None or sidecar is None)
    return main


@contextmanager
def _parent(path, create):
    with ExitStack() as stack:
        try:
            folder = stack.enter_context(user_files.directory(path.parent, create=create))
        except FileNotFoundError:
            if create:
                raise CatalogError("LIB-PRIVATE") from None
            folder = None
        except OSError:
            raise CatalogError("LIB-PRIVATE") from None
        yield folder


class Bound:
    """Pin a catalogue without opening and closing SQLite's own POSIX lock file."""
    def __init__(self, path, folder, info):
        self.path, self.folder, self.info = path, folder, info

    def check(self):
        try:
            with user_files.directory(self.path.parent) as current:
                _private(os.path.samestat(os.fstat(current), os.fstat(self.folder)))
                info = _inspect(current, self.path.name)
                _private(info and os.path.samestat(info, self.info))
        except OSError:
            raise CatalogError("LIB-PRIVATE") from None


class Statements:
    """SQLite can recover a journal while preparing SQL, before authorization."""
    def __init__(self, connection, bound):
        self.connection = connection
        self.bound = bound

    def execute(self, sql, params=()):
        # BEGIN holds SQLite's lock until completion. A scan may insert
        # thousands of rows inside that one transaction.
        if not self.connection.in_transaction:
            self.bound.check()
        return self.connection.execute(sql, params)

    def executescript(self, schema):
        self.bound.check()
        return self.connection.executescript(schema)


def _prepare(path, folder, create):
    try:
        info = _inspect(folder, path.name)
        if info is None and create:
            flags = os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_RDWR
            fd = os.open(path.name, flags, 0o600, dir_fd=folder)
            try:
                info = os.fstat(fd)
            finally:
                os.close(fd)
    except OSError:
        raise CatalogError("LIB-PRIVATE") from None
    return info


@contextmanager
def scan_lock(path):
    """Keep the same private database throughout a potentially long scan."""
    with _parent(path, True) as folder:
        try:
            fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise CatalogError("LIB-BUSY") from None
        info = _prepare(path, folder, True)
        fd = os.open(path.name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=folder)
        try:
            _private(os.path.samestat(os.fstat(fd), info))
            bound = Bound(path, folder, info)
            bound.check()
            yield bound
        finally:
            os.close(fd)


@contextmanager
def connect(path, *, create=False, expected=None):
    with _parent(path, create and expected is None) as folder:
        if expected:
            expected.check()
            _private(folder is not None and os.path.samestat(os.fstat(folder), os.fstat(expected.folder)))
        info = None if folder is None else _prepare(path, folder, create and expected is None)
        if expected:
            _private(info and os.path.samestat(info, expected.info))
        if info is None:
            yield None
            return
        bound = Bound(path, folder, info)
        bound.check()
        # SQLite resolves this descriptor-relative name itself. Never let it
        # create the main file via the pathname or follow an unchecked alias.
        uri = (Path("/proc/self/fd")/str(folder)/path.name).as_uri()+"?mode=rw"
        db = None
        unsafe = False

        def authorize(action, first, *_):
            nonlocal unsafe
            if action == sqlite3.SQLITE_ATTACH:
                return sqlite3.SQLITE_DENY
            if (action == sqlite3.SQLITE_TRANSACTION and first in ("BEGIN", "COMMIT")
                    or action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE)):
                try:
                    bound.check()
                except CatalogError:
                    unsafe = True
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        try:
            db = sqlite3.connect(uri, uri=True, timeout=4)
            bound.check()
            db.set_authorizer(authorize)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            with db:
                yield Statements(db, bound)
                bound.check()
        except sqlite3.Error:
            raise CatalogError("LIB-PRIVATE" if unsafe else "LIB-DATABASE") from None
        finally:
            if db is not None:
                db.close()
