"""GTK playback controls with one cancellable look-ahead frame per window."""
from .gtk import GLib, Gtk, box, button, label, on
from .engine import ERRORS
from .sequence import next_part, translated_transform
from .canvas import Canvas
from .model import View
from .filenames import display_name


class Playback:
    def __init__(self, host):
        self.host = host
        self.strip = box(False, 6)
        self.strip.add_css_class("sequence")
        self.strip.set_visible(False)
        self.strip.set_halign(Gtk.Align.CENTER)
        self.strip.set_valign(Gtk.Align.END)
        self.strip.set_margin_bottom(14)
        self.previous = button("go-previous-symbolic", "上一帧、页或条目  Page Up", lambda: self.step(-1))
        self.play = button("media-playback-start-symbolic", "播放或暂停动图  P", self.toggle)
        self.next = button("go-next-symbolic", "下一帧、页或条目  Page Down", lambda: self.step(1))
        self.position = label()
        self.position.set_max_width_chars(25)
        self.strip.append(self.previous)
        self.strip.append(self.play)
        self.strip.append(self.position)
        self.strip.append(self.next)
        self.timer = 0
        self.slides = 0
        self.showing = False
        self.active = False
        self.requested = None
        self.buffer = None
        self.due = False

    def clear(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.host.loader.stop("sequence")
        self.requested = self.buffer = None
        self.active = self.due = False

    def stop(self, *, remember=True):
        was_active = self.active
        self.clear()
        self.end_slides()
        if self.host.view and remember:
            self.host.view.paused = True
        self.refresh()
        if was_active and remember and self.host.alive and self.host.inspector:
            self.host.inspector.refresh()

    def reset_image(self):
        self.clear()
        self.strip.set_visible(False)
        if self.slides:
            GLib.source_remove(self.slides)
            self.slides = 0

    def on_image(self):
        frame, view = self.host.canvas.frame, self.host.view
        if frame and view:
            m = frame.info
            self.active = bool(m.get("media") == "animation" and not view.paused and not view.edits
                               and self.host.settings.get("animate", True))
            if self.active:
                self.schedule()
        self.refresh()
        self.schedule_slide()

    def refresh(self):
        frame, view = self.host.canvas.frame, self.host.view
        if not frame or not view or frame.info["parts"] < 2:
            self.strip.set_visible(False)
            return
        media = frame.info["media"]
        count = frame.info["parts"]
        item = frame.info.get("item", "")
        unit = {"animation": "帧", "pages": "页", "archive": "项"}[media]
        self.position.set_text(f"{item}  {view.part+1} / {count} {unit}".strip())
        self.position.set_tooltip_text(item or self.position.get_text())
        self.play.set_visible(media == "animation")
        self.play.set_icon_name("media-playback-pause-symbolic" if self.active else "media-playback-start-symbolic")
        self.play.set_tooltip_text("暂停动图  P" if self.active else "播放动图  P")
        self.previous.set_sensitive(view.part > 0 and not view.edits)
        self.next.set_sensitive(view.part+1 < count and not view.edits)
        self.strip.set_visible(True)

    def toggle(self):
        win = self.host
        frame, view = win.canvas.frame, win.view
        if not frame or frame.info["media"] != "animation" or not self.can_move():
            return
        if self.active:
            self.stop()
            return
        self.clear()
        self.active, view.paused = True, False
        if view.part+1 == frame.info["parts"]:
            view.rounds = 0
            self.load(frame.info.get("first_animation_frame", 0), 0, 0)
        else:
            self.schedule()
        self.refresh()

    def can_move(self):
        win = self.host
        if not win.view or not win.canvas.frame or win.editor.busy or win.saving or win.pending:
            return False
        if win.view.edits:
            win.notify_user("请先处理当前帧的编辑")
            return False
        return True

    def step(self, delta):
        if not self.can_move():
            return
        win = self.host
        current = self.requested if self.requested is not None and not self.active else win.view.part
        target = current + delta
        self.stop()
        if not 0 <= target < win.canvas.frame.info["parts"]:
            win.notify_user("已到首项或末项")
            return
        self.load(target, 0, 0)

    def schedule(self):
        win = self.host
        info = win.canvas.frame.info
        jump = next_part(win.view.part, info["parts"], win.view.rounds, info["plays"],
                         info.get("first_animation_frame", 0))
        if not jump:
            self.active, win.view.paused = False, True
            self.refresh()
            if win.inspector:
                win.inspector.refresh()
            return
        delay = info.get("delay") or 100
        if win.view.part < info.get("first_animation_frame", 0):
            delay = 0
        self.load(jump[0], jump[1], max(10, min(3600000, delay)))

    def load(self, part, rounds, milliseconds):
        win = self.host
        view = win.view
        source = view.current
        expected = win.canvas.frame.identity
        self.requested = part
        self.due = not milliseconds
        self.buffer = None

        def deliver(frame, error, _hit):
            if view is not win.view or source != view.current or part != self.requested:
                return
            if frame and frame.identity != expected:
                error = "SG-CHANGED"
            if error:
                self.stop()
                win.notify_user(ERRORS.get(error, "当前项无法打开") + " · " + error)
                return
            self.buffer = (frame, part, rounds)
            self.present()

        def tick():
            self.timer = 0
            self.due = True
            self.present()
            return GLib.SOURCE_REMOVE
        if milliseconds:
            self.timer = GLib.timeout_add(milliseconds, tick)
        win.loader.load("sequence", source, deliver, part, **win.decode_options(source))

    def present(self):
        if not self.due or not self.buffer:
            return
        win, view = self.host, self.host.view
        frame, part, rounds = self.buffer
        self.buffer = self.requested = None
        self.due = False
        if not win.alive or view.edits or win.editor.busy:
            self.stop()
            return
        view.part, view.rounds = part, rounds
        view.clear_history()
        win.canvas.display(frame)
        win.update_status()
        win.update_panels()
        self.refresh()
        if self.active:
            self.schedule()

    def toggle_slides(self):
        if self.showing:
            self.end_slides()
            self.host.notify_user("幻灯片已停止")
        elif self.can_move() and len(self.host.view.files) > 1:
            self.showing = True
            self.schedule_slide()
            self.host.notify_user("正在播放幻灯片 · 按 F5 停止")
        else:
            self.host.notify_user("请打开至少两张图片")

    def schedule_slide(self):
        if self.showing and not self.slides:
            interval = self.host.settings.get("slide_seconds", 4)
            self.slides = GLib.timeout_add(1000*int(max(1, min(300, interval))), self.advance_slide)

    def advance_slide(self):
        self.slides = 0
        win = self.host
        if (not self.showing or not win.alive or not win.view or win.view.edits or not win.is_active()
                or win.view.index+1 >= len(win.view.files) or win.saving):
            self.end_slides()
            return GLib.SOURCE_REMOVE
        win.navigate(1)
        return GLib.SOURCE_REMOVE

    def end_slides(self):
        if self.slides:
            GLib.source_remove(self.slides)
            self.slides = 0
        self.showing = False


class Comparison:
    """A pinned reference stays local to the current window."""
    def __init__(self, host):
        self.host = host
        self.view = None
        self.settings = host.settings
        self.widget = box(True, 0)
        self.widget.set_visible(False)
        self.canvas = Canvas(self)
        self.widget.append(self.canvas)
        bar = box(False, 6)
        bar.add_css_class("strip")
        self.caption = label("", hexpand=True, xalign=0)
        self.caption.set_max_width_chars(24)
        bar.append(self.caption)
        self.link = Gtk.CheckButton(label="同步缩放", active=True)
        on(self.link, "toggled", lambda *_: self.from_primary())
        bar.append(self.link)
        bar.append(button("window-close-symbolic", "退出并排", self.close))
        self.widget.append(bar)
        self.syncing = False

    def toggle(self):
        if self.view is not None:
            self.close()
            return
        win = self.host
        if not win.editor.ready(allow_tiles=True):
            return
        win.pause_motion()
        self.view = View([win.view.current], zoom=win.view.zoom, dx=win.view.dx, dy=win.view.dy,
                         part=win.view.part, convert_color=win.view.convert_color)
        self.canvas.display(win.canvas.frame)
        self.canvas.background = win.canvas.background
        self.caption.set_text("参考 · " + display_name(win.view.current.name))
        self.widget.set_visible(True)
        win.pair.set_position(max(1, win.pair.get_width()//2))
        if len(win.view.files) > 1 and not win.view.edits:
            win.navigate(1 if win.view.index+1 < len(win.view.files) else -1)
        win.notify_user("右侧已固定参考图，可在左侧翻图")

    def close(self):
        self.canvas.display(None)
        self.widget.set_visible(False)
        self.view = None

    def copy(self, source, target):
        if self.syncing or not self.link.get_active() or not source.frame or not target.frame:
            return
        self.syncing = True
        try:
            dst = target.parent.view
            dst.zoom, dst.dx, dst.dy = translated_transform(
                source.parent.view, source.logical_size(), target.logical_size())
            target.tiles.update()
            target.queue_draw()
            if target is self.host.canvas:
                self.host.update_status()
        finally:
            self.syncing = False

    def from_primary(self):
        self.copy(self.host.canvas, self.canvas)

    def update_status(self):
        self.copy(self.canvas, self.host.canvas)

    def pixel(self, x, y):
        self.host.pixel(x, y, self.canvas)

    def navigate(self, delta):
        self.host.navigate(delta)
