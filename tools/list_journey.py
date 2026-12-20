"""Exercise file identity at the GTK boundary on private throwaway pictures."""
import argparse
from pathlib import Path

from gtk_journey import Journey, check, digest


class ListChanges(Journey):
    def exercise(self):
        from gallery.app import Window
        from gallery.edits import Edit
        from gallery.exchange import prepare, same_file

        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "main")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "initial")
        original, second = self.paths
        chosen = prepare(self.paths)
        win.accept(chosen.files, exact=True, selection=chosen)
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "selection")
        tab = win.view
        other = Window(self.app, [second])
        other.present()
        yield from self.wait(lambda: not other.pending and other.canvas.frame, "other window")
        other.editor.apply(Edit("rotate", (90,)))
        yield from self.wait(lambda: other.view.edits and not other.editor.busy, "other draft")
        before = other.canvas.frame.rgba
        win.editor.batch()
        yield from self.delay(.24)
        check(not self.top("批量处理") and "草稿" in win.toast.get_text(), "cross-window batch guard")
        check(other.view.edits and before == other.canvas.frame.rgba, "other draft changed")
        self.record("protected-other-draft", unchanged=True)
        other.editor.history(False)
        yield from self.wait(lambda: not other.editor.busy and not other.view.edits, "other undo")
        other.close()
        yield from self.wait(lambda: not other.alive and not other.get_visible(), "other window closed")
        # A bare Xvfb display has no window manager to return input focus.
        # Journey.focus leaves the dedicated Wayland compositor in control.
        self.focus("01 云海")
        yield from self.wait(win.is_active, "return")
        replacement = self.files/"替代.png"
        replacement.write_bytes(second.read_bytes())
        replacement.replace(second)
        check(not same_file(second, tab.stamps[second]), "test replacement must change inode")
        win.editor.batch()
        yield from self.wait(lambda: self.top("批量处理"), "dialog")
        dialog = self.top("批量处理")
        dialog.mode.set_selected(1)
        dialog.preview.emit("clicked")
        yield from self.wait(lambda: not dialog.busy, "batch plan")
        check(len(dialog.plan) == 2 and not dialog.plan[0].conflict
              and "已变化" in dialog.plan[1].conflict, "replacement not blocked")
        yield from self.capture("01-changed")
        dialog.run.emit("clicked")
        yield from self.wait(lambda: self.top("按预览改名？"), "explicit confirmation")
        self.top("按预览改名？").get_child().get_last_child().get_last_child().emit("clicked")
        yield from self.wait(lambda: not dialog.busy and len(dialog.results) == 2, "renaming")
        check([row.status for row in dialog.results] == ["成功", "跳过"], "rename results")
        target = dialog.results[0].row.target
        check(tab.current == target and same_file(target, tab.stamps[target]), "renamed identity")
        check(not original.exists() and not dialog.results[1].row.target.exists(), "wrong file renamed")
        check(digest(target) == self.refs[0]["sha256"] and digest(second) == self.refs[1]["sha256"],
              "changed source bytes")
        dialog.close()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "renamed image")
        self.record("renamed", intact=True, replacement_skipped=True)
        win.navigate(1)
        yield from self.wait(lambda: not win.pending, "replaced image")
        check(not win.canvas.frame and "SG-CHANGED" in win.explanation.get_text(), "stale picture appeared")
        yield from self.capture("02-refused")
        win.navigate(-1)
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "return to original")
        win.editor.apply(Edit("rotate", (90,)))
        yield from self.wait(lambda: win.view.edits and not win.editor.busy, "edit")
        win.editor.save()
        yield from self.wait(lambda: self.top("另存与压缩"), "save")
        dialog = self.top("另存与压缩")
        dialog.name.set_text("新标签.png")
        dialog.submit.emit("clicked")
        yield from self.wait(lambda: win.view is not tab and not win.saving and win.canvas.frame, "copy tab")
        check(win.view.current.name == "新标签.png" and tab.files == [target, second]
              and win.canvas.frame.width == 640 and win.canvas.frame.height == 960, "list scope escaped")
        check(not tab.edits and digest(target) == self.refs[0]["sha256"], "original or saved state")
        self.record("copy-in-new-tab", source_count=len(tab.files), preserved=True)
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    ListChanges(args.evidence, args.installed).run()
