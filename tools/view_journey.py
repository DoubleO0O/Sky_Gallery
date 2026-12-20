"""Operate the installed canvas with real Wayland pointer and keyboard events."""
import argparse
import json
import math
from pathlib import Path
import subprocess as sp

from PIL import Image, ImageChops
from gtk_journey import Journey, check, digest
from layout_journey import sway
from seat_input import Seat


class Viewport(Journey):
    def rectangle(self, widget):
        win = self.win
        ok, b = widget.compute_bounds(win)
        check(ok and widget.get_mapped() and b.get_width() > 0 and b.get_height() > 0, "widget bounds")
        tree = json.loads(sp.check_output(["swaymsg", "-r", "-t", "get_tree"], timeout=7))

        def find(n):
            if n.get("focused") and n.get("pid"):
                yield n["rect"]
            for child in n["nodes"] + n["floating_nodes"]:
                yield from find(child)
        r, = find(tree)
        return (round(r["x"]+b.get_x()), round(r["y"]+b.get_y()), round(b.get_width()), round(b.get_height()))

    def click(self, key, suffix=""):
        widget = self.win.commands.more if key == "more" else self.win.commands.controls[key]
        x, y, w, h = self.rectangle(widget)
        self.seat.point(x+w//2, y+h//2)
        yield from self.delay(.15)
        self.seat.button(True)
        yield from self.delay(.1)
        self.seat.button(False)
        yield from self.delay(.3)
        self.record("click-"+key+suffix, xy=(x+w//2, y+h//2))

    def frame(self, i):
        win = self.win
        yield from self.wait(lambda: win.is_active() and not win.pending and win.canvas.frame, "active canvas")
        check(win.view.current == self.paths[i] and win.canvas.frame.pixel(480, 320) == tuple(self.refs[i]["rgba"]),
              "unexpected image")

    @staticmethod
    def transform(canvas):
        view = canvas.parent.view
        return (view.zoom, view.dx, view.dy)

    @staticmethod
    def under(canvas):
        x, y = canvas.pointer
        ox, oy, k = canvas.geometry()
        return (x-ox)/k, (y-oy)/k

    def state(self, event, canvas=None):
        canvas = canvas or self.win.canvas
        self.record(event, rect=self.rectangle(canvas), geo=canvas.geometry(), view=self.transform(canvas),
                    pointer=canvas.pointer, under=self.under(canvas) if canvas.pointer else None,
                    zoom_text=self.win.zoom_text.get_text())

    def zoom_pan(self):
        win = self.win
        canvas = win.canvas
        for w, h in ((720, 540), (568, 542)):
            sway(f"floating enable, resize set width {w} px height {h} px, move position center")
            yield from self.wait(lambda: win.get_width() == w and win.get_height() == h, "resize")
            yield from self.delay(.45)
            x, y, scale = canvas.geometry()
            self.state("fit-"+str(w))
            check(min(x, y) >= -.01 and min(x, y) < .01 and 0 < scale < 1
                  and win.zoom_text.get_text() == f"{scale:.0%}", "fit geometry")
            yield from self.capture("visible-"+str(w))
        yield from self.key("1")
        yield from self.wait(lambda: canvas.scale() == 1, "one to one")
        self.state("original-size")
        yield from self.capture("original")
        left, top, w, h = self.rectangle(canvas)
        ox, oy, _ = canvas.geometry()
        with Image.open(self.folder/"original.png") as screen, Image.open(self.paths[0]) as image:
            area = (60, 50, w-60, h-50)
            actual = screen.convert("RGB").crop(tuple(a+b for a, b in zip(area, (left, top, left, top))))
            reference = image.crop(tuple(a-round(b) for a, b in zip(area, (ox, oy, ox, oy))))
            delta = ImageChops.difference(actual, reference)
            self.record("pixel-diff", size=actual.size, bbox=delta.getbbox())
            check(delta.getbbox() is None, "actual pixels")
        p = left+w//3, top+h//3
        self.seat.point(p[0]+25, p[1]+6)
        yield from self.delay(.13)
        self.seat.point(*p)
        yield from self.delay(.18)
        check(canvas.pointer and abs(canvas.pointer[0]-w/3) < 3, "pointer delivery")
        before = self.under(canvas)
        self.state("before-wheel")
        self.seat.wheel(-1)
        yield from self.delay(.45)
        self.state("wheel")
        check(canvas.scale() > 1 and math.dist(before, self.under(canvas)) < .01 and win.view.index == 0, "wheel")
        yield from self.capture("off-center")
        initial = self.transform(canvas)
        self.seat.button(True, 274)
        try:
            yield from self.wait(lambda: canvas.temporary is not None, "hold middle", 4)
            self.state("held")
            check(canvas.scale() == initial[0]*2 and math.dist(before, self.under(canvas)) < .01, "temporary scale")
            yield from self.capture("magnifier")
        finally:
            self.seat.button(False, 274)
        yield from self.wait(lambda: not canvas.temporary, "release middle", 4)
        check(initial == self.transform(canvas), "restore after magnifier")
        self.state("released")
        self.seat.button(True)
        try:
            yield from self.delay(.13)
            for i in range(1, 6):
                self.seat.point(p[0]+18*i, p[1]+10*i)
                yield from self.delay(.14)
                self.state("pan-"+str(i))
                check(abs(win.view.dx-initial[1]-18*i) < 1.1 and abs(win.view.dy-initial[2]-10*i) < 1.1, "pan")
        finally:
            self.seat.button(False)
        yield from self.capture("panned")
        yield from self.key("0")
        yield from self.wait(lambda: self.transform(canvas) == (0, 0, 0), "fit recovery")
        self.state("recovered")
        sway("floating disable")
        yield from self.wait(lambda: win.get_width() == 1920, "tiled")
        yield from self.delay(.45)

    def pair(self):
        win = self.win
        yield from self.key("c")
        yield from self.frame(1)
        ref = win.reference
        yield from self.wait(lambda: ref.canvas.get_mapped() and ref.canvas.get_width() > 600, "pair")
        yield from self.delay(.6)
        check(ref.view.current == self.paths[0] and ref.link.get_active(), "pinned image")
        x, y, w, h = self.rectangle(win.canvas)
        self.seat.point(x+w//2, y+h//2)
        yield from self.delay(.15)
        self.seat.button(True)
        try:
            yield from self.delay(.13)
            self.seat.point(x+w//2+49, y+h//2+29)
            yield from self.delay(.22)
        finally:
            self.seat.button(False)
        yield from self.delay(.15)
        self.state("drag-left")
        self.state("drag-right", ref.canvas)
        check(abs(win.view.dx-49) < 1 and abs(win.view.dy-29) < 1 and
              self.transform(win.canvas) == self.transform(ref.canvas), "linked pan from fit")
        yield from self.key("0")
        for key, canvas, direction in (("primary", win.canvas, -1), ("reference", ref.canvas, -1)):
            x, y, w, h = self.rectangle(canvas)
            self.seat.point(x+w//2, y+h//2)
            yield from self.delay(.15)
            self.seat.point(x+w//3, y+h//3)
            yield from self.delay(.2)
            check(canvas.pointer, "comparison pointer")
            old = canvas.scale()
            self.seat.wheel(direction)
            yield from self.delay(.45)
            self.state(key+"-left")
            self.state(key+"-right", ref.canvas)
            check(canvas.scale() > old and self.transform(win.canvas) == self.transform(ref.canvas)
                  and abs(win.view.dx) > 5 and abs(win.view.dy) > 5, "linked transforms")
            yield from self.capture(key+"-linked")
        yield from self.key("c")
        yield from self.wait(lambda: not ref.widget.get_visible(), "close pair")
        yield from self.key("0")
        yield from self.key("Left")
        yield from self.frame(0)

    def exercise(self):
        from gallery.app import Window
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        self.win = self.app.get_active_window()
        yield from self.frame(0)
        yield from self.delay(.5)
        self.win.canvas.grab_focus()
        with Seat() as self.seat:
            try:
                yield from self.zoom_pan()
                yield from self.pair()
            except Exception:
                yield from self.capture("unexpected")
                raise
        check(all(digest(p) == r["sha256"] for p, r in zip(self.paths, self.refs)), "originals changed")
        self.record("preserved", hashes=[digest(p) for p in self.paths])
        self.finished = True
        self.win.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    options = parser.parse_args()
    Viewport(options.evidence, options.installed).run()