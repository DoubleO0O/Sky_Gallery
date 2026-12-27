"""An opt-in, local snapshot of browser positions. No startup hooks or commands."""
from contextlib import contextmanager
from dataclasses import dataclass
import errno
import json
import math
import os
from pathlib import Path
import re
import stat

from . import catalog_scan, user_files
from .catalog_scan import CatalogError, directory, object_key, version, volume_key
from .formats import identify
from .model import View


MAX_BYTES = 8 << 20
MAX_ITEMS = 20_000
MAX_WINDOWS = 12
MAX_TABS = 64
FILENAME = "browsing.json"
INVALID = "浏览记录不可用或不完整，请重新选择图片"
OFFLINE = "图片离线或已变化，未更新上次记录"
CHANGED = "浏览记录已变化，请重新确认"
UNSAFE = "无法安全访问本机浏览记录，请检查权限和空间"


class Error(Exception):
    """User-facing message without filenames."""


def require(value, message=INVALID):
    if not value:
        raise Error(message)


def path():
    return user_files.home("STATE")/"sky-gallery"/"resume"/FILENAME


def directory_id(fd):
    info = os.fstat(fd)
    user_files.require(stat.S_IMODE(info.st_mode) == 0o700)
    return info.st_dev, info.st_ino


@dataclass(frozen=True)
class Record:
    """Only identity and version, no photo paths or file contents before consent."""
    parent: tuple | None
    version: tuple | None

    def anchor(self, fd):
        user_files.require(self.parent == directory_id(fd))


def prepare(allow_empty=False):
    try:
        with user_files.directory(path().parent, private=True) as fd:
            parent = directory_id(fd)
            try:
                info = os.stat(FILENAME, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                version = None
            else:
                require(stat.S_IMODE(info.st_mode) == 0o600 and info.st_size <= MAX_BYTES)
                version = user_files.stamp(info)
    except FileNotFoundError:
        parent = version = None
    except OSError:
        raise Error(UNSAFE) from None
    require(allow_empty or version is not None, "尚未保存浏览会话")
    return Record(parent, version)


@contextmanager
def checked(record):
    try:
        if record.parent is None:
            with user_files.directory(path().parent, create=True, private=True) as fd:
                record = Record(directory_id(fd), None)
        with user_files.directory(path().parent, anchor=record.anchor) as fd:
            require(user_files.entry(fd, FILENAME) == record.version, CHANGED)
            yield record
    except OSError as error:
        conflict = isinstance(error, user_files.UnsafeEntry) or error.errno in (errno.ENOENT, errno.EEXIST)
        raise Error(CHANGED if conflict else UNSAFE) from None


def forget(record=None):
    record = record or prepare()
    require(record.version is not None, CHANGED)
    with checked(record):
        user_files.clear(path(), record.version, anchor=record.anchor, prior_limit=MAX_BYTES)


def freeze(windows):
    """Copy mutable state on GTK. File access is confined to save/restore workers."""
    groups = []
    items = tabs = 0
    for win in windows:
        if not win.tabs:
            continue
        require(not (win.editor.busy or win.saving or win.pending or any(v.edits for v in win.tabs)),
                "请先另存所有草稿并等待当前操作完成")
        saved = []
        for view in win.tabs:
            tabs += 1
            items += len(view.files)
            require(tabs <= MAX_TABS and items <= MAX_ITEMS, "最多保存 64 个标签和 20,000 个列表项")
            require(not view.blocked and not view.conflict, OFFLINE)
            saved.append(dict(files=[(p, view.stamps.get(p)) for p in view.files], index=view.index,
                              zoom=view.zoom, dx=view.dx, dy=view.dy, part=view.part, lock=view.lock))
        groups.append(dict(tabs=saved, active=win.tabs.index(win.view)))
    require(1 <= len(groups) <= MAX_WINDOWS, "请在打开图片后保存，最多保存 12 个窗口")
    return groups


def fingerprint(file, volumes, previous=None):
    with directory(file.parent) as parent:
        fd = os.open(file.name, os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent)
        try:
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode), OFFLINE)
            cache_key = info.st_dev, os.fstat(parent).st_dev
            if cache_key not in volumes:
                volumes[cache_key] = volume_key(parent, info.st_dev)
            active = volumes[cache_key]
            key = object_key(fd, active)
            if previous and key and key != previous and active.startswith("btrfs-"):
                if info.st_dev not in volumes:
                    volumes[info.st_dev] = catalog_scan.volume(info.st_dev)
                if object_key(fd, volumes[info.st_dev]) == previous:
                    return version(info), previous
            return version(info), key
        finally:
            os.close(fd)


def local(text):
    require(isinstance(text, str) and text.startswith("/") and not text.startswith("//")
            and "\0" not in text)
    try:
        raw = os.fsencode(text)
    except UnicodeError:
        raise Error(INVALID) from None
    require(len(raw) <= 4095 and os.fsdecode(raw) == text)
    file = Path(text)
    require(str(file) == text and ".." not in file.parts and file.name and identify(file))
    return file


def encode(groups):
    volumes, known = {}, {}

    def entry(file, expected):
        local(str(file))
        if file not in known:
            try:
                known[file] = fingerprint(file, volumes)
            except (CatalogError, OSError):
                raise Error(OFFLINE) from None
        stamp, key = known[file]
        require(not expected or stamp == expected, OFFLINE)
        require(key, "文件系统缺少可靠的创建时间，不能安全保存本次列表")
        return [str(file), stamp, key]

    windows = []
    for group in groups:
        tabs = [tab | {"files": [entry(p, version) for p, version in tab["files"]]} for tab in group["tabs"]]
        windows.append(group | {"tabs": tabs})
    return {"schema": 1, "windows": windows}


def save(groups, record=None):
    record = record or prepare(allow_empty=True)
    snapshot = encode(groups)
    validate(snapshot)
    try:
        # Escape just the surrogate-escaped filename bytes, retaining compact UTF-8 for other names.
        data = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
            "utf-8", errors="backslashreplace")
    except (ValueError, UnicodeError):
        raise Error(INVALID) from None
    require(len(data) <= MAX_BYTES, "浏览记录超过 8 MiB，请减少列表项")
    with checked(record) as current:
        user_files.write(path(), data, expected=current.version, anchor=current.anchor, prior_limit=MAX_BYTES)


def validate(data):
    def integer(i, n):
        return type(i) is int and 0 <= i < n

    require(isinstance(data, dict) and set(data) == {"schema", "windows"}
            and type(data["schema"]) is int and data["schema"] == 1)
    groups = data["windows"]
    require(isinstance(groups, list) and 1 <= len(groups) <= MAX_WINDOWS)
    count = tabs = 0
    identities = {}
    for group in groups:
        require(isinstance(group, dict) and set(group) == {"active", "tabs"}
                and isinstance(group["tabs"], list) and integer(group["active"], len(group["tabs"])))
        for tab in group["tabs"]:
            require(isinstance(tab, dict) and set(tab) == {"files", "index", "zoom", "dx", "dy", "part", "lock"})
            files = tab["files"]
            require(isinstance(files, list) and integer(tab["index"], len(files))
                    and integer(tab["part"], 1024) and type(tab["lock"]) is bool)
            count += len(files)
            tabs += 1
            require(count <= MAX_ITEMS and tabs <= MAX_TABS)
            for key in ("zoom", "dx", "dy"):
                n = tab[key]
                require(type(n) in (int, float) and -1e10 < n < 1e10 and math.isfinite(n))
            require(0 <= tab["zoom"] <= 128)
            for row in files:
                require(isinstance(row, list) and len(row) == 3 and all(isinstance(s, str) for s in row))
                local(row[0])
                require(re.fullmatch(r"\d{1,20},\d{1,20},\d{1,20},-?\d{1,21},-?\d{1,21}", row[1])
                        and re.fullmatch("[0-9a-f]{64}", row[2]))
                require(identities.setdefault(row[0], row[1:]) == row[1:])


def distinct(fields):
    result = dict(fields)
    require(len(result) == len(fields))
    return result


def restore(record=None):
    record = record or prepare()
    require(record.version is not None, CHANGED)
    with checked(record):
        raw, _ = user_files.read(path(), MAX_BYTES, expected=record.version, anchor=record.anchor)
    require(len(raw) <= MAX_BYTES)
    try:
        data = json.loads(raw, object_pairs_hook=distinct)
        validate(data)
    except (ValueError, UnicodeError, RecursionError, TypeError):
        raise Error(INVALID) from None
    volumes, known, restored = {}, {}, []
    for group in data["windows"]:
        tabs = []
        for tab in group["tabs"]:
            rows = tab["files"]
            view = View([Path(row[0]) for row in rows], paused=True,
                        **{k: v for k, v in tab.items() if k != "files"})
            for file, (_, stamp, key) in zip(view.files, rows, strict=True):
                view.stamps[file] = stamp
                if file not in known:
                    try:
                        known[file] = fingerprint(file, volumes, key)
                    except (FileNotFoundError, NotADirectoryError, PermissionError):
                        known[file] = "SG-OFFLINE"
                    except (Error, CatalogError, OSError):
                        known[file] = "SG-CHANGED"
                current = known[file]
                if isinstance(current, str):
                    view.blocked[file] = current
                elif (current[1] != key or current[0].split(",", 1)[1:] != stamp.split(",", 1)[1:]):
                    view.blocked[file] = "SG-CHANGED"
                else:
                    view.stamps[file] = current[0]
            tabs.append(view)
        restored.append((tabs, group["active"]))
    with checked(record):
        return restored
