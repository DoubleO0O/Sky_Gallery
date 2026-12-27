"""Verify 96 MP colour, true 1:1 detail, reclamation and source identity on Wayland."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import threading

from PIL import Image

from bench_support import private_seat, tree
from gtk_journey import Journey, check, digest


def memory_events():
    cg = Path("/proc/self/cgroup").read_text().strip().split("::", 1)[1]
    root = Path("/sys/fs/cgroup")/cg.lstrip("/")
    values = {name: int(value) for name, value in
              (line.split() for line in (root/"memory.events").read_text().splitlines())}
    for name in ("current", "high", "max", "peak"):
        values["bytes_"+name] = (root/("memory."+name)).read_text().strip()
    return values


def sample_block(canvas):
    tile = canvas.tiles.frame
    return bool(tile and not canvas.tiles.request and tile.info["region"][-1] == 1
                and tile.identity == canvas.frame.identity)


def screen_pixel(canvas, win, image, x, y):
    success, bounds = canvas.compute_bounds(win)
    check(success, "canvas bounds")
    ox, oy, scale = canvas.geometry()
    sx = int(bounds.get_x()+round(ox)+(x+.5)*scale)
    sy = int(bounds.get_y()+round(oy)+(y+.5)*scale)
    return image.getpixel((sx, sy))[:3]


class Large(Journey):
    def verify_screen(self, win, name, orientation, quadrant=None):
        canvas = win.canvas
        yield from self.capture(name)
        with Image.open(self.folder/(name+".png")) as image:
            check(image.size == (1920, 1080), "display mode")
            w, h = canvas.logical_size()
            if quadrant is None:
                points = [(w//2+i, h//2) if orientation == 1 else (w//2, h//2+i)
                          for i in range(-60, 60)]
                strip = [screen_pixel(canvas, win, image, x, y)[0] for x, y in points]
                check(statistics.pstdev(strip) > 110, "native contrast not visible")
                check(all((value > 200) == (i % 4 < 2) for i, value in enumerate(strip)),
                      "wrong pixel phase or orientation")
                self.record("screen-lines", name=name, contrast=round(statistics.pstdev(strip), 2),
                            samples=len(strip), orientation=orientation)
            else:
                color = screen_pixel(canvas, win, image, w//4, h//4)
                check(max(abs(c-r) for c, r in zip(color, quadrant)) <= 4, "wrong visible quadrant")
                self.record("screen-color", name=name, rgb=color, expected=quadrant)

    def exercise(self):
        from gallery.app import Window
        from gallery.gtk import Gio
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        canvas = win.canvas
        yield from self.wait(lambda: canvas.frame, "initial pixels")
        yield from self.wait(win.is_active, "active")
        inputs = json.loads((self.photos/"manifest.json").read_text())
        check(set(inputs) == {"large.jpg", "large.png", "large.tif", "rotated.jpg"}, "input list")
        for index, (name, info) in enumerate(inputs.items()):
            path = self.photos/name
            check(digest(path) == info["sha256"], "input digest")
            win.accept([path], exact=True)
            yield from self.wait(lambda: not win.pending, "overview")
            overview = canvas.frame
            check(overview and overview.info.get("tiled") and max(overview.width, overview.height) <= 2304,
                  "bounded overview " + name + " " + win.explanation.get_text())
            ori = info["orientation"]
            w, h = canvas.logical_size()
            check((w, h) == ((12000, 8000) if ori == 1 else (8000, 12000)), "oriented dimensions")
            check(not win.editor.ready() and "分块" in win.toast.get_text(), "unsafe preview edit")
            self.record("overview", name=name, digest=info["sha256"], size=(w, h),
                        overview=(overview.width, overview.height), route=overview.info["route"])
            if index == 0:
                win.show_histogram()
                yield from self.wait(lambda: win.inspector.bins, "overview histogram")
                check("概览" in win.inspector.graph_caption.get_text(), "unlabelled histogram")
                yield from self.capture("histogram")
                win.show_side(None)
                yield from self.delay(.4)
            yield from self.key("1")
            yield from self.wait(lambda: sample_block(canvas), "native viewport " + name)
            check(canvas.scale() == 1, "native scale")
            check(canvas.tiles.frame.width*canvas.tiles.frame.height <= 12_000_000, "oversize viewport")
            ox, oy, _ = canvas.geometry()
            win.pixel(round(ox)+w//2+.5, round(oy)+h//2+.5)
            check(f"{w//2}, {h//2}" in win.pixel_text.get_text(), "pixel coordinates")
            yield from self.verify_screen(win, f"native-{index}", ori)
            canvas.begin_drag(None, 300, 200)
            canvas.move_drag(None, -w//4, -h//4)
            yield from self.delay(.12)
            canvas.move_drag(None, w//4, h//4)
            canvas.end_drag(None, w//4, h//4)
            yield from self.wait(lambda: sample_block(canvas) and canvas.tiles.pixel(w//4, h//4), "drag")
            expected = info["colors"][0 if ori == 1 else 2]
            yield from self.verify_screen(win, f"pan-{index}", ori, expected)
            check(digest(path) == info["sha256"], "changed input")
            self.record("viewport", name=name, region=canvas.tiles.frame.info["region"],
                        bytes=self.app.cache.bytes, limit=self.app.cache.limit)
        win.reference.toggle()
        yield from self.wait(lambda: sample_block(win.reference.canvas) and sample_block(canvas), "pair")
        canvas.set_zoom(1.5)
        yield from self.wait(lambda: sample_block(win.reference.canvas) and sample_block(canvas)
                             and win.reference.canvas.scale() == 1.5, "linked viewports")
        yield from self.capture("pair")
        win.reference.close()
        self.app.monitor.emit("low-memory-warning", Gio.MemoryMonitorWarningLevel.CRITICAL)
        check(not self.app.cache.bytes and not self.app.thumb_cache.bytes and not canvas.tiles.frame
              and not canvas.tiles.request and not win.reference.canvas.tiles.frame, "pressure purge")
        self.record("injected-gio-warning", overview_preserved=canvas.frame is overview)
        canvas.set_zoom(1.0)
        yield from self.wait(lambda: sample_block(canvas), "recovered viewport")
        yield from self.verify_screen(win, "recovered", ori, expected)
        # Replace only our own disposable copy with a differently oriented version.
        local = self.files/"同名副本.jpg"
        shutil.copyfile(self.photos/"large.jpg", local)
        win.accept([local], exact=True)
        yield from self.wait(lambda: canvas.frame and not win.pending, "disposable preview")
        changed = self.files/"替换件.jpg"
        shutil.copyfile(self.photos/"rotated.jpg", changed)
        os.replace(changed, local)
        canvas.set_zoom(1)
        yield from self.wait(lambda: not canvas.tiles.request and "文件已变化" in win.toast.get_text(),
                             "replacement refused")
        check(not canvas.tiles.frame, "replacement leaked into old image")
        self.record("changed-source-refused", original_view=True)
        win.accept([self.photos/"large.png", self.paths[0]], exact=True)
        yield from self.wait(lambda: canvas.frame and not win.pending, "cancel preview")
        canvas.set_zoom(1)
        yield from self.wait(lambda: canvas.tiles in win.loader.requests, "region in flight")
        win.navigate(1)
        yield from self.wait(lambda: canvas.frame and not win.pending, "next")
        yield from self.delay(1.2)
        check(not canvas.tiles.frame and not canvas.tiles.request and win.view.current == self.paths[0]
              and canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "late block")
        yield from self.capture("latest")
        self.record("cancelled", recovered=True)
        if self.idle:
            check(self.app.cache.bytes, "empty before idle")
            yield from self.wait(lambda: not self.app.cache.bytes and not self.app.thumb_cache.bytes
                                 and not win.loader.requests, "idle reclamation", 85)
            check(canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "lost visible image")
            self.record("idle", cache_bytes=self.app.cache.bytes, tasks=len(win.loader.requests))
        check(all(digest(self.photos/name) == item["sha256"] for name, item in inputs.items()),
              "input integrity")
        win.close()
        self.finished = True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--installed", action="store_true")
    parser.add_argument("--idle", action="store_true")
    parser.add_argument("--pressure", action="store_true")
    args = parser.parse_args()
    private_seat()
    case = Large(args.evidence, args.installed)
    case.photos, case.idle = args.photos, args.idle
    commit = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip() if args.installed else None
    case.record("setup", installed=args.installed, source=commit, idle=args.idle,
                pressure=args.pressure)
    before = memory_events()
    stop = threading.Event()
    samples = []

    def monitor():
        while not stop.is_set():
            samples.append(tree(os.getpid()))
            stop.wait(.1)

    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    try:
        case.run()
    finally:
        stop.set()
        thread.join()
        (case.folder/"resources.json").write_text(json.dumps(samples))
        after = memory_events()
        peak = max(s["rss"] for s in samples)
        case.record("resources", before=before, after=after, peak_tree_rss=peak, samples=len(samples))
    check(peak < 1536 << 20 and after["oom_kill"] == before["oom_kill"], "excessive memory")
    if args.pressure:
        check(after["high"] > before["high"] and int(after["bytes_high"]) <= 512 << 20,
              "memory.high did not actually throttle")
    case.record("verified", inputs=4, unchanged=True)


if __name__ == "__main__":
    main()
