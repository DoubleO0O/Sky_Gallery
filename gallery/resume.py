"""An opt-in, local snapshot of browser positions. No startup hooks or commands."""
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat

from .catalog_scan import CatalogError, directory, object_key, version, volume
from .formats import identify
from .model import View


MAX_BYTES = 8 << 20
MAX_ITEMS = 20_000
MAX_WINDOWS = 12
MAX_TABS = 64
FILENAME = "browsing.json"
INVALID = "浏览记录不可用或不完整，请重新选择图片"
OFFLINE = "图片离线或已变化，未更新上次记录"


class Error(Exception):
    """User-facing message without filenames."""


def require(value, message=INVALID):
    if not value:
        raise Error(message)


def path():
    home = Path(os.environ.get("XDG_STATE_HOME", Path.home()/".local/state"))
    return home/"sky-gallery"/"resume"/FILENAME


@contextmanager
def private(create=False):
    folder = path().parent
    require(folder.is_absolute() and folder.anchor == "/" and ".." not in folder.parts)
    try:
        if create:
            parent = Path("/")
            for component in folder.parts[1:]:
                with directory(parent) as fd:
                    try:
                        os.mkdir(component, mode=0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                parent /= component
        with directory(folder) as fd:
            info = os.fstat(fd)
            require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700)
            yield fd
    except FileNotFoundError:
        raise Error("尚未保存浏览会话") from None
    except (CatalogError, OSError):
        raise Error("无法安全访问本机浏览记录，请检查权限和空间") from None


def allowed(fd):
    metadata = os.fstat(fd)
    require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == os.getuid() and metadata.st_nlink == 1
            and stat.S_IMODE(metadata.st_mode) == 0o600 and metadata.st_size <= MAX_BYTES)


def existing(folder):
    try:
        fd = os.open(FILENAME, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=folder)
    except FileNotFoundError:
        return False
    try:
        allowed(fd)
        return True
    finally:
        os.close(fd)


def forget():
    with private() as folder:
        require(existing(folder), "尚未保存浏览会话")
        os.unlink(FILENAME, dir_fd=folder)
        os.fsync(folder)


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


def fingerprint(file, volumes):
    with directory(file.parent) as parent:
        fd = os.open(file.name, os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=parent)
        try:
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode), OFFLINE)
            if info.st_dev not in volumes:
                volumes[info.st_dev] = volume(info.st_dev)
            return version(info), object_key(fd, volumes[info.st_dev])
        finally:
            os.close(fd)


def local(text):
    require(isinstance(text, str) and text.startswith("/") and not text.startswith("//")
            and "\0" not in text and len(os.fsencode(text)) <= 4095)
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


def save(groups):
    snapshot = encode(groups)
    validate(snapshot)
    try:
        data = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    except (ValueError, UnicodeError):
        raise Error(INVALID) from None
    require(len(data) <= MAX_BYTES, "浏览记录超过 8 MiB，请减少列表项")
    with private(create=True) as folder:
        existing(folder)
        tmp = ".new-"+secrets.token_hex(16)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600, dir_fd=folder)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            existing(folder)
            os.replace(tmp, FILENAME, src_dir_fd=folder, dst_dir_fd=folder)
            os.fsync(folder)
        finally:
            try:
                os.unlink(tmp, dir_fd=folder)
            except FileNotFoundError:
                pass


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


def restore():
    with private() as folder:
        require(existing(folder), "尚未保存浏览会话")
        fd = os.open(FILENAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=folder)
        with os.fdopen(fd, "rb") as source:
            allowed(fd)
            raw = source.read(MAX_BYTES+1)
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
                        known[file] = fingerprint(file, volumes)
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
    return restored
