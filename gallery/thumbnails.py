"""Small, disposable previews for the visible strip and current library page."""
from .gtk import Gdk, GLib, Gtk, box, button, label, pixbuf, on
from .formats import identify, VIDEO
from .loader import Loader
from .filenames import display_name
from .raster import browse_options


class Thumbnails:
    def __init__(self, host):
        self.host = host
        self.loader = Loader(host.app.thumb_cache, threads=1)

    def clear(self, group):
        for key in list(self.loader.requests):
            if key[0] == group:
                self.loader.stop(key)

    def attach(self, group, key, path, picture, *, stamp=None, edge=144):
        host = self.host
        fmt = identify(path)
        video = path.suffix.lower().lstrip(".") in VIDEO
        if video:
            if not host.app.registry.enabled("video"):
                return
            kind = path.suffix.lower()[1:]
        elif fmt and not host.app.registry.gate(path):
            kind = fmt.key
        else:
            return
        options = dict(kind=kind, **browse_options(kind, host.app.registry.active_formats))
        if fmt and fmt.module == "raw":
            options["raw_preview"] = True

        def ready(frame, code, _hit):
            if not host.alive or not picture.get_root():
                return
            if code == "SG-PREVIEW" and options.pop("raw_preview", False):
                self.loader.load((group, key), path, ready, edge=edge, **options)
                return
            if not frame or (not video and host.app.registry.gate(path, frame.info)):
                picture.set_tooltip_text("无法生成缩略图，请打开文件核对")
                theme = Gtk.IconTheme.get_for_display(picture.get_display())
                picture.set_paintable(theme.lookup_icon(
                    "image-missing-symbolic", None, 24, 1, Gtk.TextDirection.NONE, Gtk.IconLookupFlags(0)))
                return
            if stamp and stamp != ",".join(map(str, frame.identity)):
                picture.set_tooltip_text("文件已变更，请重新扫描")
                return
            picture.set_paintable(Gdk.Texture.new_for_pixbuf(pixbuf(frame)))
        self.loader.load((group, key), path, ready, edge=edge, **options)


class Filmstrip:
    """Keep a small moving range instead of allocating a widget for every file."""
    def __init__(self, win):
        self.host = win
        self.root = box(False, 4, 0)
        self.root.add_css_class("panel")
        self.root.add_css_class("filmstrip")
        self.root.set_visible(False)
        self.root.append(button("go-previous-symbolic", "较早的缩略图", lambda: self.page(-1)))
        self.list = box(False, 4)
        self.list.set_homogeneous(True)
        self.scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True, child=self.list,
                                        vscrollbar_policy=Gtk.PolicyType.NEVER)
        self.root.append(self.scroll)
        self.root.append(button("go-next-symbolic", "后面的缩略图", lambda: self.page(1)))
        self.root.append(button("window-close-symbolic", "收起缩略图", self.toggle))
        self.timer = 0
        self.items = {}
        self.start = 0
        self.shown = None

    def toggle(self):
        self.show(not self.root.get_visible())

    def show(self, visible):
        self.root.set_visible(visible)
        self.host.remember(thumbnails=visible)
        if visible:
            win = self.host
            height = win.bottom.get_height() or win.get_default_size()[1]
            win.bottom.set_position(max(80, height-win.settings.get("strip_height", 112)))
        self.refresh()

    def moved(self, *_):
        win = self.host
        height = win.bottom.get_height()
        amount = height-win.bottom.get_position()
        if self.root.get_visible() and win.can_save_pane(2) and 65 <= amount <= min(360, height-80):
            win.remember(strip_height=amount)

    def clear(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.host.thumbnails.clear("strip")
        self.shown = None
        self.items.clear()
        while child := self.list.get_first_child():
            self.list.remove(child)

    def page(self, direction):
        if self.host.view:
            self.refresh(self.start + direction*max(len(self.items), 1))

    def refresh(self, start=None):
        view = self.host.view
        if not self.root.get_visible() or not view:
            self.clear()
            return
        width = self.host.get_width() or self.host.get_default_size()[0]
        count = min(13, max(3, (width-125)//107))
        if start is None:
            start = view.index - count//2
        self.start = max(0, min(start, len(view.files)-count))
        shown = (view, self.start, tuple(view.files[self.start:self.start+count]), view.index, view.revision)
        if shown == self.shown:
            return
        self.clear()
        self.shown = shown

        def render():
            self.timer = 0
            if not self.host.alive or self.shown is not shown:
                return GLib.SOURCE_REMOVE
            for i, path in enumerate(shown[2], self.start):
                picture = Gtk.Picture(vexpand=True, can_shrink=True, height_request=32)
                picture.set_content_fit(Gtk.ContentFit.CONTAIN)
                content = box(True, 3)
                content.append(picture)
                text = display_name(path.name)
                name = label(text, max_width_chars=13)
                name.add_css_class("meta")
                content.append(name)
                control = Gtk.Button(child=content, tooltip_text=text)
                control.add_css_class("flat")
                if i == view.index:
                    control.add_css_class("selected")
                control.update_property([Gtk.AccessibleProperty.LABEL], [f"第 {i+1} 张  {text}"])
                on(control, "clicked", lambda _, target=i: self.select(view, target))
                self.items[i] = control
                self.list.append(control)
                stamp = view.stamps.get(path)
                if path in view.blocked:
                    picture.set_tooltip_text("设备离线或文件已变化，请重新选择")
                else:
                    self.host.thumbnails.attach("strip", i, path, picture, stamp=stamp, edge=180)
            return GLib.SOURCE_REMOVE
        self.timer = GLib.timeout_add(115, render)

    def select(self, view, index):
        if self.host.view is view and index != view.index:
            self.host.navigate(index-view.index)
            self.host.canvas.grab_focus()
