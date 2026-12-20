"""Continuous mixed-use run of the installed GTK application on a private Wayland seat."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import threading
import time

from PIL import Image

from bench_support import private_seat, screen, tree
from benchmark import matched, verify_inputs
from gtk_journey import Journey, check, digest
from large_journey import sample_block
from seat_input import Seat

HOURS = 8
TARGET = 11520
UNUSED = Path("/usr/lib/sky-gallery/modules/video.json")


def inventory(folder, name):
    check(not Path("/var/lib/pacman/db.lck").exists(), "external package transaction")
    raw = subprocess.check_output(["/usr/bin/pacman", "-Q"], env={"LC_ALL": "C"}, timeout=30)
    packages = dict(row.split(" ", 1) for row in raw.decode().splitlines() if row.startswith("sky-gallery"))
    check(len(packages) == 13 and set(packages.values()) == {packages["sky-gallery"]}, "installed batch")
    data = dict(packages=packages, log=digest(Path("/var/log/pacman.log")),
                inventory=hashlib.sha256(raw).hexdigest(), media=digest(UNUSED))
    with (folder/(name+".json")).open("x") as stream:
        json.dump(data, stream, indent=2)
    return data


def append_record(handle, **row):
    handle.write(json.dumps(dict(ns=time.monotonic_ns(), **row), separators=(",", ":"))+"\n")
    handle.flush()


class Monitor:
    """Sample independently of the UI loop. Include the age of the last GTK snapshot."""
    def __init__(self, folder):
        self.stop = threading.Event()
        self.state = {}
        self.folder = folder
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def update(self, win):
        self.state = dict(ui_ns=time.monotonic_ns(), tabs=len(win.tabs),
                          cache=win.app.cache.bytes, thumbnails=win.app.thumb_cache.bytes,
                          cache_limit=win.app.cache.limit, thumb_limit=win.app.thumb_cache.limit,
                          jobs=len(win.loader.requests)+len(win.thumbnails.loader.requests),
                          drafts=sum(len(t.edits) for t in win.tabs),
                          unused=win.app.registry.inventory.installed.get("video"),
                          selected="video" in win.app.registry.features)
        return win.alive

    def sample(self):
        start = time.monotonic()
        with (self.folder/"resources.jsonl").open("x", buffering=1) as stream:
            i = 0
            while not self.stop.is_set():
                usage = tree(os.getpid())
                now = time.monotonic()
                append_record(stream, index=i, elapsed=round(now-start, 3), manifest=digest(UNUSED), **self.state,
                              **{k: v for k, v in usage.items() if k != "ns"})
                i += 1
                self.stop.wait(max(.1, start+5*i-time.monotonic()))


class Endurance(Journey):
    def load_set(self, folder, large):
        self.photos = folder
        self.inputs = verify_inputs(folder)
        self.order = [folder/s["name"] for s in self.inputs]
        self.large = large
        self.large_set = json.loads((large/"manifest.json").read_text())
        check(set(self.large_set) == {"large.jpg", "rotated.jpg", "large.png", "large.tif"}, "large set")
        check(len({tuple(s["rgb"]) for s in self.inputs}) == len(self.inputs), "photo colors")
        self.originals = {**{p: row["sha256"] for p, row in zip(self.order, self.inputs)},
                          **{large/p: r["sha256"] for p, r in self.large_set.items()},
                          **{p: row["sha256"] for p, row in zip(self.paths, self.refs)}}
        self.check_originals()
        (self.folder/"inputs.json").write_text(json.dumps(
            dict(photos=self.inputs, large=self.large_set, edits=self.refs), ensure_ascii=False))

    def check_originals(self):
        check(all(digest(p) == expected for p, expected in self.originals.items()), "source digest changed")

    def mark(self, event, **values):
        append_record(self.journal, event=event, flips=self.flips, cycles=self.cycles, **values)

    def keypress(self, *keys):
        yield from self.wait(self.win.is_active, "main keyboard focus", 8)
        self.win.canvas.grab_focus()
        self.seat.key(*keys, pause=0, hold=.018)
        yield

    def verify_photo(self, index):
        win = self.win
        expected = self.inputs[index]["rgb"]
        yield from self.wait(lambda: win.view.index == index and not win.pending and win.canvas.frame
                             and not win.canvas.frame.info.get("preview"), "full photo", 35)
        frame = win.canvas.frame
        check((frame.width, frame.height) == (4000, 3000) and win.view.current == self.order[index]
              and list(frame.pixel(2000, 1500)[:3]) == expected, "wrong active photo")
        # Wait until a compositor capture actually contains this photo at full detail.
        deadline = time.monotonic()+6
        while time.monotonic() < deadline:
            yield
            _, rgb, contrast = screen()
            if matched(rgb, expected) and contrast >= 15:
                return rgb, contrast
        raise AssertionError(f"unexpected screen at {index}: {rgb} contrast {contrast}")

    def toggle_extra(self, enabled):
        from gallery import settings
        win = self.win
        win.manage_modules()
        dialog = win.modules_window
        yield from self.wait(lambda: dialog and dialog.is_active() and not dialog.busy, "module settings")
        dialog.stack.set_visible_child_name("management")
        control = dialog.controls["extra"][0]
        check(control.get_active() != enabled, "extra prior state")
        control.set_active(enabled)
        dialog.save.emit("clicked")
        yield from self.wait(lambda: not dialog.get_visible() or dialog.last_error, "save extra", 90)
        check(not dialog.last_error, "component failed")
        yield from self.wait(lambda: win.is_active() and not win.pending and win.canvas.frame, "refresh")
        check((self.app.registry.gate(Path("check.qoi")) is None) == enabled
              and self.app.registry.gate(Path("check.png")) is None
              and ("qoi" in settings.read()["formats"]) == enabled
              and self.app.registry.inventory.available("extra"), "component gate or persisted choice")
        self.mark("module", enabled=enabled)

    def cycle(self):
        win = self.win
        base = win.view
        # Open a fresh tab, keep the edit across a tab round-trip, then reopen a real PNG export.
        win.accept(self.paths, exact=True, force_tab=True)
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "edit input")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "edit source")
        yield from self.keypress("r")
        yield from self.wait(lambda: not win.editor.busy and win.view.edits, "rotate")
        check((win.canvas.frame.width, win.canvas.frame.height) == (640, 960), "rotation dimensions")
        draft = hashlib.sha256(win.canvas.frame.rgba).hexdigest()
        edited = win.view
        yield from self.keypress("ctrl", "Tab")
        yield from self.wait(lambda: win.view is base and not win.pending, "hidden draft")
        yield from self.keypress("ctrl", "Tab")
        yield from self.wait(lambda: win.view is edited and not win.pending, "restore tab")
        check(win.view.edits and hashlib.sha256(win.canvas.frame.rgba).hexdigest() == draft, "draft lost")
        yield from self.keypress("ctrl", "s")
        yield from self.wait(lambda: self.top("另存与压缩"), "export dialog")
        dialog = self.top("另存与压缩")
        name = f"循环-{self.cycles:04}.png"
        dialog.name.set_text(name)
        dialog.submit.emit("clicked")
        target = self.files/name
        yield from self.wait(lambda: not win.saving and not win.pending and win.canvas.frame, "reopen")
        check(win.view.current == target and not win.view.edits
              and hashlib.sha256(win.canvas.frame.rgba).hexdigest() == draft, "wrong export")
        with Image.open(target) as actual, Image.open(self.paths[0]) as original:
            expected = original.transpose(Image.Transpose.ROTATE_270).convert("RGBA")
            check(actual.convert("RGBA").tobytes() == expected.tobytes(), "independent output pixels")
        self.mark("export", digest=digest(target), pixels=draft, saved=True)
        yield from self.toggle_extra(False)
        yield from self.toggle_extra(True)
        # Include bad files in the same literal list. Never count these as successful photo flips.
        name = list(self.large_set)[self.cycles % len(self.large_set)]
        win.accept([self.large/name, self.files/"03 损坏.png", self.paths[1]], exact=True)
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "96 MP overview", 40)
        check(win.canvas.frame.info.get("tiled"), "not a large image")
        yield from self.keypress("1")
        yield from self.wait(lambda: sample_block(win.canvas), "96 MP block", 40)
        w, h = win.canvas.logical_size()
        rotated = self.large_set[name]["orientation"] == 6
        trace = [win.canvas.tiles.pixel(w//2 if rotated else w//2+i, h//2+i if rotated else h//2)[0]
                 for i in range(32)]
        check(all(v > 235 if i % 4 < 2 else v < 20 for i, v in enumerate(trace)), "large pixel mismatch")
        self.mark("large", name=name, area=win.canvas.tiles.frame.info["region"])
        yield from self.keypress("Right")
        yield from self.wait(lambda: win.view.index == 1 and not win.pending, "invalid file")
        check(not win.canvas.frame and win.prompt.get_visible() and "SG-" in win.explanation.get_text(),
              "failure not isolated")
        yield from self.keypress("Right")
        yield from self.wait(lambda: win.view.index == 2 and not win.pending and win.canvas.frame, "recover")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[1]["rgba"]), "recovery pixels")
        self.mark("damaged-recovered")
        yield from self.keypress("ctrl", "w")
        yield from self.wait(lambda: win.view is base and len(win.tabs) == 1 and not win.pending, "close tab")
        yield from self.verify_photo(base.index)
        self.check_originals()
        self.cycles += 1
        self.mark("cycle-complete")

    def exercise(self):
        from gallery.app import Window
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "GTK window")
        self.win = win = self.app.get_active_window()
        yield from self.wait(lambda: win.is_active() and not win.pending and win.canvas.frame, "startup")
        self.monitor.update(win)
        self.GLib.timeout_add(750, self.monitor.update, win)
        self.monitor.thread.start()
        self.seat.point(0, 0)
        win.accept(self.order, exact=True)
        yield from self.verify_photo(0)
        direction = 1
        self.flips = self.cycles = 0
        begin = time.monotonic()
        self.mark("begin", seconds=self.seconds, target=self.target, interval=self.interval)
        yield from self.cycle()
        while time.monotonic()-begin < self.seconds or self.flips < self.target:
            if not 0 <= win.view.index+direction < len(self.order):
                direction *= -1
            index = win.view.index+direction
            before = win.load_number
            yield from self.keypress("Right" if direction == 1 else "Left")
            rgb, contrast = yield from self.verify_photo(index)
            check(win.load_number == before+1 and len(win.tabs) == 1, "missing or duplicate navigation")
            self.flips += 1
            self.mark("flip", index=index, rgb=rgb, contrast=contrast, request=win.load_number)
            if not self.flips % self.interval:
                yield from self.cycle()
            if self.flips % 24 == 0:
                print(json.dumps({"flips": self.flips, "cycles": self.cycles, "seconds": int(time.monotonic()-begin),
                                  "cache": self.app.cache.bytes}), flush=True)
            # Keep activity distributed across the whole shift, including faster cache hits.
            due = begin+min(self.seconds, self.flips*self.seconds/self.target)
            if due > time.monotonic():
                yield from self.delay(due-time.monotonic())
        self.mark("mixed-complete", elapsed=time.monotonic()-begin)
        check(self.monitor.thread.is_alive(), "monitor exited")
        self.check_originals()
        yield from self.capture("mixed")
        if self.idle:
            yield from self.wait(lambda: self.app.cache.bytes == self.app.thumb_cache.bytes == 0
                                 and not win.loader.requests, "idle release", 85)
            yield from self.verify_photo(win.view.index)
            self.mark("released", usage=tree(os.getpid()), cache=self.app.cache.bytes)
        self.record("mixed", flips=self.flips, cycles=self.cycles, elapsed=time.monotonic()-begin,
                    kind="pilot" if self.pilot else "qualification")
        win.close()
        self.finished = True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--large", type=Path, required=True)
    parser.add_argument("--pilot", type=int, metavar="SECONDS",
                        help="Short trial only. Omit for the complete eight-hour run.")
    args = parser.parse_args()
    private_seat()
    if args.pilot is not None and not 30 <= args.pilot <= 7200:
        parser.error("pilot must be between 30 and 7200 seconds")
    case = Endurance(args.evidence, installed=True)
    case.pilot = args.pilot is not None
    case.seconds = args.pilot or HOURS*3600
    case.target = max(12, case.seconds*TARGET//(HOURS*3600))
    case.interval = 12 if case.pilot and case.seconds <= 600 else 120
    case.idle = not case.pilot or case.seconds >= 150
    case.load_set(args.photos, args.large)
    case.monitor = Monitor(case.folder)
    source = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT")
    commit = source.read_text().strip()
    before = inventory(case.folder, "packages-before")
    case.record("setup", installed=True, source=commit, pid=os.getpid(), boot=Path(
                "/proc/sys/kernel/random/boot_id").read_text().strip(), pilot=case.pilot,
                package=subprocess.check_output(["pacman", "-Q", "sky-gallery"], text=True).strip(),
                memory=Path("/proc/meminfo").read_text().splitlines()[0], processors=os.cpu_count())
    with (case.folder/"activity.jsonl").open("x", buffering=1) as case.journal, Seat() as case.seat:
        try:
            case.run()
            check(source.read_text().strip() == commit, "installed source changed")
        finally:
            case.monitor.stop.set()
            if case.monitor.thread.ident:
                case.monitor.thread.join()
    check(inventory(case.folder, "packages-after") == before, "package inventory changed")


if __name__ == "__main__":
    main()
