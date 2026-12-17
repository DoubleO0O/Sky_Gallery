"""Sequential libarchive reader for the restricted worker, never an extractor."""
import ctypes as C
from io import BytesIO
from pathlib import PurePosixPath
import re
import stat

MAX_ENTRIES = 1024
MAX_MEMBER = 96 * 1024 * 1024
MAX_EXPANDED = 512 * 1024 * 1024
MEDIA = frozenset("jpg jpeg png apng bmp gif webp tiff tif ico avif qoi dds tga pcx jp2".split())
NESTED = frozenset("zip tar 7z rar cbz cbr gz tgz xz bz2".split())


class ArchiveError(Exception):
    pass


def safe_name(value):
    if not value:
        raise ArchiveError("SG-ENCODING")
    try:
        name = value.decode("utf-8")
    except UnicodeDecodeError:
        raise ArchiveError("SG-ENCODING") from None
    name = name.replace("\\", "/")
    path = PurePosixPath(name)
    if (not name or name.startswith("/") or re.match(r"^[a-z]:", name, re.I)
            or ".." in path.parts or len(path.parts) > 32 or len(value) > 4096
            or any(ord(c) < 32 or ord(c) == 127 for c in name)):
        raise ArchiveError("SG-ARCHIVE-PATH")
    return path


def _api():
    lib = C.CDLL("libarchive.so.13")
    ptr = C.c_void_p
    for name, result, args in (
        ("archive_read_new", ptr, []),
        ("archive_read_support_format_zip", C.c_int, [ptr]),
        ("archive_read_support_format_7zip", C.c_int, [ptr]),
        ("archive_read_support_format_rar", C.c_int, [ptr]),
        ("archive_read_support_format_rar5", C.c_int, [ptr]),
        ("archive_read_open_fd", C.c_int, [ptr, C.c_int, C.c_size_t]),
        ("archive_read_next_header", C.c_int, [ptr, C.POINTER(ptr)]),
        ("archive_entry_pathname_utf8", C.c_char_p, [ptr]),
        ("archive_entry_size", C.c_int64, [ptr]),
        ("archive_entry_filetype", C.c_uint, [ptr]),
        ("archive_entry_hardlink", C.c_char_p, [ptr]),
        ("archive_entry_is_encrypted", C.c_int, [ptr]),
        ("archive_read_data", C.c_ssize_t, [ptr, ptr, C.c_size_t]),
        ("archive_read_data_skip", C.c_int, [ptr]),
        ("archive_read_free", C.c_int, [ptr]),
        ("archive_error_string", C.c_char_p, [ptr]),
        ("archive_format_name", C.c_char_p, [ptr]),
    ):
        func = getattr(lib, name)
        func.argtypes = args
        func.restype = result
    return lib


def member(stream, index, *, kra=False, kind=""):
    api = _api()
    archive = api.archive_read_new()
    if not archive:
        raise ArchiveError("SG-LIMIT")
    entry = C.c_void_p()
    stream.seek(0)

    def failure():
        message = (api.archive_error_string(archive) or b"").lower()
        if b"encrypt" in message or b"password" in message or b"passphrase" in message:
            raise ArchiveError("SG-ENCRYPTED")
        if b"volume" in message or b"split" in message or b"part of" in message:
            raise ArchiveError("SG-VOLUME")
        if b"convert" in message or b"utf" in message:
            raise ArchiveError("SG-ENCODING")
        raise ArchiveError("SG-DECODE")

    try:
        for coder in ("zip", "7zip", "rar", "rar5"):
            getattr(api, "archive_read_support_format_" + coder)(archive)
        if api.archive_read_open_fd(archive, stream.fileno(), 65536):
            failure()
        selected = None
        total = count = items = 0
        seen = set()
        while True:
            status = api.archive_read_next_header(archive, C.byref(entry))
            if status == 1:
                break
            if status != 0:
                failure()
            source = (api.archive_format_name(archive) or b"").lower()
            expected = {"zip": b"zip", "cbz": b"zip", "kra": b"zip",
                        "rar": b"rar", "cbr": b"rar", "7z": b"7-zip"}.get(kind)
            if expected and expected not in source:
                raise ArchiveError("SG-MISMATCH")
            items += 1
            if items > MAX_ENTRIES:
                raise ArchiveError("SG-LIMIT")
            path = safe_name(api.archive_entry_pathname_utf8(entry))
            if path in seen:
                raise ArchiveError("SG-ARCHIVE-PATH")
            seen.add(path)
            entry_type = api.archive_entry_filetype(entry)
            if api.archive_entry_is_encrypted(entry):
                raise ArchiveError("SG-ENCRYPTED")
            if entry_type == stat.S_IFDIR:
                continue
            if entry_type != stat.S_IFREG or api.archive_entry_hardlink(entry):
                raise ArchiveError("SG-ARCHIVE-PATH")
            length = api.archive_entry_size(entry)
            total += length
            if not 0 <= length <= MAX_MEMBER or total > MAX_EXPANDED:
                raise ArchiveError("SG-LIMIT")
            suffix = path.suffix.lower().lstrip(".")
            if suffix in NESTED:
                raise ArchiveError("SG-NESTED")
            show = str(path) == "mergedimage.png" if kra else suffix in MEDIA
            if show:
                take = count == index
                count += 1
                if take:
                    output = BytesIO()
                    block = C.create_string_buffer(65536)
                    while True:
                        n = api.archive_read_data(archive, block, len(block))
                        if n < 0:
                            failure()
                        if not n:
                            break
                        if output.tell() + n > length:
                            raise ArchiveError("SG-LIMIT")
                        output.write(block.raw[:n])
                    if output.tell() != length:
                        raise ArchiveError("SG-DECODE")
                    output.seek(0)
                    selected = output, str(path)[:240]
                    continue
            if api.archive_read_data_skip(archive) < 0:
                failure()
        if selected is None:
            raise ArchiveError("SG-PREVIEW" if kra else "SG-PART")
        return *selected, count
    finally:
        api.archive_read_free(archive)
