"""Linux mount identities and directory-relative moves."""
import ctypes
import errno
import os
from pathlib import Path


def mount_id(fd):
    """Device and inode can be identical across distinct bind mounts."""
    for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines():
        if line.startswith("mnt_id:"):
            value = line.partition(":")[2].strip()
            if value.isascii() and value.isdecimal():
                return value
            break
    raise OSError(errno.ENOTSUP, "Mount identity unavailable")


def rename(directory, before, after, *, exchange=False, target_dir=None):
    libc = ctypes.CDLL(None, use_errno=True)
    if not hasattr(libc, "renameat2"):
        raise OSError(errno.ENOSYS, "renameat2")
    move = libc.renameat2
    move.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    move.restype = ctypes.c_int
    target_dir = directory if target_dir is None else target_dir
    # RENAME_EXCHANGE retains the displaced name. RENAME_NOREPLACE fails
    # if the destination exists, including a dangling symbolic link.
    if move(directory, os.fsencode(before), target_dir, os.fsencode(after), 2 if exchange else 1):
        raise OSError(ctypes.get_errno(), "renameat2")
