"""Native GTK application. Keep file I/O and decoding off the GTK main loop."""
from concurrent.futures import ThreadPoolExecutor
import math
import os
from pathlib import Path

from .gtk import Gdk, Gio, GLib, Gtk, box, button, label
from .canvas import Canvas
from .engine import ERRORS
from .loader import Cache, Loader, scan_directory
from .model import View
from .formats import FORMATS, MODULES, extensions, identify, matches
from .modules import Registry
from .module_ui import Modules
from . import settings

APP_ID = "io.github.DoubleO0O.SkyGallery"


class Gallery(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.prefs = settings.read()
        self.registry = Registry(self.prefs)
        self.cache = Cache()
        self.io = ThreadPoolExecutor(max_workers=2, thread_name_prefix="index")

    def do_startup(self):
        Gtk.Application.do_startup(self)
        GLib.set_application_name("Sky Gallery")
        provider = Gtk.CssProvider()
        provider.load_from_path(str(Path(__file__).with_name("style.css")))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.monitor = Gio.MemoryMonitor.dup_default()
        self.monitor.connect("low-memory-warning", lambda *_: self.cache.clear())

    def do_shutdown(self):
        self.io.shutdown(wait=False, cancel_futures=True)
        Gtk.Application.do_shutdown(self)

    def do_activate(self):
        self.open_paths([])

    def do_open(self, files, _count, _hint):
        paths = [Path(f.get_path()) for f in files if f.get_path()]
        self.open_paths(paths)

    def open_paths(self, paths):
        window = self.get_active_window()
        if not isinstance(window, Window) or self.prefs.get("mode") == "window":
            window = Window(self)
        if paths:
            window.accept(paths)
        window.present()


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Sky Gallery")
        self.app = app
        self.settings = app.prefs
        self.loader = Loader(app.cache)
        self.tabs = []
        self.view = None
        self.alive = True
        self.pending = False
        self.notice_timer = 0
        self.direction = 1
        self.modules_window = None
        self.add_css_class("sky")
        self.set_default_size(1140, 760)
        self.connect("close-request", self.close_request)
        self.header = Gtk.HeaderBar()
        self.set_titlebar(self.header)
        self.title_text = label("Sky Gallery")
        self.title_text.set_max_width_chars(32)
        self.title_text.add_css_class("caption")
        self.header.set_title_widget(self.title_text)
        self.header.pack_start(button("document-open-symbolic", "打开图片  Ctrl+O", self.choose))
        self.header.pack_start(button("go-previous-symbolic", "上一张  ←", lambda: self.navigate(-1)))
        self.header.pack_start(button("go-next-symbolic", "下一张  →", lambda: self.navigate(1)))
        self.more = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text="更多")
        self.header.pack_end(self.more)
        self.header.pack_end(button("view-fullscreen-symbolic", "全屏  F11", self.toggle_full))
        self.header.pack_end(button("zoom-fit-best-symbolic", "适应窗口  0", lambda: self.canvas.set_zoom(0)))
        self.header.pack_end(button("zoom-in-symbolic", "放大  +", lambda: self.zoom(1.25)))
        self.header.pack_end(button("zoom-out-symbolic", "缩小  −", lambda: self.zoom(0.8)))

        self.body = box(True, 0)
        self.set_child(self.body)
        self.tabbar = box()
        self.tabbar.add_css_class("panel")
        self.body.append(self.tabbar)
        self.overlay = Gtk.Overlay(hexpand=True, vexpand=True)
        self.body.append(self.overlay)
        self.canvas = Canvas(self)
        self.overlay.set_child(self.canvas)
        self.prompt = box(True, 12, 16)
        self.prompt.set_halign(Gtk.Align.CENTER)
        self.prompt.set_valign(Gtk.Align.CENTER)
        self.symbol = Gtk.Image.new_from_icon_name("image-x-generic-symbolic")
        self.symbol.set_pixel_size(54)
        self.prompt.append(self.symbol)
        self.headline = label("天空画廊")
        self.headline.add_css_class("emptytitle")
        self.prompt.append(self.headline)
        self.explanation = label("拖入图片，或从文件夹中选择")
        self.explanation.add_css_class("meta")
        self.prompt.append(self.explanation)
        opening = Gtk.Button(label="打开图片", halign=Gtk.Align.CENTER, margin_top=8)
        opening.add_css_class("open")
        opening.connect("clicked", lambda _: self.choose())
        self.prompt.append(opening)
        manage = Gtk.Button(label="选择格式与组件", halign=Gtk.Align.CENTER)
        manage.add_css_class("flat")
        manage.connect("clicked", lambda _: self.manage_modules())
        self.prompt.append(manage)
        if not self.app.registry.active_formats:
            self.explanation.set_text("尚未启用图片格式，请先选择需要的组件")
        self.overlay.add_overlay(self.prompt)
        self.toast = label(halign=Gtk.Align.CENTER, valign=Gtk.Align.END, margin_bottom=22)
        self.toast.add_css_class("notice")
        self.toast.set_visible(False)
        self.overlay.add_overlay(self.toast)
        self.status = box(False, 18)
        self.status.add_css_class("strip")
        self.body.append(self.status)
        self.position = label()
        self.details = label(hexpand=True, xalign=0)
        self.pixel_text = label()
        self.zoom_text = label()
        for item in (self.position, self.details, self.pixel_text, self.zoom_text):
            item.add_css_class("meta")
            self.status.append(item)
        self.status.set_visible(False)
        keys = Gtk.EventControllerKey.new()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.key)
        keys.connect("key-released", self.release)
        self.add_controller(keys)
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self.dropped)
        self.add_controller(drop)
        self.menu()
        self.rebuild_tabs()

    def manage_modules(self):
        if not self.modules_window or not self.modules_window.get_visible():
            self.modules_window = Modules(self)
        self.modules_window.present()

    def modules_changed(self):
        self.app.cache.clear()
        for win in self.app.get_windows():
            if isinstance(win, Window) and win.alive:
                win.loader.stop("prefetch")
                if win.view:
                    win.show_current()
                else:
                    win.explanation.set_text("拖入图片，或从文件夹中选择" if self.app.registry.active_formats
                                             else "尚未启用图片格式，请先选择需要的组件")

    def menu(self):
        panel = box(True, 1, 6)
        popover = Gtk.Popover(child=panel)
        self.more.set_popover(popover)
        for name, action in [("打开图片…", self.choose), ("原始大小    1", lambda: self.canvas.set_zoom(1)),
                             ("格式与组件…", self.manage_modules),
                             ("新建窗口", lambda: Window(self.app).present()),
                             ("关闭标签    Ctrl+W", self.close_tab)]:
            b = Gtk.Button(label=name)
            b.add_css_class("flat")
            b.connect("clicked", lambda _, fn=action: (popover.popdown(), fn()))
            panel.append(b)

    def choose(self):
        dialog = Gtk.FileChooserNative.new("打开图片", self, Gtk.FileChooserAction.OPEN, "打开", "取消")
        dialog.set_select_multiple(True)

        def response(d, result):
            if result == Gtk.ResponseType.ACCEPT:
                paths = [Path(f.get_path()) for f in d.get_files() if f.get_path()]
                if paths:
                    self.accept(paths)
            d.destroy()

        dialog.connect("response", response)
        dialog.show()

    def dropped(self, _target, files, _x, _y):
        paths = [Path(f.get_path()) for f in files.get_files() if f.get_path()]
        if paths:
            self.accept(paths)
        return bool(paths)

    def accept(self, paths, *, force_tab=False, exact=False, index=0):
        tab = View(list(paths), index=index)
        if self.view and not self.view.edits and not force_tab and self.settings.get("mode") != "tab":
            self.tabs[self.tabs.index(self.view)] = tab
        else:
            self.tabs.append(tab)
        self.activate_tab(tab)
        if len(paths) == 1 and not exact:
            future = self.app.io.submit(scan_directory, paths[0], extensions(self.app.registry.active_formats))
            future.add_done_callback(lambda f: GLib.idle_add(self.scanned, tab, f))

    def scanned(self, tab, future):
        if self.alive and any(t is tab for t in self.tabs) and not future.cancelled():
            try:
                tab.files, tab.index = future.result()
            except OSError:
                self.notify_user("目录暂时不可读，仍可查看当前文件")
            if self.view is tab:
                self.update_status()
                self.prefetch()

    def activate_tab(self, tab):
        self.view = tab
        self.rebuild_tabs()
        self.show_current()

    def rebuild_tabs(self):
        while item := self.tabbar.get_first_child():
            self.tabbar.remove(item)
        self.tabbar.set_visible(len(self.tabs) > 1)
        for tab in self.tabs:
            b = Gtk.ToggleButton(active=self.view is tab, hexpand=True)
            b.set_child(label(tab.current.name))
            b.connect("clicked", lambda _, t=tab: self.activate_tab(t))
            self.tabbar.append(b)
        self.tabbar.append(button("window-close-symbolic", "关闭标签", self.close_tab))

    def close_tab(self):
        if not self.view or len(self.tabs) == 1:
            self.close()
        elif self.view.edits:
            self.notify_user("请先导出或撤销编辑")
        else:
            self.tabs.remove(self.view)
            self.activate_tab(self.tabs[-1])

    def show_current(self):
        self.loader.stop("visible")
        self.loader.stop("prefetch")
        self.pending = True
        self.title_text.set_text(self.view.current.name)
        self.set_title(self.view.current.name + " — Sky Gallery")
        self.prompt.set_visible(False)
        self.pixel_text.set_text("")
        self.canvas.display(None)
        self.update_status()
        if error := self.app.registry.gate(self.view.current):
            self.loaded(None, error, False)
            return
        self.loader.load("visible", self.view.current, self.loaded, self.view.part,
                         **self.decode_options(self.view.current))

    def decode_options(self, path):
        fmt = identify(path)
        return dict(kind=fmt.key if fmt else "", metadata=self.app.registry.enabled("metadata"))

    def loaded(self, frame, error, hit):
        if frame and (gate := self.app.registry.gate(self.view.current, frame.info)):
            frame, error = None, gate
        self.pending = False
        self.canvas.display(frame)
        if error:
            self.headline.set_text("暂时无法打开")
            self.symbol.set_from_icon_name("image-missing-symbolic")
            self.explanation.set_text(ERRORS.get(error, "解码失败") + "  ·  " + error)
            if error == "SG-MODULE":
                fmt = identify(self.view.current)
                if fmt:
                    name = MODULES[fmt.module].title
                    self.explanation.set_text(f"请在“格式与组件”中启用 {fmt.name}，所需组件为“{name}”")
                else:
                    self.explanation.set_text("暂不支持此文件类型，可以在格式页中查询可用后缀。")
            self.prompt.set_visible(True)
        else:
            self.prompt.set_visible(False)
            fmt = identify(self.view.current, frame.info)
            if fmt:
                self.app.registry.accepted(fmt.module)
            self.prefetch()
        self.update_status()

    def prefetch(self):
        if self.pending or not self.view:
            return
        neighbour = self.view.index + self.direction
        if 0 <= neighbour < len(self.view.files):
            path = self.view.files[neighbour]
            if not self.app.registry.gate(path):
                self.loader.load("prefetch", path, **self.decode_options(path))

    def navigate(self, amount):
        if not self.view:
            return
        if self.view.step(amount):
            self.direction = 1 if amount > 0 else -1
            self.rebuild_tabs()
            self.show_current()
        else:
            self.notify_user("请先保存编辑" if self.view.edits else
                             ("已经是最后一张" if amount > 0 else "已经是第一张"))

    def update_status(self):
        if not self.view:
            return
        self.status.set_visible(self.settings.get("status", True))
        self.position.set_text(f"{self.view.index + 1} / {len(self.view.files)}")
        frame = self.canvas.frame
        if frame:
            w, h = frame.info["source"]
            self.details.set_text(f"{frame.info['format']}    {w} × {h}    {frame.identity[2]/1024:.1f} KiB")
            self.zoom_text.set_text(f"{self.canvas.scale():.0%}")
        else:
            self.details.set_text("正在载入…" if self.pending else "无法显示")
            self.zoom_text.set_text("")

    def pixel(self, x, y):
        ox, oy, scale = self.canvas.geometry()
        px, py = math.floor((x-ox)/scale), math.floor((y-oy)/scale)
        try:
            color = self.canvas.frame.pixel(px, py)
            self.pixel_text.set_text(f"{px}, {py}    #" + bytes(color).hex().upper())
        except IndexError:
            self.pixel_text.set_text("")

    def notify_user(self, message):
        self.toast.set_text(message)
        self.toast.set_visible(True)
        if self.notice_timer:
            GLib.source_remove(self.notice_timer)

        def hide():
            self.toast.set_visible(False)
            self.notice_timer = 0
            return GLib.SOURCE_REMOVE

        self.notice_timer = GLib.timeout_add(2800, hide)

    def toggle_full(self):
        if self.is_fullscreen():
            self.unfullscreen()
        else:
            self.fullscreen()

    def zoom(self, factor):
        self.canvas.set_zoom(self.canvas.scale()*factor)

    def key(self, _controller, key, _code, state):
        focus = self.get_focus()
        if (isinstance(focus, (Gtk.Entry, Gtk.Text, Gtk.TextView, Gtk.SpinButton))
                or (focus and focus.get_ancestor(Gtk.Popover))):
            return False
        if state & Gdk.ModifierType.CONTROL_MASK:
            bindings = {Gdk.KEY_o: self.choose, Gdk.KEY_w: self.close_tab,
                        Gdk.KEY_comma: self.manage_modules}
        else:
            bindings = {Gdk.KEY_Right: lambda: self.navigate(1), Gdk.KEY_Left: lambda: self.navigate(-1),
                        Gdk.KEY_0: lambda: self.canvas.set_zoom(0), Gdk.KEY_1: lambda: self.canvas.set_zoom(1),
                        Gdk.KEY_plus: lambda: self.zoom(1.25), Gdk.KEY_equal: lambda: self.zoom(1.25),
                        Gdk.KEY_minus: lambda: self.zoom(0.8), Gdk.KEY_F11: self.toggle_full,
                        Gdk.KEY_Escape: self.unfullscreen, Gdk.KEY_space: lambda: self.canvas.magnify(True)}
        if action := bindings.get(key):
            action()
            return True
        return False

    def release(self, _controller, key, _code, _state):
        if key == Gdk.KEY_space:
            self.canvas.magnify(False)

    def close_request(self, *_):
        if any(tab.edits for tab in self.tabs):
            self.notify_user("请先保存或撤销编辑")
            return True
        self.alive = False
        self.loader.close()
        return False
