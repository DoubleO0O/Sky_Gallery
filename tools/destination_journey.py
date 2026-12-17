"""Exercise real save dialogs with private files and changing destination identities."""
import argparse
import fcntl
from pathlib import Path

from gtk_journey import Journey, check, digest


class DestinationJourney(Journey):
    def ready(self):
        win = self.win
        yield from self.wait(lambda: win.is_active() and win.canvas.frame and not (
            win.pending or win.editor.busy or win.saving), "ready for edit")

    def batch(self, output, prefix, *, rename=False):
        self.win.editor.batch()
        yield from self.wait(lambda: self.top("批量处理"), "batch")
        dialog = self.top("批量处理")
        if rename:
            dialog.mode.set_selected(1)
        else:
            dialog.destination(output)
        dialog.prefix.set_text(prefix)
        dialog.preview.emit("clicked")
        yield from self.wait(lambda: not dialog.busy, "batch preview")
        check(dialog.plan and dialog.run.get_sensitive(), dialog.summary.get_text())
        return dialog

    def save(self):
        self.win.editor.save()
        yield from self.wait(lambda: self.top("另存与压缩"), "save as")
        dialog = self.top("另存与压缩")
        check(dialog.submit.get_label() == "另存副本" and dialog.overwrite.get_visible(), "save action")
        return dialog

    def rejected(self, dialog, message):
        yield from self.wait(lambda: not self.win.saving and not dialog.busy, "refuse save")
        check(dialog.get_visible() and message in dialog.error.get_text() and self.win.view.edits
              and self.win.canvas.frame.rgba == self.draft, "draft or warning lost "+dialog.error.get_text())

    def confirm(self, title):
        yield from self.wait(lambda: self.top(title), "confirmation")
        dialog = self.top(title)
        confirm = dialog.get_child().get_last_child().get_last_child()
        check(confirm.has_css_class("destructive-action"), "missing warning")
        confirm.emit("clicked")

    def exercise(self):
        from gallery.app import Window
        from gallery.edits import Edit
        from gallery.engine import decode

        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "main window")
        self.win = win = self.app.get_active_window()
        yield from self.ready()
        paths = self.paths
        before = [ref["sha256"] for ref in self.refs]
        check([digest(p) for p in paths] == before, "unexpected sources")
        output, removed = self.folder/"外接设备", self.folder/"脱机"
        output.mkdir()
        win.editor.apply(Edit("rotate", (90,)))
        yield from self.ready()
        self.draft = win.canvas.frame.rgba
        dialog = yield from self.save()
        dialog.destination(output)
        dialog.name.set_text("单张.png")
        yield from self.wait(dialog.selection.done, "selected folder")
        dialog.selection.result()
        output.rename(removed)
        output.mkdir()
        dialog.submit.emit("clicked")
        yield from self.rejected(dialog, "替换")
        check(not list(output.iterdir()) and not list(removed.iterdir()), "wrong directory received a photo")
        yield from self.capture("rejected-single")
        dialog.destination(output)
        output.chmod(0o500)
        try:
            dialog.submit.emit("clicked")
            yield from self.rejected(dialog, "只读")
            yield from self.capture("read-only")
            check(not list(output.iterdir()), "write in read-only target")
        finally:
            output.chmod(0o700)
        dialog.submit.emit("clicked")
        target = output/"单张.png"
        yield from self.ready()
        check(win.view.current == target and decode(target).rgba == self.draft, "approved save not recovered")
        self.record("single", target_changed=True, wrong_writes=0, read_only=True, draft=True,
                    recovered=digest(target))
        win.accept(paths, exact=True)
        yield from self.ready()
        batch = yield from self.batch(output, "换盘-")
        check(not any(r.conflict for r in batch.plan), "unexpected preview conflict")
        output.rename(self.folder/"脱机二")
        output.mkdir()
        batch.run.emit("clicked")
        yield from self.wait(lambda: not batch.busy, "reject redirected batch")
        check([(r.status, r.code) for r in batch.results] == [("失败", "WRITE-CHANGED")]*2
              and not list(output.iterdir()) and len(list((self.folder/"脱机二").iterdir())) == 1,
              "silent destination change")
        report = batch.report.get_buffer()
        check(report.get_text(*report.get_bounds(), False).count("选择目标目录") == 2, "missing repair advice")
        yield from self.capture("rejected-batch")
        batch.close()
        yield from self.ready()
        self.record("batch-replaced", outcomes=[r.code for r in batch.results], wrong_writes=0)

        # Two independent collisions. The first is visible at preview, the
        # second is created by another writer after the user saw the preview.
        (output/"冲突-001.png").write_bytes(b"existing")
        more = self.files/"副本.png"
        more.write_bytes(paths[0].read_bytes())
        win.accept([*paths, more], exact=True)
        yield from self.ready()
        batch = yield from self.batch(output, "冲突-")
        check([bool(r.conflict) for r in batch.plan] == [True, False, False], "conflict preview")
        yield from self.capture("batch-preview")
        (output/"冲突-002.png").write_bytes(b"winner")
        batch.run.emit("clicked")
        yield from self.wait(lambda: not batch.busy, "batch results")
        statuses = [r.status for r in batch.results]
        check(statuses == ["跳过", "失败", "成功"] and batch.results[1].code == "WRITE-EXISTS"
              and (output/"冲突-001.png").read_bytes() == b"existing"
              and (output/"冲突-002.png").read_bytes() == b"winner"
              and decode(output/"冲突-003.png").rgba == decode(more).rgba, "conflict or output")
        yield from self.capture("batch-result")
        self.record("collisions", statuses=statuses, existing=True, competing=True, reopened=True)
        batch.close()
        yield from self.ready()
        group = []
        for i in range(10):
            path = self.files/f"照片-{i}.png"
            path.write_bytes(paths[i % 2].read_bytes())
            group.append(path)
        win.accept(group, exact=True)
        yield from self.ready()
        batch = yield from self.batch(output, "取消-")
        batch.run.emit("clicked")
        yield from self.wait(lambda: batch.results or not batch.busy, "first row")
        check(batch.busy and batch.stop.get_visible(), "late cancel")
        batch.stop.emit("clicked")
        yield from self.wait(lambda: not batch.busy, "finish cancellation")
        states = [r.status for r in batch.results]
        count = states.count("成功")
        check(0 < count < len(group) and states == ["成功"]*count+["取消"]*(len(group)-count), "cancel orders")
        for i, outcome in enumerate(batch.results):
            check(digest(group[i]) == before[i % 2] and outcome.row.target.exists() == (i < count),
                  "changed source or wrong publication")
        yield from self.capture("cancelled")
        self.record("cancel", statuses=states, intact=len(group))
        batch.close()
        yield from self.ready()
        batch = yield from self.batch(None, "改名-", rename=True)
        batch.run.emit("clicked")
        yield from self.confirm("按预览改名？")
        yield from self.wait(lambda: not batch.busy, "rename completion")
        hashes = []
        for i, outcome in enumerate(batch.results):
            check(outcome.status == "成功" and not group[i].exists(), "rename result")
            new = outcome.row.target
            hashes.append(digest(new))
            check(hashes[-1] == before[i % 2] and decode(new).pixel(480, 320) == tuple(self.refs[i % 2]["rgba"]),
                  "renamed image mismatch")
        check(len(hashes) == len(group), "missing results")
        yield from self.capture("renamed")
        self.record("rename", hashes=hashes)
        batch.close()
        yield from self.ready()

        # Cover the overwrite confirmation with independent locks and a
        # replacement by an external editor. Never modify either reference.
        copy = self.files/"覆盖副本.png"
        copy.write_bytes(paths[0].read_bytes())
        win.accept([copy], exact=True)
        yield from self.ready()
        win.editor.apply(Edit("rotate", (90,)))
        yield from self.ready()
        check(win.canvas.frame.rgba == self.draft, "draft mismatch")
        dialog = yield from self.save()
        dialog.overwrite.emit("clicked")
        yield from self.wait(lambda: self.top("确认覆盖当前原图？"), "explicit overwrite")
        yield from self.capture("overwrite-review")
        self.top("确认覆盖当前原图？").close()
        yield from self.wait(dialog.is_active, "cancel overwrite")
        check(digest(copy) == before[0] and win.view.edits, "cancel overwrite modified data")
        with copy.open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            dialog.overwrite.emit("clicked")
            yield from self.confirm("确认覆盖当前原图？")
            yield from self.rejected(dialog, "占用")
            check(digest(copy) == before[0], "locked file changed")
            yield from self.capture("locked")
        dialog.overwrite.emit("clicked")
        yield from self.wait(lambda: self.top("确认覆盖当前原图？"), "review again")
        other = self.files/"外部写入.png"
        other.write_bytes(paths[1].read_bytes())
        other.replace(copy)
        yield from self.confirm("确认覆盖当前原图？")
        yield from self.rejected(dialog, "替换")
        check(digest(copy) == before[1] and [digest(p) for p in paths] == before, "lost external edit")
        yield from self.capture("external-change")
        dialog.destination(output)
        dialog.name.set_text("不应写出.png")
        dialog.submit.emit("clicked")
        yield from self.rejected(dialog, "替换")
        check(not (output/"不应写出.png").exists() and not list(self.folder.rglob(".sky-gallery-*.part")),
              "leftovers or changed-source export")
        self.record("overwrite", confirmation=True, cancelled=True, locked=True, draft=True,
                    external=digest(copy), originals=before, leftovers=0)
        dialog.close()
        yield from self.ready()
        win.editor.history(False)
        yield from self.wait(lambda: not win.editor.busy and not win.view.edits, "undo")
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    DestinationJourney(args.folder, args.installed).run()
