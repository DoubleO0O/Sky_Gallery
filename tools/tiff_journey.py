"""Exercise TIFF overwrite guards and lossless still copies in the real GTK save dialog."""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import struct

from PIL import Image
from gtk_journey import Journey, check, digest
from tools.tiff_fixtures import DETAIL, DOCUMENT, MAIN, bigtiff, tiff


def samples():
    return (("plain", "单张.tiff", tiff()), ("subifd-ii", "小端子图.tif", tiff(330, order="<")),
            ("subifd-mm", "大端子图.tiff", tiff(330)), ("layers", "隐藏图层.tif", tiff(37724)),
            ("ifd8", "宽指针子图.tiff", bigtiff(True)))


def inspect_original(path, case):
    """Decode the child independently, without changing the original directory pointer on disk."""
    raw = path.read_bytes()
    with Image.open(BytesIO(raw)) as main:
        check((main.format, main.n_frames, main.size, main.tobytes()) == ("TIFF", 1, (8, 6), MAIN),
              "original page "+case)
        if case == "plain":
            check(330 not in main.tag_v2 and 37724 not in main.tag_v2, "unexpected attachment")
            return None
        if case == "layers":
            block = main.tag_v2[37724]
            check(block.startswith(DOCUMENT+b"8BIMLayr"), "missing layer data")
            start = len(DOCUMENT)+12
            size, count, top, left, bottom, right, channels, channel, length = struct.unpack_from(
                ">Ih4iHhI", block, start-4)
            check((count, top, left, bottom, right, channels, channel) == (1, 0, 0, 2, 4, 1, 0),
                  "wrong layer geometry")
            pixels = block[start+size-length:start+size]
            check(pixels[:2] == b"\0\0", "expected uncompressed channel")
            detail = pixels[2:]
        else:
            if case == "ifd8":
                # Even when Pillow omits type 18, its on-disk entry must point at the child.
                tag, kind, count, offset = struct.unpack_from("<HHQQ", raw, 16+8+9*20)
                check((tag, kind, count) == (330, 18, 1), "missing IFD8")
                child = raw[:8]+struct.pack("<Q", offset)+raw[16:]
            else:
                value = main.tag_v2[330]
                offset = value[0] if isinstance(value, tuple) else value
                child = raw[:4]+struct.pack("<I" if case == "subifd-ii" else ">I", offset)+raw[8:]
            with Image.open(BytesIO(child)) as image:
                check(image.size == (4, 2), "wrong child dimensions")
                detail = image.tobytes()
        check(detail == DETAIL, "wrong embedded pixels "+case)
        return hashlib.sha256(detail).hexdigest()


class TIFFJourney(Journey):
    def __init__(self, folder, installed=False):
        super().__init__(folder, installed)
        from gallery import app, edit_ui, engine, storage
        code = (Path("/usr/lib/sky-gallery") if installed else Path(__file__).resolve().parents[1])/"gallery"
        check(all(Path(module.__file__).resolve().parent == code for module in (app, edit_ui, engine, storage)),
              "unexpected gallery module origin")
        self.record("setup", installed=installed, modules={name: digest(code/(name+".py"))
                    for name in ("app", "edit_ui", "engine", "storage", "worker")})

    def exercise(self):
        from gallery.app import Window
        from gallery.edits import Edit
        from gallery.storage import SaveError, export

        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "initial picture")
        expected = Image.frombytes("L", (8, 6), MAIN).convert("RGBA")
        rotated = expected.transpose(Image.Transpose.ROTATE_270).tobytes()
        originals = {}
        for case, name, raw in samples():
            path = self.folder/name
            path.write_bytes(raw)
            before = originals[name] = digest(path)
            child = inspect_original(path, case)
            allowed = case == "plain"
            win.accept([path], exact=True)
            yield from self.wait(lambda: win.view.current == path and not win.pending and win.canvas.frame
                                 and not win.canvas.frame.info.get("preview"), "load "+case)
            frame = win.canvas.frame
            check(frame.info["format"] == "TIFF" and frame.info["parts"] == 1
                  and frame.info["tiff_single"] is allowed and frame.rgba == expected.tobytes(), "display "+case)
            win.editor.apply(Edit("rotate", (90,)))
            yield from self.wait(lambda: win.view.edits and not win.editor.busy, "rotate "+case)
            draft = win.canvas.frame
            check((draft.width, draft.height, draft.rgba) == (6, 8, rotated), "rotation "+case)
            blocked = None
            if not allowed:
                try:
                    export(path, path, draft, replace_source=True)
                except SaveError as err:
                    blocked = err.code
                    check(blocked == "WRITE-TIFF-COMPOUND" and digest(path) == before
                          and not list(self.folder.glob("*.part")), "wrong refusal "+case)
                else:
                    raise RuntimeError("overwrote "+case)
            win.editor.save()
            yield from self.wait(lambda: self.top("另存与压缩"), "save dialog "+case)
            dialog = self.top("另存与压缩")
            yield from self.wait(dialog.submit.get_mapped, "visible submit "+case)
            notes = dialog.notes.get_text()
            check(dialog.overwrite.get_visible() == allowed and dialog.overwrite.get_mapped() == allowed
                  and dialog.notes.get_mapped() and "元数据" in notes, "save controls "+case)
            if allowed:
                check("不能覆盖" not in notes, "incorrect plain TIFF warning")
                dialog.overwrite.emit("clicked")
                yield from self.wait(lambda: self.top("确认覆盖当前原图？"), "overwrite confirmation")
                self.top("确认覆盖当前原图？").close()
                yield from self.wait(dialog.is_active, "cancel overwrite")
                check(win.view.edits and win.canvas.frame.rgba == rotated, "discarded draft")
            else:
                check(all(word in notes for word in ("TIFF", "子图", "图层", "不能覆盖", "只保留当前画面")),
                      "missing disclosure "+case)
            target = path.with_name(path.stem+"-静态副本.png")
            dialog.name.set_text(target.name)
            yield from self.capture("save-"+case)
            check(not target.exists() and not win.saving and digest(path) == before, "premature write "+case)
            dialog.submit.emit("clicked")
            yield from self.wait(lambda: not win.saving, "complete save "+case)
            check(not self.top("另存与压缩"), "save rejected "+dialog.error.get_text())
            yield from self.wait(lambda: win.view.current == target and not win.pending and win.canvas.frame
                                 and not win.view.edits, "reopen "+case)
            with Image.open(target) as copy:
                check((copy.format, copy.n_frames, copy.size) == ("PNG", 1, (6, 8))
                      and copy.convert("RGBA").tobytes() == rotated == win.canvas.frame.rgba,
                      "wrong copy "+case)
            after = inspect_original(path, case)
            check(after == child and digest(path) == before, "changed original "+case)
            self.record("preserved-"+case, source=name, before=before, after=digest(path),
                        child_before=child, child_after=after, overwrite=allowed, blocked=blocked, notes=notes,
                        output=digest(target), pixels=hashlib.sha256(rotated).hexdigest())
        yield from self.capture("reopened-copy")
        check({name: digest(self.folder/name) for name in originals} == originals, "a source changed later")
        check(not any(tab.edits for tab in win.tabs) and not win.saving, "unfinished save")
        win.close()
        check(not win.alive, "window refused close")
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    TIFFJourney(args.folder, args.installed).run()
