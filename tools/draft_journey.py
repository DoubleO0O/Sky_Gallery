"""Verify a standalone draft can be rescued even without a desktop selection session."""
import argparse
from pathlib import Path
from threading import Event
from unittest.mock import patch

from gtk_journey import Journey, check, digest


class LocalDraft(Journey):
    def pending_tab(self, win, *, reload):
        """Order real worker completions, without replacing their pixel results."""
        from gallery.app import Window
        from gallery import edit_ui, loader
        from gallery.edits import Edit
        from gallery.engine import decode

        a, b = self.paths
        case = "late-read" if reload else "hidden-edit"
        win.accept([a], exact=True)
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "single image")
        owner, source = win.view, win.canvas.frame
        original = digest(a)
        change = Edit("rotate", (90,))
        apply, read = edit_ui.apply_edits, loader.decode
        editing, resume_edit, decoded, resume_read, returned = (Event() for _ in range(5))

        def edit(frame, ops):
            editing.set()
            check(resume_edit.wait(20), "render barrier")
            return apply(frame, ops)

        def late(path, **kwargs):
            image = read(path, **kwargs)
            if path == a and not kwargs.get("edge"):
                decoded.set()
                check(resume_read.wait(20), "read barrier")
                returned.set()
            return image

        if not reload:
            other = Window(self.app, [a])
            other.present()
            yield from self.wait(lambda: not other.pending and other.canvas.frame, "other window")
            edit_ui.trash_current(other)
            yield from self.wait(lambda: self.top("移到回收站？"), "review before edit")
            prompt = self.top("移到回收站？")

        with patch.object(edit_ui, "apply_edits", edit):
            try:
                win.editor.apply(change)
                yield from self.wait(editing.is_set, "first edit")
                check(win.editor.busy and not owner.edits, "expected uncommitted first edit")
                win.accept([b], exact=True)
                yield from self.wait(lambda: not win.pending and win.canvas.frame, "second image")
                check(win.view.current == b and owner in win.tabs and edit_ui.protected(self.app, {a})
                      and not edit_ui.protected(self.app, {b}), "wrong protected tab")
                win.close()
                check(win.alive and not win.closing_dialog, "closed during render")
                if not reload:
                    prompt.get_child().get_last_child().get_last_child().emit("clicked")
                    check(not other.saving and "已停止删除" in other.toast.get_text(), "stale consent")
                    edit_ui.trash_current(other)
                    check(not self.top("移到回收站？") and "草稿" in other.toast.get_text(), "unguarded trash")
                    other.editor.batch()
                    check(not self.top("批量处理") and "草稿" in other.toast.get_text(), "unguarded batch")
                    other.editor.save()
                    yield from self.wait(lambda: self.top("另存与压缩"), "other export")
                    dialog = self.top("另存与压缩")
                    dialog.overwrite.emit("clicked")
                    yield from self.wait(lambda: self.top("确认覆盖当前原图？"), "review overwrite")
                    self.top("确认覆盖当前原图？").get_child().get_last_child().get_last_child().emit("clicked")
                    check(not other.saving and "其他窗口" in dialog.error.get_text(), "unguarded overwrite")
                    dialog.close()
                    other.close()
                    yield from self.wait(lambda: not other.alive, "other window closed")
                    resume_edit.set()
                    yield from self.wait(lambda: not win.editor.busy, "hidden edit")
                    tab = win.tabbar.get_first_child()
                    for _ in range(win.tabs.index(owner)):
                        tab = tab.get_next_sibling()
                    check(tab.get_child().get_text().startswith("●") and win.view.current == b
                          and win.canvas.frame.pixel(480, 320) == tuple(self.refs[1]["rgba"]),
                          "background draft marker or foreground image")
                    win.activate_tab(owner)
                else:
                    win.app.cache.clear()
                    with patch.object(loader, "decode", late):
                        win.activate_tab(owner)
                        yield from self.wait(decoded.is_set, "original read in progress")
                        check(win.pending, "uncontrolled read")
                        resume_edit.set()
                        yield from self.wait(lambda: not win.editor.busy, "render before read")
                        check(not win.pending and "visible" not in win.loader.requests
                              and "detail" not in win.loader.requests, "unretired read")
                        resume_read.set()
                        yield from self.wait(returned.is_set, "old read returned")
                        yield from self.delay(.3)
            finally:
                resume_edit.set()
                resume_read.set()
        expected = apply(source, [change])
        check(win.view is owner and owner.edits == [change] and win.canvas.frame is owner.preview
              and win.canvas.frame.rgba == expected.rgba, "edited frame displaced")
        yield from self.capture(case+"-preview")
        target = self.files/(case+"-saved.png")
        win.editor.save()
        yield from self.wait(lambda: self.top("另存与压缩"), "export pending edit")
        dialog = self.top("另存与压缩")
        dialog.name.set_text(target.name)
        dialog.submit.emit("clicked")
        yield from self.wait(lambda: not win.saving and not win.pending and win.canvas.frame
                             and win.view.current == target, "reopen after switching")
        check(not owner.edits and not self.app.writing and digest(a) == original == self.refs[0]["sha256"]
              and digest(b) == self.refs[1]["sha256"] and win.canvas.frame.rgba == expected.rgba == decode(target).rgba,
              "wrong export or original changed")
        self.record(case, original=original, other=digest(b), recovered=digest(target), size=[640, 960],
                    controls=(["close", "late-read"] if reload else
                              ["close", "earlier-consent", "trash", "batch", "overwrite", "tab-marker"]))

    def exercise(self):
        from gallery.app import Window
        from gallery.edits import Edit
        from gallery.engine import decode

        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "main window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "initial image")
        clean, other = self.paths
        for case in ("replacement", "removed"):
            current = self.files/(case+".png")
            current.write_bytes(clean.read_bytes())
            win.accept([current], exact=True)
            yield from self.wait(lambda: not win.pending and win.canvas.frame and win.view.current == current,
                                 "standalone image")
            check(not win.view.session, "fixture is being watched by a selection session")
            win.editor.apply(Edit("rotate", (90,)))
            yield from self.wait(lambda: win.view.edits and not win.editor.busy, "draft")
            draft = win.canvas.frame
            win.editor.save()
            yield from self.wait(lambda: self.top("另存与压缩"), "save dialog")
            dialog = self.top("另存与压缩")
            check(dialog.overwrite.get_visible() and not dialog.recover, "ordinary save")
            if case == "replacement":
                dialog.overwrite.emit("clicked")
                title = "确认覆盖当前原图？"
                yield from self.wait(lambda: self.top(title), "overwrite review")
                foreign = self.files/"other.png"
                foreign.write_bytes(other.read_bytes())
                foreign.replace(current)
                self.top(title).get_child().get_last_child().get_last_child().emit("clicked")
            else:
                current.unlink()
                dialog.submit.emit("clicked")
            yield from self.wait(lambda: not dialog.busy and not win.saving, "rejected")
            check(dialog.get_visible() and win.view.edits and win.canvas.frame is draft,
                  "draft discarded on failed write")
            check(win.view.conflict and "草稿仅可另存" in win.details.get_text(), "missing draft recovery mode")
            check("保存未完成" in win.toast.get_text() and "已校验并保存" not in win.toast.get_text(),
                  "stale success message")
            check(not dialog.overwrite.get_visible() and dialog.rescue.get_visible(), "unsafe overwrite action")
            yield from self.capture(case+"-notice")
            if case == "removed":
                dialog.close()
                yield from self.wait(lambda: not self.top("另存与压缩"), "close")
                win.editor.save()
                yield from self.wait(lambda: self.top("另存与压缩"), "reopen")
                dialog = self.top("另存与压缩")
            else:
                dialog.rescue.emit("clicked")
            check(dialog.recover and dialog.selection is None and not dialog.overwrite.get_visible(),
                  "implicit rescue target")
            dialog.submit.emit("clicked")
            check(not win.saving and "重新选择" in dialog.error.get_text(), "missing destination confirmation")
            dialog.destination(self.files)
            dialog.name.set_text(other.name)
            dialog.submit.emit("clicked")
            yield from self.wait(lambda: not win.saving, "occupied name")
            check("目标已存在" in dialog.error.get_text() and digest(other) == self.refs[1]["sha256"]
                  and win.view.edits and win.canvas.frame is draft, "occupied file changed")
            target = self.files/(case+"-saved.png")
            dialog.name.set_text(target.name)
            dialog.submit.emit("clicked")
            yield from self.wait(lambda: not win.saving and not win.pending and win.canvas.frame
                                 and win.view.current == target, "reopened copy")
            check(win.canvas.frame.rgba == draft.rgba == decode(target).rgba and not win.view.edits,
                  "recovered pixels")
            check(digest(clean) == self.refs[0]["sha256"] and digest(other) == self.refs[1]["sha256"],
                  "reference file changed")
            check(digest(current) == digest(other) if case == "replacement" else not current.exists(),
                  "replacement or missing source changed")
            self.record(case, original=digest(clean), other=digest(other), recovered=digest(target),
                        size=[draft.width, draft.height], protected=True, explicit=True)
            yield from self.capture(case+"-recovered")
        for reload in (False, True):
            yield from self.pending_tab(win, reload=reload)
        win.close()
        self.finished = True


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--installed", action="store_true")
    args = p.parse_args()
    LocalDraft(args.folder, args.installed).run()
