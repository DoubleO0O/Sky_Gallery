"""Bounded local file selections, independent of the desktop transport."""
from dataclasses import dataclass, replace
import os
from pathlib import Path
import re
import stat
from urllib.parse import unquote_to_bytes, urlsplit

from .catalog_scan import taken_at, version
from .engine import DecodeError, decode
from .formats import identify, matches
from .harbor_observer import harbor_label, selection_code
from .model import View
from .raster import browse_options


MAX_BYTES = 4 * 1024 * 1024
MAX_FILES = 20_000


class ListError(Exception):
    """A short explanation without clipboard data."""


def checked(path):
    if (not path.is_absolute() or path.anchor != "/" or ".." in path.parts or not path.name
            or "\x00" in str(path) or len(os.fsencode(path)) > 4095):
        raise ListError("列表中有无效的本地路径")
    return path


def parse_list(data, *, copied=False, local_bytes=False):
    if not 0 < len(data) <= MAX_BYTES:
        raise ListError("文件列表为空或超过 4 MiB")
    try:
        lines = data.decode("utf-8").replace("\r\n", "\n").split("\n")
        if copied and lines.pop(0) not in ("copy", "cut"):
            raise ListError("剪贴板不是可识别的文件列表")
        paths = []
        for uri in lines:
            if not uri or uri.startswith("#"):
                continue
            if (not uri.startswith("file://") or len(uri) > 16384 or len(paths) >= MAX_FILES
                    or re.search(r"[\x00-\x20\x7f?#]|%(?:2[fF]|00)|(?!%[a-fA-F0-9]{2})%", uri)):
                raise ListError("仅接受有效的本地文件列表，最多 20,000 项")
            ref = urlsplit(uri)
            if ref.netloc not in ("", "localhost") or not ref.path.startswith("/") or ref.path.startswith("//"):
                raise ListError("请先将远程目录挂载到本机")
            # Keep the URI stream itself strictly UTF-8. The Linux clipboard
            # may percent-encode bytes that do not form Unicode filenames.
            raw = unquote_to_bytes(ref.path)
            paths.append(checked(Path(os.fsdecode(raw) if local_bytes else raw.decode("utf-8"))))
    except (ValueError, UnicodeError):
        raise ListError("无法识别文件列表的编码") from None
    if not paths:
        raise ListError("没有可打开的本地文件")
    return paths


def stamp(path):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise ListError("文件列表中含有链接或特殊文件，已停止打开")
    return version(st)


def same_file(path, expected):
    try:
        return bool(expected) and stamp(path) == expected
    except (OSError, ListError):
        return False


@dataclass(frozen=True)
class Selection:
    files: list
    stamps: dict
    index: int
    skipped: int = 0
    undated: int = 0

    def view(self):
        return View(list(self.files), index=self.index, session=os.urandom(16).hex(), stamps=dict(self.stamps))


def prepare(paths, current=None, cancel=None):
    if not 1 <= len(paths) <= MAX_FILES:
        raise ListError("请选择 1 至 20,000 个本地文件")
    stamps = {}
    for path in paths:
        if cancel and cancel.is_set():
            raise ListError("已取消")
        if identify(checked(path)) is None or path in stamps:
            continue
        try:
            stamps[path] = stamp(path)
        except OSError:
            raise ListError("列表中有文件已离线、被移动或不可读，原列表已保留") from None
    if not stamps:
        raise ListError("列表中没有可识别的图片")
    files = list(stamps)
    return Selection(files, stamps, files.index(current) if current in stamps else 0, len(paths)-len(files))


def by_capture(selection, enabled, cancel, progress=None):
    """Stable descending order, without substituting filesystem dates."""
    dates = {}
    for i, path in enumerate(selection.files):
        if cancel.is_set():
            raise ListError("已取消排序")
        if not same_file(path, selection.stamps.get(path)):
            raise ListError("列表中的文件有变化，已保留原顺序")
        fmt = identify(path)
        if fmt and any(f.key in enabled for f in matches(path)):
            try:
                frame = decode(path, edge=96, kind=fmt.key, cancel=cancel, **browse_options(fmt.key, enabled))
            except DecodeError:
                pass
            else:
                if ",".join(map(str, frame.identity)) != selection.stamps[path]:
                    raise ListError("图片在读取期间发生变化，已取消排序")
                if identify(path, frame.info).key in enabled and (date := taken_at(frame.info.get("meta", {}))):
                    dates[path] = date
        if progress and (i+1) % 10 == 0:
            progress(i+1, len(selection.files))
    if cancel.is_set() or not dates:
        raise ListError("已取消排序" if cancel.is_set() else "没有可用的拍摄时间，保留原顺序")
    ordered = sorted(selection.files, key=lambda path: dates.get(path, ""), reverse=True)
    current = selection.files[selection.index]
    return replace(selection, files=ordered, index=ordered.index(current), undated=len(ordered)-len(dates))


class FollowScope:
    """A short-lived, tab-local allowlist. Drop stale or out-of-range receipts."""
    def __init__(self, view, *, cancel=None):
        if not view.session or not view.files or len(view.files) > MAX_FILES:
            raise ListError("请先粘贴或拖入文件管理器的图片列表")
        self.session, self.revision = view.session, view.revision
        self.salt = os.urandom(32)
        self.positions = {}
        for i, path in enumerate(view.files):
            if cancel and cancel.is_set():
                raise ListError("已取消跟随")
            if path not in view.stamps:
                continue
            code = self.identifier(path)
            # Never let a later row win if two entries share a receipt.
            self.positions[code] = None if code in self.positions else i
        self.serial = 0

    def identifier(self, path):
        return selection_code(self.salt, harbor_label(path.parent), harbor_label(path.name))

    def receive(self, view, serial, identifier):
        if (not view or self.session != view.session or self.revision != view.revision
                or type(serial) is not int or serial <= self.serial):
            return None
        self.serial = serial
        return self.positions.get(identifier)
