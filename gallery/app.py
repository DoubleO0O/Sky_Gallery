"""Native GTK application. Keep file I/O and decoding off the GTK main loop."""
from concurrent.futures import ThreadPoolExecutor
import math
import os
from pathlib import Path

from .gtk import Gdk, Gio, GLib, Gtk, box, button, label
from .canvas import Canvas
from .inspector import Inspector, BACKGROUNDS
from .thumbnails import Filmstrip, Thumbnails
from .engine import ERRORS
from .loader import Cache, Loader, scan_directory
from .model import View
from .formats import FORMATS, MODULES, extensions, identify, matches
from .modules import Registry
from .module_ui import Modules, confirm
from .edit_ui import Editor, trash_current
from .edits import Edit
from .playback import Playback, Comparison
from . import settings, metrics

APP_ID = "io.github.DoubleO0O.SkyGallery"


class Gallery(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.prefs = settings.read()
        self.preference_writer = settings.Preferences()
        self.preference_timer = 0
        self.registry = Registry(self.prefs)
        self.cache = Cache()
        self.thumb_cache = Cache(24 << 20)
        self.io = ThreadPoolExecutor(max_workers=2, thread_name_prefix="index")
        self.catalog_io = ThreadPoolExecutor(max_workers=1, thread_name_prefix="catalog")

    def do_startup(self):
        Gtk.Application.do_startup(self)
        GLib.set_application_name("Sky Gallery")
        provider = Gtk.CssProvider()
        provider.load_from_path(str(Path(__file__).with_name("style.css")))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.monitor = Gio.MemoryMonitor.dup_default()
        self.monitor.connect("low-memory-warning", self.release_cache)
        if metrics.FD is not None:
            GLib.timeout_add_seconds(5, self.counters)

    def counters(self):
        windows = [w for w in self.get_windows() if isinstance(w, Window) and w.alive]
        metrics.emit("sample", cache=self.cache.bytes, limit=self.cache.limit, thumbnails=self.thumb_cache.bytes,
                     tasks=sum(len(w.loader.requests)+len(w.thumbnails.loader.requests) for w in windows),
                     tabs=sum(len(w.tabs) for w in windows), windows=len(windows),
                     edits=sum(len(t.edits) for w in windows for t in w.tabs))
        return metrics.FD is not None

    def release_cache(self, *_):
        self.cache.clear()
        self.thumb_cache.clear()
        for w in self.get_windows():
            if isinstance(w, Window) and w.alive:
                w.loader.stop("prefetch")
                for name in ("strip", "library"):
                    w.thumbnails.clear(name)

    def library_changed(self):
        for w in self.get_windows():
            if isinstance(w, Window) and w.alive and w.library:
                if w.library.root.get_visible():
                    w.library.refresh()
                else:
                    w.library.sync_active()

    def do_shutdown(self):
        if self.preference_timer:
            GLib.source_remove(self.preference_timer)
            self.preference_timer = 0
            try:
                self.preference_writer.snapshot(self.prefs)()
            except OSError:
                pass
        self.io.shutdown(wait=False, cancel_futures=True)
        self.catalog_io.shutdown(wait=False, cancel_futures=True)
        Gtk.Application.do_shutdown(self)

    def remember(self, **prefs):
        if all(key in self.prefs and self.prefs[key] == value for key, value in prefs.items()):
            return
        self.prefs.update(prefs)
        if self.preference_timer:
            GLib.source_remove(self.preference_timer)
        self.preference_timer = GLib.timeout_add(350, self.save_preferences)

    def save_preferences(self):
        self.preference_timer = 0
        self.hold()

        def finished(future):
            self.release()
            try:
                future.result()
            except OSError:
                window = self.get_active_window()
                if isinstance(window, Window):
                    window.notify_user("偏好无法写入，请检查目录权限和空间")
            return GLib.SOURCE_REMOVE
        future = self.io.submit(self.preference_writer.snapshot(self.prefs))
        future.add_done_callback(lambda f: GLib.idle_add(finished, f))
        return GLib.SOURCE_REMOVE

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
        self.render_hit = False
        self.drawn_frame = None
        self.load_number = 0
        self.saving = False
        self.closing_dialog = False
        self.notice_timer = 0
        self.direction = 1
        self.modules_window = None
        self.inspector = None
        self.library = None
        self.thumbnails = Thumbnails(self)
        self.remember = app.remember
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
        self.favorite_button = button("non-starred-symbolic", "收藏当前图片", self.toggle_favorite)
        self.header.pack_end(self.favorite_button)
        self.header.pack_end(button("dialog-information-symbolic", "图片信息  I", self.show_information))
        self.header.pack_end(button("document-edit-symbolic", "轻编辑  Ctrl+E", lambda: self.editor.show()))
        self.header.pack_end(button("object-rotate-right-symbolic", "向右旋转  R",
                                    lambda: self.editor.apply(Edit("rotate", (90,)))))
        self.header.pack_end(button("user-trash-symbolic", "移到回收站  Delete", lambda: trash_current(self)))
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
        self.canvas = Canvas(self)
        if self.settings.get("background") in BACKGROUNDS:
            self.canvas.background = self.settings["background"]
        self.overlay.set_child(self.canvas)
        self.editor = Editor(self)
        self.playback = Playback(self)
        self.overlay.add_overlay(self.playback.strip)
        self.reference = Comparison(self)
        self.pair = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, vexpand=True, hexpand=True)
        self.pair.set_start_child(self.overlay)
        self.pair.set_end_child(self.reference.widget)
        self.split = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, vexpand=True)
        self.split.set_start_child(self.pair)
        self.side = box(True, 0)
        self.side.set_visible(False)
        self.editor.widget.set_vexpand(True)
        self.side.append(self.editor.widget)
        self.split.set_end_child(self.side)
        self.split.set_resize_end_child(False)
        self.split.set_shrink_end_child(False)
        self.split.connect("notify::position", self.side_moved)
        self.left = box(True, 0)
        self.left.set_visible(False)
        self.panels = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, vexpand=True)
        self.panels.set_start_child(self.left)
        self.panels.set_end_child(self.split)
        self.panels.set_resize_start_child(False)
        self.panels.set_shrink_start_child(False)
        self.panels.connect("notify::position", self.library_moved)
        self.filmstrip = Filmstrip(self)
        self.bottom = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        self.bottom.set_start_child(self.panels)
        self.bottom.set_end_child(self.filmstrip.root)
        self.bottom.set_resize_end_child(False)
        self.bottom.set_shrink_end_child(False)
        self.bottom.connect("notify::position", self.filmstrip.moved)
        self.body.append(self.bottom)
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
        if self.settings.get("information"):
            self.show_side("info")
        if self.settings.get("thumbnails"):
            self.filmstrip.show(True)
        if self.settings.get("library_visible") and app.registry.enabled("library"):
            self.show_library()

    def get_library(self):
        if self.library is None:
            from .library_ui import Library
            self.library = Library(self)
            self.library.root.set_vexpand(True)
            self.library.root.set_visible(False)
            self.left.append(self.library.root)
        return self.library

    def show_library(self):
        if not self.require("library"):
            return
        panel = self.get_library()
        self.left.set_visible(True)
        panel.root.set_visible(True)
        self.panels.set_position(self.settings.get("library_width", 284))
        self.remember(library_visible=True)
        panel.refresh(probe=True)

    def toggle_library(self):
        if self.left.get_visible():
            self.library.hide()
            self.left.set_visible(False)
            self.remember(library_visible=False)
            self.canvas.grab_focus()
        else:
            self.show_library()

    def library_moved(self, *_):
        width = self.panels.get_position()
        if self.left.get_visible() and self.get_mapped() and 238 <= width <= 650:
            self.remember(library_width=width)

    def toggle_favorite(self):
        if self.require("library"):
            self.get_library().toggle_favorite()

    def manage_modules(self):
        if not self.modules_window or not self.modules_window.get_visible():
            self.modules_window = Modules(self)
        self.modules_window.present()

    def require(self, key):
        registry = self.app.registry
        if registry.enabled(key):
            return True
        title = MODULES[key].title
        if registry.available(key):
            detail = f"“{title}”已安装但尚未启用。请在“功能与安装”中打开开关并应用。"
        else:
            detail = f"这项操作需要“{title}”。请在“功能与安装”中检查并安装组件。"
        confirm(self, title, detail, "格式与组件", self.manage_modules)
        return False

    def show_side(self, name):
        if name != "editor":
            self.editor.tool.set_selected(0)
        if name == "info" and self.inspector is None:
            self.inspector = Inspector(self)
            self.side.append(self.inspector.widget)
        if self.inspector:
            self.inspector.widget.set_visible(name == "info")
            self.inspector.refresh()
        self.side.set_visible(bool(name))
        self.editor.widget.set_visible(name == "editor")
        if name:
            self.split.set_position(max(80, (self.split.get_width() or self.get_default_size()[0]) -
                                        self.settings.get("side_width", 300)))
        self.remember(information=name == "info")

    def side_moved(self, *_):
        width = self.split.get_width()
        panel = width-self.split.get_position()
        if self.side.get_visible() and self.get_mapped() and 235 <= panel <= 720 and panel < width-80:
            self.remember(side_width=panel)

    def show_information(self):
        visible = self.inspector and self.inspector.widget.get_visible()
        self.show_side(None if visible else "info")

    def show_histogram(self):
        self.show_side("info")
        self.inspector.chart.set_active(True)
        self.inspector.widget.get_vadjustment().set_value(0)

    def pause_motion(self):
        self.playback.stop()

    def lock_zoom(self):
        if self.view:
            self.view.lock = not self.view.lock
            self.notify_user("已锁定同尺寸图片的检查区域" if self.view.lock else "已解除倍率锁定")

    def update_panels(self):
        self.editor.refresh()
        if self.inspector and not self.playback.active:
            self.inspector.refresh()
        if not self.playback.active and self.app.registry.enabled("library"):
            self.get_library().sync_active()

    def modules_changed(self):
        self.app.cache.clear()
        self.app.thumb_cache.clear()
        for win in self.app.get_windows():
            if isinstance(win, Window) and win.alive:
                win.loader.stop("prefetch")
                win.filmstrip.clear()
                win.thumbnails.clear("library")
                win.reference.close()
                if win.library:
                    if not self.app.registry.enabled("library"):
                        win.library.close()
                        win.left.remove(win.library.root)
                        win.library = None
                        win.left.set_visible(False)
                        win.favorite_button.set_icon_name("non-starred-symbolic")
                    elif win.left.get_visible():
                        win.library.refresh()
                if win.editor.widget.get_visible() and not self.app.registry.enabled("editor"):
                    win.editor.hide()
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
                             ("锁定检查区域    L", self.lock_zoom),
                             ("并排对照    C", self.reference.toggle),
                             ("图片信息    I", self.show_information),
                             ("RGB 直方图", self.show_histogram),
                             ("本地图库    Ctrl+L", self.toggle_library),
                             ("收藏当前图片    F", self.toggle_favorite),
                             ("底部缩略图    T", self.filmstrip.toggle),
                             ("开始或停止幻灯片    F5", self.playback.toggle_slides),
                             ("播放或暂停动图    P", self.playback.toggle),
                             ("上一帧或页    Page Up", lambda: self.playback.step(-1)),
                             ("下一帧或页    Page Down", lambda: self.playback.step(1)),
                             ("轻编辑    Ctrl+E", self.editor.show),
                             ("另存与压缩…    Ctrl+S", self.editor.save),
                             ("批量处理…    Ctrl+B", self.editor.batch),
                             ("移到回收站…", lambda: trash_current(self)),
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
                    self.open_here(paths)
            d.destroy()

        dialog.connect("response", response)
        dialog.show()

    def dropped(self, _target, files, _x, _y):
        paths = [Path(f.get_path()) for f in files.get_files() if f.get_path()]
        if paths:
            self.open_here(paths)
        return bool(paths)

    def open_here(self, paths, **opts):
        if self.view and self.settings.get("mode") == "window":
            other = Window(self.app)
            other.accept(paths, **opts)
            other.present()
            return other
        self.accept(paths, **opts)
        return self

    def accept(self, paths, *, force_tab=False, exact=False, index=0, stamps=None):
        tab = View(list(paths), index=index, stamps=stamps or {})
        if (self.view and not self.view.edits and not self.editor.busy and not self.saving
                and not force_tab and self.settings.get("mode") != "tab"):
            self.tabs[self.tabs.index(self.view)] = tab
        else:
            self.tabs.append(tab)
        self.activate_tab(tab)
        if len(paths) == 1 and not exact:
            metrics.emit("scan_begin", number=self.load_number)
            future = self.app.io.submit(scan_directory, paths[0], extensions(self.app.registry.active_formats))
            future.add_done_callback(lambda f: GLib.idle_add(self.scanned, tab, f))

    def scanned(self, tab, future):
        if self.alive and any(t is tab for t in self.tabs) and not tab.revision and not future.cancelled():
            try:
                tab.files, tab.index = future.result()
                metrics.emit("scan_end", count=len(tab.files), index=tab.index)
            except OSError:
                self.notify_user("目录暂时不可读，仍可查看当前文件")
            if self.view is tab:
                self.update_status()
                self.prefetch()
                self.filmstrip.refresh()

    def activate_tab(self, tab):
        self.playback.stop(remember=False)
        self.view = tab
        self.rebuild_tabs()
        self.show_current()

    def rebuild_tabs(self):
        while item := self.tabbar.get_first_child():
            self.tabbar.remove(item)
        self.tabbar.set_visible(len(self.tabs) > 1)
        for tab in self.tabs:
            b = Gtk.ToggleButton(active=self.view is tab, hexpand=True)
            b.set_child(label(("●  " if tab.edits else "") + tab.current.name))
            b.connect("clicked", lambda _, t=tab: self.activate_tab(t))
            self.tabbar.append(b)
        self.tabbar.append(button("window-close-symbolic", "关闭标签", self.close_tab))

    def close_tab(self):
        if self.editor.busy or self.saving:
            self.notify_user("请等待当前操作完成")
            return
        if not self.view or len(self.tabs) == 1:
            self.close()
        elif self.view.edits:
            tab = self.view
            def discard():
                if tab in self.tabs:
                    self.tabs.remove(tab)
                    self.activate_tab(self.tabs[-1])
            confirm(self, "关闭未保存的标签？", "返回可继续编辑或另存。放弃后无法恢复草稿。",
                    "放弃并关闭", discard, destructive=True)
        else:
            self.tabs.remove(self.view)
            self.activate_tab(self.tabs[-1])

    def paths_changed(self, changes):
        self.app.cache.clear()
        self.app.thumb_cache.clear()
        for window in self.app.get_windows():
            if not isinstance(window, Window) or not window.alive:
                continue
            if window.reference.view and window.reference.view.current in changes:
                window.reference.close()
            for tab in list(window.tabs):
                if not any(p in changes for p in tab.files):
                    continue
                new = changes.get(tab.current, tab.current)
                for path in changes:
                    tab.stamps.pop(path, None)
                tab.files = [changes.get(p, p) for p in tab.files if changes.get(p, p) is not None]
                tab.revision += 1
                if not tab.files:
                    window.tabs.remove(tab)
                else:
                    tab.index = tab.files.index(new) if new in tab.files else min(tab.index, len(tab.files)-1)
                    if not new:
                        tab.part = 0
                        tab.clear_history()
                        tab.fit()
            if window.tabs:
                window.activate_tab(window.view if window.view in window.tabs else window.tabs[-1])
            else:
                window.loader.stop("visible")
                window.loader.stop("detail")
                window.loader.stop("prefetch")
                window.pause_motion()
                window.view = None
                window.pending = False
                window.canvas.display(None)
                window.status.set_visible(False)
                window.headline.set_text("天空画廊")
                window.explanation.set_text("拖入图片，或从文件夹中选择")
                window.symbol.set_from_icon_name("image-x-generic-symbolic")
                window.title_text.set_text("Sky Gallery")
                window.set_title("Sky Gallery")
                window.prompt.set_visible(True)
                window.editor.hide()
                window.filmstrip.clear()
                window.update_panels()
                window.rebuild_tabs()
            if window.library:
                window.library.paths_changed(changes)

    def show_current(self):
        self.load_number += 1
        self.drawn_frame = None
        metrics.emit("request", index=self.view.index, number=self.load_number, count=len(self.view.files))
        self.playback.reset_image()
        self.loader.stop("visible")
        self.loader.stop("detail")
        self.loader.stop("prefetch")
        self.pending = True
        self.title_text.set_text(self.view.current.name)
        self.set_title(self.view.current.name + " — Sky Gallery")
        self.prompt.set_visible(False)
        self.pixel_text.set_text("")
        self.canvas.display(None)
        if self.library:
            self.library.set_active(None)
        if self.inspector:
            self.inspector.refresh()
        self.update_status()
        if self.view.preview is not None:
            self.loaded(self.view.preview, None, True)
            return
        if error := self.app.registry.gate(self.view.current):
            self.loaded(None, error, False)
            return
        self.loader.load("visible", self.view.current, self.loaded, self.view.part,
                         **self.decode_options(self.view.current, quick=True))

    def decode_options(self, path, *, quick=False):
        fmt = identify(path)
        options = dict(kind=fmt.key if fmt else "", metadata=self.app.registry.enabled("metadata"))
        if self.view and not self.view.convert_color:
            options["color"] = False
        if fmt and fmt.module == "raw" and path == self.view.current and self.view.raw_preview:
            options["raw_preview"] = True
        if quick and fmt and fmt.key == "jpeg":
            options["quick"] = True
        return options

    def loaded(self, frame, error, hit):
        expected = self.view.stamps.get(self.view.current)
        if frame and expected and expected != ",".join(map(str, frame.identity)):
            frame, error = None, "SG-CHANGED"
        if frame and (gate := self.app.registry.gate(self.view.current, frame.info)):
            frame, error = None, gate
        self.pending = False
        if frame:
            size = tuple(frame.info.get("display_size", (frame.width, frame.height)))
            if self.view.lock and self.view.last_size and self.view.last_size != size:
                self.view.fit()
            self.view.last_size = size
        self.canvas.display(frame)
        self.render_hit = hit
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
            if frame.info.get("preview"):
                self.refine(frame)
            self.prefetch()
        self.update_status()
        self.filmstrip.refresh()
        self.playback.on_image()
        self.update_panels()
        if self.inspector and self.playback.active:
            self.inspector.refresh()

    def refine(self, preview):
        view, source = self.view, self.view.current

        def detailed(frame, error, _hit):
            if self.view is not view or view.current != source or self.canvas.frame is not preview:
                return
            if error == "SG-CHANGED" or (frame and frame.identity != preview.identity):
                self.loaded(None, "SG-CHANGED", False)
                return
            if error:
                self.notify_user("保留快速预览 · " + ERRORS.get(error, "无法加载原图"))
                return
            self.canvas.display(frame)
            self.update_status()
            self.update_panels()

        self.loader.load("detail", source, detailed, view.part, **self.decode_options(source))

    def prefetch(self):
        if self.pending or not self.view:
            return
        neighbour = self.view.index + self.direction
        if 0 <= neighbour < len(self.view.files):
            path = self.view.files[neighbour]
            if not self.app.registry.gate(path):
                def ready(frame, error, hit):
                    if frame:
                        metrics.emit("prefetch", index=neighbour, number=self.load_number, hit=hit)
                self.loader.load("prefetch", path, ready, **self.decode_options(path, quick=True))

    def painted(self, frame):
        if metrics.FD is not None and frame is not self.drawn_frame:
            self.drawn_frame = frame
            metrics.emit("paint", index=self.view.index, number=self.load_number,
                         count=len(self.view.files), part=self.view.part, cache=self.app.cache.bytes,
                         hit=self.render_hit, preview=bool(frame.info.get("preview")),
                         width=frame.width, height=frame.height, edited=bool(self.view.edits))

    def navigate(self, amount):
        if not self.view or self.editor.busy or self.saving:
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
            w, h = frame.info.get("rendered", frame.info["source"])
            suffix = "    快速预览" if frame.info.get("preview") else ""
            if frame.info.get("hdr"):
                suffix += "    SDR 映射"
            if "sensor" in frame.info:
                suffix += "    " + frame.info["route"]
            self.details.set_text(f"{frame.info['format']}    {w} × {h}    {frame.identity[2]/1024:.1f} KiB{suffix}")
            self.zoom_text.set_text(f"{self.canvas.scale():.0%}")
            self.reference.from_primary()
        else:
            self.details.set_text("正在载入…" if self.pending else "无法显示")
            self.zoom_text.set_text("")

    def pixel(self, x, y, canvas=None):
        canvas = canvas or self.canvas
        if canvas.frame.info.get("preview"):
            self.pixel_text.set_text("快速预览 · 像素检查需原图")
            return
        ox, oy, scale = canvas.geometry()
        px, py = math.floor((x-ox)/scale), math.floor((y-oy)/scale)
        try:
            color = canvas.frame.pixel(px, py)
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
                        Gdk.KEY_e: self.editor.show, Gdk.KEY_s: self.editor.save,
                        Gdk.KEY_l: self.toggle_library,
                        Gdk.KEY_b: self.editor.batch, Gdk.KEY_z: lambda: self.editor.history(False),
                        Gdk.KEY_y: lambda: self.editor.history(True),
                        Gdk.KEY_comma: self.manage_modules}
        else:
            bindings = {Gdk.KEY_Right: lambda: self.navigate(1), Gdk.KEY_Left: lambda: self.navigate(-1),
                        Gdk.KEY_p: self.playback.toggle, Gdk.KEY_F5: self.playback.toggle_slides,
                        Gdk.KEY_Page_Up: lambda: self.playback.step(-1),
                        Gdk.KEY_Page_Down: lambda: self.playback.step(1),
                        Gdk.KEY_c: self.reference.toggle, Gdk.KEY_l: self.lock_zoom,
                        Gdk.KEY_i: self.show_information,
                        Gdk.KEY_f: self.toggle_favorite, Gdk.KEY_t: self.filmstrip.toggle,
                        Gdk.KEY_r: lambda: self.editor.apply(Edit("rotate", (90,))),
                        Gdk.KEY_Delete: lambda: trash_current(self),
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
        if self.library and {"modify", "organize"} & self.library.jobs.keys():
            self.notify_user("正在保存图库标记，请稍候再关闭")
            return True
        if self.editor.busy or self.saving or self.app.registry.running:
            self.notify_user("请等待操作完成或从任务窗口取消")
            return True
        dirty = [tab for tab in self.tabs if tab.edits]
        if dirty:
            if not self.closing_dialog:
                self.closing_dialog = True
                def discard():
                    self.closing_dialog = False
                    for tab in dirty:
                        tab.clear_history()
                    self.close()
                confirm(self, "仍有未保存的编辑", f"此窗口有 {len(dirty)} 个草稿。返回可继续编辑或另存。"
                        "放弃后无法恢复草稿。", "放弃并退出", discard, destructive=True,
                        cancel=lambda: setattr(self, "closing_dialog", False))
            return True
        self.alive = False
        if self.inspector:
            self.inspector.stop()
        if self.library:
            self.library.close()
        self.filmstrip.clear()
        self.thumbnails.loader.close()
        self.pause_motion()
        if self.notice_timer:
            GLib.source_remove(self.notice_timer)
            self.notice_timer = 0
        self.loader.close()
        return False
