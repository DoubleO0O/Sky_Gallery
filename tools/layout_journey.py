"""Reopen a real GTK profile across processes in the dedicated Arch seat."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from gtk_journey import Journey, check, digest

PHASES = ("initial", "window", "tab", "restore", "default")


def sway(command):
    result = subprocess.check_output(["swaymsg", "-r", command], text=True, timeout=8)
    check(all(r["success"] for r in json.loads(result)), command)


class Layout(Journey):
    def __init__(self, root, installed, phase):
        super().__init__(root/phase, installed, profile=root/"profile", initialize=phase == "initial")
        check(self.wayland, "dedicated Wayland seat required")
        self.phase = phase

    def frame(self, index, window=None):
        win = window or self.win
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "visible image")
        check(win.view.current == self.paths[index], "file")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[index]["rgba"]), "wrong image")

    def exercise(self):
        from gallery.app import Window
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        self.win = win = self.app.get_active_window()
        yield from self.frame(0)
        yield from self.wait(win.is_active, "input focus")
        yield from self.delay(.35)
        win.canvas.grab_focus()
        yield from getattr(self, self.phase)()
        for path, ref in zip(self.paths, self.refs):
            check(digest(path) == ref["sha256"], "modified original")
        check(not win.view.edits, "unexpected draft at exit")
        self.finished = True
        win.close()

    def preferences(self):
        win = self.win
        win.commands.run("preferences")
        yield from self.wait(lambda: self.top("偏好与工具栏"), "preferences")
        self.dialog = self.top("偏好与工具栏")
        yield from self.wait(self.dialog.is_active, "preferences focused")

    def apply(self):
        self.dialog.apply.emit("clicked")
        yield from self.wait(self.win.is_active, "focus after preferences")
        self.win.canvas.grab_focus()
        yield from self.delay(.35)

    def search(self, query, action):
        win = self.win
        menu = win.commands
        win.canvas.grab_focus()
        yield from self.key("k", ctrl=True)
        yield from self.wait(menu.popover.get_visible, "search opens")
        focus = win.get_focus()
        check(focus is menu.search or (focus and focus.is_ancestor(menu.search)), "search focus")
        if action == "crop":
            yield from self.key("r")
            yield from self.key("i")
            yield from self.key("Right")
            check(menu.search.get_text() == "ri" and not win.view.edits and win.view.index == 0
                  and not win.side.get_visible(), "shortcut conflict")
        menu.search.set_text(query)
        yield from self.wait(lambda: menu.rows[action].get_visible()
                             and not menu.rows["next"].get_visible(), "filtered items")
        matches = [k for k, row in menu.rows.items() if row.get_visible()]
        check(matches == [action], "ambiguous search "+repr(matches))
        yield from self.capture("search-"+action)
        yield from self.key("Return")
        yield from self.wait(lambda: not menu.popover.get_visible(), "action dispatched")

    def initial(self):
        win = self.win
        check(self.app.prefs.get("mode", "replace") == "replace", "default")
        self.app.open_paths(self.paths[::-1])
        yield from self.frame(1)
        check(len(self.app.get_windows()) == 1 and len(win.tabs) == 1, "reuse window")
        self.app.open_paths(self.paths)
        yield from self.frame(0)
        controls = win.commands.controls
        check(len(win.commands.visible) == len(controls), "wide toolbar")
        for key in ("next", "previous", "in", "out", "fit", "edit", "info", "favorite", "trash"):
            check(controls[key].get_mapped() and controls[key].get_tooltip_text(), key+" accessible")
        controls["next"].emit("clicked")
        yield from self.frame(1)
        controls["previous"].emit("clicked")
        yield from self.frame(0)
        scale = win.canvas.scale()
        controls["in"].emit("clicked")
        check(win.canvas.scale() > scale, "zoom in")
        controls["fit"].emit("clicked")
        check(win.canvas.scale() == scale, "fit")
        controls["rotate"].emit("clicked")
        yield from self.wait(lambda: not win.editor.busy and win.view.edits, "toolbar rotate")
        draft = win.view
        self.app.open_paths(self.paths[::-1])
        yield from self.frame(1)
        check(draft.edits and len(win.tabs) == 2, "draft retained")
        win.close_tab()
        check(win.view is draft and win.canvas.frame.width == 640, "retained draft pixels")
        win.editor.history(False)
        yield from self.wait(lambda: not win.editor.busy and not draft.edits, "undo")
        yield from self.frame(0)
        win.editor.hide()
        win.canvas.grab_focus()
        yield from self.key("Tab")
        check(win.get_focus() and win.get_focus() is not win.canvas, "keyboard focus movement")
        yield from self.capture("dark-focus")
        self.record("default-replacement-and-drafts", tools=len(controls), focus=type(win.get_focus()).__name__)

        sway("floating enable, resize set width 430 px height 400 px, move position center")
        yield from self.delay(.6)
        self.record("resize", width=win.get_width(), height=win.get_height(), visible=win.commands.visible)
        check(350 <= win.get_width() <= 445 and win.get_height() <= 420, "narrow window")
        check(1 <= len(win.commands.visible) <= 5 and win.more.get_mapped(), "discoverable overflow")
        yield from self.capture("narrow")
        yield from self.search("裁剪", "crop")
        check(win.editor.widget.get_visible() and win.editor.tool.get_selected() == 1, "crop tool")
        yield from self.capture("crop")
        win.editor.hide()
        yield from self.search("压缩", "save")
        yield from self.wait(lambda: self.top("另存与压缩"), "export from search")
        self.top("另存与压缩").close()
        yield from self.wait(win.is_active, "focus after export")
        yield from self.search("直方图", "histogram")
        yield from self.wait(lambda: win.inspector and win.inspector.chart.get_active(), "histogram")
        yield from self.capture("histogram")
        win.show_side(None)
        win.canvas.grab_focus()
        yield from self.key("F11")
        yield from self.wait(win.is_fullscreen, "enter fullscreen")
        yield from self.capture("fullscreen")
        yield from self.key("Escape")
        yield from self.wait(lambda: not win.is_fullscreen() and win.get_width() <= 445, "restore size")
        sway("floating disable")
        yield from self.wait(lambda: win.get_width() > 1000, "normal size")
        yield from self.preferences()
        d = self.dialog
        for key in ("mode", "density", "theme", "wheel"):
            d.controls[key].set_selected(1)
        d.controls["status"].set_active(False)
        d.controls["slide_seconds"].set_value(7)
        d.pages.set_visible_child_name("toolbar")
        yield from self.delay(.28)
        d.arrows[1][0].emit("clicked")
        check(d.order[:2] == ["previous", "open"], "reorder")
        yield from self.capture("preferences")
        yield from self.apply()
        check(not win.status.get_visible() and win.commands.left.get_first_child() is controls["previous"],
              "apply preferences")
        for scale in ("1.25", "1.5", "2"):
            sway("output * scale "+scale)
            yield from self.wait(lambda: abs(win.get_width()-1920/float(scale)) < 20, "output scale")
            yield from self.delay(.4)
            output = json.loads(subprocess.check_output(["swaymsg", "-r", "-t", "get_outputs"]))[0]
            check(abs(output["scale"]-float(scale)) < .01, "Wayland scale")
            check(win.more.get_mapped() and win.canvas.get_width() > 0, "reachable controls")
            x, y, ratio = win.canvas.geometry()
            win.pixel(x+480*ratio, y+320*ratio)
            check(bytes(self.refs[0]["rgba"]).hex().upper() in win.pixel_text.get_text(), "pixel at scale")
            self.record("scaled", scale=output["scale"], width=win.get_width(), height=win.get_height())
            yield from self.capture("light-"+scale)
        sway("output * scale 1")
        self.record("window-preferences-saved", order=win.commands.order, keys=3)

    def window(self):
        win = self.win
        check(win.settings["mode"] == "window" and win.settings["wheel"] == "navigate", "window prefs")
        check(win.has_css_class("light") and win.has_css_class("compact"), "theme/density")
        check(win.commands.order[0] == "previous" and not win.status.get_visible(), "toolbar/status")
        check(win.settings["slide_seconds"] == 7, "slide interval")
        win.canvas.pointer = (1, 1)
        win.canvas.scroll(None, 0, 1)
        yield from self.frame(1)
        win.canvas.pointer = (win.canvas.get_width()/2, win.canvas.get_height()/2)
        win.canvas.scroll(None, 0, -1)
        yield from self.frame(0)
        self.app.open_paths(self.paths[::-1])
        yield from self.wait(lambda: self.app.get_active_window() is not win, "second window active")
        other = self.app.get_active_window()
        yield from self.frame(1, other)
        check(len(self.app.get_windows()) == 2 and len(win.tabs) == 1, "separate windows")
        yield from self.frame(0)
        yield from self.capture("two-windows")
        other.close()
        yield from self.wait(win.is_active, "first window active")
        yield from self.preferences()
        self.dialog.controls["mode"].set_selected(2)
        yield from self.apply()
        self.record("independent-windows", windows=2, restored=True)

    def tab(self):
        win = self.win
        check(win.settings["mode"] == "tab", "tab pref")
        first = win.view
        win.navigate(1)
        yield from self.frame(1)
        win.canvas.set_zoom(2, (120, 160))
        start = first.zoom, first.dx, first.dy
        self.app.open_paths(self.paths[::-1])
        yield from self.frame(1)
        second = win.view
        check(first is not second and len(win.tabs) == 2, "tab created")
        win.navigate(1)
        yield from self.frame(0)
        win.canvas.set_zoom(3, (400, 350))
        other = second.zoom, second.dx, second.dy
        win.canvas.grab_focus()
        yield from self.key("Page_Up", ctrl=True)
        yield from self.frame(1)
        check(win.view is first and first.files == self.paths and first.index == 1
              and start == (first.zoom, first.dx, first.dy), "first tab state")
        yield from self.key("Tab", ctrl=True)
        yield from self.frame(0)
        check(win.view is second and second.files == self.paths[::-1] and second.index == 1
              and other == (second.zoom, second.dx, second.dy), "second tab state")
        check(start != other, "distinct geometry")
        yield from self.capture("tabs")
        win.canvas.set_zoom(0)
        win.show_library()
        win.show_histogram()
        win.filmstrip.show(True)
        win.inspector.chart.set_active(False)
        yield from self.delay(.6)
        win.panels.set_position(325)
        yield from self.delay(.25)
        win.split.set_position(win.split.get_width()-348)
        win.bottom.set_position(win.bottom.get_height()-152)
        yield from self.delay(.65)
        self.record("panes", **self.sizes())
        self.check_panes()
        yield from self.capture("three-panels")

    def sizes(self):
        w = self.win
        return {"left": w.panels.get_position(), "right": w.split.get_width()-w.split.get_position(),
                "bottom": w.bottom.get_height()-w.bottom.get_position()}

    def check_panes(self):
        w = self.win
        check(w.left.get_mapped() and w.side.get_mapped() and w.filmstrip.root.get_mapped(), "panes visible")
        check(not w.inspector.chart.get_active() and not w.status.get_visible(), "independent visibility")
        for name, size in (("left", 325), ("right", 348), ("bottom", 152)):
            check(abs(self.sizes()[name]-size) <= 3, name+" size "+str(self.sizes()))

    def restore(self):
        win = self.win
        yield from self.delay(.4)
        self.record("reopened-panes", **self.sizes())
        yield from self.capture("reopened")
        self.check_panes()
        sway("floating enable, resize set width 430 px height 400 px, move position center")
        yield from self.delay(.65)
        self.record("small-with-panes", width=win.get_width(), canvas=win.canvas.get_width(),
                    left=win.left.get_visible(), right=win.side.get_visible())
        yield from self.capture("small-with-panes")
        check(win.get_width() <= 445 and win.canvas.get_width() >= 140 and win.side.get_visible()
              and not win.left.get_visible(), "narrow canvas with panels")
        sway("floating disable")
        yield from self.wait(lambda: win.get_width() > 1000, "restore normal size")
        yield from self.delay(.65)
        self.check_panes()
        yield from self.preferences()
        self.dialog.restore.emit("clicked")
        self.dialog.controls["mode"].set_selected(0)
        self.dialog.controls["wheel"].set_selected(0)
        yield from self.apply()
        check(not win.left.get_visible() and not win.side.get_visible()
              and not win.filmstrip.root.get_visible() and win.status.get_visible(), "defaults")
        self.record("reset", order=win.commands.order)

    def default(self):
        from gallery.layout import TOOLBAR
        win = self.win
        check(win.settings["mode"] == "replace" and win.settings["wheel"] == "zoom", "replace prefs")
        check(not win.left.get_visible() and not win.side.get_visible()
              and not win.filmstrip.root.get_visible() and win.status.get_visible(), "default panes")
        check(win.settings["histogram"] and tuple(win.commands.order) == TOOLBAR, "default tools")
        check(not win.has_css_class("compact") and win.has_css_class("light"), "layout reset scope")
        self.app.open_paths(self.paths[::-1])
        yield from self.frame(1)
        check(len(win.tabs) == 1 and len(self.app.get_windows()) == 1, "replace after restart")
        yield from self.capture("reset")
        self.record("reopened-reset", defaults=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    parser.add_argument("--phase", choices=PHASES)
    args = parser.parse_args()
    if args.phase:
        Layout(args.evidence, args.installed, args.phase).run()
    else:
        args.evidence.mkdir(mode=0o700, parents=True, exist_ok=False)
        results = []
        for phase in PHASES:
            subprocess.run([sys.executable, "-B", __file__, args.evidence, "--phase", phase,
                            *(["--installed"] if args.installed else [])], check=True, timeout=180)
            results.append({"phase": phase, "events": json.loads((args.evidence/phase/"events.json").read_text())})
            (args.evidence/"events.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
