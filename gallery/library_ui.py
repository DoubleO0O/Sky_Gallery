"""Asynchronous directory, album and tag controls. Browsing alone never creates a catalogue."""
from pathlib import Path
import threading

from .catalog import Catalog, CatalogError
from .catalog_scan import DirectoryChoice
from .filenames import display_name
from .gtk import Gdk, Gio, GLib, Gtk, box, button, label, Dialog, on, release
from .gtk import note


ERRORS = {
    "LIB-OFFLINE": "目录不可读或设备已离线。原有记录仍然保留。",
    "LIB-VOLUME": "已连接的目录身份不匹配。请接回原设备并重新扫描。",
    "LIB-SELECTION": "所选目录或图片已更换，已停止添加。请核对后重新选择。",
    "LIB-OVERLAP": "选择的目录与现有递归范围重叠。",
    "LIB-FORMATS": "请先选择需要索引的格式。",
    "LIB-CANCEL": "扫描已取消，上次完整记录保留。",
    "LIB-BUSY": "另一次扫描正在进行，请稍后重试。",
    "LIB-CONFLICT": "另一窗口已修改此标记。请刷新后再试。",
    "LIB-PRIVATE": "无法安全访问图库。请检查目录、数据库和日志的链接、所有者及权限。保留所有文件，勿清理日志。",
    "LIB-EXISTS": "名称已存在，请使用其他名称。",
    "LIB-VALUE": "请填写有效名称与颜色。",
    "LIB-SCOPE": "请先选择一个具体的图片目录。",
    "LIB-DATABASE": "图库暂时不可用。请检查空间和目录权限。",
    "LIB-SCHEMA": "图库版本不匹配，请使用相应版本打开。",
}
STATE = {"offline": "离线", "changed": "设备不符", "recheck": "待复核", "ready": "已连接"}
PAGE = 12


def clear(container):
    while item := container.get_first_child():
        container.remove(item)


def selector(title):
    control = Gtk.DropDown(hexpand=True)
    control.update_property([Gtk.AccessibleProperty.LABEL], [title])
    factory = Gtk.SignalListItemFactory()
    factory.connect("setup", lambda _, item: item.set_child(label(xalign=0, max_width_chars=18)))
    factory.connect("bind", lambda _, item: item.get_child().set_text(item.get_item().get_string()))
    control.set_factory(factory)
    return control


def message(error):
    code = str(error) if isinstance(error, CatalogError) else "LIB-DATABASE"
    return ERRORS.get(code, "图库操作未完成。") + "  ·  " + code


class Library:
    def __init__(self, host):
        self.host = host
        self.catalog = Catalog()
        self.disposed = False
        self.busy = False
        self.cancel = None
        self.jobs = {}
        self.results = []
        self.rows = []
        self.filters = {}
        self.data = {}
        self.drawing = False
        self.active = None
        self.offset = 0
        self.dialog = None
        self.root = Gtk.ScrolledWindow(min_content_width=238, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.root.add_css_class("panel")
        panel = box(True, 9, 12)
        self.root.set_child(panel)
        header = box(False, 4)
        title = label("本地图库", hexpand=True, xalign=0)
        title.add_css_class("heading")
        header.append(title)
        self.add = button("folder-new-symbolic", "添加图片目录", self.choose)
        header.append(self.add)
        self.rescan = button("view-refresh-symbolic", "重新扫描选定目录", self.reindex)
        header.append(self.rescan)
        header.append(button("window-close-symbolic", "收起本地图库", host.toggle_library))
        panel.append(header)
        self.filters["root"] = selector("目录")
        panel.append(self.filters["root"])
        self.search = Gtk.SearchEntry(placeholder_text="按文件名搜索", hexpand=True)
        self.search.update_property([Gtk.AccessibleProperty.LABEL], ["按文件名搜索"])
        on(self.search, "search-changed", self.search_changed)
        panel.append(self.search)
        self.refine = Gtk.Expander(label="相册、标签和筛选")
        panel.append(self.refine)
        extra = box(True, 7)
        extra.set_margin_top(8)
        self.refine.set_child(extra)
        for key, caption in (("album", "相册"), ("tag", "标签")):
            self.filters[key] = selector(caption)
            extra.append(self.filters[key])
        for key, control in self.filters.items():
            on(control, "notify::selected", self.search_changed)
            self.data[key] = []
        self.taken = Gtk.Entry(placeholder_text="拍摄日期，如 2025-10", max_length=19)
        self.taken.update_property([Gtk.AccessibleProperty.LABEL], ["拍摄日期或时间"])
        on(self.taken, "changed", self.search_changed)
        extra.append(self.taken)
        self.minimum = Gtk.DropDown.new_from_strings(["不限评分", "至少 1 星", "至少 2 星", "至少 3 星",
                                                      "至少 4 星", "5 星"])
        self.order = Gtk.DropDown.new_from_strings(["按名称", "拍摄时间倒序", "评分倒序"])
        self.minimum.update_property([Gtk.AccessibleProperty.LABEL], ["最低评分"])
        self.order.update_property([Gtk.AccessibleProperty.LABEL], ["排序方式"])
        for control in (self.minimum, self.order):
            on(control, "notify::selected", self.search_changed)
            extra.append(control)
        self.only_favorite = Gtk.CheckButton(label="只看收藏")
        self.offline = Gtk.CheckButton(label="保留离线与旧版本记录")
        self.video = Gtk.CheckButton(label="显示视频缩略图",
                                     active=host.app.registry.enabled("video") and host.settings.get("videos", False))
        for control in (self.only_favorite, self.offline, self.video):
            on(control, "toggled", self.search_changed)
            extra.append(control)
        self.duplicates = Gtk.Button(label="检查重复与相似图片…")
        on(self.duplicates, "clicked", lambda *_: self.compare())
        extra.append(self.duplicates)
        current = box(False, 4)
        self.favorite = button("non-starred-symbolic", "收藏当前图片", self.toggle_favorite)
        current.append(self.favorite)
        self.rating = Gtk.DropDown.new_from_strings(["未评分", "1 星", "2 星", "3 星", "4 星", "5 星"])
        self.rating.update_property([Gtk.AccessibleProperty.LABEL], ["当前图片评分"])
        self.rating.set_hexpand(True)
        on(self.rating, "notify::selected", self.rate)
        current.append(self.rating)
        self.organize = Gtk.Button(label="整理…")
        on(self.organize, "clicked", lambda *_: self.organizer())
        current.append(self.organize)
        panel.append(current)
        self.status = note("")
        self.status.add_css_class("meta")
        panel.append(self.status)
        self.stop = Gtk.Button(label="取消任务", visible=False)
        on(self.stop, "clicked", lambda *_: self.cancel.set() if self.cancel else None)
        panel.append(self.stop)
        self.list = box(True, 3)
        self.list.set_vexpand(True)
        panel.append(self.list)
        self.pages = box()
        self.back = button("go-previous-symbolic", "上一页图库结果", lambda: self.page(-1))
        self.pages.append(self.back)
        self.count = label(hexpand=True)
        self.count.add_css_class("meta")
        self.pages.append(self.count)
        self.next = button("go-next-symbolic", "下一页图库结果", lambda: self.page(1))
        self.pages.append(self.next)
        panel.append(self.pages)
        self.monitor = Gio.VolumeMonitor.get()
        self.connections = [self.monitor.connect(event, self.volumes_changed)
                            for event in ("mount-added", "mount-removed")]
        self.set_active(None)
        self.set_busy(False)

    def volumes_changed(self, *_):
        if self.root.get_visible() and not self.disposed:
            self.refresh(probe=True)

    def close(self):
        self.disposed = True
        release(self.root)
        if self.cancel:
            self.cancel.set()
        for ident in self.connections:
            self.monitor.disconnect(ident)
        for job in self.jobs.values():
            job.cancel()
        self.jobs.clear()
        self.host.thumbnails.clear("library")
        if self.dialog:
            self.dialog.destroy()

    def hide(self):
        for name in ("query", "choices", "activate", "favorite", "consent"):
            job = self.jobs.pop(name, None)
            if job:
                job.cancel()
        self.root.set_visible(False)
        self.host.thumbnails.clear("library")
        self.results.clear()
        self.rows.clear()
        clear(self.list)

    def run(self, name, work, done, failed=None):
        if self.disposed:
            return
        previous = self.jobs.pop(name, None)
        if previous:
            previous.cancel()
        def finished(future):
            if self.disposed or self.jobs.get(name) is not future:
                return GLib.SOURCE_REMOVE
            del self.jobs[name]
            try:
                value = future.result()
            except Exception as error:
                if failed:
                    failed(error)
                else:
                    self.report_error(error)
            else:
                done(value)
            return GLib.SOURCE_REMOVE
        pool = self.host.app.catalog_io if name == "scan" else self.host.app.io
        job = pool.submit(work)
        self.jobs[name] = job
        job.add_done_callback(lambda f: GLib.idle_add(finished, f))

    def report_error(self, error):
        text = message(error)
        self.status.set_text(text)
        self.host.notify_user(text)

    def set_busy(self, on):
        self.busy = on
        for button_ in (self.add, self.rescan, self.duplicates):
            button_.set_sensitive(not on)
        self.stop.set_visible(on)
        self.cancel = threading.Event() if on else None

    def choose(self):
        chooser = Gtk.FileChooserNative.new("添加图片目录", self.host, Gtk.FileChooserAction.SELECT_FOLDER,
                                            "选择目录", "返回")
        def chosen(dialog, response):
            if response == Gtk.ResponseType.ACCEPT and dialog.get_file():
                path = dialog.get_file().get_path()
                if path:
                    self.confirm_directory(Path(path))
            dialog.destroy()
        chooser.connect("response", chosen)
        chooser.show()

    def confirm_directory(self, folder, *, favorite=None):
        if self.busy:
            self.host.notify_user("请等待当前图库任务完成")
            return
        # Retain the selected inode and mount across the modal prompt. Opening
        # an external directory or checking the viewed file may block.
        self.run("consent", lambda: DirectoryChoice(folder, favorite), self.confirm_choice)

    def confirm_choice(self, choice):
        folder, favorite = choice.path, choice.favorite
        if self.busy or (favorite and self.selection_identity() != favorite):
            self.host.notify_user("图库任务或当前图片已变化，请重新选择")
            return
        dialog = Dialog(title="添加到本地图库", transient_for=self.host, modal=True, default_width=425,
                        destroy_with_parent=True)
        area = box(True, 12, 18)
        dialog.set_child(area)
        area.append(note("仅在本机保存路径、摘要、尺寸、拍摄时间和个人标记。不会修改原图。"))
        area.append(Gtk.Label(label=display_name(folder), wrap=True, selectable=True, xalign=0, max_width_chars=35))
        recursive = Gtk.CheckButton(label="包含子目录，不跟随符号链接")
        area.append(recursive)
        videos = Gtk.CheckButton(label="同时索引视频缩略图", active=self.video.get_active(),
                                 sensitive=self.host.app.registry.enabled("video"))
        area.append(videos)
        row = box()
        row.set_halign(Gtk.Align.END)
        no = Gtk.Button(label="返回")
        on(no, "clicked", lambda *_: dialog.close())
        row.append(no)
        yes = Gtk.Button(label="添加目录并收藏" if favorite else "添加并扫描")
        yes.add_css_class("suggested-action")
        def scan(*_):
            include = videos.get_active()
            recurse = recursive.get_active()
            dialog.destroy()
            if favorite and self.selection_identity() != favorite:
                self.host.notify_user("当前图片已变化，请重新确认要收藏的图片")
                return
            if include:
                self.video.set_active(True)
            self.scan([(folder, recurse, include)], selection=choice)
        on(yes, "clicked", scan)
        row.append(yes)
        area.append(row)
        dialog.present()
        no.grab_focus()
        return dialog

    def selection(self, key):
        selected = self.filters[key].get_selected()
        return self.data[key][selected-1] if 0 < selected <= len(self.data[key]) else None

    def reindex(self):
        root = self.selection("root")
        roots = [root] if root else self.data["root"]
        if not roots:
            self.choose()
            return
        self.scan([(Path(r["path"]), r["recursive"], self.video.get_active()) for r in roots])

    def paths_changed(self, changes):
        if self.busy:
            self.host.notify_user("文件已改变，请在当前扫描结束后刷新图库")
            return
        def apply(roots):
            pending = []
            for row in roots:
                folder = Path(row["path"])
                if any(p.parent == folder or (row["recursive"] and folder in p.parents) for p in changes):
                    pending.append((folder, row["recursive"], row["videos"]))
            if pending:
                self.scan(pending)
        self.run("changed", self.catalog.roots, apply)

    def scan(self, folders, *, selection=None):
        if self.busy:
            return
        self.set_busy(True)
        self.status.set_text("正在准备图库…")
        token = self.cancel
        favorite = selection.favorite if selection is not None else None
        formats = self.host.app.registry.active_formats
        allow_video = self.host.app.registry.enabled("video")

        def update(indexed, errors):
            if not self.disposed and token is self.cancel:
                self.status.set_text(f"已检查 {indexed+errors} 项    无法读取 {errors} 项")
            return GLib.SOURCE_REMOVE

        def work():
            reports, errors = [], []
            for path, recursive, videos in folders:
                try:
                    reports.append(self.catalog.scan(
                        path, formats, recursive=recursive, videos=allow_video and videos, cancel=token,
                        selection=selection,
                        report=lambda count, bad: GLib.idle_add(update, count, bad)))
                except CatalogError as error:
                    if str(error) == "LIB-CANCEL" or len(folders) == 1:
                        raise
                    errors.append(str(error))
            if favorite:
                item = self.catalog.find(*favorite)
                if item:
                    self.catalog.mark(item.id, favorite=True, expected=item.revision)
                else:
                    raise CatalogError("LIB-CONFLICT")
            return reports, errors

        def done(result):
            self.set_busy(False)
            reports, errors = result
            details = f"已索引 {sum(r.indexed for r in reports)} 项，跳过 {sum(r.errors for r in reports)} 项"
            if errors:
                details += f"。{len(errors)} 个目录未更新，" + ERRORS.get(errors[0], "请重新检查")
            self.status.set_text(details)
            if selection is not None:
                self.host.notify_user(details)
            self.host.app.library_changed()

        def failed(error):
            self.set_busy(False)
            self.refresh()
            self.report_error(error)
        self.run("scan", work, done, failed)

    def refresh(self, *, probe=False):
        def choices():
            return {"root": self.catalog.probe() if probe else self.catalog.roots(),
                    "album": self.catalog.collections("album"), "tag": self.catalog.collections("tag")}

        def done(data):
            self.drawing = True
            for key, header in (("root", "全部目录"), ("album", "全部相册"), ("tag", "全部标签")):
                rows = data[key]
                before = self.selection(key)
                self.data[key] = rows
                names = [header]
                for r in rows:
                    if key == "root":
                        names.append(display_name(Path(r["path"]).name) + " · " + STATE[r["state"]])
                    else:
                        names.append(r["name"])
                control = self.filters[key]
                control.set_model(Gtk.StringList.new(names))
                control.set_selected(next((i for i, row in enumerate(rows, 1)
                                           if before and before["id"] == row["id"]), 0))
                if key == "root":
                    control.set_tooltip_text(display_name((self.selection(key) or {}).get("path", "全部已选目录")))
            self.drawing = False
            if not data["root"] and not self.busy:
                self.status.set_text("点上方文件夹按钮添加目录。普通浏览不会建立索引。")
            self.query()
            self.sync_active()
        self.run("choices", choices, done)

    def search_changed(self, control, *_):
        if self.drawing:
            return
        if control is self.video:
            if control.get_active() and not self.host.app.registry.enabled("video"):
                control.set_active(False)
                self.host.require("video")
                return
            self.host.remember(videos=control.get_active())
            if control.get_active():
                self.status.set_text("重新扫描后会加入视频。点击播放按钮才会交给默认播放器。")
        if control is self.filters["root"]:
            selected = self.selection("root")
            control.set_tooltip_text(display_name(selected["path"]) if selected else "全部已选目录")
        self.offset = 0
        self.query()

    def query(self):
        if not self.root.get_visible():
            return
        opts = {key: (self.selection(key) or {}).get("id") for key in self.filters}
        opts.update(name=self.search.get_text(), taken=self.taken.get_text(),
                    favorite=self.only_favorite.get_active(), rating=self.minimum.get_selected(),
                    include_offline=self.offline.get_active(), videos=self.video.get_active()
                    and self.host.app.registry.enabled("video"),
                    order=("name", "taken", "rating")[self.order.get_selected()])

        def results(rows):
            if self.root.get_visible():
                self.results = rows
                self.page(0)
        self.run("query", lambda: self.catalog.query(**opts), results)

    def page(self, direction):
        self.host.thumbnails.clear("library")
        clear(self.list)
        self.rows.clear()
        count = len(self.results)
        last = max(0, (count-1)//PAGE)
        self.offset = min(last, max(0, self.offset+direction))
        begin = self.offset*PAGE
        self.back.set_sensitive(self.offset > 0)
        self.next.set_sensitive(self.offset < last)
        self.count.set_text(f"{count} 项    {self.offset+1} / {last+1} 页" if count else "没有匹配项")
        for idx, item in enumerate(self.results[begin:begin+PAGE], begin):
            row = box()
            picture = Gtk.Picture(width_request=52, height_request=44, can_shrink=True)
            picture.set_content_fit(Gtk.ContentFit.CONTAIN)
            row.append(picture)
            details = box(True, 2)
            details.set_hexpand(True)
            details.append(label(display_name(item.path.name), xalign=0, max_width_chars=16))
            flags = ("★ " if item.favorite else "") + (f"{item.rating} 星  " if item.rating else "")
            caption = (("▶  点击播放" if item.video else item.taken[:10] or item.kind.upper())
                       if item.available else "离线或旧版本")
            line = label(flags+caption, xalign=0, max_width_chars=17)
            line.add_css_class("meta")
            details.append(line)
            row.append(details)
            control = Gtk.Button(child=row, tooltip_text=display_name(item.path))
            control.add_css_class("flat")
            if self.host.view and self.host.view.current == item.path and item.available:
                control.add_css_class("selected")
            control.set_sensitive(item.available)
            on(control, "clicked", lambda _, entry=item: self.activate(entry))
            control.update_property([Gtk.AccessibleProperty.LABEL], [display_name(item.path.name)+" "+caption])
            self.rows.append((item, control, picture))
            self.list.append(control)
            if item.available:
                self.host.thumbnails.attach("library", idx, item.path, picture, stamp=item.stamp, edge=104)
        if direction:
            self.root.get_vadjustment().set_value(0)

    def activate(self, item, group=None):
        if not item.available:
            self.host.notify_user("此项已离线或被替换，请重新扫描")
            return
        entries = list(self.results if group is None else group)
        origin, request = self.host.view, self.host.load_number

        def current():
            return self.host.alive and self.host.view is origin and self.host.load_number == request

        def checked(ok):
            if not current():
                return
            if not ok:
                self.host.notify_user("文件已更改或设备已离线，请重新扫描")
                self.refresh(probe=True)
                return
            if item.video:
                if self.host.require("video"):
                    self.play_video(item)
                return
            images = [entry for entry in entries if entry.available and not entry.video]
            if item not in images:
                return
            self.host.open_here([x.path for x in images], exact=True, index=images.index(item),
                                stamps={x.path: x.stamp for x in images})
            self.host.canvas.grab_focus()

        def failed(error):
            if current():
                self.report_error(error)

        self.run("activate", lambda: self.catalog.current(item), checked, failed)

    def play_video(self, item):
        def finished(_source, response):
            try:
                Gio.AppInfo.launch_default_for_uri_finish(response)
            except GLib.Error:
                self.host.notify_user("未能启动默认播放器，请检查系统关联")
        Gio.AppInfo.launch_default_for_uri_async(item.path.as_uri(), None, None, finished)

    def selection_identity(self):
        win = self.host
        if not win.view or not win.canvas.frame or win.pending:
            return None
        return win.view.current, win.canvas.frame.identity

    def sync_active(self):
        selected = self.selection_identity()
        self.set_active(None)
        if selected and not self.disposed and self.host.app.registry.enabled("library"):
            def done(item):
                if self.selection_identity() == selected:
                    self.set_active(item)
            self.run("selected", lambda: self.catalog.find(*selected), done)

    def set_active(self, item):
        self.active = item
        self.drawing = True
        self.rating.set_selected(item.rating if item else 0)
        self.rating.set_sensitive(bool(item))
        self.organize.set_sensitive(bool(item))
        self.drawing = False
        for control in (self.favorite, self.host.favorite_button):
            marked = bool(item and item.favorite)
            control.set_icon_name("starred-symbolic" if marked else "non-starred-symbolic")
            text = "取消收藏" if marked else "收藏当前图片"
            control.set_tooltip_text(text)
            control.update_property([Gtk.AccessibleProperty.LABEL], [text])
        for row, widget, _ in self.rows:
            if item and row.id == item.id:
                widget.add_css_class("selected")
            else:
                widget.remove_css_class("selected")

    def modify(self, item, change):
        if "modify" in self.jobs:
            self.host.notify_user("上一项标记正在保存")
            self.sync_active()
            return

        def work():
            if not self.catalog.current(item):
                raise CatalogError("LIB-CONFLICT")
            change()

        def failed(error):
            self.sync_active()
            self.report_error(error)
        self.run("modify", work, lambda _: self.host.app.library_changed(), failed)

    def rate(self, selector_, *_):
        if self.drawing or not self.active:
            return
        item = self.active
        rating = selector_.get_selected()
        self.modify(item, lambda: self.catalog.mark(item.id, rating=rating, expected=item.revision))

    def toggle_favorite(self):
        selected = self.selection_identity()
        if not selected:
            self.host.notify_user("请先打开可读的图片")
            return

        def done(item):
            if self.selection_identity() != selected:
                return
            if item:
                self.modify(item, lambda: self.catalog.mark(
                    item.id, favorite=not item.favorite, expected=item.revision))
            else:
                self.host.show_library()
                self.confirm_directory(selected[0].parent, favorite=selected)
        self.run("favorite", lambda: self.catalog.find(*selected), done)

    def organizer(self):
        if self.active:
            self.dialog = Organizer(self, self.active)
            self.dialog.present()

    def compare(self):
        if self.busy:
            return
        self.set_busy(True)
        self.status.set_text("正在核对相同摘要的文件内容，并查找相似画面…")
        token = self.cancel

        def failed(error):
            self.set_busy(False)
            self.report_error(error)

        def done(groups):
            self.set_busy(False)
            exact, similar = groups
            text = f"{len(exact)} 组内容相同，{len(similar)} 对视觉相似"
            self.status.set_text(text)
            modal = Dialog(transient_for=self.host, modal=True, default_width=560, default_height=530,
                               title="核对重复和相似图片")
            self.dialog = modal
            root = box(True, 12, 16)
            modal.set_child(root)
            root.append(note(text + "。图片没有改动。相似候选最多展示 500 对，仅供人工检查。"))
            stack = Gtk.Stack(vexpand=True)
            root.append(Gtk.StackSwitcher(stack=stack, halign=Gtk.Align.CENTER))
            root.append(stack)
            for slug, title, groups_ in (("exact", "逐字节相同", exact), ("similar", "视觉相似", similar)):
                body = box(True, 5)
                page = Gtk.ScrolledWindow(child=body, hscrollbar_policy=Gtk.PolicyType.NEVER)
                stack.add_titled(page, slug, title)
                if not groups_:
                    body.append(note("没有找到匹配项"))
                else:
                    self.comparison_page(modal, body, groups_, 0)
            back = Gtk.Button(label="返回", halign=Gtk.Align.END)
            on(back, "clicked", lambda *_: modal.close())
            root.append(back)
            modal.present()
        self.run("scan", lambda: self.catalog.duplicates(token), done, failed)

    def comparison_page(self, modal, body, groups, start):
        clear(body)
        chunk = 36
        pager = box()
        for caption, step in (("上一页", -chunk), ("下一页", chunk)):
            control = Gtk.Button(label=caption, sensitive=0 <= start+step < len(groups))
            on(control, "clicked", lambda _, delta=step:
                            self.comparison_page(modal, body, groups, start+delta))
            pager.append(control)
        pager.append(label(f"{start//chunk+1} / {(len(groups)+chunk-1)//chunk}", hexpand=True))
        body.append(pager)
        for idx, group in enumerate(groups[start:start+chunk], start):
            names = "、".join(display_name(p.path.name) for p in group[:3])
            text = f"{idx+1}   ·   {len(group)} 张    {names}"
            choice = Gtk.Button(child=label(text, xalign=0, max_width_chars=40))
            choice.set_tooltip_text("\n".join(display_name(p.path) for p in group[:12]))
            def view(_control, members=group):
                modal.close()
                self.activate(members[0], members)
            on(choice, "clicked", view)
            body.append(choice)


class Organizer(Dialog):
    def __init__(self, library, item):
        super().__init__(title="整理图片", transient_for=library.host, modal=True,
                         default_width=410, default_height=510)
        self.library = library
        self.item = item
        self.busy = False
        self.live = True
        on(self, "close-request", self.closing)
        self.lists = {}
        self.checks = {}
        root = box(True, 10, 16)
        self.set_child(root)
        root.append(label(display_name(item.path.name), xalign=0, max_width_chars=36))
        self.tabs = Gtk.Stack(vexpand=True)
        root.append(Gtk.StackSwitcher(stack=self.tabs, halign=Gtk.Align.CENTER))
        root.append(self.tabs)
        for key, caption in (("album", "相册"), ("tag", "彩色标签")):
            body = box(True, 4)
            page = Gtk.ScrolledWindow(child=body, hscrollbar_policy=Gtk.PolicyType.NEVER)
            self.tabs.add_titled(page, key, caption)
            self.lists[key] = body
        row = box()
        root.append(row)
        self.name = Gtk.Entry(placeholder_text="新建名称", max_length=64, hexpand=True)
        self.name.update_property([Gtk.AccessibleProperty.LABEL], ["相册或标签名称"])
        row.append(self.name)
        self.color = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False, title="选择标签颜色"))
        self.color.update_property([Gtk.AccessibleProperty.LABEL], ["选择标签颜色"])
        blue = Gdk.RGBA()
        blue.parse("#397acc")
        self.color.set_rgba(blue)
        row.append(self.color)
        self.color.set_visible(False)
        on(self.tabs, "notify::visible-child-name", lambda *_:
                          self.color.set_visible(self.tabs.get_visible_child_name() == "tag"))
        self.add = Gtk.Button(label="新建并加入")
        on(self.add, "clicked", lambda *_: self.create())
        on(self.name, "activate", lambda *_: self.create())
        row.append(self.add)
        self.note = note("勾选即加入，取消勾选只会移除关联，原图不变。")
        root.append(self.note)
        self.done = Gtk.Button(label="完成", halign=Gtk.Align.END)
        on(self.done, "clicked", lambda *_: self.close())
        self.done.add_css_class("suggested-action")
        root.append(self.done)
        self.reload()

    def closing(self, *_):
        if self.busy:
            return True
        self.live = False
        self.library.refresh()
        self.library.dialog = None
        return False

    def block(self, active):
        self.busy = active
        for control in (self.tabs, self.name, self.color, self.add, self.done):
            control.set_sensitive(not active)

    def create(self):
        if self.busy:
            return
        key = self.tabs.get_visible_child_name()
        name = self.name.get_text()
        rgba = self.color.get_rgba()
        color = "#"+bytes(round(v*255) for v in (rgba.red, rgba.green, rgba.blue)).hex()
        self.reload(create=(key, name, color))

    def set_membership(self, control, key, ident):
        if not self.busy:
            self.reload(change=(key, ident, control.get_active()))

    def reload(self, *, create=None, change=None):
        self.block(True)
        item = self.item
        writing = create is not None or change is not None

        def work():
            catalog = self.library.catalog
            try:
                return catalog.organize(item, create=create, change=change), False
            except CatalogError as error:
                if not writing or str(error) != "LIB-CONFLICT":
                    raise
                # Never replay a stale click. Show the committed state for a fresh decision.
                return catalog.organize(item), True

        def done(result):
            if not self.live:
                return
            (self.item, groups), conflict = result
            self.checks.clear()
            self.block(False)
            if conflict:
                self.note.set_text("标记已在其他窗口更改，已刷新列表。请核对后再试。  ·  LIB-CONFLICT")
            elif writing:
                if create is not None:
                    self.name.set_text("")
                self.note.set_text("整理结果已保存，原图未改变。")
                self.library.host.app.library_changed()
            for key, items in groups.items():
                body = self.lists[key]
                clear(body)
                if not items:
                    body.append(note("在下方填写名称，创建第一个相册或标签。"))
                for info in items:
                    row = box()
                    toggle = Gtk.CheckButton(label=info["name"], active=bool(info["selected"]), hexpand=True)
                    on(toggle, "toggled", self.set_membership, key, info["id"])
                    self.checks[(key, info["id"])] = toggle
                    row.append(toggle)
                    if key == "tag":
                        rgba = Gdk.RGBA()
                        rgba.parse(info["color"])
                        swatch = Gtk.DrawingArea(content_width=20, content_height=20,
                                                 tooltip_text=info["color"], valign=Gtk.Align.CENTER)
                        def draw(_widget, context, w, h, c=rgba):
                            context.set_source_rgb(c.red, c.green, c.blue)
                            context.arc(w/2, h/2, 7, 0, 6.284)
                            context.fill()
                        swatch.set_draw_func(draw)
                        row.append(swatch)
                    body.append(row)

        def failed(error):
            if not self.live:
                return
            if change is not None:
                key, ident, selected = change
                # Keep the handler blocked while undoing the optimistic GTK toggle.
                self.checks[key, ident].set_active(not selected)
            self.block(False)
            self.note.set_text(message(error))
        self.library.run("organize", work, done, failed)
