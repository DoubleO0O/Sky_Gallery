"""Recoverable local-file moves using the freedesktop.org Trash Specification.

GIO supplies the desktop's permission check. Its path-only trash operation
cannot tell us which inode was moved. Reserve the recovery record first, then
use the same checked, no-replace move as batch rename. Never unlink an image.
"""
from contextlib import ExitStack, contextmanager
from datetime import datetime
import errno
import os
from pathlib import Path
import secrets
import stat
from urllib.parse import quote_from_bytes

from .storage import (SaveError, _current, _directory, _mount, _move_checked,
                      _same_dir, _sync_dir, identity)


def permitted(path):
    from gi.repository import Gio, GLib
    try:
        file = Gio.File.new_for_path(os.fspath(path))
        info = file.query_info("access::can-trash", Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS)
        return info.get_attribute_boolean("access::can-trash")
    except GLib.Error:
        return False


def _private(fd):
    st = os.fstat(fd)
    if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
        raise SaveError("WRITE-TRASH")


def _child(parent, name, stack, *, shared=False):
    if not shared:
        try:
            os.mkdir(name, 0o700, dir_fd=parent)
        except FileExistsError:
            pass
        else:
            _sync_dir(parent)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
    fd = os.open(name, flags, dir_fd=parent)
    stack.callback(os.close, fd)
    if _mount(fd) != _mount(parent):
        raise SaveError("WRITE-TRASH")
    if shared:
        if not os.fstat(fd).st_mode & stat.S_ISVTX:
            raise SaveError("WRITE-TRASH")
    else:
        _private(fd)
    return fd


def _volume_trash(top, stack):
    # Try sticky .Trash/<uid>, then the private .Trash-<uid> layout. Never
    # create a shared trash, follow a link or change an existing permission.
    uid = str(os.getuid())
    try:
        shared = _child(top, ".Trash", stack, shared=True)
        return Path(".Trash")/uid, _child(shared, uid, stack)
    except (OSError, SaveError):
        return Path(".Trash-"+uid), _child(top, ".Trash-"+uid, stack)


def _directories(path, directory, stack):
    location = os.environ.get("XDG_DATA_HOME")
    data = Path(location) if location and os.path.isabs(location) else Path.home()/".local/share"
    home = stack.enter_context(_directory(data, create=True))
    mount = _mount(directory)
    if _mount(home) == mount:
        root = data/"Trash"
        trash = _child(home, "Trash", stack)
        stored = path
    else:
        top = path.parent
        while top.parent != top:
            with _directory(top.parent) as parent:
                if _mount(parent) != mount:
                    break
            top = top.parent
        volume = stack.enter_context(_directory(top))
        if _mount(volume) != mount:
            raise SaveError("WRITE-TRASH")
        relative, trash = _volume_trash(volume, stack)
        root = top/relative
        stored = path.relative_to(top)
    if path.is_relative_to(root):
        raise SaveError("WRITE-TRASH")
    files = _child(trash, "files", stack)
    info = _child(trash, "info", stack)
    return root, stored, trash, files, info


def _absent(directory, name):
    try:
        _current(directory, name)
    except FileNotFoundError:
        return True
    return False


@contextmanager
def _reserve(info, files, preferred, data):
    # The specification requires O_EXCL on the info entry before the move.
    # Also preserve orphaned files in a trash left by an interrupted writer.
    for attempt in range(32):
        name = preferred if attempt == 0 else "Gallery-"+secrets.token_hex(16)
        record = name+".trashinfo"
        if not _absent(files, name):
            continue
        try:
            handle = os.open(record, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                             0o600, dir_fd=info)
        except OSError as err:
            if err.errno in (errno.EEXIST, errno.ENAMETOOLONG):
                continue
            raise
        with os.fdopen(handle, "w+b") as stream:
            verified = None
            try:
                stream.write(data)
                stream.flush()
                verified = identity(os.fstat(handle))
                os.fsync(handle)
                _sync_dir(info)

                def check_record():
                    if (identity(_current(info, record)) != verified or os.fstat(handle).st_nlink != 1
                            or os.pread(handle, len(data)+1, 0) != data):
                        raise SaveError("WRITE-TRASH")

                yield name, check_record
                return
            except (OSError, SaveError) as error:
                # Remove only our own unmodified, unused recovery receipt.
                # If the move could not be undone, its metadata is essential.
                try:
                    unused = isinstance(error, FileExistsError) or _absent(files, name)
                    if (verified and unused and identity(_current(info, record)) == verified
                            and identity(os.fstat(handle)) == verified):
                        os.unlink(record, dir_fd=info)
                        _sync_dir(info)
                except (OSError, SaveError):
                    pass
                raise
    raise SaveError("WRITE-TRASH")


def recycle(path, directory, fd, original):
    if not permitted(path):
        raise SaveError("WRITE-TRASH")
    try:
        with ExitStack() as stack:
            root, stored, trash, files, info = _directories(path, directory, stack)
            escaped = quote_from_bytes(os.fsencode(stored))
            now = datetime.now().isoformat(timespec="seconds")
            data = f"[Trash Info]\nPath={escaped}\nDeletionDate={now}\n".encode("ascii")
            with _reserve(info, files, path.name, data) as (name, check_record):
                def verify():
                    for folder, handle in ((root, trash), (root/"files", files), (root/"info", info)):
                        _same_dir(folder, handle)
                        _private(handle)
                    check_record()

                _move_checked(path, directory, fd, original, files, name, check_target=verify,
                              conflict="WRITE-TRASH-CONFLICT")
    except SaveError as error:
        if error.code in ("WRITE-CHANGED", "WRITE-TRASH-CONFLICT"):
            raise
        raise SaveError("WRITE-TRASH") from None
    except OSError:
        raise SaveError("WRITE-TRASH") from None
