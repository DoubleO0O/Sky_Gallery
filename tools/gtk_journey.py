"""Drive real GTK widgets on a dedicated X11 or headless Wayland seat."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.samples import generate


def check(condition, label):
    if not condition:
        raise AssertionError(label)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Journey:
    def __init__(self, folder, installed=False, *, profile=None, initialize=True):
        self.folder = folder.resolve()
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.files = self.folder/"桌面试图"
        self.refs = generate(self.files)
        self.paths = [self.files/entry["name"] for entry in self.refs]
        self.wayland = os.environ.get("GDK_BACKEND") == "wayland"
        if self.wayland:
            check(os.getenv("GALLERY_TEST_GUEST") == "dedicated" and os.uname().nodename == "gallery-lab"
                  and os.environ.get("WLR_BACKENDS") == "headless", "private Wayland seat required")
        else:
            check(os.getenv("DISPLAY") and os.getenv("DISPLAY") == os.getenv("GALLERY_ISOLATED_DISPLAY"),
                  "private X11 seat required")
        for var in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
            os.environ[var] = str((profile or self.folder)/var)
        if installed:
            sys.path.insert(0, "/usr/lib/sky-gallery")
        from gallery.app import Gallery
        from gallery.gtk import GLib, Gtk
        from gallery.formats import choices
        from gallery import settings
        from gallery.engine import binary
        self.GLib, self.Gtk = GLib, Gtk
        check((binary() == "/usr/bin/sky-gallery") == installed, "wrong worker")
        if installed and self.wayland:
            stamp = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip()
            version = subprocess.check_output(["pacman", "-Q", "sky-gallery"], text=True, timeout=12).split()
            check(len(version) == 2 and version[0] == "sky-gallery" and len(stamp) == 40, "package identity")
            (self.folder/"installed.json").write_text(json.dumps(dict(source=stamp, version=version[1])))
        if initialize:
            settings.write({"features": ["editor", "metadata", "library"], "formats": sorted(choices(5))})
        self.app = Gallery()
        self.failed = False
        self.finished = False
        self.events = []

    def top(self, title):
        return next((w for w in self.Gtk.Window.list_toplevels()
                     if w.get_visible() and w.get_title() == title), None)

    def key(self, key, ctrl=False):
        if self.wayland:
            args = ["wtype", "-s", "200"]
            if ctrl:
                args += ["-M", "ctrl"]
            args += ["-P", key, "-s", "55", "-p", key]
            if ctrl:
                args += ["-m", "ctrl"]
            # Sway adds a virtual keyboard for each wtype invocation. Keep
            # processing Wayland events while the device announces itself.
            with subprocess.Popen([*args, "-s", "160"]) as child:
                try:
                    yield from self.wait(lambda: child.poll() is not None, "input device", 6)
                    check(child.returncode == 0, "keyboard event")
                finally:
                    if child.poll() is None:
                        child.terminate()
        else:
            subprocess.run(["xdotool", "key", ("ctrl+" if ctrl else "")+key], check=True, timeout=5)

    def focus(self, title):
        if not self.wayland:
            ids = subprocess.check_output(["xdotool", "search", "--onlyvisible", "--name", title],
                                          text=True).splitlines()
            check(len(ids) == 1, "unexpected app windows")
            subprocess.run(["xdotool", "windowfocus", ids[0]], check=True)

    def capture(self, name):
        yield from self.delay(.24)
        target = self.folder/(name + ".png")
        if self.wayland:
            subprocess.run(["grim", "-l", "1", target], check=True, timeout=8)
        else:
            from PIL import ImageGrab
            ImageGrab.grab(xdisplay=os.environ["DISPLAY"]).save(target)
        self.record(name, screenshot=digest(target))

    def record(self, event, **details):
        self.events.append(dict(event=event, **details))
        print(json.dumps(self.events[-1], ensure_ascii=False), flush=True)
        (self.folder/"events.json").write_text(json.dumps(self.events, ensure_ascii=False, indent=2))

    def wait(self, fn, step, seconds=30):
        end = time.monotonic()+seconds
        while not fn():
            if time.monotonic() > end:
                raise TimeoutError(step)
            yield

    def delay(self, seconds):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            yield

    def exercise(self):
        from gallery.engine import decode
        from gallery.app import Window
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        self.win = win
        yield from self.wait(lambda: bool(win.canvas.frame), "first frame")
        self.focus("Sky Gallery")
        yield from self.wait(win.is_active, "window focus")
        yield from self.delay(.28)
        original = win.canvas.frame
        check(original.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "wrong source")
        yield from self.key("e", ctrl=True)
        yield from self.wait(lambda: win.editor.widget.get_visible(), "editor")
        yield from self.capture("01-edit")
        check(win.zoom_text.get_text() == f"{win.canvas.scale():.0%}", "fit scale after opening panel")
        yield from self.key("r")
        yield from self.wait(lambda: bool(win.view.edits) and not win.editor.busy, "rotate")
        check((win.canvas.frame.width, win.canvas.frame.height) == (640, 960), "rotation")
        rotated = win.canvas.frame.rgba
        yield from self.key("z", ctrl=True)
        yield from self.wait(lambda: bool(win.view.redo) and not win.editor.busy, "undo")
        check(win.canvas.frame.rgba == original.rgba, "undo content")
        yield from self.key("y", ctrl=True)
        yield from self.wait(lambda: bool(win.view.edits) and not win.editor.busy, "redo")
        check(win.canvas.frame.rgba == rotated, "redo content")
        dirty = win.view
        self.app.open_paths([self.paths[1]])
        yield from self.wait(lambda: win.view is not dirty and not win.pending, "safe new tab")
        check(len(win.tabs) == 2 and dirty.edits, "lost draft")
        win.activate_tab(dirty)
        check(win.canvas.frame.rgba == rotated, "draft pixels after switching")
        win.close_tab()
        yield from self.wait(lambda: self.top("关闭未保存的标签？"), "confirm close")
        self.top("关闭未保存的标签？").close()
        yield from self.delay(.2)
        check(win.view is dirty and len(win.tabs) == 2 and dirty.edits, "cancel close")
        self.focus("Sky Gallery")
        yield from self.wait(win.is_active, "return to draft")
        yield from self.key("s", ctrl=True)
        yield from self.wait(lambda: self.top("另存与压缩"), "save dialog")
        dialog = self.top("另存与压缩")
        dialog.name.set_text("另存结果.png")
        yield from self.capture("02-export")
        dialog.submit.grab_focus()
        yield from self.delay(.1)
        dialog.submit.emit("clicked")
        target = self.files/"另存结果.png"
        yield from self.wait(lambda: not win.saving, "save worker")
        check(not self.top("另存与压缩"), "save error " + dialog.error.get_text())
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "saved frame")
        check(win.view.current == target and decode(target).rgba == rotated and not win.view.edits,
              "saved image")
        check(digest(self.paths[0]) == self.refs[0]["sha256"], "original changed")
        self.record("draft-undo-redo-export", original=self.refs[0]["sha256"], exported=digest(target))
        win.editor.show("crop")
        for widget, value in zip(win.editor.dimensions["crop"], (12, 8, 220, 160)):
            widget.set_value(value)
        win.editor.numeric("crop")
        yield from self.wait(lambda: not win.editor.busy, "precise crop")
        check(win.canvas.frame.width == 220 and win.canvas.frame.height == 160, "crop geometry")
        win.editor.history(False)
        yield from self.wait(lambda: not win.editor.busy, "crop restore")
        win.editor.hide()
        win.view.clear_history()
        win.accept(self.paths, exact=True)
        yield from self.wait(lambda: bool(win.canvas.frame) and not win.pending, "batch sample")
        win.editor.batch()
        yield from self.wait(lambda: self.top("批量处理"), "batch dialog")
        batch = self.top("批量处理")
        batch.preview.emit("clicked")
        yield from self.wait(lambda: not batch.busy, "batch preview")
        check(len(batch.plan) == 2 and not any(r.conflict for r in batch.plan), "batch plan")
        yield from self.capture("03-batch")
        batch.run.emit("clicked")
        yield from self.wait(lambda: not batch.busy, "batch export")
        check([r.status for r in batch.results] == ["成功", "成功"], "batch results")
        for r, ref in zip(batch.results, self.refs):
            check(decode(r.row.target).pixel(480, 320) == tuple(ref["rgba"]), "wrong batch output")
            check(digest(r.row.source) == ref["sha256"], "batch source changed")
        batch.close()
        self.record("batch-export", count=2)
        yield from self.additional()
        win.close()
        self.finished = True

    def additional(self):
        yield

    def run(self):
        journey = self.exercise()

        def failure(exc, value, tb):
            self.failed = True
            traceback.print_exception(exc, value, tb)
            self.app.quit()

        def advance():
            try:
                next(journey)
                return True
            except StopIteration:
                return False
            except BaseException:
                failure(*sys.exc_info())
                return False
        sys.excepthook = failure
        self.GLib.timeout_add(50, advance)
        status = self.app.run_local(["gallery-test", *map(str, self.paths)])
        check(self.finished and not self.failed and status == 0, "journey did not finish")
        self.record("finished", status=status)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    options = parser.parse_args()
    Journey(options.evidence, options.installed).run()
