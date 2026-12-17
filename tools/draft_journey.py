"""Verify a standalone draft can be rescued even without a desktop selection session."""
import argparse
from pathlib import Path

from gtk_journey import Journey, check, digest


class LocalDraft(Journey):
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
        win.close()
        self.finished = True


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--installed", action="store_true")
    args = p.parse_args()
    LocalDraft(args.folder, args.installed).run()
