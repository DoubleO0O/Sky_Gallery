"""User-initiated file manager actions. No background clipboard access."""
from dataclasses import replace
from pathlib import Path
import threading

from . import exchange, metrics, session_bus
from .gtk import Gio, GLib, button, confirm


class Desktop:
    def __init__(self, win):
        self.win = win
        self.cancel = None
        self.transfer = None
        self.timeout = 0
        self.observer = None
        self.preparing_follow = False
        self.watchdog = 0
        self.following = None
        self.indicator = None
        self.watch = None

    def reset(self):
        self.preparing_follow = False
        if self.cancel:
            self.cancel.set()
            self.cancel = None
        if self.transfer:
            self.transfer.cancel()
            self.transfer = None
        if self.timeout:
            GLib.source_remove(self.timeout)
            self.timeout = 0

    def close(self):
        self.reset()
        self.stop()
        if self.watch:
            self.watch.close()
            self.watch = None

    def watch_selection(self, view, *, renew=False):
        if self.watch and (renew or not self.watch.live() or view.current not in self.watch.expected):
            self.watch.close()
            self.watch = None
        if not self.watch and view.session and view.current in view.stamps:
            from .selection_watch import SelectionWatch
            self.watch = SelectionWatch(self.win, view)

    def work(self, task, done, *, preparing_follow=False):
        self.reset()
        self.preparing_follow = preparing_follow
        win = self.win
        origin, request = win.view, win.load_number
        self.cancel = cancel = threading.Event()

        def progress(n, total):
            def update():
                if self.cancel is cancel and win.alive and request == win.load_number:
                    win.notify_user(f"正在按拍摄时间排序 · {n} / {total} · Esc 取消")
            GLib.idle_add(update)

        def ready(future):
            if cancel.is_set() or not win.alive or self.cancel is not cancel:
                return
            self.cancel = None
            self.preparing_follow = False
            if win.view is not origin or request != win.load_number:
                return
            try:
                value = future.result()
            except exchange.ListError as exc:
                win.notify_user(str(exc))
            except Exception:
                win.notify_user("文件列表暂时不可用，请检查来源或重新选择")
            else:
                done(value)

        future = win.app.io.submit(task, cancel, progress)
        future.add_done_callback(lambda f: GLib.idle_add(ready, f))

    def paste(self):
        self.reset()
        win = self.win
        clipboard = win.get_clipboard()
        self.transfer = pending = Gio.Cancellable()
        data = bytearray()
        request = win.load_number

        def failed():
            if self.transfer is pending:
                self.reset()
                win.notify_user("无法读取文件列表，请先在文件管理器中复制图片")

        def expired():
            self.timeout = 0
            failed()
            return GLib.SOURCE_REMOVE

        def opened(source, result):
            if self.transfer is not pending:
                return
            try:
                stream, mime = source.read_finish(result)
            except GLib.Error:
                failed()
                return
            if not stream:
                failed()
                return

            def chunk(reader, reply):
                if self.transfer is not pending:
                    return
                try:
                    packet = reader.read_bytes_finish(reply).get_data()
                except GLib.Error:
                    failed()
                    return
                if packet:
                    data.extend(packet)
                    if len(data) > exchange.MAX_BYTES:
                        failed()
                        return
                    reader.read_bytes_async(65536, GLib.PRIORITY_DEFAULT, pending, chunk)
                    return
                reader.close_async(GLib.PRIORITY_DEFAULT, None, None)
                self.reset()
                if not win.alive or request != win.load_number:
                    return
                self.import_files(lambda: exchange.parse_list(
                    data, copied=mime == "x-special/gnome-copied-files", local_bytes=True))
            stream.read_bytes_async(65536, GLib.PRIORITY_DEFAULT, pending, chunk)

        self.timeout = GLib.timeout_add_seconds(8, expired)
        clipboard.read_async(["text/uri-list", "x-special/gnome-copied-files"],
                             GLib.PRIORITY_DEFAULT, pending, opened)

    def import_files(self, files):
        win = self.win
        anchor = win.view.current if win.view else None

        def accepted(selection):
            other = win.open_here(selection.files, exact=True, selection=selection)
            if selection.skipped:
                other.notify_user(f"已跳过 {selection.skipped} 个重复项或非图片")
            metrics.emit("selection", count=len(selection.files), index=selection.index)

        self.work(lambda stop, _: exchange.prepare(files(), anchor, stop), accepted)

    def order(self):
        win, view = self.win, self.win.view
        if not view or len(view.files) < 2 or len(view.files) > exchange.MAX_FILES:
            win.notify_user("请先打开包含 2 至 20,000 张图片的列表")
            return
        if view.blocked:
            win.notify_user("列表含离线或已变化的图片，请重新选择后再排序")
            return
        self.stop()
        files, current = list(view.files), view.current
        stamps = dict(view.stamps)
        enabled = win.app.registry.active_formats

        def sort(stop, progress):
            initial = exchange.prepare(files, current, stop)
            if any(stamps.get(p, stamp) != stamp for p, stamp in initial.stamps.items()):
                raise exchange.ListError("原列表有文件变化，请重新选择")
            return exchange.by_capture(initial, enabled, stop, progress)

        def ordered(result):
            if win.view is not view or view.current != current or view.files != files:
                return
            view.files, view.index, view.stamps = result.files, result.index, result.stamps
            view.revision += 1
            self.watch_selection(view)
            win.update_status()
            win.filmstrip.refresh()
            win.loader.stop("prefetch")
            win.prefetch()
            win.notify_user(f"拍摄时间从新到旧 · {result.undated} 张时间未知，排在末尾")
            metrics.emit("ordered", count=len(view.files), index=view.index, unknown=result.undated)

        win.notify_user("正在读取拍摄时间 · 按 Esc 取消")
        self.work(sort, ordered)

    def reveal(self):
        win, view = self.win, self.win.view
        if not view or not win.canvas.frame:
            win.notify_user("请先打开一张可读的图片")
            return
        file = view.current
        expected = view.stamps.get(file) or ",".join(map(str, win.canvas.frame.identity))

        manager = "org.freedesktop.FileManager1"

        def verify(cancel, _progress):
            if not exchange.same_file(file, expected):
                return None, None
            try:
                bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                with session_bus.pinned(bus, manager) as (owner, _pid, poll):
                    if cancel.is_set() or not exchange.same_file(file, expected):
                        return None, None
                    if session_bus.current(bus, manager, owner, poll):
                        return bus, owner
            except session_bus.ERRORS:
                pass
            return None, ""

        def send(result):
            bus, owner = result
            if not bus:
                metrics.emit("reveal", accepted=False)
                win.notify_user("文件已移动、离线或被替换，请核对原图" if owner is None else
                                "文件管理器离线或无法确认属于本次登录，未发送路径，原列表已保留")
                return
            self.transfer = pending = Gio.Cancellable()

            def completed(connection, result):
                if self.transfer is not pending:
                    return
                self.transfer = None
                try:
                    connection.call_finish(result)
                except GLib.Error:
                    metrics.emit("reveal", accepted=False)
                    if win.alive:
                        win.notify_user("文件管理器未响应，原列表已保留")
                else:
                    metrics.emit("reveal", accepted=True)
            uri = Gio.File.new_for_path(str(file)).get_uri()
            bus.call(owner, "/org/freedesktop/FileManager1", manager, "ShowItems",
                     GLib.Variant("(ass)", ([uri], "")), GLib.VariantType.new("()"),
                     session_bus.NO_START, 4000, pending, completed)

        self.work(verify, send)

    def toggle_follow(self):
        if self.observer or self.preparing_follow:
            self.stop("已停止跟随")
            return
        win, view = self.win, self.win.view
        if not view or not view.session:
            win.notify_user("请先在 Harbor 中复制搜索结果，再按 Ctrl+V 打开")
            return
        if view.edits or win.saving or win.editor.busy:
            win.notify_user("请先处理当前编辑")
            return

        revision, session, number = view.revision, view.session, win.load_number

        def live():
            return (win.alive and win.view is view and win.load_number == number
                    and view.session == session and view.revision == revision
                    and not view.edits and not win.saving and not win.editor.busy)

        def attach_if_current(scope):
            if live():
                self.attach(view, scope)

        def start():
            if not live():
                return
            # Copy the selection while GTK owns it. Encoding and hashing up
            # to 20,000 search labels belongs on the I/O worker.
            snapshot = replace(view, files=list(view.files), stamps=dict(view.stamps))
            win.notify_user("正在核对跟随列表 · Esc 取消")
            self.work(lambda cancel, _: exchange.FollowScope(snapshot, cancel=cancel),
                      attach_if_current, preparing_follow=True)

        confirm(win, "跟随 Sky Harbor 的选择？",
                "本次只读取当前登录会话中 Harbor 选中行的文件名和原目录。"
                "只显示已粘贴或拖入的图片，不接收目录外的新文件。"
                "请在 Harbor 的搜索结果列表中使用方向键。切换标签、退出或点击停止会结束跟随。",
                "开始跟随", start)

    def attach(self, view, scope):
        win = self.win
        self.stop()
        self.reset()
        self.following = scope
        flags = Gio.SubprocessFlags
        try:
            self.observer = child = Gio.Subprocess.new(
                ["/usr/bin/python3", "-IB", str(Path(__file__).with_name("harbor_observer.py"))],
                flags.STDIN_PIPE | flags.STDOUT_PIPE | flags.STDERR_SILENCE)
            child.get_stdin_pipe().write_all(scope.salt, None)
        except GLib.Error:
            self.stop("不能启动桌面联动，请检查辅助功能组件")
            return
        pipe = Gio.DataInputStream.new(child.get_stdout_pipe())
        win.playback.end_slides()

        def expired():
            self.watchdog = 0
            self.stop("Harbor 未响应，请检查本地会话及辅助功能")
            return GLib.SOURCE_REMOVE

        def received(reader, result):
            if child is not self.observer or not win.alive:
                return
            try:
                text, _ = reader.read_line_finish_utf8(result)
                if not text:
                    self.stop("Harbor 已离线或辅助功能不可用，原列表已保留")
                    return
                if self.watchdog:
                    if text != "ready 1":
                        raise ValueError
                    GLib.source_remove(self.watchdog)
                    self.watchdog = 0
                    if not self.indicator:
                        self.indicator = button("media-playback-stop-symbolic", "停止跟随 Harbor  Ctrl+G",
                                                self.toggle_follow)
                        win.header.pack_end(self.indicator)
                    self.indicator.set_visible(True)
                    win.notify_user("正在跟随 Harbor 选图 · Ctrl+G 停止")
                    metrics.emit("follow", active=True)
                else:
                    seq, code = text.split()
                    target = scope.receive(win.view, int(seq), code)
                    if (view is not win.view or view.revision != scope.revision or view.edits
                            or win.editor.busy or win.saving):
                        self.stop("列表或编辑已变化，已停止跟随")
                        return
                    if target is None:
                        win.notify_user("所选图片不在本次列表中，保留当前图片")
                    else:
                        metrics.emit("peer", serial=int(seq), index=target)
                        if target != view.index:
                            win.navigate(target-view.index)
            except (GLib.Error, ValueError):
                self.stop("与 Harbor 的连接已结束，列表保留")
                return
            reader.read_line_async(GLib.PRIORITY_DEFAULT, None, received)
        self.watchdog = GLib.timeout_add_seconds(7, expired)
        pipe.read_line_async(GLib.PRIORITY_DEFAULT, None, received)

    def stop(self, reason=None):
        if self.preparing_follow:
            self.reset()
        self.following = None
        if self.watchdog:
            GLib.source_remove(self.watchdog)
            self.watchdog = 0
        if self.observer:
            child, self.observer = self.observer, None
            child.force_exit()
            metrics.emit("follow", active=False)
        if self.indicator:
            self.indicator.set_visible(False)
        if reason and self.win.alive:
            self.win.notify_user(reason)
