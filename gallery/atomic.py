"""Linux directory-relative moves which never silently replace a destination."""
import ctypes
import errno
import os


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
