"""Follow a mixed command-line selection through GTK navigation and a real batch rename."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image

from gtk_journey import Journey, check, digest

MODULES = ("app", "atomic", "canvas", "edit_ui", "engine", "filenames", "formats", "gtk",
           "instance", "library_ui", "loader", "metrics", "model", "modules", "storage", "worker")
NAMES = ("20 山谷 #2.PNG", "10 云海 %.png", "30 未选.png", "旅行短片.AVI", "说明.txt")
TARGETS = ("已选-001.PNG", "已选-002.png")
COLORS = ((34, 142, 168), (208, 103, 54), (93, 177, 81))
PACKAGES = ("sky-gallery", "sky-gallery-raster", "sky-gallery-editor")


def installation():
    """Read the actual application files, including the two enabled package probes."""
    from gallery import app
    from gallery.engine import binary

    root = Path(app.__file__).resolve().parent
    modules = {name: digest(root/(name+".py")) for name in MODULES}
    if binary() != "/usr/bin/sky-gallery":
        return dict(modules=modules)
    check(root == Path("/usr/lib/sky-gallery/gallery"), "uninstalled GTK code")
    files = [Path(binary()), *(root.parent/"modules"/(module+ext)
                               for module in ("raster", "editor") for ext in (".json", ".png"))]
    versions = subprocess.check_output(["pacman", "-Q", *PACKAGES], timeout=10, text=True).splitlines()
    owners = subprocess.check_output(["pacman", "-Qoq", *files], timeout=10, text=True).splitlines()
    check(len(owners) == len(files) and len(versions) == len(PACKAGES), "package ownership")
    return dict(modules=modules, versions=versions, files={p.name: [owner, digest(p)]
                                                         for p, owner in zip(files, owners, strict=True)})


def names(paths):
    return [path.name for path in paths]


def report(batch):
    text = batch.report.get_buffer()
    return [line.rstrip() for line in text.get_text(*text.get_bounds(), False).splitlines()]


class Selection(Journey):
    def prepare(self, root):
        # Import only after Journey selects the installed or the development package.
        from tools.probes import video

        self.album = root/"混合选择"
        self.album.mkdir(mode=0o700)
        self.entries = [self.album/name for name in NAMES]
        self.targets = [self.album/name for name in TARGETS]
        self.frames = []
        for path, color in zip(self.entries[:3], COLORS, strict=True):
            photo = Image.new("RGB", (800, 520), color)
            photo.paste((29, 43, 62), (30, 17, 152, 49))
            photo.paste((253, 220, 136), (724, 447, 770, 492))
            photo.save(path)
            self.frames.append(photo.convert("RGBA").tobytes())
        self.entries[3].write_bytes(video())
        self.entries[4].write_text("这份文档没有参与图片重命名。\n", encoding="utf-8")
        self.paths = [self.entries[i] for i in (3, 0, 4, 0, 1, 3, 1)]
        self.before = self.snapshot("before", self.entries)
        self.build = installation()

    def snapshot(self, stage, paths):
        from gallery.engine import identity

        check(set(self.album.iterdir()) == set(paths), "unexpected album entries")
        dest = self.folder/stage
        dest.mkdir(mode=0o700)
        rows = []
        for path in paths:
            stat = path.lstat()
            check(path.is_file() and not path.is_symlink() and stat.st_nlink == 1, "unexpected file type")
            copy = dest/path.name
            copy.write_bytes(path.read_bytes())
            check(identity(path.lstat()) == identity(stat), "file changed during snapshot")
            rows.append(dict(name=path.name, stamp=list(identity(stat)), sha256=digest(copy)))
        return rows

    def focus_viewer(self):
        self.focus("Sky Gallery")
        yield from self.wait(self.win.is_active, "viewer focus")
        self.win.canvas.grab_focus()

    def visible(self, label, paths, index, color, key=""):
        win = self.win
        if key:
            yield from self.key(key)
        path = paths[index]
        yield from self.wait(lambda: not win.pending and win.view.current == path and win.canvas.frame
                             and not win.canvas.frame.info.get("preview"), label)
        yield from self.wait(lambda: not win.toast.get_visible(), "unobscured "+label, 10)
        frame = win.canvas.frame
        check(win.view.files == paths and win.view.index == index and win.tabs == [win.view]
              and win.title_text.get_text() == path.name and win.get_title() == path.name+" — Sky Gallery"
              and frame.rgba == self.frames[color] and digest(path) == self.before[color]["sha256"]
              and win.view.stamps[path] == ",".join(map(str, frame.identity)), "wrong photo "+label)
        yield from self.capture(label)
        self.record(label+"-image", key=key, files=names(win.view.files), index=win.view.index,
                    title=win.get_title(), position=win.position.get_text(), request=win.load_number,
                    source=digest(path), pixels=sha256(frame.rgba).hexdigest(), stamp=list(frame.identity))

    def rename(self):
        win = self.win
        yield from self.key("b", ctrl=True)
        yield from self.wait(lambda: self.top("批量处理"), "Ctrl+B")
        batch = self.top("批量处理")
        yield from self.wait(batch.preview.get_mapped, "batch controls")
        check(batch.inputs == self.entries[:2], "wrong batch inputs")
        batch.mode.set_selected(1)
        batch.prefix.set_text("已选-")
        check(not batch.run.get_sensitive(), "missing preview guard")
        batch.preview.emit("clicked")
        yield from self.wait(lambda: not batch.busy, "rename preview")
        check(batch.operation == "rename" and batch.run.get_sensitive() and len(batch.plan) == 2
              and all(r.source == p and r.target == t and not r.conflict and list(r.expected) == old["stamp"]
                      for r, p, t, old in zip(batch.plan, self.entries[:2], self.targets, self.before[:2],
                                              strict=True)), "rename would leave the original selection")
        yield from self.capture("preview")
        self.record("plan", action="Ctrl+B", mode=batch.mode.get_selected_item().get_string(),
                    inputs=names(batch.inputs), rows=report(batch), summary=batch.summary.get_text(),
                    expected=[list(r.expected) for r in batch.plan])
        batch.run.emit("clicked")
        title = "按预览改名？"
        yield from self.wait(lambda: self.top(title), "review rename")
        question = self.top(title)
        confirm = question.get_child().get_last_child().get_last_child()
        yield from self.wait(confirm.get_mapped, "rename confirmation")
        check(confirm.has_css_class("destructive-action") and confirm.get_label() == "确认重命名"
              and not batch.busy and not self.app.writing and set(self.album.iterdir()) == set(self.entries)
              and [digest(p) for p in self.entries] == [row["sha256"] for row in self.before],
              "files changed before confirmation")
        yield from self.capture("confirmation")
        self.record("consent", title=question.get_title(), button=confirm.get_label(),
                    before=[digest(p) for p in self.entries])
        confirm.emit("clicked")
        yield from self.wait(lambda: not batch.busy and not self.top(title) and not win.pending,
                             "rename completion")
        check([r.status for r in batch.results] == ["成功", "成功"] and not self.app.writing
              and not win.saving and win.view.files == self.targets, "incomplete batch")
        yield from self.capture("result")
        self.record("results", rows=report(batch), summary=batch.summary.get_text(),
                    outcomes=[[r.row.source.name, r.row.target.name, r.status, r.code, r.stamp]
                              for r in batch.results])
        batch.dismiss.emit("clicked")
        yield from self.wait(lambda: not self.top("批量处理"), "close batch")
        yield from self.focus_viewer()

    def exercise(self):
        from gallery.app import Window
        from gallery.engine import decode

        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "main window")
        self.win = win = self.app.get_active_window()
        yield from self.focus_viewer()
        self.record("setup", argv=names(self.paths), before=self.before, build=self.build,
                    notice=win.toast.get_text())
        yield from self.visible("first", self.entries[:2], 0, 0)
        yield from self.visible("next", self.entries[:2], 1, 1, "Right")
        yield from self.visible("back", self.entries[:2], 0, 0, "Left")
        yield from self.rename()
        yield from self.visible("renamed", self.targets, 0, 0)
        reopen = self.targets[::-1]
        self.app.open_paths(reopen)
        yield from self.visible("reopened", reopen, 0, 1)
        yield from self.visible("forward", reopen, 1, 0, "Right")
        yield from self.visible("return", reopen, 0, 1, "Left")
        only = [self.entries[3], self.targets[1], self.entries[4], self.targets[1]]
        self.app.open_paths(only)
        self.record("single", inputs=names(only), notice=win.toast.get_text())
        yield from self.visible("one", self.targets[1:], 0, 1)
        for key, notice in (("Left", "已经是第一张"), ("Right", "已经是最后一张")):
            yield from self.key(key)
            yield from self.wait(lambda: win.toast.get_visible() and win.toast.get_text() == notice, key, 6)
            check(win.view.files == self.targets[1:] and win.canvas.frame.rgba == self.frames[1],
                  "one remaining image was expanded")
            self.record("boundary-"+key, notice=win.toast.get_text(), files=names(win.view.files),
                        index=win.view.index, request=win.load_number)
        outputs = self.targets+self.entries[2:]
        reopened = [decode(p, kind="png").rgba for p in outputs[:3]]
        check(reopened == self.frames, "changed image pixels")
        after = self.snapshot("after", outputs)
        check(after[2:] == self.before[2:] and all(
            row["stamp"][:4] == old["stamp"][:4] and row["sha256"] == old["sha256"]
            for row, old in zip(after, self.before, strict=True)), "unexpected source change")
        self.record("intact", after=after, pixels=[sha256(b).hexdigest() for b in reopened],
                    build=installation())
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="gallery-selection-") as private:
        root = Path(private).resolve()
        read, write = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        os.environ["SKY_GALLERY_COUNTER_FD"] = str(write)
        with os.fdopen(read, "rb") as counters:
            try:
                trial = Selection(args.out, args.installed, profile=root)
                trial.prepare(root)
                trial.run()
            finally:
                os.close(write)
            (trial.folder/"counters.jsonl").write_bytes(counters.read())
