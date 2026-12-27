"""Drive the installed GTK viewer through easily confused Linux directory entries."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from edit_matrix import controls
from gtk_journey import Journey, check, digest

MODULES = ("app", "catalog", "catalog_scan", "edit_ui", "engine", "filenames", "inspector",
           "instance", "library_ui", "loader", "resume", "resume_ui", "storage", "thumbnails")
NAMES = ("01 起点.png", r"02-\xff.png", os.fsdecode(b"02-\xff.png"), "02-�.png",
         "03-\n\t山谷.png", "04-\u202e.png")
LABELS = ("01 起点.png", r"02-\\xff.png", r"02-\xff.png", "02-�.png", r"03-\n\t山谷.png", r"04-\u202e.png")
COLORS = ((202, 66, 98), (82, 117, 208), (65, 174, 112), (232, 168, 60), (145, 97, 185), (42, 166, 185))
RAW = 2


def names(paths):
    return [os.fsencode(p.name).hex() for p in paths]


class Filenames(Journey):
    def prepare(self, root):
        self.album = root/os.fsdecode(b"album-\xfe")
        self.album.mkdir(mode=0o700)
        self.originals = [self.album/name for name in NAMES]
        self.paths = self.originals[:1]  # Let normal directory enumeration supply the list.
        self.sources = []
        self.pixels = []
        for path, color in zip(self.originals, COLORS, strict=True):
            image = Image.new("RGB", (800, 520), color)
            image.paste((25, 35, 48), (20, 20, 104, 60))
            image.save(path)
            self.sources.append(digest(path))
            self.pixels.append(image.convert("RGBA").tobytes())

    def current(self, index):
        win = self.win
        return (not win.pending and win.view.current == self.originals[index]
                and win.canvas.frame and not win.canvas.frame.info.get("preview"))

    def visible(self, step, index, key):
        win = self.win
        yield from self.wait(lambda: self.current(index), "selected image "+step, 12)
        frame = win.canvas.frame
        label = win.title_text.get_text()
        check(win.view.files == self.originals and win.view.index == index and label == LABELS[index]
              and win.get_title() == label+" — Sky Gallery" and frame.rgba == self.pixels[index]
              and win.view.stamps[win.view.current] == ",".join(map(str, frame.identity)), "stale image "+step)
        yield from self.capture(step)
        self.record(step+"-image", key=key, index=win.view.index, filename=names([win.view.current])[0],
                    label=label, title=win.get_title(), source=digest(win.view.current),
                    pixels=sha256(frame.rgba).hexdigest())

    def decision(self, title, label, capture=None):
        yield from self.wait(lambda: self.top(title), title, 10)
        dialog = self.top(title)
        button, = [w for w in controls(dialog) if isinstance(w, self.Gtk.Button) and w.get_label() == label]
        yield from self.wait(button.get_mapped, "decision button")
        if capture:
            yield from self.capture(capture)
        button.emit("clicked")
        yield from self.wait(lambda: not self.top(title) and not self.app.session_busy, title+" decision")

    def panels(self):
        win = self.win
        yield from self.key("t")
        yield from self.wait(lambda: len(win.filmstrip.items) == len(NAMES) and all(
            btn.get_child().get_first_child().get_paintable() for btn in win.filmstrip.items.values()),
            "loaded thumbnails")
        win.show_information()
        yield from self.wait(lambda: win.inspector and win.inspector.filename.get_mapped(), "inspector")
        labels = [button.get_tooltip_text() for button in win.filmstrip.items.values()]
        chosen = [i for i, button in win.filmstrip.items.items() if button.has_css_class("selected")]
        check(labels == list(LABELS) and chosen == [RAW] and win.inspector.filename.get_text() == LABELS[RAW],
              "panels disagree")
        yield from self.capture("panels")
        self.record("labels", thumbnails=labels, selected=chosen, info=win.inspector.filename.get_text())
        win.show_side(None)
        win.filmstrip.show(False)
        win.canvas.grab_focus()
        yield from self.key("Delete")
        title = "移到回收站？"
        yield from self.wait(lambda: self.top(title), "trash confirmation", 10)
        question, = [w.get_text() for w in controls(self.top(title)) if isinstance(w, self.Gtk.Label)
                     and "将移除" in w.get_text()]
        check("“"+LABELS[RAW]+"”" in question, "wrong deletion prompt")
        yield from self.decision(title, "返回", "trash")
        check(not win.saving and not win.app.writing and self.current(RAW), "unexpected write")
        self.record("cancelled", prompt=question, originals=[digest(p) for p in self.originals])

    def library(self):
        from gallery.catalog import Catalog
        win = self.win
        self.focus("Sky Gallery")
        yield from self.wait(win.is_active, "return from confirmation")
        win.canvas.grab_focus()
        yield from self.key("f")
        yield from self.decision("添加到本地图库", "添加目录并收藏", "consent")
        lib = win.library
        yield from self.wait(lambda: lib and not lib.busy and not lib.jobs and lib.active and lib.active.favorite
                             and len(lib.rows) == len(NAMES), "catalogue load")
        ids = {item.path: item.id for item, _, _ in lib.rows}
        check(set(ids) == set(self.originals) and lib.active.path == self.originals[RAW], "catalogue selection")
        lib.rescan.emit("clicked")
        check(lib.busy, "scan did not start")
        yield from self.wait(lambda: not lib.busy and not lib.jobs, "catalogue refresh")
        catalogue = Catalog()
        fresh = {item.path: item.id for item in catalogue.query()}
        marks = [item.path for item in catalogue.query(favorite=True)]
        check(fresh == ids and marks == [self.originals[RAW]], "marked another file")
        matches = []
        for index, text in enumerate(LABELS):
            lib.search.set_text(text)
            yield from self.wait(lambda: not lib.jobs and len(lib.rows) == 1
                                 and lib.rows[0][0].path == self.originals[index], "filter "+str(index), 7)
            entry, control, _ = lib.rows[0]
            check(control.get_tooltip_text().endswith("/"+text) and entry.favorite is (index == RAW),
                  "catalogue alias")
            if index == RAW:
                yield from self.capture("marked")
            matches.append(entry.path)
        self.record("catalogue", before=[ids[p] for p in self.originals], after=[fresh[p] for p in self.originals],
                    favorite=names(marks), searches=names(matches))
        lib.search.set_text("")
        win.toggle_library()
        win.canvas.grab_focus()

    def session(self):
        from gallery import resume
        from gallery.app import Window
        win = self.win
        check(not resume.path().exists(), "automatic save")
        win.browsing("save")
        yield from self.decision("保存本次浏览会话？", "保存到本机")
        check(resume.path().is_file(), "missing session")
        yield from self.key_with_focus("Right")
        yield from self.wait(lambda: self.current(RAW+1), "leave saved item")
        win.browsing("restore")
        yield from self.decision("继续上次浏览？", "继续浏览")
        other, = [w for w in self.app.get_windows() if isinstance(w, Window) and w is not win]
        check(self.current(RAW+1), "restore replaced current window")
        self.win = other
        yield from self.wait(lambda: self.current(RAW), "restored image")
        check(not other.view.blocked and len(other.tabs) == 1, "unexpected restored state")
        self.record("restored", order=names(other.view.files), index=other.view.index, old_index=win.view.index)
        win.close()
        yield from self.wait(lambda: not win.get_visible(), "close previous window")
        yield from self.visible("resumed", RAW, "restore")

    def key_with_focus(self, key, ctrl=False):
        self.focus("Sky Gallery")
        yield from self.wait(self.win.is_active, "viewer focus")
        self.win.canvas.grab_focus()
        yield from self.key(key, ctrl=ctrl)

    def copy(self):
        win = self.win
        yield from self.key_with_focus("r")
        yield from self.wait(lambda: win.view.edits and not win.editor.busy, "rotate")
        frame = win.canvas.frame
        check((frame.width, frame.height) == (520, 800), "rotation size")
        yield from self.key_with_focus("s", ctrl=True)
        yield from self.wait(lambda: self.top("另存与压缩"), "save dialog")
        dialog = self.top("另存与压缩")
        yield from self.wait(dialog.submit.get_mapped, "copy button")
        name = dialog.name.get_text()
        target = self.album/name
        check(name == "图片 - 编辑.png" and dialog.location.get_text().endswith(r"/album-\xfe")
              and not target.exists(), "copy default or directory")
        yield from self.capture("export")
        dialog.submit.emit("clicked")
        yield from self.wait(lambda: not win.saving, "save worker")
        check(not self.top("另存与压缩"), "save refused")
        yield from self.wait(lambda: not win.pending and win.view.current == target and win.canvas.frame, "reopen")
        check(win.canvas.frame.rgba == frame.rgba and not win.view.edits, "reopened another image")
        yield from self.capture("reopened")
        self.record("copy", name=name, source=digest(self.originals[RAW]), output=digest(target),
                    pixels=sha256(win.canvas.frame.rgba).hexdigest())
        check(set(self.album.iterdir()) == {*self.originals, target}, "changed original names")
        for i, path in enumerate([*self.originals, target]):
            (self.folder/f"sample-{i}.png").write_bytes(path.read_bytes())
        after = [digest(path) for path in self.originals]
        check(after == self.sources, "changed original")
        self.record("intact", names=names(self.originals), originals=after)

    def exercise(self):
        from gallery import filenames
        from gallery.app import Window
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        self.win = self.app.get_active_window()
        yield from self.wait(lambda: len(self.win.view.files) == len(NAMES), "enumeration", 12)
        code = Path(filenames.__file__).resolve().parent
        self.record("setup", originals=self.sources, names=names(self.win.view.files),
                    modules={key: digest(code/(key+".py")) for key in MODULES})
        self.focus("Sky Gallery")
        yield from self.wait(self.win.is_active, "focus")
        self.win.canvas.grab_focus()
        for step, index in enumerate([*range(len(NAMES)), *range(len(NAMES)-2, -1, -1), 1, RAW]):
            key = "" if not step else "Left" if len(NAMES) <= step < 2*len(NAMES)-1 else "Right"
            if key:
                yield from self.key(key)
            yield from self.visible(f"move-{step:02}", index, key)
        yield from self.panels()
        yield from self.library()
        yield from self.session()
        yield from self.copy()
        self.win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    # Both byte names and the private SQLite profile belong on a native Linux filesystem.
    with TemporaryDirectory(prefix="gallery-names-") as workspace:
        root = Path(workspace).resolve()
        trial = Filenames(args.out, args.installed, profile=root)
        trial.prepare(root)
        trial.run()
