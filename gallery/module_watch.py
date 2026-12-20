"""Monitor system package changes and verify samples away from the GTK thread."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import user_files
from .formats import file_stamp, plan_modules
from .gtk import Gio, GLib
from .modules import Registry


class ModuleWatch:
    def __init__(self, app):
        self.app = app
        self.registry = app.registry
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="packages")
        self.monitors = []
        self.timer = 0
        self.generation = 0
        self.cycle = 0
        self.active = False
        self.closed = False
        self.again = False
        self.recheck = False
        self.deferred = None
        self.core = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT")
        self.initial = file_stamp(self.core) if self.registry.inventory.managed else None
        if self.registry.inventory.managed:
            directory = self.registry.inventory.directory
            for path in (directory.parent, directory, self.core.parent, Path("/var/lib/pacman/local")):
                try:
                    monitor = Gio.File.new_for_path(str(path)).monitor_directory(Gio.FileMonitorFlags.NONE)
                    monitor.connect("changed", self.changed)
                    self.monitors.append(monitor)
                except GLib.Error:
                    pass
        self.pool.submit(self.check_for_record)

    def check_for_record(self):
        # Construct the journal and import transaction code only if the
        # background probe finds something that needs reconciliation.
        try:
            pending = user_files.present(self.registry.journal_path)
        except OSError:
            # A missing or unsafe link target must not hide a bad record.
            pending = True
        if pending:
            GLib.idle_add(self.request)

    def changed(self, *_):
        self.request(650, verify=True)

    def request(self, delay=100, *, verify=False):
        if self.closed:
            return
        self.recheck |= verify
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(delay, self.refresh)

    def refresh(self):
        self.timer = 0
        if self.closed:
            return False
        if self.active or self.registry.running:
            self.again = True
            self.request(800)
            return False
        self.active, self.again = True, False
        self.cycle += 1
        generation = self.generation
        check, self.recheck = self.recheck, False
        future = self.pool.submit(self.scan)
        future.add_done_callback(lambda f: GLib.idle_add(self.scanned, f, generation, check))
        return False

    def scan(self):
        reg = self.registry
        if reg.inventory.managed and file_stamp(self.core) != self.initial:
            return None, None
        inventory, outcome = reg.reconcile_snapshot()
        return inventory or reg.snapshot(), outcome

    def stale(self, generation) -> bool:
        # running holds the (module, action) pair until the foreground operation ends.
        return self.closed or self.registry.running is not None or self.generation != generation

    def scanned(self, future, generation, check):
        if self.closed:
            return
        from .recovery import Outcome
        from .transactions import Failure
        self.active = False
        reg = self.registry
        if self.stale(generation):
            # A completed reconciliation can already have retired its journal.
            # Carry the notice across the foreground task, never the old inventory.
            if not future.cancelled() and future.exception() is None:
                previous, notice = future.result()
                if notice and notice.status != "broken":
                    self.deferred = previous.identity(notice.key), notice
            self.request(500, verify=check)
            return
        try:
            fresh, outcome = future.result()
        except Exception as exc:
            if isinstance(exc, Failure) and exc.code in ("M-LOCK", "M-CHANGED"):
                self.display(Outcome("busy").message if exc.code == "M-LOCK" else
                             "检查期间组件已更改，稍后将重新检测。")
                self.request(1800, verify=check)
            elif isinstance(exc, Failure) and exc.code == "M-STATE-ENTRY":
                reg.recovery = Outcome("unsafe")
                self.display(reg.recovery.message, notify=True, recovery=reg.recovery)
                self.finish_check(False)
            else:
                self.display(Outcome("unknown").message, notify=True)
                self.finish_check(False)
            return
        if fresh is None:
            if not reg.restart:
                reg.restart = True
                self.display("核心包已在外部更新。请先另存草稿，退出全部窗口后重启。", notify=True)
            self.finish_check(False)
            return
        changed = reg.probe(fresh)
        if self.deferred:
            identity, notice = self.deferred
            self.deferred = None
            if not outcome:
                outcome = (notice if fresh.identity(notice.key) == identity else
                           Outcome("changed", notice.key, notice.action, notice.stage))
        if reg.recovery and reg.recovery.status == "unsafe":
            reg.recovery = None
        if outcome:
            reg.recovery = outcome
            if outcome.status == "broken":
                reg.problems[outcome.key] = "M-LOADER"
            elif outcome.status in ("verified", "unconfirmed"):
                reg.problems.pop(outcome.key, None)
                reg.accepted(outcome.key)
            self.display(outcome.message, notify=True, recovery=outcome)
        keys = set(plan_modules(reg.formats, reg.features)[0])
        if check or changed:
            keys.update(changed)
        keys = sorted(key for key in keys if fresh.available(key)
                      and (check or reg.verified.get(key) != fresh.installed[key]))
        if changed:
            self.reload()
        self.display()
        if keys and not fresh.source:
            self.active = True
            self.verify_next(keys, generation, Registry({}, fresh), outcome is None)
        else:
            self.finish_check(outcome is None)

    def verify_next(self, keys, generation, registry, report):
        if self.stale(generation) or not keys:
            self.active = False
            if not self.stale(generation):
                self.finish_check(report)
            if not self.closed and (self.again or self.stale(generation)):
                self.request(500, verify=self.stale(generation))
            return
        key = keys.pop(0)
        self.registry.checking.add(key)
        self.display()

        def complete(future):
            from .transactions import Failure
            reg = self.registry
            reg.checking.discard(key)
            if not self.stale(generation):
                failed = key in reg.problems
                error = future.exception()
                if isinstance(error, Failure) and error.code == "M-CHANGED":
                    reg.verified.pop(key, None)
                    self.active = False
                    self.display()
                    self.request(500, verify=True)
                    return
                if error is None:
                    reg.problems.pop(key, None)
                    reg.accepted(key)
                else:
                    reg.problems[key] = "M-LOADER"
                    reg.verified.pop(key, None)
                if failed != (key in reg.problems):
                    self.reload()
                self.display()
            self.verify_next(keys, generation, registry, report)

        job = self.pool.submit(registry.verify, key)
        job.add_done_callback(lambda f: GLib.idle_add(complete, f))

    def finish_check(self, report):
        for window in self.app.get_windows():
            dialog = getattr(window, "modules_window", None)
            if dialog and not dialog.disposed and not dialog.busy:
                dialog.redetected(self.cycle, report)

    def display(self, message=None, *, notify=False, recovery=None):
        for window in self.app.get_windows():
            dialog = getattr(window, "modules_window", None)
            if dialog and not dialog.disposed and not dialog.busy:
                dialog.sync()
                if message:
                    if recovery is not None and not (dialog.last_error and dialog.copy.get_visible()):
                        dialog.show_recovery(recovery)
                    else:
                        dialog.status_message(message)
            elif notify and getattr(window, "alive", False):
                window.notify_user(message)

    def reload(self):
        win = next((w for w in self.app.get_windows() if getattr(w, "alive", False)), None)
        if win:
            win.modules_changed()

    def invalidate(self):
        self.generation += 1

    def stop(self):
        self.closed = True
        for monitor in self.monitors:
            monitor.cancel()
        if self.timer:
            GLib.source_remove(self.timer)
        self.pool.shutdown(wait=False, cancel_futures=True)
