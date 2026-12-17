"""A collapsible property inspector. Only the active canvas is analysed."""
import math

from .formats import identify
from .filenames import display_name
from .gtk import GLib, Gtk, Pango, box, button, label, on
from .inspection import field_groups, histogram
from .gtk import note


BACKGROUNDS = ("checker", "white", "black")


class Inspector:
    def __init__(self, host):
        self.host = host
        self.job = None
        self.frame = None
        self.bins = []
        self.updating = False
        self.widget = Gtk.ScrolledWindow(visible=False, min_content_width=232,
                                         hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        self.widget.add_css_class("panel")
        content = box(True, 12, 14)
        self.widget.set_child(content)
        top = box()
        heading = label("图片信息", xalign=0, hexpand=True)
        heading.add_css_class("heading")
        top.append(heading)
        top.append(button("window-close-symbolic", "收起图片信息", lambda: host.show_side(None)))
        content.append(top)
        self.filename = label(xalign=0)
        self.filename.add_css_class("meta")
        content.append(self.filename)
        self.graph = Gtk.DrawingArea(content_height=106, hexpand=True)
        self.graph.update_property([Gtk.AccessibleProperty.LABEL], ["红绿蓝通道直方图"])
        self.graph.set_draw_func(self.draw)
        self.graph_caption = label("", xalign=0)
        self.graph_caption.add_css_class("meta")
        self.chart = Gtk.CheckButton(label="RGB 直方图", active=host.settings.get("histogram", True))
        on(self.chart, "toggled", self.toggle_histogram)
        content.append(self.chart)
        content.append(self.graph)
        content.append(self.graph_caption)
        row = box()
        row.append(label("透明背景", xalign=0, hexpand=True))
        self.background = Gtk.DropDown.new_from_strings(["棋盘格", "纯白", "纯黑"])
        self.background.update_property([Gtk.AccessibleProperty.LABEL], ["透明背景"])
        self.background.set_selected(BACKGROUNDS.index(host.canvas.background))
        on(self.background, "notify::selected", self.change_background)
        row.append(self.background)
        content.append(row)
        self.icc = Gtk.CheckButton(label="将嵌入 ICC 转为 sRGB")
        on(self.icc, "toggled", self.toggle_color)
        content.append(self.icc)
        self.raw = Gtk.DropDown.new_from_strings(["RAW · 原片显影", "RAW · 内嵌预览"])
        self.raw.update_property([Gtk.AccessibleProperty.LABEL], ["相机原片查看方式"])
        on(self.raw, "notify::selected", self.change_raw)
        content.append(self.raw)
        self.fields = box(True, 8)
        content.append(self.fields)
        self.explanation = note("")
        self.explanation.add_css_class("meta")
        content.append(self.explanation)
        self.enable = Gtk.Button(label="选择专业信息组件")
        on(self.enable, "clicked", lambda *_: host.manage_modules())
        content.append(self.enable)

    def change_background(self, selector, *_):
        choice = BACKGROUNDS[selector.get_selected()]
        self.host.remember(background=choice)
        for canvas in (self.host.canvas, self.host.reference.canvas):
            canvas.background = choice
            canvas.queue_draw()

    def reset_view(self, attribute, value):
        if self.updating:
            return
        win = self.host
        if not win.view or win.view.edits or win.saving or win.editor.busy:
            win.notify_user("请先保存或放弃当前编辑")
            self.refresh()
            return
        if getattr(win.view, attribute) != value:
            win.pause_motion()
            win.view.clear_history()
            setattr(win.view, attribute, value)
            if attribute == "raw_preview":
                win.view.fit()
            win.show_current()

    def toggle_color(self, control):
        self.reset_view("convert_color", control.get_active())

    def change_raw(self, control, *_):
        self.reset_view("raw_preview", control.get_selected() == 1)

    def toggle_histogram(self, control):
        self.host.remember(histogram=control.get_active())
        self.analyse()

    def stop(self):
        if self.job:
            self.job.cancel()
            self.job = None
        self.frame = None
        self.bins = []

    def analyse(self):
        if self.job:
            self.job.cancel()
            self.job = None
        shown = self.chart.get_active()
        self.graph.set_visible(shown)
        self.graph_caption.set_visible(shown)
        self.bins = []
        self.graph.queue_draw()
        self.graph_caption.set_text("原图就绪后显示")
        if self.host.playback.active:
            self.graph_caption.set_text("暂停播放以计算当前帧")
            return
        if not shown or not self.frame or (self.frame.info.get("preview") and not self.frame.info.get("tiled")):
            return
        self.graph_caption.set_text("正在统计…")
        frame = self.frame

        def ready(future):
            if future is self.job and self.host.alive and self.frame is frame:
                self.job = None
                try:
                    self.bins = future.result()
                except Exception:
                    self.graph_caption.set_text("当前图像无法统计")
                    return
                self.graph.queue_draw()
                scope = "大图概览 · " if frame.info.get("tiled") else ""
                self.graph_caption.set_text(f"{scope}{frame.width*frame.height:,} 像素  ·  0 – 255  ·  对数")
            return GLib.SOURCE_REMOVE
        self.job = self.host.app.io.submit(histogram, frame)
        self.job.add_done_callback(lambda future: GLib.idle_add(ready, future))

    def draw(self, _area, ctx, width, height):
        ctx.set_source_rgb(.095, .104, .125)
        ctx.paint()
        ctx.set_source_rgba(.8, .87, 1, .14)
        ctx.set_line_width(1)
        for i in range(1, 4):
            ctx.move_to(round(width*i/4)+.5, 0)
            ctx.line_to(round(width*i/4)+.5, height)
            ctx.move_to(0, round(height*i/4)+.5)
            ctx.line_to(width, round(height*i/4)+.5)
        ctx.stroke()
        if not self.bins:
            return
        top = math.log1p(max(self.bins))
        for c, rgb in enumerate(((1, .36, .36), (.29, .9, .6), (.36, .68, 1))):
            ctx.move_to(0, height)
            for level, n in enumerate(self.bins[c*256:(c+1)*256]):
                ctx.line_to(level*(width-1)/255, height-math.log1p(n)*(height-6)/top)
            ctx.line_to(width, height)
            ctx.set_source_rgba(*rgb, .20)
            ctx.fill_preserve()
            ctx.set_line_width(1.25)
            ctx.set_source_rgba(*rgb, .93)
            ctx.stroke()

    def refresh(self):
        if not self.widget.get_visible():
            self.stop()
            return
        win = self.host
        view, frame = win.view, win.canvas.frame
        self.updating = True
        self.filename.set_text(display_name(view.current.name) if view else "未打开图片")
        self.icc.set_active(view.convert_color if view else True)
        self.icc.set_sensitive(bool(frame and frame.info.get("icc") and not view.edits and not view.redo))
        fmt = identify(view.current) if view else None
        self.raw.set_visible(bool(fmt and fmt.module == "raw"))
        self.raw.set_selected(int(bool(view and view.raw_preview)))
        self.raw.set_sensitive(bool(view and not view.edits and not view.redo and not win.pending))
        self.updating = False
        self.frame = frame
        self.analyse()
        while child := self.fields.get_first_child():
            self.fields.remove(child)
        if frame:
            for name, fields in field_groups(frame):
                self.section(name, fields)
        enabled = win.app.registry.enabled("metadata")
        self.enable.set_visible(not enabled)
        if not enabled:
            message = "更多拍摄参数、IPTC、XMP 和 GPS 由专业信息组件读取。"
        elif frame and frame.info.get("extended") is False:
            message = "扩展信息读取失败，已保留基本属性。"
        elif frame and frame.info.get("media") == "animation" and win.playback.active:
            message = "播放期间请暂停，再检查当前帧的像素和直方图。"
        elif frame:
            message = "仅显示文件中可读取的字段。"
        else:
            message = "等待图片载入" if win.pending else "没有可显示的图像信息"
        self.explanation.set_text(message)

    def section(self, name, fields):
        self.fields.append(Gtk.Separator(margin_top=4, margin_bottom=4))
        if name == "GPS":
            # Location is shown only by an explicit action for this selection.
            content = box(True, 5)
            self.fields.append(Gtk.Expander(label="GPS · 展开查看位置", child=content))
        else:
            title = label(name, xalign=0)
            title.add_css_class("heading")
            self.fields.append(title)
            content = self.fields
        for caption, value in fields:
            row = box(False, 10)
            title = label(caption, xalign=0, valign=Gtk.Align.START, width_chars=8, max_width_chars=9)
            title.add_css_class("meta")
            row.append(title)
            item = Gtk.Label(label=value, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                             max_width_chars=20, xalign=0, hexpand=True, selectable=True)
            item.update_property([Gtk.AccessibleProperty.LABEL], [caption + " " + value])
            row.append(item)
            content.append(row)
