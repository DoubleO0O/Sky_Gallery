"""Bind resumable package data to one directory for the lifetime of a transfer."""
from contextlib import contextmanager, nullcontext
import errno
import hashlib
import os
from pathlib import Path
import re

from . import atomic, user_files


def require(value):
    if not value:
        raise user_files.UnsafeEntry(errno.EPERM, "Download cache changed")


class Area:
    def __init__(self, root, folder, lock=None):
        self.root = root
        self.folder = folder
        self.path = Path("/proc/self/fd")/str(folder)
        self.lock = user_files.stamp(os.fstat(lock.fileno())) if lock else None
        self.check()

    def bound(self, fd):
        require(os.path.samestat(os.fstat(fd), os.fstat(self.folder)))
        if self.lock is not None:
            require(user_files.entry(fd, ".lock") == self.lock)

    def check(self):
        try:
            with user_files.directory(self.root, private=True, anchor=self.bound):
                pass
        except FileNotFoundError:
            raise user_files.UnsafeEntry(errno.ENOENT, "Download cache missing") from None


class Transfer:
    """Only modify the cache entries observed before contacting the server."""
    def __init__(self, area, checksum):
        require(re.fullmatch("[a-f0-9]{64}", checksum))
        self.area = area
        self.folder = area.folder
        self.output = checksum
        self.part = checksum+".part"
        self.tag = checksum+".etag"
        self.expected = {key: user_files.entry(self.folder, key) for key in (self.output, self.part, self.tag)}

    def check(self):
        self.area.check()
        for name, previous in self.expected.items():
            require(user_files.entry(self.folder, name) == previous)

    @contextmanager
    def opened(self, name, write=False):
        before = self.expected[name]
        flags = os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
        flags |= os.O_RDWR if write else os.O_RDONLY
        if write and before is None:
            flags |= os.O_CREAT | os.O_EXCL
        try:
            fd = os.open(name, flags, 0o600, dir_fd=self.folder)
        except OSError as exc:
            if exc.errno in (errno.ENOENT, errno.ELOOP, errno.EISDIR, errno.ENXIO, errno.EEXIST):
                raise user_files.UnsafeEntry(exc.errno, "Download file changed") from None
            raise
        with os.fdopen(fd, "r+b" if write else "rb", buffering=0) as stream:
            info = user_files.stamp(os.fstat(fd))
            require((write and before is None) or before == info)
            require(user_files.entry(self.folder, name) == info)
            self.expected[name] = info
            yield stream

    def update(self, stream, name):
        info = user_files.stamp(os.fstat(stream.fileno()))
        require(info[:2] == self.expected[name][:2] and user_files.entry(self.folder, name) == info)
        self.expected[name] = info

    def cached(self, size):
        if self.expected[self.output] is None:
            return False
        with self.opened(self.output) as stream:
            valid = (self.expected[self.output][2] == size
                     and hashlib.file_digest(stream, "sha256").hexdigest() == self.output)
            self.check()
            return valid

    @property
    def received(self):
        return self.expected[self.part][2] if self.expected[self.part] else 0

    def resume(self, size):
        self.check()
        if self.expected[self.tag] and 0 < self.received < size:
            with self.opened(self.tag) as stream:
                value = stream.read(183).decode("ascii", "replace")
            if re.fullmatch(r'"[\x21\x23-\x7e]{1,180}"', value):
                return self.received, value
        return 0, ""

    @contextmanager
    def writer(self, offset, etag):
        self.check()
        with self.opened(self.part, True) as dest, self.opened(self.tag, True) as tag:
            self.check()
            if offset:
                require(dest.seek(0, os.SEEK_END) == offset)
            else:
                dest.truncate(0)
            self.update(dest, self.part)
            tag.truncate(0)
            if re.fullmatch(r'"[\x21\x23-\x7e]{1,180}"', etag):
                require(tag.write(etag.encode("ascii")) == len(etag))
            self.update(tag, self.tag)
            os.fsync(tag.fileno())
            yield dest
            self.check()
            os.fsync(dest.fileno())

    def append(self, stream, block):
        # A network read can block. Do not write if the file was linked or
        # changed while the client was waiting for the next bytes.
        expected = self.expected[self.part]
        require(user_files.stamp(os.fstat(stream.fileno())) == expected == user_files.entry(self.folder, self.part))
        if stream.write(block) != len(block):
            raise OSError(errno.ENOSPC, "Short cache write")
        self.update(stream, self.part)

    def forget_tag(self):
        self.check()
        if self.expected[self.tag] is not None:
            user_files.clear(self.area.root/self.tag, self.expected[self.tag], anchor=self.area.bound)
            self.expected[self.tag] = None

    def publish(self, size, control):
        """Retain a displaced entry until the exchange and both identities are checked."""
        self.check()
        previous, partial = self.expected[self.output], self.expected[self.part]
        with self.opened(self.part) as stream, (self.opened(self.output) if previous else nullcontext()) as old:
            if partial[2] != size or hashlib.file_digest(stream, "sha256").hexdigest() != self.output:
                self.forget_tag()
                return False
            control.check()
            self.check()
            try:
                atomic.rename(self.folder, self.part, self.output, exchange=old is not None)
            except (FileExistsError, FileNotFoundError):
                raise user_files.UnsafeEntry(errno.EEXIST, "Download conflict") from None
            published = user_files.stamp(os.fstat(stream.fileno()))
            require(published[:4] == partial[:4] and user_files.entry(self.folder, self.output) == published)
            os.fsync(self.folder)
            self.area.check()
            require(user_files.entry(self.folder, self.output) == published)
            if old:
                try:
                    displaced = user_files.entry(self.folder, self.part)
                    require(displaced and displaced[:4] == previous[:4]
                            and user_files.stamp(os.fstat(old.fileno())) == displaced)
                except user_files.UnsafeEntry:
                    if user_files.entry(self.folder, self.output) == published:
                        atomic.rename(self.folder, self.part, self.output, exchange=True)
                        os.fsync(self.folder)
                    raise
                os.unlink(self.part, dir_fd=self.folder)
            self.expected[self.output] = published
            self.expected[self.part] = None
            self.forget_tag()
            os.fsync(self.folder)
            return True
