"""Check playback, page and archive order, view lock and comparison on GTK."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import time
import zipfile

from PIL import Image
from gtk_journey import Journey, check


COLORS = [(41, 134, 211), (219, 58, 79), (83, 175, 124)]


def generate(root):
    samples = []
    frames = [Image.new("RGB", (96, 64), color) for color in COLORS]
    for fmt, suffix in [("GIF", "gif"), ("PNG", "apng"), ("WEBP", "webp"), ("TIFF", "tif")]:
        path = root/("多帧-" + fmt+"."+suffix)
        opts = dict(save_all=True, append_images=frames[1:])
        if fmt != "TIFF":
            opts.update(loop=2, duration=[100, 200, 300])
        if fmt == "WEBP":
            opts.update(lossless=True)
        frames[0].save(path, format=fmt, **opts)
        samples.append((fmt, path, {"GIF": 3, "PNG": 2, "WEBP": 2, "TIFF": 0}[fmt]))
    path = root/"归档.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for number, frame in enumerate(frames):
            buf = BytesIO()
            frame.save(buf, format="PNG")
            archive.writestr(f"目录/{number}.png", buf.getvalue())
    samples.append(("ZIP", path, 0))
    return samples


class Motion(Journey):
    matrix = None

    def exercise(self):
        from gallery.app import Window
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame is not None, "start")
        self.focus("Sky Gallery")
        yield from self.wait(win.is_active, "active")
        yield from self.key("1")
        yield from self.key("l")
        yield from self.wait(lambda: win.view.lock, "locked")
        win.canvas.set_zoom(2)
        win.view.dx, win.view.dy = 48, -12
        yield from self.key("Right")
        yield from self.wait(lambda: win.view.index == 1 and not win.pending, "locked next")
        check((win.view.zoom, win.view.dx, win.view.dy) == (2, 48, -12), "inspection reset")
        yield from self.key("c")
        yield from self.wait(lambda: win.reference.view and win.view.index == 0 and not win.pending, "pair")
        win.canvas.set_zoom(1.5)
        yield from self.delay(.22)
        check(win.reference.view.zoom == 1.5, "unsynced reference")
        check(win.reference.canvas.frame.pixel(480, 320) == tuple(self.refs[1]["rgba"]), "reference content")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "primary content")
        win.reference.canvas.set_zoom(1)
        check(win.view.zoom == 1, "reverse zoom")
        win.reference.link.set_active(False)
        win.canvas.set_zoom(.75)
        check(win.reference.view.zoom == 1, "unlinked zoom changed")
        yield from self.capture("01-compare")
        win.reference.close()
        win.settings["slide_seconds"] = 1
        yield from self.key("F5")
        yield from self.wait(lambda: win.view.index == 1 and not win.pending, "slideshow")
        yield from self.wait(lambda: not win.playback.showing, "slideshow stopped")
        self.record("lock-compare-slideshow", final=win.view.index)
        samples = generate(self.files)
        if self.matrix:
            matrix = json.loads((self.matrix/"manifest.json").read_text())
            for name, entry in matrix.items():
                if name in ("F2-07-1", "F4-08-1", "F5-02-1", "F5-03-1", "F5-04-1", "F5-05-1"):
                    samples.append((entry["name"], self.matrix/name/("valid."+entry["suffix"]),
                                    entry.get("plays", 0)))
        original = win.canvas.display
        observed = []

        def track(frame):
            original(frame)
            if frame:
                observed.append((frame.info["part"], frame.pixel(48, 32), time.monotonic(),
                                 frame.info["delay"]))
        win.canvas.display = track

        for name, path, plays in samples:
            observed.clear()
            win.accept([path], exact=True)
            yield from self.wait(lambda: not win.pending, name+" opened")
            check(win.canvas.frame is not None, name+" decode "+win.explanation.get_text())
            check(win.playback.strip.get_visible(), name+" controls")
            if plays:
                yield from self.wait(lambda: not win.playback.active, name+" natural end", 65)
                check([line[0] for line in observed] == [0, 1, 2]*plays, name+" repetition")
                for a, b in zip(observed, observed[1:]):
                    check((b[2]-a[2])*1000 + 5 >= a[3], name+" duration")
                check([r[3] for r in observed] == [100, 200, 300]*plays, name+" durations")
            else:
                for part in (1, 2):
                    yield from self.key("Page_Down")
                    yield from self.wait(lambda: win.view.part == part, name+" forward page")
            for index, color, *_ in observed:
                check(max(abs(a-b) for a,b in zip(color, COLORS[index])) <= 2, name+" frame pixels")
            self.record(name, order=[v[0] for v in observed], delays=[v[3] for v in observed],
                        rendered_ms=[round(1000*(v[2]-observed[0][2]), 1) for v in observed])
            yield from self.key("Page_Up")
            yield from self.wait(lambda: win.view.part == 1, name+" step back")
            yield from self.delay(.45)
            check(win.view.part == 1 and not win.playback.active, name+" pause")
            if name in ("GIF", "ZIP", "多页PDF"):
                yield from self.capture("page-"+name)
            if plays:
                win.playback.toggle()
                yield from self.wait(lambda: win.view.part == 2, name+" resume")
                if win.playback.active:
                    win.playback.toggle()
                before = len(observed)
                yield from self.delay(.4)
                check(len(observed) == before, name+" paused frame advanced")
            if name == "GIF":
                win.playback.toggle()
                win.accept([self.paths[0]], exact=True)
                yield from self.wait(lambda: not win.pending, "late decoder")
                yield from self.delay(.6)
                check(win.canvas.frame.pixel(480,320) == tuple(self.refs[0]["rgba"]), "late frame displayed")
        win.canvas.display = original
        win.close()
        self.finished = True


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("evidence", type=Path)
    p.add_argument("--matrix", type=Path)
    p.add_argument("--installed", action="store_true")
    args = p.parse_args()
    test = Motion(args.evidence, args.installed)
    test.matrix = args.matrix
    test.run()
