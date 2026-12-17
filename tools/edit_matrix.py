"""Drive the installed editor and save one independently readable copy per operation."""
import argparse
import hashlib
from pathlib import Path
import subprocess

from PIL import Image, ImageCms, ImageDraw
from gtk_journey import Journey, check, digest


def controls(widget):
    yield widget
    item = widget.get_first_child()
    while item is not None:
        yield from controls(item)
        item = item.get_next_sibling()


def inputs(folder):
    folder.mkdir()
    pattern = Image.new("RGB", (384, 256))
    pattern.putdata([((x*3 + y) % 217, (x + 2*y) % 226, 40 + ((x//2) ^ y) % 165)
                     for y in range(256) for x in range(384)])
    pattern.save(folder/"色板.png")
    tagged = pattern.convert("RGBA")
    ImageDraw.Draw(tagged).rectangle((8, 8, 92, 92), fill=(0, 0, 0, 0))
    exif = Image.Exif()
    exif[270] = "Synthetic colour grid"
    tagged.save(folder/"透明.png", exif=exif,
                icc_profile=ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    first, second = [Image.new("RGB", (192, 128), c) for c in ("#309360", "#994434")]
    first.save(folder/"动画.gif", append_images=[second], save_all=True, duration=[1400, 1800], loop=0)
    return {p.name: digest(p) for p in sorted(folder.iterdir())}


def pixels(data):
    return hashlib.sha256(data).hexdigest()


class Edits(Journey):
    def load(self, name="色板.png", tool=None):
        win = self.win
        path = self.grid/name
        check(not win.view.edits and not win.editor.busy and not win.saving, "previous export")
        win.accept([path], exact=True)
        yield from self.wait(lambda: not win.pending and win.canvas.frame and win.view.current == path,
                             "load "+name)
        win.pause_motion()
        self.focus("Sky Gallery")
        yield from self.wait(win.is_active, "focus")
        win.editor.show(tool)
        yield from self.wait(win.editor.widget.get_mapped, "editor")
        yield from self.delay(.2)
        check(not win.canvas.frame.info.get("preview") and len(win.tabs) == 1, "full source")
        if name == "色板.png":
            check(pixels(win.canvas.frame.rgba) == self.original, "source pixel mismatch")

    def save(self, case, fmt="png", quality=92, *, warnings=()):
        win = self.win
        frame = win.canvas.frame
        path = self.grid/(case+"."+fmt)
        check(not path.exists(), "duplicate output")
        win.editor.save()
        yield from self.wait(lambda: self.top("另存与压缩"), "save dialog")
        dialog = self.top("另存与压缩")
        check(dialog.fmt.get_selected() == 0 and dialog.name.get_text().endswith(" - 编辑.png"),
              "unsafe save default")
        dialog.fmt.set_selected(dialog.formats.index(fmt))
        dialog.quality.set_value(quality)
        dialog.name.set_text(path.name)
        yield from self.wait(dialog.submit.get_mapped, "submit ready")
        notes = dialog.notes.get_text()
        if warnings:
            check(dialog.notes.get_mapped() and all(text in notes for text in warnings), "missing loss notes "+notes)
            yield from self.capture(case+"-review")
        check(not path.exists() and not win.saving, "saved before confirmation")
        operations = [op.name for op in win.view.edits]
        source = win.view.current
        args = [op.args for op in win.view.edits]
        dialog.submit.emit("clicked")
        yield from self.wait(lambda: not win.saving, "save completed")
        check(not self.top("另存与压缩"), "save failed "+dialog.error.get_text())
        yield from self.wait(lambda: not win.pending and win.canvas.frame and win.view.current == path,
                             "reopened "+case)
        check(not win.view.edits and not win.view.redo and digest(source) == self.sources[source.name],
              "draft or source changed")
        with Image.open(path) as out:
            check(out.format == fmt.upper() and out.size == (frame.width, frame.height), "output header")
            rgba = out.convert("RGBA").tobytes()
            check(win.canvas.frame.rgba == rgba, "app did not reopen output correctly")
            if fmt in ("png", "tiff"):
                check(frame.rgba == rgba, "lossless copy altered")
            self.record(case, source=source.name, original=digest(source), file=path.name, sha256=digest(path),
                        bytes=path.stat().st_size, format=out.format, size=out.size, quality=quality,
                        operations=operations, args=args, before=pixels(frame.rgba), reopened=pixels(rgba),
                        notes=notes, part=frame.info.get("part", 0))

    def done(self, count=1):
        yield from self.wait(lambda: not self.win.editor.busy and len(self.win.view.edits) == count,
                             "edit count "+str(count), 8)

    def transform(self, name, count=1):
        button, = [w for w in controls(self.win.editor.widget)
                   if isinstance(w, self.Gtk.Button) and w.get_tooltip_text() == name]
        button.emit("clicked")
        yield from self.done(count)

    def pointer(self, path):
        win = self.win
        ox, oy, scale = win.canvas.geometry()
        ok, bounds = win.canvas.compute_bounds(win)
        check(ok and scale == 1, "image coordinates")
        positions = [(round(bounds.get_x()+ox+x+.25), round(bounds.get_y()+oy+y+.25)) for x, y in path]
        if self.wayland:
            from seat_input import Seat
            seat = Seat()
            point, button = seat.point, seat.button
        else:
            def point(x, y):
                subprocess.run(["xdotool", "mousemove", str(x), str(y)], timeout=4, check=True)

            def button(down):
                subprocess.run(["xdotool", "mousedown" if down else "mouseup", "1"], timeout=4, check=True)
        try:
            # A newly registered Wayland pointer may deliver only enter on
            # its first frame. Move within the canvas before calibrating.
            yield from self.delay(.2)
            point(positions[0][0]+24, positions[0][1]+13)
            yield from self.delay(.17)
            point(*positions[0])
            yield from self.delay(.18)
            # Client-side decorations and fractional canvas origins can shift
            # the desktop position. Calibrate against the delivered motion.
            check(win.canvas.pointer, "pointer has not reached the canvas")
            px, py = win.canvas.pointer
            dx, dy = path[0][0]-int(px-ox), path[0][1]-int(py-oy)
            check(max(abs(dx), abs(dy)) <= 12, "unexpected desktop offset")
            if dx or dy:
                positions = [(x+dx, y+dy) for x, y in positions]
                point(*positions[0])
                yield from self.delay(.14)
            px, py = win.canvas.pointer
            check((int(px-ox), int(py-oy)) == path[0], "wrong start pixel")
            button(True)
            try:
                yield from self.delay(.13)
                for dest in positions[1:]:
                    point(*dest)
                    yield from self.delay(.12)
            finally:
                button(False)
            yield from self.done()
        finally:
            if self.wayland:
                seat.close()

    def exercise(self):
        from gallery.app import Window
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "first image")
        self.grid = self.folder/"原图与副本"
        self.sources = inputs(self.grid)
        with Image.open(self.grid/"色板.png") as im:
            self.original = pixels(im.convert("RGBA").tobytes())
        self.record("inputs", originals=self.sources, pattern=self.original, seat="wayland" if self.wayland else "x11")
        editor = win.editor
        for kind, values in (("crop", (37, 19, 198, 147)), ("resize", (243,)), ("adjust", (50, 100, 100))):
            yield from self.load(tool=kind)
            fields = editor.color if kind == "adjust" else editor.dimensions[kind]
            for item, n in zip(fields, values):
                item.set_value(n)
            if kind == "resize":
                check(editor.keep.get_active() and fields[1].get_value_as_int() == 162, "aspect lock")
            part = getattr(editor, kind+"_expander")
            part.get_child().get_last_child().emit("clicked")
            yield from self.done()
            yield from self.save(kind)
            part.set_expanded(False)
        for title, name in (("水平翻转", "horizontal"), ("垂直翻转", "vertical"), ("右转 90°", "clockwise")):
            yield from self.load()
            yield from self.transform(title)
            yield from self.save(name)
        for kind, path in (("text", [(64, 64)]), ("arrow", [(48, 144), (154, 144), (302, 144)]),
                           ("brush", [(40, 54), (120, 191), (208, 57), (315, 191)]),
                           ("mosaic", [(52, 50), (219, 185)])):
            yield from self.load(tool=kind)
            editor.palette.set_selected(0)
            if kind == "text":
                editor.message.set_text("天空 Gallery")
            yield from self.pointer(path)
            check(win.view.edits[0].name == kind, "wrong tool")
            yield from self.capture(kind+"-canvas")
            yield from self.save(kind)
        yield from self.load()
        history = [self.original]
        for step, title in enumerate(("右转 90°", "水平翻转", "左转 90°"), 1):
            yield from self.transform(title, step)
            history.append(pixels(win.canvas.frame.rgba))
        check(len(set(history)) == 4, "distinct steps")
        for undo, steps in ((True, (2, 1, 0)), (False, (1, 2, 3))):
            for n in steps:
                control = editor.undo if undo else editor.redo
                check(control.get_sensitive(), "disabled undo or redo")
                control.emit("clicked")
                yield from self.done(n)
                history.append(pixels(win.canvas.frame.rgba))
                check(history[-1] == history[n], "history pixels")
        self.record("history", states=history)
        yield from self.save("restored")
        for case, fmt, quality in (("low", "jpeg", 18), ("high", "jpeg", 96),
                                   ("web", "webp", 92), ("print", "tiff", 92)):
            yield from self.load()
            yield from self.save(case, fmt, quality)
        yield from self.load("透明.png")
        yield from self.save("flatten", "jpeg", 96, warnings=("透明", "白色", "ICC", "EXIF", "有损"))
        yield from self.load("动画.gif")
        check(win.canvas.frame.info.get("parts") == 2, "two animation frames")
        yield from self.save("still", warnings=("当前动画帧", "不会导出"))
        check(all(digest(self.grid/p) == h for p, h in self.sources.items()), "changed original")
        self.record("intact", originals=self.sources)
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    Edits(args.evidence, args.installed).run()
