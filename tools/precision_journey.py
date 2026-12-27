"""Check 16-bit inputs and exports through the viewer, inspector and real GTK save dialog."""
import argparse
import hashlib
from pathlib import Path
import struct
import zipfile

from PIL import Image, PngImagePlugin, TiffImagePlugin

from edit_matrix import controls
from gtk_journey import Journey, check, digest

MODULES = ("codec_document", "codec_region", "edit_ui", "edits", "engine", "inspection", "storage", "worker")
DEEP = ("gray.png", "little.tif", "big.tiff", "archive.cbz")
COMMENTS = ("label.png", "label.jpeg", "label.tiff")
DESCRIPTION = "Synthetic image note 687"


def inputs(folder):
    folder.mkdir(mode=0o700)
    values = [256*(x//2)+(x % 2)*255 for x in range(512)]
    for name, mode, order in zip(DEEP[:3], ("I;16", "I;16", "I;16B"), ("<", "<", ">"), strict=True):
        data = struct.pack(order+"512H", *values)*256
        Image.frombytes(mode, (512, 256), data).save(folder/name)
    with zipfile.ZipFile(folder/DEEP[3], "x") as archive:
        archive.writestr("image.png", (folder/DEEP[0]).read_bytes())
    tag = PngImagePlugin.PngInfo()
    tag.add_text("Description", DESCRIPTION)
    tiff = TiffImagePlugin.ImageFileDirectory_v2()
    tiff[270] = DESCRIPTION
    for name, kwargs in zip(COMMENTS, (dict(pnginfo=tag), dict(comment=DESCRIPTION.encode()),
                                       dict(tiffinfo=tiff)), strict=True):
        Image.new("RGB", (128, 80), (153, 31, 92)).save(folder/name, **kwargs)
    return {name: digest(folder/name) for name in (*DEEP, *COMMENTS)}


class Precision(Journey):
    def open(self, name):
        win = self.win
        source = self.grid/name
        win.accept([source], exact=True)
        yield from self.wait(lambda: not win.pending and win.view.current == source, "load "+name)
        check(win.canvas.frame and not win.canvas.frame.info.get("preview"), "not a full display")
        return win.canvas.frame

    def save_copy(self, name, deep):
        win = self.win
        original = self.grid/name
        target = self.grid/(name+"-copy.png")
        win.editor.save()
        yield from self.wait(lambda: self.top("另存与压缩"), "open save dialog")
        dialog = self.top("另存与压缩")
        yield from self.wait(dialog.submit.get_mapped, "visible export")
        notes = dialog.notes.get_text()
        check(dialog.notes.get_mapped() and "元数据" in notes and DESCRIPTION not in notes
              and dialog.overwrite.get_visible() == (not deep), "missing export warning or unsafe overwrite")
        if deep:
            check("16 位" in notes and "8 位" in notes and "不能覆盖" in notes, "missing reduced depth disclosure")
        dialog.name.set_text(target.name)
        if name in (DEEP[0], COMMENTS[0]):
            yield from self.capture("02-export" if deep else "04-comment")
        check(not target.exists() and not win.saving, "saved before consent")
        dialog.submit.emit("clicked")
        yield from self.wait(lambda: not win.saving, "export completion")
        check(not self.top("另存与压缩"), "save rejected "+dialog.error.get_text())
        yield from self.wait(lambda: not win.pending and win.view.current == target and win.canvas.frame,
                             "copy reopened")
        with Image.open(target) as copy:
            visible = copy.convert("RGBA").tobytes()
            check(copy.format == "PNG" and visible == win.canvas.frame.rgba and DESCRIPTION.encode() not in
                  target.read_bytes() and digest(original) == self.sources[name], "copy or original mismatch")
        self.record("copy-"+name, notes=notes, overwrite=not deep, source=digest(original), output=digest(target),
                    pixels=hashlib.sha256(visible).hexdigest())

    def exercise(self):
        from gallery import engine
        from gallery.app import Window
        from gallery.edits import Edit
        from gallery.storage import SaveError, export

        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "viewer")
        self.grid = self.folder/"precision"
        self.sources = inputs(self.grid)
        code = Path(engine.__file__).resolve().parent
        self.record("setup", originals=self.sources,
                    modules={name: digest(code/(name+".py")) for name in MODULES})
        for name in DEEP:
            frame = yield from self.open(name)
            check((frame.width, frame.height) == (512, 256) and frame.info["source_bits"] == 16
                  and all(frame.pixel(x, 138) == (x//2,)*3+(255,) for x in range(512)), "wrong gray ramp")
            win.show_histogram()
            panel = win.inspector
            yield from self.wait(lambda: panel.frame is frame and panel.bins, "histogram")
            precision = [control.get_text() for control in controls(panel.fields)
                         if isinstance(control, self.Gtk.Label) and "16 位" in control.get_text()]
            check(len(precision) == 1 and "8 位" in precision[0] and panel.bins == [512]*768,
                  "precision or histogram")
            if name == DEEP[0]:
                yield from self.capture("01-precision")
            self.record("display-"+name, route=frame.info["route"], label=precision[0],
                        bins=panel.bins, pixels=hashlib.sha256(frame.rgba).hexdigest())
            win.show_side(None)
            if name == DEEP[3]:
                continue
            win.editor.apply(Edit("rotate", (90,)))
            yield from self.wait(lambda: not win.editor.busy and win.view.edits, "rotation")
            path = self.grid/name
            try:
                export(path, path, win.canvas.frame, replace_source=True)
            except SaveError as err:
                check(err.code == "WRITE-DEPTH" and digest(path) == self.sources[name], "wrong protection")
                self.record("guard-"+name, code=err.code, original=digest(path))
            else:
                raise RuntimeError("high precision input overwritten")
            yield from self.save_copy(name, True)
            if name == DEEP[0]:
                yield from self.capture("03-rotated")
        for name in COMMENTS:
            yield from self.open(name)
            yield from self.save_copy(name, False)
        self.record("intact", originals={name: digest(self.grid/name) for name in self.sources})
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    Precision(args.out, args.installed).run()
