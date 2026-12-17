"""One ordered set of actions for the toolbar, overflow menu and command search."""
from .gtk import GLib, Gtk, box, button, label, Dialog, on
from .edits import Edit
from .edit_ui import trash_current
from .layout import normalize_order, visible_tools


class Commands:
    def __init__(self, host):
        self.win = host
        self.actions = {}
        self.controls = {}
        self.rows = {}
        self.visible = []
        self.idle = 0
        self.left = box(False, 3)
        self.right = box(False, 3)
        # Keep the minimum size independent of the last allocation. A header
        # with every button installed would prevent shrinking to the next row.
        def tools(group):
            return Gtk.ScrolledWindow(child=group, propagate_natural_width=True, kinetic_scrolling=False,
                                      hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                      vscrollbar_policy=Gtk.PolicyType.NEVER)
        host.header.pack_start(tools(self.left))
        # GTK exposes the focused toggle as a child. Keep its wrapper from
        # being announced as a second, non-focusable button with the same name.
        self.more = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text="更多命令  Ctrl+K",
                                   accessible_role=Gtk.AccessibleRole.GROUP)
        self.more.add_css_class("flat")
        self.more.update_property([Gtk.AccessibleProperty.LABEL], ["更多命令和搜索"])
        host.header.pack_end(self.more)
        host.header.pack_end(tools(self.right))
        self.add("open", "打开图片", "Ctrl+O", "document-open", host.choose, "选择文件")
        self.add("paste", "粘贴图片列表", "Ctrl+V", "edit-paste", lambda: host.desktop.paste(), "文件管理器 Harbor")
        self.add("reveal", "在文件管理器中显示", "Ctrl+J", "folder-open", lambda: host.desktop.reveal(),
                 "定位 原文件 Harbor")
        self.add("follow", "跟随或停止 Harbor 选图", "Ctrl+G", "view-list", lambda: host.desktop.toggle_follow(),
                 "联动 搜索结果 Sky Harbor")
        self.add("capture_order", "按拍摄时间从新到旧", "Ctrl+D", "view-sort-descending",
                 lambda: host.desktop.order(), "倒序 排序 EXIF")
        self.add("previous", "上一张", "←", "go-previous", lambda: host.navigate(-1))
        self.add("next", "下一张", "→", "go-next", lambda: host.navigate(1))
        self.add("out", "缩小", "−", "zoom-out", lambda: host.zoom(.8))
        self.add("in", "放大", "+", "zoom-in", lambda: host.zoom(1.25))
        self.add("fit", "适应窗口", "0", "zoom-fit-best", lambda: host.canvas.set_zoom(0))
        self.add("actual", "原始大小", "1", "zoom-original", lambda: host.canvas.set_zoom(1), "原大 100%")
        self.add("rotate", "向右旋转", "R", "object-rotate-right",
                 lambda: host.editor.apply(Edit("rotate", (90,))))
        self.add("full", "切换全屏", "F11", "view-fullscreen", host.toggle_full)
        self.add("edit", "轻编辑", "Ctrl+E", "document-edit", host.editor.show)
        self.add("info", "图片信息", "I", "dialog-information", host.show_information,
                 "EXIF IPTC XMP GPS ICC RAW 属性 透明背景")
        self.add("favorite", "切换收藏", "F", "non-starred", host.toggle_favorite, "星标")
        self.add("trash", "移到回收站", "Delete", "user-trash", lambda: trash_current(host), "删除")
        self.add("strip", "底部缩略图", "T", "view-grid", host.filmstrip.toggle)
        self.add("status", "显示或收起状态栏", "", "view-more", host.toggle_status)
        self.add("library", "本地图库", "Ctrl+L", "folder-pictures", host.toggle_library,
                 "标签 目录 索引 相册 评分 搜索 重复 视频")
        self.add("histogram", "RGB 直方图", "", "view-statistics", host.show_histogram, "色彩 统计")
        self.add("lock", "锁定或解除检查区域", "L", "changes-prevent", host.lock_zoom, "连拍 倍率")
        self.add("compare", "并排对照", "C", "view-dual", host.reference.toggle, "同步缩放 比较")
        self.add("slides", "开始或停止幻灯片", "F5", "media-playback-start", host.playback.toggle_slides)
        self.add("pause", "播放或暂停动图", "P", "media-playback-pause", host.playback.toggle)
        self.add("prev_page", "上一帧或页", "Page Up", "media-skip-backward", lambda: host.playback.step(-1))
        self.add("next_page", "下一帧或页", "Page Down", "media-skip-forward", lambda: host.playback.step(1))
        self.add("crop", "裁剪", "", "edit-cut", lambda: host.editor.show("crop"))
        self.add("resize", "调整尺寸", "", "zoom-original", lambda: host.editor.show("resize"), "缩放像素")
        self.add("adjust", "基础调色", "", "applications-graphics", lambda: host.editor.show("adjust"),
                 "亮度 对比度 饱和度")
        for key, title in (("text", "文字"), ("arrow", "箭头"), ("brush", "画笔"), ("mosaic", "马赛克")):
            self.add(key, title, "", "document-edit", lambda name=key: host.editor.show(name), "标注")
        self.add("save", "另存与压缩", "Ctrl+S", "document-save-as", host.editor.save, "导出 转码 保存")
        self.add("batch", "批量处理", "Ctrl+B", "edit-copy", host.editor.batch, "重命名 批量导出")
        self.add("window", "新建窗口", "Ctrl+N", "window-new", host.new_window)
        self.add("tab", "打开到新标签", "Ctrl+T", "tab-new", lambda: host.choose(force_tab=True))
        self.add("close", "关闭标签", "Ctrl+W", "window-close", host.close_tab)
        self.add("save_session", "保存浏览会话", "Ctrl+Shift+S", "document-save",
                 lambda: host.browsing("save"), "记录 窗口 标签")
        self.add("resume_session", "继续上次浏览", "Ctrl+Shift+R", "document-open-recent",
                 lambda: host.browsing("restore"), "恢复 会话 窗口 标签")
        self.add("forget_session", "清除浏览记录", "", "edit-clear",
                 lambda: host.browsing("forget"), "清除 会话 隐私")
        self.add("preferences", "偏好与工具栏", "", "preferences-system", host.preferences,
                 "设置 窗口 标签 主题 密度 滚轮 恢复默认")
        self.add("modules", "格式与组件", "Ctrl+,", "application-x-addon", host.manage_modules, "安装 格式 模块")
        self.order = normalize_order(host.settings.get("toolbar"))
        for key in self.order:
            name, shortcut, icon, fn, _ = self.actions[key]
            self.controls[key] = button(icon, (name+"  "+shortcut).strip(), fn)
        self.popover = None
        self.more.set_create_popup_func(self.build_menu)
        self.arrange(410)

    def add(self, key, name, shortcut, icon, callback, words=""):
        self.actions[key] = (name, shortcut, icon+"-symbolic", callback, words)

    def build_menu(self, *_):
        if self.popover:
            return
        area = box(True, 6, 6)
        self.popover = Gtk.Popover(child=area, has_arrow=True)
        self.more.set_popover(self.popover)
        self.search = Gtk.SearchEntry(placeholder_text="搜索命令  Ctrl+K", width_request=245)
        self.search.update_property([Gtk.AccessibleProperty.LABEL], ["搜索命令"])
        on(self.search, "search-changed", lambda *_: self.filter())
        on(self.search, "activate", self.first)
        on(self.search, "stop-search", lambda *_: self.popover.popdown())
        area.append(self.search)
        self.quick = box(False, 4)
        self.quick.set_homogeneous(True)
        for key in ("preferences", "modules"):
            control = Gtk.Button(label=self.actions[key][0])
            on(control, "clicked", lambda _, name=key: self.run(name))
            self.quick.append(control)
        area.append(self.quick)
        commands = box(True, 1)
        self.scroll = Gtk.ScrolledWindow(child=commands, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         propagate_natural_height=True, max_content_height=425)
        area.append(self.scroll)
        for key, (text, shortcut, _icon, _, _words) in self.actions.items():
            if key in ("preferences", "modules"):
                continue
            row = box(False, 10)
            row.append(label(text, hexpand=True, xalign=0))
            hint = label(shortcut, xalign=1)
            hint.add_css_class("meta")
            row.append(hint)
            control = Gtk.Button(child=row)
            control.add_css_class("flat")
            control.update_property([Gtk.AccessibleProperty.LABEL], [text+" "+shortcut])
            on(control, "clicked", lambda _, name=key: self.run(name))
            commands.append(control)
            self.rows[key] = control
        self.none = label("没有匹配命令", margin_top=12, margin_bottom=12)
        commands.append(self.none)
        on(self.popover, "show", self.opened)

    def opened(self, *_):
        self.scroll.set_max_content_height(max(120, min(425, self.win.get_height()-188)))
        self.search.set_text("")
        self.filter()
        self.search.grab_focus()

    def filter(self):
        text = self.search.get_text().casefold().strip()
        found = []
        for key, (name, shortcut, _icon, _fn, words) in self.actions.items():
            match = all(word in (name+" "+shortcut+" "+words).casefold() for word in text.split())
            if match:
                found.append(key)
            if key in self.rows:
                self.rows[key].set_visible(match)
        self.quick.set_visible(not text or any(k in found for k in ("preferences", "modules")))
        self.quick.get_first_child().set_visible("preferences" in found)
        self.quick.get_last_child().set_visible("modules" in found)
        self.none.set_visible(not found)
        self.scroll.get_vadjustment().set_value(0)
        return found

    def first(self, *_):
        matches = self.filter()
        if matches:
            self.run(matches[0])

    def run(self, name):
        if self.popover:
            self.popover.popdown()
        self.win.canvas.grab_focus()
        self.actions[name][3]()

    def open(self):
        self.more.popup()
        self.search.grab_focus()

    def defer_resize(self, *_):
        if not self.idle:
            self.idle = GLib.idle_add(self.resize)

    def resize(self):
        self.idle = 0
        if self.win.alive:
            self.arrange(self.win.get_width())
            self.win.fit_panes()
            self.win.filmstrip.refresh()
        return GLib.SOURCE_REMOVE

    def arrange(self, width):
        ordered = normalize_order(self.win.settings.get("toolbar"))
        visible = visible_tools(ordered, max(360, width), self.win.settings.get("density") == "compact")
        self.win.title_text.set_max_width_chars(32 if width > 950 else 17 if width > 575 else 8)
        if self.visible == visible and self.order == ordered:
            return
        self.visible, self.order = visible, ordered
        for key, control in self.controls.items():
            if parent := control.get_parent():
                parent.remove(control)
        left_count = min(3, len(visible))
        for index, key in enumerate(visible):
            (self.left if index < left_count else self.right).append(self.controls[key])
        self.more.set_tooltip_text("更多命令和收起的工具  Ctrl+K" if len(visible) < len(ordered)
                                   else "更多命令  Ctrl+K")


def color_scheme(window, prefs):
    for css, key, selected in (("light", "theme", "light"), ("compact", "density", "compact")):
        if prefs.get(key) == selected:
            window.add_css_class(css)
        else:
            window.remove_css_class(css)


class PreferencesDialog(Dialog):
    def __init__(self, host):
        super().__init__(title="偏好与工具栏", transient_for=host, modal=True, default_width=450,
                         default_height=560)
        self.host = host
        self.add_css_class("sky")
        color_scheme(self, host.settings)
        root = box(True, 12, 16)
        self.set_child(root)
        self.pages = Gtk.Stack(vexpand=True)
        root.append(Gtk.StackSwitcher(stack=self.pages, halign=Gtk.Align.CENTER))
        root.append(self.pages)
        page = box(True, 10, 8)
        self.pages.add_titled(Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER),
                              "general", "浏览与外观")
        self.controls = {}
        self.values = {}
        for key, caption, codes, choices in (
                ("mode", "打开方式", ("replace", "window", "tab"), ["复用当前窗口", "独立窗口", "新标签"]),
                ("wheel", "滚轮", ("zoom", "navigate"), ["缩放", "翻图"]),
                ("theme", "外观", ("dark", "light"), ["深色", "浅色"]),
                ("density", "工具密度", ("normal", "compact"), ["标准", "紧凑"])):
            self.values[key] = codes
            control = Gtk.DropDown.new_from_strings(choices)
            control.set_selected(codes.index(host.settings.get(key, codes[0])))
            self.row(page, key, caption, control)
        seconds = Gtk.SpinButton.new_with_range(1, 300, 1)
        seconds.set_value(host.settings.get("slide_seconds", 4))
        self.row(page, "slide_seconds", "幻灯片间隔（秒）", seconds)
        for key, text in (("status", "显示状态栏"), ("animate", "自动播放动图")):
            check = Gtk.CheckButton(label=text, active=host.settings.get(key, True))
            self.controls[key] = check
            page.append(check)
        note = Gtk.Label(label="在复用窗口时，未保存的草稿会保留在原标签中。缩放位置随标签保留。",
                         xalign=0, wrap=True, max_width_chars=36)
        note.add_css_class("meta")
        page.append(note)
        self.buttons = box(True, 3, 5)
        self.pages.add_titled(Gtk.ScrolledWindow(child=self.buttons, hscrollbar_policy=Gtk.PolicyType.NEVER),
                              "toolbar", "工具栏顺序")
        self.order = normalize_order(host.settings.get("toolbar"))
        self.rebuild()
        self.reset_layout = False
        actions = box()
        self.restore = Gtk.Button(label="恢复默认布局")
        on(self.restore, "clicked", lambda *_: self.reset())
        actions.append(self.restore)
        actions.append(label(hexpand=True))
        self.discard = Gtk.Button(label="取消")
        on(self.discard, "clicked", lambda *_: self.close())
        actions.append(self.discard)
        self.apply = Gtk.Button(label="应用")
        self.apply.add_css_class("suggested-action")
        on(self.apply, "clicked", lambda *_: self.save())
        actions.append(self.apply)
        root.append(actions)

    def row(self, box_, key, caption, control):
        row = box()
        row.append(label(caption, xalign=0, hexpand=True))
        row.append(control)
        control.update_property([Gtk.AccessibleProperty.LABEL], [caption])
        self.controls[key] = control
        box_.append(row)

    def reset(self):
        self.order = normalize_order(None)
        self.controls["density"].set_selected(0)
        self.controls["status"].set_active(True)
        self.reset_layout = True
        self.restore.set_label("应用后恢复布局")
        self.rebuild()

    def move(self, index, direction):
        target = index+direction
        if 0 <= target < len(self.order):
            self.order[index], self.order[target] = self.order[target], self.order[index]
            self.rebuild()
            pair = self.arrows[target]
            next_control = pair[direction > 0]
            (next_control if next_control.get_sensitive() else pair[direction < 0]).grab_focus()

    def rebuild(self):
        while child := self.buttons.get_first_child():
            self.buttons.remove(child)
        self.arrows = []
        for index, key in enumerate(self.order):
            text, _, icon, _, _ = self.host.commands.actions[key]
            row = box()
            row.append(Gtk.Image.new_from_icon_name(icon))
            row.append(label(text, xalign=0, hexpand=True))
            up = button("go-up-symbolic", "前移"+text, lambda n=index: self.move(n, -1))
            down = button("go-down-symbolic", "后移"+text, lambda n=index: self.move(n, 1))
            up.set_sensitive(index > 0)
            down.set_sensitive(index+1 < len(self.order))
            self.arrows.append((up, down))
            row.append(up)
            row.append(down)
            self.buttons.append(row)

    def save(self):
        prefs = {key: values[self.controls[key].get_selected()] for key, values in self.values.items()}
        prefs.update({key: self.controls[key].get_active() for key in ("status", "animate")})
        prefs.update(slide_seconds=self.controls["slide_seconds"].get_value_as_int(), toolbar=self.order[:])
        if self.reset_layout:
            prefs.update(side_width=300, library_width=284, strip_height=112,
                         library_visible=False, information=False, thumbnails=False, histogram=True)
        self.host.remember(**prefs)
        self.host.app.apply_layout(self.reset_layout)
        self.close()
