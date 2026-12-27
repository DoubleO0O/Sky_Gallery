"""Exercise actual Harbor, Gallery and nested Mirror through a private seat."""
import argparse
import json
from pathlib import Path
import os
import shutil
import time

from bench_support import Process
from peer_support import (DesktopTest, application, count_tabs, match, require,
                          run, screenshot_pixel, selected, wait)
from seat_input import Seat


class MirrorJourney(DesktopTest):
    def event(self, key, since=0, **values):
        self.gallery.read()
        return next((e for e in reversed(self.gallery.events) if e["event"] == key and e["ns"] >= since
                     and all(e.get(k) == v for k, v in values.items())), None)

    def painted(self, index, original, since=0):
        paint = wait(lambda: self.event("paint", since, index=index, count=20), f"paint {index} / 20")
        expected = self.rows[original]["rgb"]
        wait(lambda: match(screenshot_pixel(1440, 270), expected), f"wrong screen at {index}", 5)
        return paint["number"]

    def turn(self, key, index, order):
        start = time.monotonic_ns()
        self.seat.key(key, pause=.04)
        number = self.painted(index, order[index], start)
        self.keep_turn(start, key, index, order[index], number)

    def keep_turn(self, start, key, index, original, number):
        pixel = screenshot_pixel(1440, 270)
        require(match(pixel, self.rows[original]["rgb"]), "changed before recording turn")
        self.turns.append(dict(start=start, end=time.monotonic_ns(), key=key, index=index,
                               original=original, number=number, pixel=pixel))

    def traverse(self, initial, order, label):
        for i in range(initial-1, -1, -1):
            self.turn("Left", i, order)
        self.boundary("Left", order[0])
        for i in range(1, 20):
            self.turn("Right", i, order)
        self.boundary("Right", order[-1])
        for i in range(18, 5, -1):
            self.turn("Left", i, order)
        self.record(label, actual_order=order, at=6, both_boundaries=True)

    def boundary(self, key, original):
        start = time.monotonic_ns()
        self.seat.key(key, pause=.23)
        require(not self.event("request", start), "escaped selection")
        self.keep_turn(start, key, 0 if key == "Left" else 19, original, None)

    def selected_row(self, index):
        row = selected(self.harbor, True)
        path = self.paths[index]
        return row[:2] == [path.name, str(path.parent)]

    def focused_photo(self):
        labels = selected(self.harbor, True)
        return next((i for i, path in enumerate(self.paths)
                     if labels[:2] == [path.name, str(path.parent)]), None)

    def follow(self):
        key = self.seat.key
        start = time.monotonic_ns()
        key("ctrl", "g", pause=.55)
        key("Tab")
        key("Return", pause=.35)
        wait(lambda: self.event("follow", start, active=True), "Harbor consent")
        key("alt", "1", pause=.35)
        key("Home", pause=.24)
        wait(lambda: self.selected_row(0), "first focused Harbor row")
        self.capture("03-follow")
        expected = [*range(1, 19), *range(17, 5, -1)]
        received = []
        start = time.monotonic_ns()
        for n, index in enumerate(expected):
            begin = time.monotonic_ns()
            direction = "Down" if n < 18 else "Up"
            key(direction, pause=.045)
            wait(lambda: self.focused_photo() == index, f"Harbor focused row {index}", 3)
            focused = self.focused_photo()
            require(focused == index, "Harbor lost focus during input")
            self.focus.append(dict(start=begin, key=direction, selected=focused, observed=time.monotonic_ns()))
            ack = wait(lambda: self.event("peer", begin, index=index), f"Gallery receipt {index}", 3)
            received.append([n, index, begin, ack["serial"], ack["ns"]])
            (self.out/"receipts.json").write_text(json.dumps(received))
        seq = [record[3] for record in received]
        require(len(seq) == 30 and seq == sorted(set(seq)), "selection delivery")
        number = self.painted(6, 6, received[-1][2])
        time.sleep(.85)
        last = self.event("paint", start)
        require(last["number"] == number and last["index"] == 6 and self.selected_row(6),
                "late paint or focus loss")
        require(match(screenshot_pixel(1440, 270), self.rows[6]["rgb"]), "late wrong picture")
        self.record("thirty-directions", actual=[r[1] for r in received], final=6, focus="Harbor")
        self.capture("04-final")
        key("alt", "2", pause=.35)
        key("ctrl", "g")
        wait(lambda: self.event("follow", start, active=False), "detach")
        self.turn("Right", 7, list(range(20)))
        self.turn("Left", 6, list(range(20)))
        key("alt", "1", pause=.28)
        require(self.selected_row(6), "Gallery changed Harbor selection")
        key("alt", "2", pause=.28)
        self.record("cross-slot", returned=True, harbor_index=6)

    def present(self):
        key = self.seat.key
        m = self.mirror()
        log_path = self.out/"mirror.log"
        wait(lambda: "[Output] resized to 1920x1080" in log_path.read_text(), "outer output ready")
        key("alt", "g", pause=.35)
        wait(lambda: "layout set to Grid" in log_path.read_text(), "Mirror grid layout")
        h = self.start("harbor", ["/usr/bin/sky-harbor", "--file-manager", "--new-window", "--", str(self.photos)])
        self.harbor = wait(lambda: application(h.pid), "Harbor application")
        wait(lambda: count_tabs(self.harbor) == 1, "Harbor tab")
        time.sleep(.5)
        key("ctrl", "f", pause=.22)
        for c in "picked":
            key(c, pause=.04)
        key("Return", pause=.9)
        key("Tab")
        key("Down")
        wait(lambda: self.selected_row(0), "search result")
        key("ctrl", "a")
        key("ctrl", "c", pause=.32)
        self.capture("01-filtered")
        command = ["env", "WAYLAND_DISPLAY="+self.env["WAYLAND_DISPLAY"], "GTK_A11Y=atspi",
                   self.viewer, "--", self.paths[6]]
        self.gallery = Process(command, self.log("gallery"))
        self.children.append(self.gallery.proc)
        wait(lambda: self.event("paint"), "initial Gallery")
        wait(lambda: self.event("scan_end", index=3, count=15), "initial directory")
        wait(lambda: match(screenshot_pixel(1440, 270), self.rows[6]["rgb"]), "initial photograph")
        opening = dict(pixel=screenshot_pixel(1440, 270), observed=time.monotonic_ns())
        require(match(opening["pixel"], self.rows[6]["rgb"]), "changed before importing selection")
        key("ctrl", "v")
        wait(lambda: self.event("selection", count=20, index=6), "ordered file transfer")
        self.painted(6, 6)
        self.capture("02-anchored")
        log = (self.out/"mirror.log").read_text()
        require(all(marker in log for marker in ("layout set to Grid", "Assigned window 1 to workspace 0, slot 0",
                                                   "Assigned window 2 to workspace 0, slot 1")), "slot mapping")
        self.record("selection", source="Harbor", count=20, anchor=6, order="filename")
        self.follow()
        self.traverse(6, list(range(20)), "harbor-order")
        begin = time.monotonic_ns()
        key("ctrl", "d")
        ordered = sorted(range(20), key=lambda i: self.rows[i]["date"], reverse=True)
        anchor = ordered.index(6)
        wait(lambda: self.event("ordered", begin, count=20, index=anchor, unknown=0), "capture order", 50)
        self.traverse(anchor, ordered, "gallery-capture-order")
        self.turn("Right", 7, ordered)
        self.turn("Left", 6, ordered)
        self.capture("05-sorted")
        target = self.paths[ordered[6]]
        for iteration in (1, 2):
            begin = time.monotonic_ns()
            key("ctrl", "j")
            wait(lambda: self.event("reveal", begin, accepted=True), "ShowItems reply")
            wait(lambda: selected(self.harbor, False)[:1] == [target.name], "revealed file")
            tabs = count_tabs(self.harbor)
            require(tabs == 2, "original folder tab not reused")
            self.record("reveal", attempt=iteration, tabs=tabs, actual=ordered[6])
            key("alt", "2", pause=.3)
        self.capture("06-reused")
        self.unchanged()
        key("ctrl", "w", pause=.4)
        require(self.gallery.proc.wait(timeout=8) == 0, "application close")
        key("alt", "1", pause=.22)
        key("ctrl", "q", pause=.35)
        require(h.wait(timeout=8) == 0, "Harbor close")
        run("swaymsg", "-q", f"[pid={m.pid}] kill")
        require(m.wait(timeout=10) == 0, "Mirror close")
        self.unchanged()
        for path in self.paths:
            # These are the thirty generated test photographs only.
            target = self.out/"inputs"/path.relative_to(self.photos)
            target.parent.mkdir(parents=True, exist_ok=True)
            with path.open("rb") as source, target.open("xb") as copy:
                shutil.copyfileobj(source, copy)
        with (self.out/"navigation.json").open("x") as file:
            json.dump(dict(opened=opening, turns=self.turns, focus=self.focus), file)
        self.record("finished", status=0, preserved=30)

    def run(self):
        self.gallery = None
        self.turns, self.focus = [], []
        try:
            with Seat() as self.seat:
                self.present()
        except BaseException:
            self.capture("unexpected")
            raise
        finally:
            if self.gallery:
                self.gallery.stopping.set()
                self.gallery.thread.join(timeout=2)
                os.close(self.gallery.fd)
                (self.out/"viewer.json").write_text(json.dumps(self.gallery.events))
            self.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    MirrorJourney(args.output, args.installed).run()
