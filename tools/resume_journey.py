"""Exercise explicit opt-in, refusal, offline entries and forgetting on an isolated GTK seat."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from gtk_journey import Journey, check, digest


MODULES = ("atomic", "resume", "resume_ui", "user_files")


class Resume(Journey):
    actions = (("save", "保存本次浏览会话？"), ("forget", "清除已保存的浏览记录？"), ("resume", "继续上次浏览？"))

    def replace_during_consent(self, win, snapshot):
        script = """
import json, os, pathlib, sys
record = pathlib.Path(sys.argv[1])
data = json.loads(record.read_text())
data['windows'][0]['tabs'][1]['zoom'] = float(sys.argv[2])
item = record.with_name('new-record')
with item.open('x') as stream:
    os.fchmod(stream.fileno(), 0o600)
    json.dump(data, stream, ensure_ascii=False)
os.replace(item, record)
print(os.getpid())
"""
        start = snapshot.read_bytes()
        for step, (command, title) in enumerate(self.actions):
            win.commands.run(command+"_session")
            yield from self.wait(lambda: self.top(title), "pending confirmation")
            zoom = 2.25+step*.25
            writer = int(subprocess.check_output([sys.executable, "-IB", "-c", script, snapshot, str(zoom)],
                                                 text=True, timeout=8))
            check(writer != os.getpid(), "expected independent writer")
            before = snapshot.stat()
            expected = digest(snapshot)
            yield from self.decide(title, True)
            kept = snapshot.is_file() and os.path.samestat(before, snapshot.stat()) and digest(snapshot) == expected
            unchanged = (self.app.get_active_window() is win and len(win.tabs) == 2 and win.view.zoom == 1.5
                         and len([w for w in self.app.get_windows() if getattr(w, "alive", False)]) == 1)
            self.record("competing-"+command, writer=writer, kept=kept, unchanged=unchanged,
                        message=win.toast.get_text(), zoom=zoom, before=expected, inode=before.st_ino,
                        after=digest(snapshot) if kept else None, current=snapshot.stat().st_ino if kept else None)
            check(kept and unchanged and "重新确认" in win.toast.get_text(), "lost confirmation "+command)
            check(json.loads(snapshot.read_text())["windows"][0]["tabs"][1]["zoom"] == zoom, "wrong record")
            (self.folder/("kept-"+command+".json")).write_bytes(snapshot.read_bytes())
        # Return this isolated profile to the original positions for the offline checks.
        snapshot.write_bytes(start)

    def decide(self, title, approve):
        yield from self.wait(lambda: self.top(title), title, 5)
        dialog = self.top(title)
        row = dialog.get_child().get_last_child()
        control = row.get_last_child() if approve else row.get_first_child()
        control.emit("clicked")
        yield from self.wait(lambda: not self.top(title) and not self.app.session_busy, "decision", 9)
        yield from self.delay(.18)

    def exercise(self):
        from gallery.app import Window
        from gallery import resume
        from gallery.edits import Edit

        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "image")
        snapshot = resume.path()
        check(not snapshot.exists(), "automatic session write")
        code = Path(resume.__file__).resolve().parent
        self.record("setup", pid=os.getpid(), uid=os.getuid(),
                    modules={name: digest(code/(name+".py")) for name in MODULES})
        a, b = self.paths
        win.canvas.set_zoom(2)
        win.accept([b, a], force_tab=True, exact=True)
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "other tab")
        win.canvas.set_zoom(1.5)
        win.commands.run("save_session")
        yield from self.decide("保存本次浏览会话？", False)
        check(not snapshot.parent.exists(), "saved without consent")
        self.record("declined", existed=False)
        win.editor.apply(Edit("rotate", (90,)))
        yield from self.wait(lambda: win.view.edits and not win.editor.busy, "draft")
        win.commands.run("save_session")
        check(not self.top("保存本次浏览会话？") and not snapshot.exists() and "另存" in win.toast.get_text(),
              "draft accepted")
        win.editor.history(False)
        yield from self.wait(lambda: not win.editor.busy and not win.view.edits, "undo")
        win.canvas.set_zoom(1.5)
        win.commands.run("save_session")
        yield from self.wait(lambda: self.top("保存本次浏览会话？"), "capture confirmation")
        yield from self.capture("01-consent")
        yield from self.decide("保存本次浏览会话？", True)
        check(snapshot.exists(), "save failed")
        data = json.loads(snapshot.read_text())
        check(data["windows"][0]["active"] == 1 and snapshot.stat().st_mode & 0o777 == 0o600,
              "record permissions or active tab")
        saved_digest = digest(snapshot)
        self.record("saved", tabs=2, saved=saved_digest, mode=0o600)
        win.commands.run("save_session")
        yield from self.wait(lambda: self.top("保存本次浏览会话？"), "save confirmation")
        win.view.zoom = 1.75
        yield from self.decide("保存本次浏览会话？", True)
        check(digest(snapshot) == saved_digest and "重新确认" in win.toast.get_text(),
              "changed snapshot after confirmation")
        win.view.zoom = 1.5
        self.record("changed-during-confirmation", retained=saved_digest)
        yield from self.replace_during_consent(win, snapshot)
        blank = win.new_window()
        yield from self.wait(blank.is_active, "empty non-restoring window")
        check(not blank.tabs and not blank.view, "automatic restore")
        saved = self.folder/"离线"
        self.files.rename(saved)
        self.files.mkdir()
        (self.files/a.name).write_bytes((saved/b.name).read_bytes())
        blank.commands.run("resume_session")
        yield from self.decide("继续上次浏览？", False)
        check(not blank.tabs and not blank.canvas.frame, "declined restore")
        blank.commands.run("resume_session")
        yield from self.decide("继续上次浏览？", True)
        yield from self.wait(lambda: len(blank.tabs) == 2 and not blank.pending, "blocked tab")
        check(blank.view is blank.tabs[1] and not blank.canvas.frame
              and "SG-OFFLINE" in blank.explanation.get_text() and "离线" in blank.explanation.get_text(),
              "offline device")
        yield from self.capture("02-offline")
        blank.activate_tab(blank.tabs[0])
        yield from self.wait(lambda: not blank.pending, "changed input")
        check("SG-CHANGED" in blank.explanation.get_text() and not blank.canvas.frame, "same-name alias")
        yield from self.capture("03-changed")
        blank.desktop.order()
        check("离线" in blank.toast.get_text(), "sort on offline list")
        self.record("blocked", offline=True, replaced=True, auto=False, displayed=False)
        blank.close()
        self.files.rename(self.folder/"同名替换")
        saved.rename(self.files)
        win.commands.run("resume_session")
        yield from self.decide("继续上次浏览？", True)
        yield from self.wait(lambda: self.app.get_active_window() is not win and
                             isinstance(self.app.get_active_window(), Window), "new window")
        fresh = self.app.get_active_window()
        yield from self.wait(lambda: fresh.canvas.frame and not fresh.pending, "restored image")
        check(len(win.tabs) == len(fresh.tabs) == 2 and fresh.view is fresh.tabs[1] and fresh.view.current == b
              and fresh.view.zoom == 1.5 and fresh.canvas.frame.pixel(480, 320) == tuple(self.refs[1]["rgba"]),
              "active tab and position")
        fresh.activate_tab(fresh.tabs[0])
        yield from self.wait(lambda: fresh.canvas.frame and not fresh.pending, "other tab restored")
        check(fresh.view.current == a and fresh.view.zoom == 2 and fresh.view.files == [a, b]
              and fresh.canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "other tab")
        self.record("restored", current=1, positions=[2, 1.5], tabs=2, preserved=2)
        yield from self.capture("04-restored")
        fresh.commands.run("forget_session")
        yield from self.decide("清除已保存的浏览记录？", False)
        check(snapshot.is_file() and digest(snapshot) == saved_digest, "record changed without consent")
        fresh.commands.run("forget_session")
        yield from self.decide("清除已保存的浏览记录？", True)
        check(not snapshot.exists() and len(fresh.tabs) == 2 and fresh.canvas.frame, "forget")
        for path, reference in zip(self.paths, self.refs):
            check(digest(path) == reference["sha256"], "changed input")
        self.record("forgotten", record=False, originals=[digest(a), digest(b)])
        fresh.close()
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    Resume(args.folder, args.installed).run()
