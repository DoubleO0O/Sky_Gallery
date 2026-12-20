"""Bounded user records in verified, descriptor-relative XDG directories."""
from contextlib import contextmanager
import errno
import os
from pathlib import Path
import secrets
import stat

from . import atomic

_DEFAULT = {"CONFIG": ".config", "STATE": ".local/state", "DATA": ".local/share", "CACHE": ".cache"}
ANY = object()
READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
RECORD_LIMIT = 128*1024


class UnsafeEntry(OSError):
    """No private name or file contents in the public diagnostic."""


def home(kind):
    value = Path(os.environ.get("XDG_"+kind+"_HOME", ""))
    if value.anchor != "/" or ".." in value.parts:
        return Path.home()/_DEFAULT[kind]
    return value


def require(ok):
    if not ok:
        raise UnsafeEntry(errno.EPERM, "Unsafe user record")


@contextmanager
def directory(path, *, create=False, private=False, anchor=None):
    require(path.anchor == "/" and ".." not in path.parts and path.name)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
    current = os.open("/", flags)
    try:
        try:
            for part in path.parts[1:]:
                try:
                    child = os.open(part, flags, dir_fd=current)
                except FileNotFoundError:
                    if not create:
                        raise
                    try:
                        os.mkdir(part, mode=0o700, dir_fd=current)
                    except FileExistsError:
                        pass
                    child = os.open(part, flags, dir_fd=current)
                os.close(current)
                current = child
        except OSError as error:
            if error.errno in (errno.ELOOP, errno.ENOTDIR):
                raise UnsafeEntry(error.errno, "Invalid user directory") from None
            raise
        info = os.fstat(current)
        require(info.st_uid == os.getuid() and not info.st_mode & (0o077 if private else 0o022))
        if anchor is not None:
            anchor(current)
        yield current
    finally:
        os.close(current)


def stamp(info):
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
            and info.st_nlink == 1 and not info.st_mode & 0o022)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def entry(folder, name):
    try:
        info = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return None
    return stamp(info)


def present(path):
    """Check the record's metadata without opening it or creating state."""
    try:
        with directory(path.parent) as folder:
            return entry(folder, path.name) is not None
    except FileNotFoundError:
        return False


def read(path, limit, *, anchor=None, expected=ANY):
    with directory(path.parent, anchor=anchor) as folder:
        initial = entry(folder, path.name)
        if initial is None:
            raise FileNotFoundError
        require(expected is ANY or initial == expected)
        fd = os.open(path.name, READ_FLAGS, dir_fd=folder)
        try:
            require(stamp(os.fstat(fd)) == initial)
            with os.fdopen(fd, "rb", closefd=False) as stream:
                content = stream.read(limit+1)
            require(stamp(os.fstat(fd)) == initial == entry(folder, path.name))
            return content, initial
        finally:
            os.close(fd)


def _retire(folder, path, prior, anchor, limit, *, staged=None):
    """Keep the old inode and name until we know which record was moved."""
    require(prior is not None and prior[2] <= limit)
    old = os.open(path.name, READ_FLAGS, dir_fd=folder)
    with os.fdopen(old, "rb") as stream:
        require(stamp(os.fstat(old)) == prior)
        content = stream.read(prior[2]+1)
        require(len(content) == prior[2] and entry(folder, path.name) == prior)
        if staged:
            temporary, output, checked, encoded = staged
            require(entry(folder, temporary) == checked)
            atomic.rename(folder, temporary, path.name, exchange=True)
        else:
            temporary = ".retired-"+secrets.token_hex(16)
            atomic.rename(folder, path.name, temporary)
        displaced = os.stat(temporary, dir_fd=folder, follow_symlinks=False)
        try:
            # A move changes ctime. Check the displaced handle, data and
            # post-move identity before removing the private temporary name.
            after = stamp(displaced)
            require(after[:4] == prior[:4] and stamp(os.fstat(old)) == after)
            os.fsync(folder)
            with directory(path.parent, anchor=anchor) as current:
                require(os.path.samestat(os.fstat(folder), os.fstat(current)))
                if staged:
                    published = stamp(os.fstat(output))
                    require(published[:4] == checked[:4] and entry(folder, path.name) == published
                            and os.pread(output, len(encoded)+1, 0) == encoded)
                else:
                    require(entry(folder, path.name) is None)
                require(os.pread(old, len(content)+1, 0) == content
                        and stamp(os.fstat(old)) == after == entry(folder, temporary))
        except OSError:
            # Never put a displaced record on top of a third writer. An
            # unresolved conflict leaves the hidden record for inspection.
            moved = os.stat(temporary, dir_fd=folder, follow_symlinks=False)
            if os.path.samestat(displaced, moved):
                if not staged:
                    atomic.rename(folder, temporary, path.name)
                elif os.path.samestat(os.fstat(output), os.stat(path.name, dir_fd=folder, follow_symlinks=False)):
                    atomic.rename(folder, temporary, path.name, exchange=True)
                os.fsync(folder)
            raise
        os.unlink(temporary, dir_fd=folder)


def write(path, content, *, expected=ANY, anchor=None, prior_limit=RECORD_LIMIT):
    """Refuse a redirected directory or a changed operation record before commit."""
    with directory(path.parent, create=anchor is None, anchor=anchor) as folder:
        prior = entry(folder, path.name)
        require(expected is ANY or prior == expected)
        name = ".new-"+secrets.token_hex(16)
        flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW
        fd = os.open(name, flags, 0o600, dir_fd=folder)
        with os.fdopen(fd, "wb") as stream:
            created = os.fstat(fd)
            staged = True
            try:
                stream.write(content)
                stream.flush()
                os.fsync(fd)
                verified = stamp(os.fstat(fd))
                require(verified[2] == len(content) and not os.fstat(fd).st_mode & 0o077)
                with directory(path.parent, anchor=anchor) as current:
                    require(os.path.samestat(os.fstat(current), os.fstat(folder)))
                    if prior is None:
                        require(entry(folder, name) == verified)
                        atomic.rename(folder, name, path.name)
                    else:
                        _retire(folder, path, prior, anchor, prior_limit, staged=(name, fd, verified, content))
                    staged = False
                os.fsync(folder)
                with directory(path.parent, anchor=anchor) as current:
                    require(os.path.samestat(os.fstat(current), os.fstat(folder)))
                result = stamp(os.fstat(fd))
                require(result[:4] == verified[:4] and entry(folder, path.name) == result
                        and os.pread(fd, len(content)+1, 0) == content)
                return result
            finally:
                if staged:
                    try:
                        info = os.stat(name, dir_fd=folder, follow_symlinks=False)
                        if os.path.samestat(info, created):
                            os.unlink(name, dir_fd=folder)
                    except FileNotFoundError:
                        pass


def clear(path, expected, *, anchor=None, prior_limit=RECORD_LIMIT):
    with directory(path.parent, anchor=anchor) as folder:
        _retire(folder, path, expected, anchor, prior_limit)
        os.fsync(folder)
