"""Editing controls and review dialogs. File access runs on the IO pool."""
from pathlib import Path
import threading

from .gtk import Gio, GLib, Gtk, box, button, label, Dialog, on
from .edits import Edit, apply_edits, loss_notes
from .gtk import confirm, note
from .engine import ERRORS
from .exchange import same_file
from .filenames import copy_name, display_name
from .storage import (Destination, MESSAGES, OUTPUT, SaveError, export, checked_trash, batch_plan,
                      overwrite_issue, process_batch)


def protected(app, paths, *, except_view=None):
    """Check all windows again when committing a previously reviewed operation."""
    return bool(app.writing.intersection(paths)) or any(
        tab is not except_view and tab.current in paths and
        (tab.edits or tab is window.editor.rendering)
        for window in app.get_windows() for tab in getattr(window, "tabs", ())
    )


def action(text, fn, *, primary=False):
    control = Gtk.Button(label=text)
    if primary:
        control.add_css_class("suggested-action")
    on(control, "clicked", lambda *_: fn())
    return control


def spin(start, low, high, step=1):
    field = Gtk.SpinButton.new_with_range(low, high, step)
    field.set_numeric(True)
    field.set_value(start)
    field.set_hexpand(True)
    return field


def field(parent, title, widget):
    row = box(False, 8)
    caption = label(title, xalign=0)
    caption.set_width_chars(6)
    row.append(caption)
    row.append(widget)
    widget.set_hexpand(True)
    widget.update_property([Gtk.AccessibleProperty.LABEL], [title])
    parent.append(row)
    return widget


def folder_button(parent, initial, selected):
    def choose():
        chooser = Gtk.FileChooserNative.new("选择目标目录", parent,
                                            Gtk.FileChooserAction.SELECT_FOLDER, "选择", "返回")
        chooser.set_current_folder(Gio.File.new_for_path(str(initial())))

        def done(dialog, response):
            if response == Gtk.ResponseType.ACCEPT and dialog.get_file():
                path = dialog.get_file().get_path()
                if path:
                    selected(Path(path))
            dialog.destroy()

        chooser.connect("response", done)
        chooser.show()
    return action("选择目录…", choose)


class Editor:
    """The original frame is pinned only while a tab has a draft."""
    COLORS = ((246, 81, 65, 255), (255, 210, 84, 255), (58, 150, 251, 255),
              (38, 192, 145, 255), (255, 255, 255, 255), (25, 26, 30, 255))
    MODES = ("pan", "crop", "text", "arrow", "brush", "mosaic")

    def __init__(self, host):
        self.host = host
        self.rendering = None
        self.gesture = []
        self.gesture_frame = None
        self.widget = Gtk.ScrolledWindow(visible=False, min_content_width=235,
                                         hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.widget.add_css_class("panel")
        self.built = False

    @property
    def busy(self):
        return self.rendering is not None

    def build_panel(self):
        if self.built:
            return
        panel = box(True, 12, 14)
        self.widget.set_child(panel)
        heading = box()
        title = label("轻编辑", xalign=0, hexpand=True)
        title.add_css_class("heading")
        heading.append(title)
        self.undo = button("edit-undo-symbolic", "撤销  Ctrl+Z", lambda: self.history(False))
        self.redo = button("edit-redo-symbolic", "重做  Ctrl+Y", lambda: self.history(True))
        heading.append(self.undo)
        heading.append(self.redo)
        heading.append(button("window-close-symbolic", "收起编辑", self.hide))
        panel.append(heading)
        self.status = note("未更改原图")
        self.status.add_css_class("meta")
        panel.append(self.status)
        transform = box(False, 3)
        transform.set_homogeneous(True)
        for icon, caption, op in (
                ("object-rotate-left-symbolic", "左转 90°", Edit("rotate", (-90,))),
                ("object-rotate-right-symbolic", "右转 90°", Edit("rotate", (90,))),
                ("object-flip-horizontal-symbolic", "水平翻转", Edit("flip", ("horizontal",))),
                ("object-flip-vertical-symbolic", "垂直翻转", Edit("flip", ("vertical",)))):
            transform.append(button(icon, caption, lambda item=op: self.apply(item)))
        panel.append(transform)
        panel.append(Gtk.Separator())
        self.tool = field(panel, "画布工具", Gtk.DropDown.new_from_strings(
            ["平移", "裁剪", "文字", "箭头", "画笔", "马赛克"]))
        self.tip = note("")
        self.tip.add_css_class("meta")
        panel.append(self.tip)
        self.marks = box(True, 8)
        panel.append(self.marks)
        self.message = field(self.marks, "文字", Gtk.Entry(placeholder_text="输入标注", max_length=512))
        self.palette = field(self.marks, "颜色", Gtk.DropDown.new_from_strings(
            ["朱红", "琥珀", "天蓝", "青绿", "白色", "黑色"]))
        self.radius = field(self.marks, "大小", spin(8, 1, 512))
        on(self.tool, "notify::selected", self.tool_changed)
        self.tool_changed()
        self.dimensions = {}
        for key, name, names in [("crop", "精确裁剪", ("起点 X", "起点 Y", "宽度", "高度")),
                                 ("resize", "调整尺寸", ("宽度", "高度"))]:
            part = box(True, 8)
            expander = Gtk.Expander(label=name, child=part)
            part.set_margin_top(8)
            self.dimensions[key] = [field(part, text, spin(0 if "起点" in text else 1,
                                                           0 if "起点" in text else 1, 65535))
                                    for text in names]
            if key == "resize":
                self.keep = Gtk.CheckButton(label="保持宽高比", active=True)
                part.append(self.keep)
                self.linked = False
                for i, item in enumerate(self.dimensions[key]):
                    on(item, "value-changed", self.proportional, i)
            part.append(action("应用" + name, lambda k=key: self.numeric(k)))
            setattr(self, key+"_expander", expander)
            panel.append(expander)
        color = box(True, 8)
        color.set_margin_top(8)
        self.color = [field(color, name, spin(100, 0, 300)) for name in ("亮度 %", "对比度 %", "饱和度 %")]
        color.append(action("应用调色", lambda: self.apply(Edit(
            "adjust", tuple(item.get_value()/100 for item in self.color)))))
        self.adjust_expander = Gtk.Expander(label="基础调色", child=color)
        panel.append(self.adjust_expander)
        panel.append(Gtk.Separator())
        panel.append(action("另存与压缩…", self.save, primary=True))
        panel.append(action("批量处理…", self.batch))
        panel.append(action("放弃本图编辑", self.discard))
        self.built = True

    def tool_changed(self, *_):
        mode = self.tool.get_selected()
        self.gesture = []
        self.tip.set_text(("拖动平移，可用下方精确裁剪。", "拖出矩形选区，松开后裁剪。",
                           "输入文字，在画布点选起点。", "从起点拖到箭头尖端。",
                           "按住鼠标在图上绘制。", "拖出矩形区域，大小决定色块边长。")[mode])
        self.marks.set_visible(mode >= 2)
        self.message.get_parent().set_visible(mode == 2)
        self.palette.get_parent().set_visible(mode != 5)
        self.radius.set_value((6, 6, 32, 6, 6, 18)[mode])
        self.host.canvas.set_cursor_from_name("crosshair" if mode else "default")

    def show(self, tool=None):
        if not self.host.require("editor") or not self.ready():
            return
        self.build_panel()
        self.host.pause_motion()
        self.host.show_side("editor")
        self.refresh()
        if tool == "crop":
            self.tool.set_selected(1)
            self.crop_expander.set_expanded(True)
        elif tool in ("text", "arrow", "brush", "mosaic"):
            self.tool.set_selected(self.MODES.index(tool))
        elif tool in ("resize", "adjust"):
            getattr(self, tool+"_expander").set_expanded(True)
        self.host.canvas.grab_focus()

    def hide(self):
        if self.built:
            self.tool.set_selected(0)
        self.host.show_side(None)

    def refresh(self):
        if not self.built or not self.widget.get_visible():
            return
        frame, view = self.host.canvas.frame, self.host.view
        self.undo.set_sensitive(bool(view and view.edits and not self.busy))
        self.redo.set_sensitive(bool(view and view.redo and not self.busy))
        if not frame or not view:
            self.status.set_text("请先打开图片")
            return
        self.status.set_text(f"{frame.width} × {frame.height}    " +
                             (f"{len(view.edits)} 项未保存" if view.edits else "未更改原图"))
        self.linked = True
        for group, fields in self.dimensions.items():
            values = (frame.width, frame.height)
            for control, n in zip(fields, (0, 0, *values) if group == "crop" else values):
                control.set_value(n)
        self.linked = False

    def proportional(self, item, index):
        frame = self.host.canvas.frame
        if self.linked or not frame or not self.keep.get_active():
            return
        self.linked = True
        ratio = frame.height / frame.width if index == 0 else frame.width / frame.height
        self.dimensions["resize"][1-index].set_value(round(item.get_value()*ratio))
        self.linked = False

    def numeric(self, key):
        self.apply(Edit(key, tuple(item.get_value_as_int() for item in self.dimensions[key])))

    def ready(self, *, allow_tiles=False):
        if self.host.pending or self.busy or self.host.saving:
            self.host.notify_user("正在处理，请稍候")
            return False
        if not self.host.view or not self.host.canvas.frame:
            self.host.notify_user("请先打开一张可读的图片")
            return False
        view = self.host.view
        if view.stamps.get(view.current) != ",".join(map(str, self.host.canvas.frame.identity)):
            self.host.show_current()
            self.host.notify_user("当前选择和画面不一致，请核对重新加载的图片后再试")
            return False
        if self.host.view.current in self.host.app.writing:
            self.host.notify_user("其他窗口正在处理此文件，请稍候")
            return False
        if self.host.view.edits and self.host.canvas.frame is not self.host.view.preview:
            self.host.show_current()
            self.host.notify_user("已重新加载草稿，请核对预览后重试")
            return False
        if self.host.canvas.frame.info.get("tiled"):
            if allow_tiles:
                return True
            self.host.notify_user("大图分块浏览仅供查看，无法用概览编辑或导出")
            return False
        if self.host.canvas.frame.info.get("preview"):
            self.host.notify_user("需要原尺寸画面，当前仅有快速预览")
            return False
        return True

    def apply(self, op):
        if self.host.require("editor") and self.ready():
            self.render(op)

    def history(self, redo):
        if not self.ready():
            return
        view = self.host.view
        if (view.redo if redo else view.edits):
            self.render(None, redo=redo)

    def render(self, edit, *, redo=False):
        win, view = self.host, self.host.view
        if win._desktop:
            win._desktop.stop()
        win.pause_motion()
        original = view.original or win.canvas.frame
        ops = list(view.edits)
        if edit:
            ops.append(edit)
        elif redo:
            ops.append(view.redo[-1])
        else:
            ops.pop()
        # A new open can select another tab while this job is running.
        # Keep the actual owner protected, even before its first edit lands.
        self.rendering = view
        if self.built:
            self.status.set_text("正在更新预览…")

        def done(future):
            self.rendering = None
            if not win.alive or view not in win.tabs:
                return
            try:
                result = future.result()
            except Exception as err:
                win.notify_user(str(err) if isinstance(err, ValueError) else "预览失败，保留上次编辑")
                self.refresh()
                return
            if edit:
                view.edit(edit)
            elif redo:
                view.redo_edit()
            else:
                view.undo()
            view.original = original if view.edits or view.redo else None
            view.preview = result if view.edits else None
            win.rebuild_tabs()
            if win.view is view:
                # Returning to the tab may have started an asynchronous read
                # of its original. It must never replace the rendered draft.
                win.loader.stop("visible")
                win.loader.stop("detail")
                win.pending = False
                win.prompt.set_visible(False)
                view.fit()
                win.canvas.display(result)
                win.update_status()
                win.update_panels()
                win.canvas.grab_focus()
            else:
                self.refresh()
        work = win.app.io.submit(apply_edits, original, ops)
        work.add_done_callback(lambda f: GLib.idle_add(done, f))

    def discard(self):
        view = self.host.view
        if view and view.edits and self.ready():
            def clear():
                view.clear_history()
                self.host.show_current()
            confirm(self.host, "放弃本图编辑？", "只清除当前草稿。磁盘上的原图保持不变。",
                    "放弃编辑", clear, destructive=True)

    def save(self):
        if self.host.require("editor") and self.ready():
            self.host.pause_motion()
            ExportDialog(self.host).present()

    def batch(self):
        if self.host.require("editor") and self.ready():
            if self.host.view.blocked:
                self.host.notify_user("列表含离线或已变化的图片，请重新选择后再批量处理")
                return
            if any(v.edits for v in self.host.tabs) or protected(self.host.app, set(self.host.view.files)):
                self.host.notify_user("批量处理前请先另存或放弃草稿")
                return
            self.host.pause_motion()
            BatchDialog(self.host).present()

    def drag_start(self, x, y):
        if not self.widget.get_visible() or self.tool.get_selected() == 0 or not self.ready():
            return False
        self.gesture_frame = self.host.canvas.frame
        self.gesture = [self.point(x, y)]
        return True

    def point(self, x, y):
        ox, oy, s = self.host.canvas.geometry()
        image = self.host.canvas.frame
        return (min(image.width-1, max(0, int((x-ox)/s))),
                min(image.height-1, max(0, int((y-oy)/s))))

    def drag_to(self, x, y):
        if self.host.canvas.frame is not self.gesture_frame or not self.gesture:
            self.gesture = []
            return
        pt = self.point(x, y)
        if self.tool.get_selected() == 4 and len(self.gesture) < 8192:
            self.gesture.append(pt)
        else:
            self.gesture[1:] = [pt]
        self.host.canvas.queue_draw()

    def preview(self, cr, scale):
        if not self.gesture or self.gesture_frame is not self.host.canvas.frame:
            return
        mode = self.tool.get_selected()
        x, y = self.gesture[0]
        u, v = self.gesture[-1]
        cr.save()
        cr.set_source_rgba(.4, .75, 1., .98)
        cr.set_line_width(2/scale)
        if mode in (1, 5):
            cr.rectangle(x, y, u-x, v-y)
            cr.set_dash([5/scale, 3/scale])
        else:
            color = self.COLORS[self.palette.get_selected()]
            cr.set_source_rgba(*(c/255 for c in color))
            cr.set_line_width(self.radius.get_value())
            cr.move_to(x, y)
            for p in self.gesture[1:]:
                cr.line_to(*p)
        cr.stroke()
        cr.restore()

    def drag_end(self):
        if not self.gesture or self.gesture_frame is not self.host.canvas.frame:
            self.gesture = []
            return
        path, self.gesture = tuple(self.gesture), []
        self.gesture_frame = None
        self.host.canvas.queue_draw()
        (x, y), (u, v) = path[0], path[-1]
        mode = self.MODES[self.tool.get_selected()]
        size, color = self.radius.get_value_as_int(), self.COLORS[self.palette.get_selected()]
        if mode in ("crop", "mosaic"):
            if min(abs(u-x), abs(v-y)) < 1:
                return
            values = (min(x,u), min(y,v), abs(u-x)+1, abs(v-y)+1)
            args = values if mode == "crop" else (*values, max(2, size))
        elif mode == "brush":
            args = (path, size, color)
        elif mode == "arrow":
            args = (x, y, u, v, size, color)
        elif mode == "text":
            args = (x, y, self.message.get_text(), max(6, size), color)
        else:
            return
        self.apply(Edit(mode, args))


def at_destination(selection, operation, *args, **kwargs):
    # Resolve the selection off the GTK thread. A failed selection must not
    # fall back to a later directory that happens to have the same pathname.
    return operation(*args, destination=selection.result() if selection else None, **kwargs)


class DraftConflict(SaveError):
    """The current pixels cannot be tied to the original path anymore."""


def save_at_destination(selection, source, target, frame, **kwargs):
    try:
        return at_destination(selection, export, source, target, frame, **kwargs)
    except SaveError as err:
        # A standalone open has no selection watcher. Check the source on
        # the IO thread so a changed output folder alone never opts a user
        # into recovering a detached draft.
        if (not kwargs.get("recover") and frame.info.get("edited")
                and not same_file(source, ",".join(map(str, frame.identity)))):
            raise DraftConflict(err.code) from None
        raise


class ExportDialog(Dialog):
    def __init__(self, win):
        super().__init__(title="另存与压缩", transient_for=win, modal=True, default_width=470)
        self.host, self.view = win, win.view
        self.frame = win.canvas.frame
        self.source = self.view.current
        self.recover = bool(self.view.conflict and self.view.edits)
        self.folder = self.source.parent
        self.selection = None if self.recover else win.app.io.submit(Destination, self.folder)
        self.busy = False
        on(self, "close-request", lambda *_: self.busy)
        self.area = box(True, 12, 18)
        self.set_child(self.area)
        self.area.append(note(f"{self.frame.width} × {self.frame.height} 像素 · 默认保存为副本"))
        self.name = field(self.area, "文件名", Gtk.Entry(text=copy_name(self.source)))
        self.recovery_note = note("原图已变化或不可用。请重新选择保存目录，将草稿另存为新文件，不能覆盖原图。")
        self.recovery_note.set_visible(self.recover)
        self.area.append(self.recovery_note)
        self.location = label("请选择保存目录" if self.recover else display_name(self.folder), hexpand=True, xalign=0)
        self.location.set_max_width_chars(40)
        row = box()
        row.append(self.location)
        row.append(folder_button(self, lambda: self.folder, self.destination))
        self.area.append(row)
        self.formats = ("png", "jpeg", "webp", "tiff")
        self.fmt = field(self.area, "格式", Gtk.DropDown.new_from_strings(["PNG", "JPEG", "WebP", "TIFF"]))
        self.quality = field(self.area, "质量 %", spin(92, 1, 100))
        self.notes = note("")
        self.notes.add_css_class("dim-label")
        self.area.append(self.notes)
        self.error = note("")
        self.error.add_css_class("heading")
        self.area.append(self.error)
        actions = box()
        self.area.append(actions)
        self.overwrite = action("覆盖原图…", self.review_overwrite)
        self.overwrite.add_css_class("destructive-action")
        self.overwrite.set_visible(not self.recover and not overwrite_issue(self.source, self.frame))
        actions.append(self.overwrite)
        actions.append(box())
        actions.get_last_child().set_hexpand(True)
        actions.append(action("取消", self.close))
        self.rescue = action("另存草稿…", self.begin_recovery, primary=True)
        self.rescue.set_visible(False)
        actions.append(self.rescue)
        self.submit = action("另存副本", self.save_as, primary=True)
        actions.append(self.submit)
        on(self.fmt, "notify::selected", self.changed)
        self.changed()

    def begin_recovery(self):
        if self.busy or not self.view.conflict or not self.view.edits:
            return
        self.recover = True
        self.selection = None
        self.location.set_text("请选择保存目录")
        self.location.set_tooltip_text(None)
        self.overwrite.set_visible(False)
        self.recovery_note.set_visible(True)
        self.rescue.set_visible(False)
        self.submit.set_visible(True)
        self.error.set_text("")
        self.name.grab_focus()

    def offer_recovery(self, message):
        self.view.conflict = True
        self.overwrite.set_visible(False)
        self.submit.set_visible(False)
        self.rescue.set_visible(True)
        if message in (MESSAGES["WRITE-CHANGED"], MESSAGES["WRITE-OFFLINE"]):
            message = "原图已被替换或暂时不可用。"
        self.error.set_text(message + " 已保留草稿，请点击“另存草稿…”并重新选择目录。")
        self.host.update_status()
        self.host.notify_user("保存未完成 · 已保留草稿")
        self.rescue.grab_focus()

    def destination(self, path):
        self.selection = self.host.app.io.submit(Destination, path)
        self.folder = path
        self.location.set_text(display_name(path))
        self.location.set_tooltip_text(display_name(path))

    def changed(self, *_):
        fmt = self.formats[self.fmt.get_selected()]
        previous = self.name.get_text().rsplit(".", 1)[0]
        self.name.set_text(previous+"."+fmt)
        self.quality.get_parent().set_visible(fmt in ("jpeg", "webp"))
        notes = loss_notes(self.frame, fmt)
        issue = overwrite_issue(self.source, self.frame)
        if issue in ("WRITE-COMPOUND", "WRITE-TIFF-COMPOUND"):
            notes.insert(0, MESSAGES[issue])
        self.notes.set_text("\n".join(notes) or "保留当前画面的像素。")
        self.error.set_text("")

    def save_as(self):
        name = self.name.get_text().strip()
        fmt = self.formats[self.fmt.get_selected()]
        if (not name or name in {".", ".."} or Path(name).name != name
                or OUTPUT.get(Path(name).suffix[1:].lower()) != OUTPUT[fmt]):
            self.error.set_text("请输入文件名，后缀须与所选格式一致。")
            return
        self.write(self.folder/name, False)

    def review_overwrite(self):
        notes = loss_notes(self.frame, self.source.suffix[1:].lower())
        detail = f"将替换“{display_name(self.source.name)}”。成功后无法从应用中撤回。\n" + "\n".join(notes)
        confirm(self, "确认覆盖当前原图？", detail, "确认覆盖",
                lambda: self.write(self.source, True), destructive=True)

    def write(self, target, replace):
        if self.busy:
            return
        if (self.view not in self.host.tabs or self.view.current != self.source
                or self.view.edits and self.frame is not self.view.preview):
            self.error.set_text("当前图片或草稿已变化，请关闭此窗口并重新确认要保存的画面。")
            return
        if self.view.conflict and not self.recover:
            self.offer_recovery("原图已被替换或暂时不可用。")
            return
        if self.recover and (replace or not self.selection):
            self.error.set_text("请重新选择目录，只能将草稿另存为新文件。")
            return
        if (self.source in self.host.app.writing
                or replace and protected(self.host.app, {self.source}, except_view=self.view)):
            self.error.set_text("其他窗口正在编辑或处理原图，请先保存草稿。")
            return
        self.host.app.writing.add(self.source)
        self.busy = self.host.saving = True
        self.set_focus(None)
        self.area.set_sensitive(False)
        self.error.set_text("正在保存并重新打开校验…")
        job = self.host.app.io.submit(save_at_destination, None if replace else self.selection,
                                      self.source, target, self.frame,
                                      quality=self.quality.get_value_as_int(), replace_source=replace,
                                      recover=self.recover)

        def finish(future):
            self.host.saving = self.busy = False
            self.host.app.writing.discard(self.source)
            try:
                saved = ",".join(map(str, future.result()))
            except Exception as err:
                self.area.set_sensitive(True)
                if isinstance(err, DraftConflict) and self.view.edits:
                    self.offer_recovery(str(err))
                else:
                    self.error.set_text(str(err) if isinstance(err, SaveError) else "导出未完成，请核对目标文件。")
                return
            self.destroy()
            self.view.clear_history()
            self.host.app.cache.clear()
            if replace:
                self.view.stamps[target] = saved
                self.view.revision += 1
            if self.host.view is self.view:
                if not replace and self.view.session:
                    self.host.accept([target], exact=True, force_tab=True, stamps={target: saved})
                    self.host.notify_user("副本已在新标签中打开，原列表保留")
                    return
                if not replace:
                    self.view.revision += 1
                    self.view.stamps[target] = saved
                    self.view.files = list(self.view.files)
                    if target not in self.view.files:
                        self.view.files.insert(self.view.index+1, target)
                    self.view.index = self.view.files.index(target)
                    self.view.part = 0
                    self.view.fit()
                self.host.rebuild_tabs()
                self.host.show_current()
            else:
                self.host.rebuild_tabs()
            self.host.notify_user("已校验并保存 · " + display_name(target.name))
        job.add_done_callback(lambda f: GLib.idle_add(finish, f))


class BatchDialog(Dialog):
    def __init__(self, win):
        super().__init__(title="批量处理", transient_for=win, modal=True,
                         default_width=620, default_height=580)
        self.host = win
        self.inputs = list(win.view.files)
        self.stamps = dict(win.view.stamps)
        self.folder = win.view.current.parent
        self.selection = win.app.io.submit(Destination, self.folder)
        self.plan = []
        self.results = []
        self.token = threading.Event()
        self.busy = False
        on(self, "close-request", lambda *_: self.busy)
        root = box(True, 10, 16)
        self.set_child(root)
        self.form = box(True, 7)
        root.append(self.form)
        self.mode = field(self.form, "操作", Gtk.DropDown.new_from_strings(["批量导出", "批量重命名"]))
        self.prefix = field(self.form, "文件前缀", Gtk.Entry(text="画廊-"))
        self.start = field(self.form, "起始编号", spin(1, 0, 99999999))
        self.formats = ["png", "jpeg", "webp", "tiff"]
        self.fmt = field(self.form, "导出格式", Gtk.DropDown.new_from_strings(["PNG", "JPEG", "WebP", "TIFF"]))
        self.quality = field(self.form, "压缩质量", spin(92, 1, 100))
        row = box()
        self.location = label(display_name(self.folder), xalign=0, hexpand=True)
        row.append(self.location)
        row.append(folder_button(self, lambda: self.folder, self.destination))
        self.form.append(row)
        self.warning = note("")
        self.form.append(self.warning)
        self.report = Gtk.TextView(editable=False, cursor_visible=False,
                                   left_margin=10, top_margin=10, right_margin=10,
                                   wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.report.update_property([Gtk.AccessibleProperty.LABEL], ["逐项预览与处理结果"])
        root.append(Gtk.ScrolledWindow(child=self.report, vexpand=True, min_content_height=100))
        self.summary = note("")
        root.append(self.summary)
        tools = box()
        root.append(tools)
        self.stop = action("取消剩余操作", self.token.set)
        self.stop.set_visible(False)
        tools.append(self.stop)
        tools.append(box())
        tools.get_last_child().set_hexpand(True)
        self.dismiss = action("关闭", self.close)
        self.preview = action("预览冲突", self.review)
        self.run = action("执行", self.start_work, primary=True)
        tools.append(self.dismiss)
        tools.append(self.preview)
        tools.append(self.run)
        for widget, signal in [(self.mode, "notify::selected"), (self.fmt, "notify::selected"),
                               (self.prefix, "changed"), (self.start, "value-changed"),
                               (self.quality, "value-changed")]:
            on(widget, signal, self.reset)
        self.reset()

    def destination(self, folder):
        self.selection = self.host.app.io.submit(Destination, folder)
        self.folder = folder
        self.location.set_text(display_name(folder))
        self.reset()

    def reset(self, *_):
        self.plan = []
        rename = bool(self.mode.get_selected())
        self.run.set_sensitive(False)
        self.location.get_parent().set_visible(not rename)
        self.fmt.get_parent().set_visible(not rename)
        self.quality.get_parent().set_visible(not rename and self.fmt.get_selected() in (1, 2))
        self.summary.set_text(f"当前列表共 {len(self.inputs)} 项。执行前请预览。")
        self.report.get_buffer().set_text("")
        self.warning.set_text("在各自原目录改名。重名或不可用的项目将跳过。" if rename else
                              "只导出每个文件的首帧或第一页，每通道 8 位。不会复制元数据和 ICC 配置。"
                              "JPEG 会将透明区域填白，JPEG 和 WebP 为有损压缩。")

    def block(self, busy):
        self.host.saving = self.busy = busy
        if busy:
            self.set_focus(None)
        self.form.set_sensitive(not busy)
        self.dismiss.set_sensitive(not busy)
        self.preview.set_sensitive(not busy)
        self.run.set_sensitive(not busy and bool(self.plan))

    def review(self):
        self.plan = []
        self.block(True)
        self.summary.set_text("正在检查文件名和目录…")
        self.operation = "rename" if self.mode.get_selected() else "export"
        extension = None if self.operation == "rename" else self.formats[self.fmt.get_selected()]
        job = self.host.app.io.submit(at_destination, None if self.operation == "rename" else self.selection,
                                      batch_plan, self.inputs,
                                      None if self.operation == "rename" else self.folder,
                                      self.prefix.get_text(), self.start.get_value_as_int(), extension,
                                      stamps=dict(self.stamps))

        def reviewed(future):
            try:
                self.plan = future.result()
            except SaveError as err:
                self.summary.set_text(str(err) + " 请重新选择目标目录。")
            except Exception:
                self.summary.set_text("无法生成预览，请核对前缀、编号和目录。")
            else:
                count = sum(bool(r.conflict) for r in self.plan)
                self.summary.set_text(f"{len(self.plan)} 项，共 {count} 项将跳过。不会覆盖任何已有文件。")
                self.report.get_buffer().set_text("\n".join(
                    f"{display_name(r.source.name)}  →  {display_name(r.target.name)}    {r.conflict}"
                    for r in self.plan))
            self.block(False)
        job.add_done_callback(lambda f: GLib.idle_add(reviewed, f))

    def start_work(self):
        if self.busy or not self.plan:
            return
        if self.operation == "rename":
            confirm(self, "按预览改名？", "已完成的重命名不会因取消而撤销。", "确认重命名",
                    self.execute, destructive=True)
        else:
            self.execute()

    def execute(self):
        writing = {r.source for r in self.plan if not r.conflict}
        if protected(self.host.app, writing):
            self.summary.set_text("其他窗口正在编辑或处理列表中的文件，请先保存草稿。")
            return
        self.host.app.writing.update(writing)
        self.block(True)
        self.results = []
        self.token.clear()
        self.stop.set_visible(True)
        self.report.get_buffer().set_text("")
        quality = self.quality.get_value_as_int()
        allowed = self.host.app.registry.active_formats

        def run():
            for result in process_batch(self.plan, self.operation, quality=quality,
                                        allowed=allowed, cancel=self.token):
                GLib.idle_add(self.record, result)

        def finish(future):
            self.host.app.writing.difference_update(writing)
            self.stop.set_visible(False)
            self.plan = []
            self.block(False)
            counts = [sum(r.status == key for r in self.results) for key in ("成功", "失败", "跳过", "取消")]
            self.summary.set_text("成功 {}    失败 {}    跳过 {}    取消 {}".format(*counts) +
                                  ("    处理异常，请核对未报告项目" if future.exception() else ""))
            if self.operation == "rename":
                moved = {r.row.source: r.row.target for r in self.results if r.status == "成功"}
                stamps = {r.row.target: r.stamp for r in self.results if r.status == "成功"}
                expected = {r.row.source: ",".join(map(str, r.row.expected))
                            for r in self.results if r.status == "成功"}
                if moved:
                    self.host.paths_changed(moved, stamps=stamps, expected=expected)
                    self.stamps = {p: s for p, s in self.stamps.items() if p not in moved} | stamps
                self.inputs = [moved.get(p, p) for p in self.inputs]
        self.host.app.io.submit(run).add_done_callback(lambda f: GLib.idle_add(finish, f))

    def record(self, outcome):
        self.results.append(outcome)
        text = self.report.get_buffer()
        detail = MESSAGES.get(outcome.code) or ERRORS.get(outcome.code)
        reason = f"{detail}  ·  {outcome.code}" if detail else outcome.code
        text.insert(text.get_end_iter(), f"{outcome.status}    {display_name(outcome.row.source.name)}  →  "
                                        f"{display_name(outcome.row.target.name)}    {reason}\n")
        self.summary.set_text(f"已处理 {len(self.results)} / {len(self.plan)}")


def trash_current(win):
    if not win.editor.ready():
        return
    view = win.view
    path, expected = view.current, win.canvas.frame.identity
    if protected(win.app, {path}):
        win.notify_user("这张图片有尚未保存的编辑，请先处理草稿")
        return
    win.pause_motion()

    def proceed():
        if (win.view is not view or view.current != path or win.pending or not win.canvas.frame
                or win.canvas.frame.identity != expected or view.stamps.get(path) != ",".join(map(str, expected))):
            win.notify_user("当前图片已变化，已停止删除")
            return
        if protected(win.app, {path}):
            win.notify_user("图片仍有未完成的编辑或写入，已停止删除")
            return
        win.app.writing.add(path)
        win.saving = True
        def done(future):
            win.app.writing.discard(path)
            win.saving = False
            try:
                future.result()
            except Exception as err:
                win.notify_user(str(err) if isinstance(err, SaveError) else "无法移到回收站，已停止删除")
            else:
                win.paths_changed({path: None}, expected={path: ",".join(map(str, expected))})
                win.notify_user("已移到回收站")
        win.app.io.submit(checked_trash, path, expected).add_done_callback(lambda f: GLib.idle_add(done, f))

    confirm(win, "移到回收站？", f"将移除“{display_name(path.name)}”。回收站不可用时会停止，不会永久删除。",
            "移到回收站", proceed, destructive=True)
