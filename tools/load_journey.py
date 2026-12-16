"""Stress delayed enumeration, late refinement and ordering on an isolated GTK desktop."""
import argparse
from pathlib import Path
import threading
from unittest.mock import patch

from gtk_journey import Journey, check
from benchmark import verify_inputs


class Loading(Journey):
    def exercise(self):
        from gallery.app import Window
        from gallery.loader import scan_directory
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: bool(win.canvas.frame), "first frame")
        import sys
        check("gallery.transactions" not in sys.modules and "gallery.module_ui" not in sys.modules,
              "module management imported on first paint")
        check(not win.editor.widget.get_child() and not win.more.get_popover(),
              "hidden controls constructed on startup")
        self.record("lazy-controls", editor=False, transactions=False, commands=False)
        # A synchronous format gate can finish before the first widget exists.
        # It must reach the window it belongs to and still allow navigation.
        omitted = self.files/"禁用.webp"
        from PIL import Image
        Image.new("RGB", (16, 12), (1, 2, 3)).save(omitted)
        old = self.app.prefs["formats"]
        self.app.prefs["formats"] = ["png"]
        try:
            other = Window(self.app, [omitted, *self.paths])
            other.present()
            yield from self.wait(other.is_active, "first error window")
            check(not other.pending and not other.canvas.frame and other.prompt.get_visible()
                  and "WebP" in other.explanation.get_text(), "early module gate")
            yield from self.capture("00-unavailable")
            other.manage_modules()
            yield from self.wait(lambda: other.modules_window and other.modules_window.is_active(),
                                 "manual component management")
            check("gallery.transactions" in sys.modules, "module page")
            other.modules_window.close()
            other.navigate(1)
            yield from self.wait(lambda: bool(other.canvas.frame), "recovered after unavailable module")
            check(other.canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "wrong recovery")
            other.close()
            yield from self.wait(win.is_active, "original window")
            check(win.view.index == 0 and win.canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]),
                  "first window changed")
            self.record("early-gate-recovered", original_unchanged=True)
        finally:
            self.app.prefs["formats"] = old
        inputs = verify_inputs(self.photos)
        paths = [self.photos/sample["name"] for sample in inputs]
        block, started = threading.Event(), threading.Event()

        def delayed(*args):
            started.set()
            if not block.wait(45):
                raise TimeoutError("Directory not released")
            return scan_directory(*args)

        with patch("gallery.app.scan_directory", delayed):
            try:
                win.accept([paths[0]])
                yield from self.wait(started.is_set, "scan scheduled")
                yield from self.wait(lambda: win.canvas.frame is not None, "first paint before scan")
                yield from self.wait(lambda: not win.canvas.frame.info.get("preview"), "full before scan")
                check(list(win.canvas.frame.pixel(2000, 1500)[:3]) == inputs[0]["rgb"], "wrong photo")
                check(len(win.view.files) == 1 and not block.is_set(), "enumeration blocked image")
                yield from self.capture("01-before-scan")
                win.accept(paths, exact=True, index=1)
            finally:
                block.set()
        yield from self.wait(lambda: win.canvas.frame is not None, "preview")
        check(win.canvas.frame.info.get("preview"), "expected downsampled JPEG")
        check(not win.editor.ready(), "preview accepted for editing")
        win.canvas.set_zoom(1.25)
        win.view.dx, win.view.dy = 60, -15
        yield from self.wait(lambda: not win.canvas.frame.info.get("preview"), "full detail")
        check((win.view.zoom, win.view.dx, win.view.dy) == (1.25, 60, -15), "zoom changed")
        check((win.view.index, len(win.view.files)) == (1, len(inputs)), "late list replaced")
        self.record("delayed-enumeration", count=len(inputs))
        # Switch again as soon as a preview is available. An outstanding detail
        # decoder must never displace the newly selected photo.
        win.navigate(1)
        yield from self.wait(lambda: win.canvas.frame is not None, "next preview")
        check(win.canvas.frame.info.get("preview"), "expected preview")
        for _ in range(15):
            win.navigate(-1)
            win.navigate(1)
        win.navigate(-1)
        yield from self.wait(lambda: win.canvas.frame is not None and not win.canvas.frame.info.get("preview"),
                             "latest image", 60)
        yield from self.delay(1)
        check(win.view.index == 1 and list(win.canvas.frame.pixel(2000, 1500)[:3]) == inputs[1]["rgb"],
              "superseded pixels")
        yield from self.capture("02-after-navigation")
        self.record("latest-after-31", index=win.view.index)
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    case = Loading(args.evidence, args.installed)
    case.photos = args.photos
    case.run()
