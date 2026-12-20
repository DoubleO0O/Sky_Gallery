"""Verified saves, collision-free batch operations and trash-only deletion.

Use directory file descriptors throughout. The encoded temporary is decoded by
the isolated reader before publication. No check-then-replace on a new name.
"""
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
import errno
import fcntl
import hashlib
import os
from pathlib import Path
import secrets
import stat
import weakref

from . import atomic
from .engine import DecodeError, decode, identity
from .formats import identify, matches
from .raster import browse_options

OUTPUT = {"png": "PNG", "jpg": "JPEG", "jpeg": "JPEG", "webp": "WEBP", "tiff": "TIFF", "tif": "TIFF"}
MESSAGES = {
    "WRITE-CHANGED": "文件或目录已被替换。请核实原件，重新打开图片或选择目标目录。",
    "WRITE-BUSY": "文件正在被占用，请关闭其他编辑程序后再试。",
    "WRITE-EXISTS": "目标已存在，请选择新名称。",
    "WRITE-READONLY": "目标为只读或没有写入权限。",
    "WRITE-ACCESS": "无法保留原图的访问权限，已停止覆盖。请在个人目录另存为新文件。",
    "WRITE-SPACE": "目标空间不足，已停止写入。",
    "WRITE-OFFLINE": "目录或设备不可用，请重新连接。",
    "WRITE-VERIFY": "输出文件复开校验失败，已停止保存。",
    "WRITE-UNSAFE": "无法安全操作此路径或文件系统，请另存到本地普通目录。",
    "WRITE-FORMAT": "可另存为 PNG、JPEG、WebP 或 TIFF。",
    "WRITE-DEPTH": "当前画面的精度低于原图，不能覆盖。请另存为 8 位副本。",
    "WRITE-COMPOUND": "此 JPEG 可能含有视频或其他附加内容，不能覆盖原图。另存副本只保留当前画面。",
    "WRITE-TIFF-COMPOUND": "此 TIFF 可能含有子图或图层，不能覆盖原图。另存副本只保留当前画面。",
    "WRITE-CANCEL": "操作已取消。",
    "WRITE-TRASH": "回收站不可用，已停止删除。",
    "WRITE-MOVE-CONFLICT": "改名时文件或目录发生变化。请核对原位置和预览中的新名称，暂勿重复操作。",
    "WRITE-TRASH-CONFLICT": "移入回收站期间发生冲突。请检查原位置和回收站，暂勿重复删除。",
    "WRITE-CONFLICT": "保存时发生冲突，请勿再次覆盖。请核对目标文件与目录中的隐藏文件 .sky-gallery-*.part，再另存副本。",
    "WRITE-SYNC": "设备未确认持久保存。请核对目标文件和可能保留的隐藏文件 .sky-gallery-*.part，暂勿断开设备。",
    "WRITE-IO": "写入未完成，请核对目录、可用空间和权限。",
}


class SaveError(Exception):
    def __init__(self, code):
        super().__init__(MESSAGES[code])
        self.code = code


def _error(error):
    if isinstance(error, DecodeError):
        return SaveError("WRITE-VERIFY")
    code = {
        errno.EEXIST: "EXISTS", errno.EACCES: "READONLY", errno.EROFS: "READONLY",
        errno.EPERM: "READONLY", errno.EAGAIN: "BUSY", errno.ENOSPC: "SPACE",
        errno.EDQUOT: "SPACE", errno.ELOOP: "UNSAFE", errno.ENOTDIR: "UNSAFE",
        errno.ENODEV: "OFFLINE", errno.ENOENT: "OFFLINE", errno.ESTALE: "OFFLINE",
        errno.EXDEV: "UNSAFE", errno.ENOSYS: "UNSAFE", errno.ENOTSUP: "UNSAFE",
        errno.EINVAL: "UNSAFE",
    }.get(error.errno, "IO")
    return SaveError("WRITE-" + code)


def _cancelled(token):
    if token and token.is_set():
        raise SaveError("WRITE-CANCEL")


def _path(value):
    path = Path(value)
    if not path.name or ".." in path.parts or "\0" in str(path):
        raise SaveError("WRITE-UNSAFE")
    return path.absolute()


@contextmanager
def _directory(path, *, create=False):
    """Do not follow symlinks, including in parents of a writable filename."""
    if path.anchor != "/" or ".." in path.parts:
        raise SaveError("WRITE-UNSAFE")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY | os.O_CLOEXEC
    fd = os.open("/", flags)
    try:
        for part in path.parts[1:]:
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _mount(fd):
    # File IDs can be identical across different bind mounts of one volume.
    for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines():
        if line.startswith("mnt_id:"):
            return line.split()[1]
    raise SaveError("WRITE-UNSAFE")


def _same_handles(a, b):
    if not os.path.samestat(os.fstat(a), os.fstat(b)) or _mount(a) != _mount(b):
        raise SaveError("WRITE-CHANGED")


def _same_dir(path, fd):
    with _directory(path) as current:
        _same_handles(current, fd)


class Destination:
    """Keep one selected directory alive, so inode reuse cannot redirect a save."""

    def __init__(self, path):
        self.path = Path(path).absolute()
        if ".." in self.path.parts:
            raise SaveError("WRITE-UNSAFE")
        try:
            with _directory(self.path) as directory:
                self._fd = os.dup(directory)
                weakref.finalize(self, os.close, self._fd)
        except OSError as error:
            raise _error(error) from None

    def check(self, path, directory):
        if self.path != path:
            raise SaveError("WRITE-CHANGED")
        _same_handles(self._fd, directory)


def _current(directory, name):
    return os.stat(name, dir_fd=directory, follow_symlinks=False)


def _ensure(directory, path, expected):
    _same_dir(path.parent, directory)
    if identity(_current(directory, path.name)) != expected:
        raise SaveError("WRITE-CHANGED")


@contextmanager
def _original(path, expected, *, exclusive=True):
    with _directory(path.parent) as directory:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                     dir_fd=directory)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or identity(st) != expected:
                raise SaveError("WRITE-CHANGED")
            fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            _ensure(directory, path, expected)
            yield directory, fd, st
        finally:
            os.close(fd)


def _rename(directory, before, after, *, exchange=False, target_dir=None, temporary=False):
    # Linux RENAME_NOREPLACE and RENAME_EXCHANGE. Refuse filesystems which
    # cannot provide the requested primitive instead of relaxing guarantees.
    target_dir = directory if target_dir is None else target_dir
    try:
        atomic.rename(directory, before, after, exchange=exchange, target_dir=target_dir)
    except OSError as error:
        if (exchange or not temporary or directory != target_dir
                or error.errno not in {errno.ENOSYS, errno.EINVAL, errno.ENOTSUP}):
            raise
        # Some shared filesystems implement atomic hard links but not
        # RENAME_NOREPLACE. link() cannot overwrite a competing destination.
        # A crash can leave two names for the same data, never zero names.
        first = _current(directory, before)
        os.link(before, after, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
        _sync_dir(directory)
        if not (os.path.samestat(first, _current(directory, after))
                and os.path.samestat(first, _current(directory, before))):
            raise SaveError("WRITE-CONFLICT")
        os.unlink(before, dir_fd=directory)


def _sync_dir(directory):
    try:
        os.fsync(directory)
    except OSError:
        raise SaveError("WRITE-SYNC") from None


def _hash(fd):
    with os.fdopen(os.dup(fd), "rb") as stream:
        stream.seek(0)
        return hashlib.file_digest(stream, "sha256").digest()


def _encode(output, frame, fmt, quality):
    from PIL import Image
    if not 1 <= quality <= 100:
        raise SaveError("WRITE-FORMAT")
    im = Image.frombytes("RGBA", (frame.width, frame.height), frame.rgba)
    args = {}
    if fmt == "JPEG":
        base = Image.new("RGB", im.size, "white")
        base.paste(im, mask=im.getchannel("A"))
        im = base
        args.update(quality=quality, subsampling=0)
    elif fmt == "WEBP":
        args.update(quality=quality, method=4)
    elif fmt == "PNG":
        args.update(compress_level=6)
    elif fmt == "TIFF":
        args.update(compression="tiff_deflate")
    im.save(output, format=fmt, **args)


def _validate(fd, frame, fmt):
    check = decode(Path(f"/proc/self/fd/{fd}"), kind=fmt.lower())
    if (check.info["format"] != fmt or check.width != frame.width or
            check.height != frame.height or check.info["parts"] != 1):
        raise SaveError("WRITE-VERIFY")
    if fmt in ("PNG", "TIFF") and frame.rgba != check.rgba:
        raise SaveError("WRITE-VERIFY")


def _same_after_move(st, before):
    # A rename changes ctime, but must preserve content, links and permissions.
    return (identity(st)[:4] == identity(before)[:4] and st.st_nlink == before.st_nlink
            and (st.st_uid, st.st_gid, st.st_mode) == (before.st_uid, before.st_gid, before.st_mode))


def _renamed(st, before):
    return st.st_nlink == 1 and _same_after_move(st, before)


_ACCESS_ACL = "system.posix_acl_access"


def _access_acl(fd):
    try:
        return os.getxattr(fd, _ACCESS_ACL)
    except OSError as error:
        if error.errno == errno.ENODATA:
            return None
        raise


def _preserve_access(source, before, output):
    """Do not activate a directory's inherited readers when restoring mode bits."""
    try:
        created = os.fstat(output)
        if (created.st_uid != before.st_uid or created.st_gid != before.st_gid
                or before.st_mode & 0o7000):
            raise SaveError("WRITE-ACCESS")
        access = _access_acl(source)
        if identity(os.fstat(source)) != identity(before):
            raise SaveError("WRITE-CHANGED")
        if access is not None:
            # The kernel restores the corresponding permission bits and mask
            # together. A prior chmod could expose the temporary to new users.
            os.setxattr(output, _ACCESS_ACL, access)
        else:
            if _access_acl(output) is not None:
                os.removexattr(output, _ACCESS_ACL)
            os.fchmod(output, stat.S_IMODE(before.st_mode))
        final = os.fstat(output)
        if ((final.st_uid, final.st_gid, final.st_mode) != (before.st_uid, before.st_gid, before.st_mode)
                or _access_acl(output) != access):
            raise SaveError("WRITE-ACCESS")
    except OSError:
        raise SaveError("WRITE-ACCESS") from None


def _finish_save(directory, name, target, output, verified, encoded_hash, original):
    """Check both sides of the exchange before disposing of either name."""
    try:
        published = _current(directory, target.name)
        displaced = _current(directory, name) if original is not None else None
        if not _renamed(published, verified) or _hash(output) != encoded_hash:
            raise SaveError("WRITE-CONFLICT")
        if original is not None:
            fd, previous, digest = original
            unchanged = _renamed(displaced, previous) and _hash(fd) == digest
        # Hashing and directory sync can take time. A writer with an already
        # open file can ignore flock, and a directory entry may have changed.
        _sync_dir(directory)
        try:
            _same_dir(target.parent, directory)
        except SaveError:
            raise SaveError("WRITE-CONFLICT") from None
        if (identity(_current(directory, target.name)) != identity(published)
                or identity(os.fstat(output)) != identity(published)):
            raise SaveError("WRITE-CONFLICT")
        if original is None:
            return published
        final = _current(directory, name)
        if not os.path.samestat(final, displaced):
            raise SaveError("WRITE-CONFLICT")
        if not unchanged or identity(final) != identity(displaced) or identity(os.fstat(fd)) != identity(final):
            # The old name still identifies the displaced file. Restore the
            # newer user data, leaving the edited pixels available in memory.
            _rename(directory, name, target.name, exchange=True)
            returned = _current(directory, name)
            if (not _renamed(returned, published) or _hash(output) != encoded_hash
                    or not os.path.samestat(_current(directory, target.name), final)
                    or identity(_current(directory, name)) != identity(returned)):
                raise SaveError("WRITE-CONFLICT")
            os.unlink(name, dir_fd=directory)
            _sync_dir(directory)
            raise SaveError("WRITE-CHANGED")
        os.unlink(name, dir_fd=directory)
        _sync_dir(directory)
        return published
    except OSError:
        # After a successful exchange the hidden entry can be the user's
        # original. Never run pre-publication cleanup on these names.
        raise SaveError("WRITE-CONFLICT") from None


def overwrite_issue(source, frame):
    """The dialog and the writer must agree even when the decoder cannot prove a single image."""
    if frame.info.get("source_bits", 8) > 8:
        return "WRITE-DEPTH"
    if (frame.info.get("parts") != 1 or frame.info.get("preview")
            or OUTPUT.get(source.suffix[1:].lower()) != frame.info["format"]):
        return "WRITE-UNSAFE"
    if frame.info["format"] == "JPEG" and frame.info.get("jpeg_single") is not True:
        return "WRITE-COMPOUND"
    if frame.info["format"] == "TIFF" and frame.info.get("tiff_single") is not True:
        return "WRITE-TIFF-COMPOUND"
    return None


def export(source, target, frame, *, quality=92, replace_source=False, cancel=None, before_commit=None,
           destination=None, recover=False):
    """Only an explicit, new-name draft rescue may omit the original read lock."""
    if frame.info.get("preview"):
        raise SaveError("WRITE-VERIFY")
    source, target = _path(source), _path(target)
    fmt = OUTPUT.get(target.suffix.lower()[1:])
    if not fmt:
        raise SaveError("WRITE-FORMAT")
    if replace_source and source != target:
        raise SaveError("WRITE-UNSAFE")
    if replace_source and (issue := overwrite_issue(source, frame)):
        raise SaveError(issue)
    if source == target and not replace_source:
        raise SaveError("WRITE-EXISTS")
    if recover and (replace_source or not frame.info.get("edited") or not isinstance(destination, Destination)):
        raise SaveError("WRITE-UNSAFE")
    _cancelled(cancel)
    try:
        guard = nullcontext((None, None, None)) if recover else _original(
            source, frame.identity, exclusive=replace_source)
        with guard as (origin, src, old):
            if replace_source and (old.st_nlink != 1 or old.st_uid != os.getuid()
                                   or not old.st_mode & stat.S_IWUSR or not os.access(source, os.W_OK)):
                raise SaveError("WRITE-READONLY")
            digest = _hash(src) if replace_source else None
            with _directory(target.parent) as directory:
                if destination is not None:
                    destination.check(target.parent, directory)
                if not recover and source.parent == target.parent:
                    _same_handles(origin, directory)
                if not replace_source:
                    try:
                        _current(directory, target.name)
                    except FileNotFoundError:
                        pass
                    else:
                        raise SaveError("WRITE-EXISTS")
                name = ".sky-gallery-" + secrets.token_hex(16) + ".part"
                fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                             0o600, dir_fd=directory)
                with os.fdopen(fd, "w+b") as output:
                    created = os.fstat(fd)
                    staged = True
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        _encode(output, frame, fmt, quality)
                        output.flush()
                        if replace_source:
                            _preserve_access(src, old, fd)
                        os.fsync(fd)
                        _cancelled(cancel)
                        verified = os.fstat(fd)
                        _validate(fd, frame, fmt)
                        encoded_hash = _hash(fd)
                        if before_commit:
                            before_commit()
                        _cancelled(cancel)
                        if not recover:
                            _ensure(origin, source, frame.identity)
                        _same_dir(target.parent, directory)
                        if (verified.st_nlink != 1 or identity(_current(directory, name)) != identity(verified)
                                or identity(os.fstat(fd)) != identity(verified)):
                            raise SaveError("WRITE-CHANGED")
                        _rename(directory, name, target.name, exchange=replace_source, temporary=True)
                        staged = False
                        published = _finish_save(directory, name, target, fd, verified, encoded_hash,
                                                 (src, old, digest) if replace_source else None)
                    finally:
                        try:
                            if staged and os.path.samestat(_current(directory, name), created):
                                os.unlink(name, dir_fd=directory)
                        except FileNotFoundError:
                            pass
                # Shared filesystems can finalize ctime only at the last
                # writable close. Return the same identity a reopen will see.
                saved = _current(directory, target.name)
                if not _renamed(saved, published):
                    raise SaveError("WRITE-CONFLICT")
                return identity(saved)
    except (DecodeError, OSError) as error:
        raise _error(error) from None


def _sync_move(directory, target_dir):
    _sync_dir(target_dir)
    if target_dir != directory:
        _sync_dir(directory)


def _undo_move(directory, name, target_dir, target, moved, conflict):
    """Return only the entry just moved, and never replace a new occupant."""
    try:
        current = _current(target_dir, target)
        if not os.path.samestat(current, moved):
            raise SaveError(conflict)
        _rename(target_dir, target, name, target_dir=directory)
        _sync_move(target_dir, directory)
        if not os.path.samestat(_current(directory, name), current):
            raise SaveError(conflict)
    except (OSError, SaveError):
        raise SaveError(conflict) from None
    raise SaveError("WRITE-CHANGED")


def _move_checked(source, directory, fd, original, target_dir, target, *,
                  check_target=None, conflict="WRITE-MOVE-CONFLICT"):
    """Move an existing entry without unlinking a pathname supplied by a user."""
    digest = _hash(fd)
    if check_target:
        check_target()
    _ensure(directory, source, identity(original))
    _rename(directory, source.name, target, target_dir=target_dir)
    try:
        moved = _current(target_dir, target)
    except OSError:
        raise SaveError(conflict) from None
    try:
        if not _same_after_move(moved, original) or _hash(fd) != digest:
            raise SaveError(conflict)
        _sync_move(directory, target_dir)
        if check_target:
            check_target()
        _same_dir(source.parent, directory)
        if (identity(_current(target_dir, target)) != identity(moved)
                or identity(os.fstat(fd)) != identity(moved)):
            raise SaveError(conflict)
    except (OSError, SaveError):
        _undo_move(directory, source.name, target_dir, target, moved, conflict)
    return identity(moved)


def safe_rename(source, target, expected):
    source, target = _path(source), _path(target)
    if source.parent != target.parent:
        raise SaveError("WRITE-UNSAFE")
    try:
        with _original(source, expected) as (directory, fd, original):
            return _move_checked(source, directory, fd, original, directory, target.name)
    except OSError as error:
        raise _error(error) from None


def checked_trash(path, expected):
    from .trash import recycle
    path = _path(path)
    try:
        with _original(path, expected) as (directory, fd, original):
            recycle(path, directory, fd, original)
    except OSError as error:
        raise _error(error) from None


@dataclass(frozen=True)
class BatchRow:
    source: Path
    target: Path
    expected: tuple
    conflict: str
    destination: Destination | None = None


@dataclass(frozen=True)
class Outcome:
    row: BatchRow
    status: str
    code: str = ""
    stamp: str = ""


def batch_plan(inputs, directory, prefix, start=1, extension=None, *, stamps=None, destination=None):
    if (not prefix or prefix in (".", "..") or "/" in prefix or "\\" in prefix
            or len(prefix.encode()) > 200 or any(ord(c) < 32 for c in prefix)
            or not 0 <= start <= 99999999 or (extension and extension not in OUTPUT)):
        raise ValueError("请使用可用的文件名前缀、编号和导出格式")
    if directory is not None:
        directory = Path(directory).absolute()
        destination = destination or Destination(directory)
        try:
            with _directory(directory) as handle:
                destination.check(directory, handle)
        except OSError as error:
            raise _error(error) from None
    rows = []
    used = set()
    for n, item in enumerate(inputs, start):
        source = _path(item)
        folder = source.parent if directory is None else Path(directory)
        target = _path(folder / f"{prefix}{n:03}.{extension or source.suffix[1:]}")
        conflict = ""
        expected = ()
        try:
            st = source.lstat()
            if not stat.S_ISREG(st.st_mode):
                conflict = "来源不是普通文件"
            else:
                expected = identity(st)
                if stamps and source in stamps and stamps[source] != ",".join(map(str, expected)):
                    conflict = "来源已变化，请重新选择"
            if not conflict and (os.path.lexists(target) or target in used):
                conflict = "名称冲突"
        except OSError:
            conflict = "来源不可用"
        rows.append(BatchRow(source, target, expected, conflict, destination))
        used.add(target)
    return rows


def process_batch(rows, action, *, quality=92, cancel=None, edits=(), allowed=None):
    if action not in ("rename", "export"):
        raise ValueError("未知批量操作")
    from .edits import apply_edits
    for row in rows:
        if cancel and cancel.is_set():
            yield Outcome(row, "取消", "WRITE-CANCEL")
            continue
        if row.conflict:
            yield Outcome(row, "跳过", row.conflict)
            continue
        try:
            if action == "rename":
                result = safe_rename(row.source, row.target, row.expected)
            else:
                kind = identify(row.source)
                if not kind or (allowed is not None and not any(f.key in allowed for f in matches(row.source))):
                    raise DecodeError("SG-MODULE")
                frame = decode(row.source, kind=kind.key, cancel=cancel, **browse_options(kind.key, allowed))
                if frame.identity != row.expected:
                    raise SaveError("WRITE-CHANGED")
                if allowed is not None and identify(row.source, frame.info).key not in allowed:
                    raise DecodeError("SG-MODULE")
                result = export(row.source, row.target, apply_edits(frame, edits, cancel),
                                quality=quality, cancel=cancel, destination=row.destination)
        except (SaveError, DecodeError, InterruptedError, ValueError, OSError) as err:
            code = err.code if isinstance(err, SaveError) else str(err) if isinstance(err, DecodeError) else "WRITE-IO"
            stopped = cancel and cancel.is_set()
            yield Outcome(row, "取消" if stopped else "失败", "WRITE-CANCEL" if stopped else code)
        else:
            yield Outcome(row, "成功", stamp=",".join(map(str, result)))
