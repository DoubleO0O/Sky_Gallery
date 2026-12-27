"""Track changes to a user-imported list, without scanning neighbouring files."""
from dataclasses import dataclass
import os
from pathlib import Path
import stat
from threading import Event

from . import exchange, metrics
from .catalog_scan import birth, version
from .formats import identify
from .gtk import Gio, GLib


MAX_FOLDERS = 64
MAX_BINDINGS = 256


@dataclass(frozen=True)
class Binding:
    stamp: str
    created: str


def bind(path):
    """Do not retain open handles that would prevent device removal."""
    fd = os.open(path, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("not a file")
        return Binding(version(info), birth(fd))
    finally:
        os.close(fd)


def inspect(source, before, target, parents, occupied):
    """A move requires a paired event, a new in-scope name and the original file."""
    try:
        if exchange.stamp(source) == before.stamp:
            return None
        # A new occupant at the old path is a conflict, not a rename.
        return False
    except FileNotFoundError:
        pass
    except (OSError, exchange.ListError):
        return False
    if (not before.created or not target or target in occupied or target.parent not in parents
            or not identify(target) or ".." in target.parts):
        return False
    try:
        after = bind(target)
        if (after.created != before.created or after.stamp.rsplit(",", 1)[0] != before.stamp.rsplit(",", 1)[0]
                or not exchange.same_file(target, after.stamp)):
            return False
        return after
    except (OSError, ValueError):
        return False


def arm(paths, stamps, cancel):
    monitors, identities = {}, {}
    flags = Gio.FileMonitorFlags.WATCH_MOVES
    for path in paths:
        if cancel.is_set():
            break
        parent = path.parent
        if parent not in monitors and len(monitors) < MAX_FOLDERS:
            try:
                monitors[parent] = Gio.File.new_for_path(str(parent)).monitor_directory(flags)
            except GLib.Error:
                monitors[parent] = None
        try:
            entry = bind(path)
            if entry.stamp == stamps[path]:
                identities[path] = entry
        except (OSError, ValueError):
            pass
    return {p: m for p, m in monitors.items() if m}, identities


class SelectionWatch:
    """Only monitor the active imported tab. Recheck identity on every later load."""
    def __init__(self, win, view):
        self.win, self.view = win, view
        self.cancel = Event()
        self.monitors = {}
        self.bound = {}
        self.pending = {}
        self.timer = 0
        self.busy = False
        self.revision = view.revision
        start = max(0, min(view.index-MAX_BINDINGS//2, len(view.files)-MAX_BINDINGS))
        window = view.files[start:start+MAX_BINDINGS]
        self.paths = [view.current, *(p for p in window if p != view.current and p in view.stamps)]
        self.expected = {p: view.stamps[p] for p in self.paths}
        job = win.app.io.submit(arm, self.paths, self.expected, self.cancel)
        job.add_done_callback(lambda f: GLib.idle_add(self.armed, f))

    def live(self):
        return (not self.cancel.is_set() and self.win.alive and self.win.view is self.view
                and self.view.revision == self.revision)

    def close(self):
        self.cancel.set()
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        for monitor in self.monitors.values():
            monitor.cancel()
        self.monitors.clear()
        self.pending.clear()

    def armed(self, future):
        if future.cancelled() or future.exception():
            return
        self.monitors, self.bound = future.result()
        if not self.live():
            self.close()
            return
        for monitor in self.monitors.values():
            monitor.connect("changed", self.changed)
        for path in self.paths:
            self.pending[path] = None
        self.schedule()

    def changed(self, _monitor, file, other, event):
        if not self.live() or not file.get_path():
            return
        first = Path(file.get_path())
        second = Path(other.get_path()) if other and other.get_path() else None
        kind = Gio.FileMonitorEvent
        if event in (kind.PRE_UNMOUNT, kind.UNMOUNTED):
            self.pending.update((p, None) for p in self.paths if p.parent == first)
        else:
            if event == kind.MOVED_IN and second:
                first, second = second, first
            moved = event in (kind.RENAMED, kind.MOVED_OUT, kind.MOVED_IN) and second
            if first in self.expected:
                if moved:
                    self.pending[first] = second
                else:
                    self.pending.setdefault(first, None)
            if moved and second in self.expected:
                self.pending.setdefault(second, None)
            if moved:
                for origin, target in list(self.pending.items()):
                    if origin != first and target == first:
                        self.pending[origin] = second
        if self.pending:
            self.schedule()

    def schedule(self):
        if not self.timer and not self.busy and self.live():
            self.timer = GLib.timeout_add(135, self.flush)

    def flush(self):
        self.timer = 0
        if not self.live() or not self.pending:
            return False
        if self.win.saving or self.win.editor.busy or self.win.app.writing.intersection(self.pending):
            self.schedule()
            return False
        changes, self.pending = self.pending, {}
        occupied, parents = set(self.view.files), set(self.monitors)
        pending = [(p, self.bound.get(p, Binding(self.expected[p], "")), target)
                   for p, target in changes.items() if p in self.expected]

        def check():
            return [(p, target, inspect(p, prior, target, parents, occupied)) for p, prior, target in pending
                    if not self.cancel.is_set()]

        self.busy = True
        job = self.win.app.io.submit(check)
        job.add_done_callback(lambda f: GLib.idle_add(self.ready, f, changes))
        return False

    def ready(self, future, changes):
        self.busy = False
        if not self.live():
            return
        win, tab = self.win, self.view
        if win.saving or win.editor.busy or win.app.writing.intersection(changes):
            self.pending = changes | self.pending
            self.schedule()
            return
        if future.cancelled() or future.exception():
            win.notify_user("无法检查文件变更，请重新选择")
            return
        moves, conflicts = {}, set()
        for source, target, result in future.result():
            if result is None or source in self.pending or tab.stamps.get(source) != self.expected.get(source):
                continue
            if result and target not in moves.values() and not (tab.current == source and tab.edits):
                moves[source] = target
                tab.stamps.pop(source)
                tab.stamps[target] = result.stamp
            else:
                conflicts.add(source)
        if not moves and not conflicts:
            self.schedule()
            return
        old = tab.current
        win.desktop.reset()
        win.desktop.stop()
        win.app.cache.clear()
        win.app.thumb_cache.clear()
        if win.reference.view and win.reference.view.current in moves.keys() | conflicts:
            win.reference.close()
        if moves:
            tab.files = [moves.get(p, p) for p in tab.files]
            metrics.emit("relocated", count=len(moves), index=tab.index,
                         across=any(p.parent != dst.parent for p, dst in moves.items()))
        tab.revision += 1
        self.revision = tab.revision
        win.rebuild_tabs()
        if win.library:
            win.library.paths_changed(set(moves) | set(moves.values()) | conflicts)
        if old in conflicts:
            win.pause_motion()
            metrics.emit("changed", index=tab.index, draft=bool(tab.edits))
            if tab.edits:
                tab.conflict = True
                win.update_status()
                win.notify_user("原图已变化，已保留草稿。请另存副本，不会覆盖原件")
            else:
                for key in ("visible", "detail", "prefetch"):
                    win.loader.stop(key)
                win.reset_display()
                win.loaded(None, "SG-CHANGED", False)
                win.notify_user("文件被移走、删除或替换，已停止显示原图")
        elif old in moves:
            tab.clear_history()
            win.show_current()
            win.notify_user("原图已移动或改名，已核对新位置")
        else:
            win.filmstrip.refresh()
            win.notify_user("列表中的文件已变化，已保留其余图片")
        for path in conflicts:
            self.bound.pop(path, None)
        if moves and win.desktop.watch is self:
            win.desktop.watch_selection(tab, renew=True)
        else:
            self.schedule()
