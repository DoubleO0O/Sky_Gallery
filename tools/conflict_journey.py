"""Exercise external source replacement with live, unsaved GTK edits."""
import argparse
import hashlib
from pathlib import Path

from gtk_journey import Journey, check, digest


class Conflict(Journey):
    def exercise(self):
        from gallery.app import Window
        from gallery.edits import Edit
        from gallery.engine import decode
        from gallery.exchange import prepare

        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "initial image")
        source, second = self.paths
        selection = prepare(self.paths)
        win.accept(selection.files, exact=True, selection=selection)
        yield from self.wait(lambda: win.canvas.frame and not win.pending and win.desktop.watch.bound, "watch")
        tab, stamp = win.view, selection.stamps[source]
        win.editor.apply(Edit("rotate", (90,)))
        yield from self.wait(lambda: tab.edits and not win.editor.busy, "draft")
        draft = win.canvas.frame
        expected = hashlib.sha256(draft.rgba).hexdigest()
        saved = self.folder/"留存原件.png"
        source.rename(saved)
        source.write_bytes(second.read_bytes())
        yield from self.wait(lambda: tab.conflict, "external change", 6)
        check(win.canvas.frame is draft and tab.edits and tab.stamps[source] == stamp and win.view is tab
              and "已保留草稿" in win.toast.get_text() and "草稿仅可另存" in win.details.get_text(), "draft notice")
        self.record("conflict", original=digest(saved), replacement=digest(source), frame=expected, protected=True)
        yield from self.capture("01-conflict")
        win.close_tab()
        yield from self.wait(lambda: self.top("仍有未保存的编辑"), "confirmation")
        self.top("仍有未保存的编辑").close()
        yield from self.wait(win.is_active, "close declined")
        check(tab.edits and win.canvas.frame is draft and not win.closing_dialog, "close protection")
        win.editor.save()
        yield from self.wait(lambda: self.top("另存与压缩"), "save dialog")
        dialog = self.top("另存与压缩")
        check(not dialog.overwrite.get_visible() and dialog.selection is None, "no implicit destination")
        dialog.submit.emit("clicked")
        check("重新选择" in dialog.error.get_text() and not win.saving, "explicit destination")
        yield from self.capture("02-explicit")
        dialog.destination(self.files)
        for index, path in enumerate((source, second)):
            dialog.name.set_text(path.name)
            dialog.submit.emit("clicked")
            yield from self.wait(lambda: not win.saving, "existing name rejection")
            check("目标已存在" in dialog.error.get_text() and tab.edits and win.canvas.frame is draft,
                  "no clobber")
            self.record(f"blocked-{index}", protected=True, sha256=digest(path))
        target = self.files/"草稿恢复.png"
        dialog.name.set_text(target.name)
        dialog.submit.emit("clicked")
        yield from self.wait(lambda: not win.saving and win.view is not tab and not win.pending
                             and win.canvas.frame, "new tab")
        check(win.view.current == target and win.canvas.frame.rgba == draft.rgba
              and decode(target).rgba == draft.rgba and not tab.edits, "reopened draft")
        check(digest(saved) == self.refs[0]["sha256"] and digest(source) == digest(second)
              == self.refs[1]["sha256"], "original or replacement changed")
        self.record("exported", sha256=digest(target), pixels=expected, size=[draft.width, draft.height])
        yield from self.capture("03-recovered")
        win.activate_tab(tab)
        yield from self.wait(lambda: not win.pending and not win.canvas.frame, "source remains detached")
        check("SG-CHANGED" in win.explanation.get_text(), "replacement leaked")
        win.navigate(1)
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "resume")
        check(win.view.current == second and not tab.conflict and digest(second) == self.refs[1]["sha256"],
              "recovery")
        self.record("preserved", first=digest(saved), second=digest(second), replacement=digest(source))
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    Conflict(args.folder, args.installed).run()
