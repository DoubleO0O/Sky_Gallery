"""Read only an explicitly selected tree. Never follow directory links or reopen a swapped path."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
import ctypes
import fcntl
import hashlib
import os
from pathlib import Path
import stat
from struct import unpack_from
import weakref

from . import atomic
from .engine import DecodeError, MAX_INPUT, decode, identity
from .formats import VIDEO, identify, matches
from .raster import browse_options


class CatalogError(Exception):
    """Stable public error code only."""


@dataclass(frozen=True)
class Record:
    rel: str
    signature: str
    version: str
    digest: str
    visual: str
    taken: str
    kind: str
    size: int
    width: int
    height: int


def check(cancel):
    if cancel and cancel.is_set():
        raise CatalogError("LIB-CANCEL")


def birth(fd):
    # Linux statx(2), including its immutable creation time. A missing bit is
    # different from a valid zero. Never use modification time as birth time.
    query = getattr(ctypes.CDLL(None), "statx", None)
    if not query:
        return ""
    data = ctypes.create_string_buffer(256)
    if query(fd, b"", 0x1000, 0x0800, ctypes.byref(data)) != 0:
        return ""
    if not unpack_from("=I", data, 0)[0] & 0x0800:
        return ""
    seconds, ns = unpack_from("=qI", data, 80)
    return f"{seconds}.{ns:09d}"


def volume(device):
    links = Path("/dev/disk/by-uuid")
    try:
        for entry in links.iterdir():
            try:
                st = entry.stat()
            except OSError:
                continue
            if stat.S_ISBLK(st.st_mode) and st.st_rdev == device:
                return "uuid-"+hashlib.sha256(os.fsencode(entry.name)).hexdigest()
    except OSError:
        pass
    # A transient device number alone is insufficient across boots.
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        boot = ""
    if not boot:
        raise CatalogError("LIB-OFFLINE")
    return f"local-{device}-{boot}"


def btrfs_identity(directory_fd):
    """Use the mounted tree, not its boot-local anonymous device or a mount path."""
    # Linux x86_64 UAPI, linux/btrfs.h. Only query an open directory on Btrfs.
    fs_type = ctypes.create_string_buffer(256)
    statfs = getattr(ctypes.CDLL(None), "fstatfs", None)
    if (not statfs or statfs(directory_fd, fs_type) != 0
            or unpack_from("=I", fs_type)[0] != 0x9123683E):
        return None
    info, subvol = bytearray(1024), bytearray(504)
    try:
        if (fcntl.ioctl(directory_fd, 0x8400941F, info) != 0      # BTRFS_IOC_FS_INFO
                or fcntl.ioctl(directory_fd, 0x81F8943C, subvol) != 0):  # BTRFS_IOC_GET_SUBVOL_INFO
            return None
    except OSError:
        return None
    fsid, tree, uuid = info[16:32], subvol[:8], subvol[296:312]
    if not any(fsid) or not any(tree) or not any(uuid):
        return None
    # Snapshots can share inode numbers, creation times and bytes. Their tree
    # and UUID must differ. The transaction generation changes on normal writes.
    return "btrfs-"+hashlib.sha256(fsid+tree+uuid).hexdigest()


def volume_key(directory_fd, device):
    if os.fstat(directory_fd).st_dev == device:
        stable = btrfs_identity(directory_fd)
        if stable:
            return stable
    return volume(device)


def object_key(fd, dev):
    st = os.fstat(fd)
    created = birth(fd)
    key = f"{dev}:{st.st_ino}:{created}"
    return hashlib.sha256(key.encode()).hexdigest() if created else ""


def version(st):
    return ",".join(map(str, identity(st)))


class DirectoryChoice:
    """Pin an explicit directory choice until the accepted scan has committed."""
    def __init__(self, path, favorite=None):
        self.path = Path(path).absolute()
        if self.path == Path("/") or ".." in self.path.parts:
            raise CatalogError("LIB-SCOPE")
        self.favorite = favorite
        try:
            with directory(self.path) as fd:
                self._fd = os.dup(fd)
                weakref.finalize(self, os.close, self._fd)
                self.check(self.path, fd)
        except OSError:
            raise CatalogError("LIB-OFFLINE") from None

    def check(self, path, fd):
        if (path != self.path or not os.path.samestat(os.fstat(self._fd), os.fstat(fd))
                or atomic.mount_id(self._fd) != atomic.mount_id(fd)):
            raise CatalogError("LIB-SELECTION")
        if self.favorite:
            source, expected = self.favorite
            if source.absolute().parent != path:
                raise CatalogError("LIB-SELECTION")
            try:
                item = os.stat(source.name, dir_fd=fd, follow_symlinks=False)
            except OSError:
                raise CatalogError("LIB-SELECTION") from None
            if not stat.S_ISREG(item.st_mode) or identity(item) != expected:
                raise CatalogError("LIB-SELECTION")


@contextmanager
def directory(path, selection=None):
    if not path.is_absolute() or ".." in path.parts:
        raise CatalogError("LIB-SCOPE")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for part in path.parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        if selection is not None:
            selection.check(path, fd)
        yield fd
    finally:
        os.close(fd)


def root_token(fd, *, previous=None):
    st = os.fstat(fd)
    dev = volume_key(fd, st.st_dev)
    token = object_key(fd, dev)
    if previous and token and previous != token and dev.startswith("btrfs-"):
        legacy = volume(st.st_dev)
        if previous == object_key(fd, legacy):
            return token, dev, legacy
    if not token:
        # No birth time: do not use this value to identify individual files.
        token = hashlib.sha256(f"root:{dev}:{st.st_ino}".encode()).hexdigest()
    return token, dev, None


def require_separate_root(fd, other, expected):
    """Nested roots are allowed only across a boundary skipped by the walk."""
    try:
        with directory(other) as parent:
            if os.fstat(parent).st_dev == os.fstat(fd).st_dev:
                raise CatalogError("LIB-OVERLAP")
            token, _, legacy = root_token(parent, previous=expected)
            if token != expected and not legacy:
                raise CatalogError("LIB-VOLUME")
    except OSError:
        raise CatalogError("LIB-OFFLINE") from None


def opened(parent, name):
    fd = os.open(name, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= MAX_INPUT:
        os.close(fd)
        raise DecodeError("SG-INPUT")
    return os.fdopen(fd, "rb")


def taken_at(meta):
    value = meta.get("DateTimeOriginal", "")
    try:
        return datetime.strptime(value, "%Y:%m:%d %H:%M:%S").isoformat(sep=" ")
    except (ValueError, TypeError):
        return ""


def signature(frame):
    """Horizontal difference hash and channel means, never a stored thumbnail."""
    from PIL import Image, ImageStat
    im = Image.frombuffer("RGBA", (frame.width, frame.height), frame.rgba, "raw", "RGBA", 0, 1)
    small = im.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = bits*2 + int(small.getpixel((x, y)) > small.getpixel((x+1, y)))
    means = bytes(round(n) for n in ImageStat.Stat(im).mean)
    return f"{bits:016x}" + means.hex()


class LegacyKeys:
    """Translate known inode identities without decoding excluded formats."""
    def __init__(self, legacy, rows):
        self.legacy = legacy
        self.inodes = {row["version"].split(",", 2)[1] for row in rows
                       if row["signature"] and "," in row["version"]}
        self.aliases = {}

    @classmethod
    def for_scan(cls, fd, dev, legacy, rows):
        if legacy:
            return cls(legacy, rows)
        if not dev.startswith("btrfs-"):
            return None
        # A previous partial upgrade may have converted the root while an
        # original was absent. Only this boot can still prove its old key.
        device = os.fstat(fd).st_dev
        prefix = f"{device},"
        pending = [r for r in rows if not r["present"] and r["signature"] and r["version"].startswith(prefix)]
        if pending:
            try:
                return cls(volume(device), pending)
            except CatalogError:
                pass  # Stable identities do not depend on boot ID availability.
        return None

    def observe(self, parent, name, device, dev):
        # No read access to photo data is needed. Do not follow a replacement,
        # import an unselected file, or trust an inode number on its own.
        if str(os.stat(name, dir_fd=parent, follow_symlinks=False).st_ino) not in self.inodes:
            return
        fd = os.open(name, os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent)
        try:
            st = os.fstat(fd)
            if st.st_dev != device or not stat.S_ISREG(st.st_mode):
                return
            old, new = object_key(fd, self.legacy), object_key(fd, dev)
            if old and new:
                self.aliases[old] = new
        finally:
            os.close(fd)


def read_record(parent, name, rel, dev, kind, formats, cancel, old):
    with opened(parent, name) as source:
        fd = source.fileno()
        st = os.fstat(fd)
        key = object_key(fd, dev)
        stamp = version(st)
        if old and old.signature == key and old.version == stamp and old.kind in (formats | VIDEO):
            return old, True
        digest = hashlib.sha256()
        while block := source.read(1 << 19):
            check(cancel)
            digest.update(block)
        check(cancel)
        # Only the read-only, already-opened file is inherited by the decoder.
        frame = decode(Path(f"/proc/self/fd/{fd}"), edge=128, kind=kind, cancel=cancel,
                       **browse_options(kind, formats))
        check(cancel)
        if kind not in VIDEO:
            fmt = identify(name, frame.info)
            if not fmt or fmt.key not in formats:
                raise DecodeError("SG-MODULE")
            kind = fmt.key
        if identity(st) != frame.identity or version(os.stat(name, dir_fd=parent, follow_symlinks=False)) != stamp:
            raise DecodeError("SG-CHANGED")
        width, height = frame.info["source"]
        return Record(rel, key, stamp, digest.hexdigest(), signature(frame), taken_at(frame.info["meta"]),
                      kind, st.st_size, width, height), False


def enumerate_files(root, dev, formats, videos, recursive, previous, cancel, report, migration=None, excluded=()):
    result = []
    reused = errors = 0
    device = os.fstat(root).st_dev

    def interrupted(error):
        raise error

    for name, folders, files, parent in os.fwalk(".", dir_fd=root, follow_symlinks=False, onerror=interrupted):
        check(cancel)
        if os.fstat(parent).st_dev != device:
            folders.clear()
            continue
        folders[:] = sorted(d for d in folders if not d.startswith(".")
                            and (not excluded or Path(name)/d not in excluded)) if recursive else []
        for entry in sorted(files):
            check(cancel)
            if entry.startswith(".") or (excluded and Path(name)/entry in excluded):
                continue
            if migration:
                try:
                    migration.observe(parent, entry, device, dev)
                except OSError:
                    # Keep the old identity offline. A later same-boot rescan
                    # may prove it, but a name or digest is never sufficient.
                    pass
            candidates = [f for f in matches(entry) if f.key in formats]
            suffix = Path(entry).suffix.lower().lstrip(".")
            if not candidates and not (videos and suffix in VIDEO):
                continue
            kind = identify(entry).key if candidates else suffix
            rel = str(Path(name)/entry)
            try:
                st = os.stat(entry, dir_fd=parent, follow_symlinks=False)
                if not stat.S_ISREG(st.st_mode) or st.st_dev != device:
                    continue
                record, cached = read_record(parent, entry, rel, dev, kind, formats, cancel, previous.get(rel))
                result.append(record)
                reused += int(cached)
            except (OSError, DecodeError, UnicodeError):
                check(cancel)
                errors += 1
            if report and (len(result)+errors) % 5 == 0:
                report(len(result), errors)
    check(cancel)
    if report:
        report(len(result), errors)
    return result, reused, errors
