"""Exercise the installed viewer with real, easily confused Harbor search rows."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import time

from bench_support import Process
from peer_journey import MirrorJourney
from peer_support import (Atspi, application, count_tabs, match, nodes, require, run,
                          screenshot_pixel, selected, wait)


# All eight files share a folder and stem. The two columns are raw filename
# bytes and the printed Harbor r14 row. They are never decoded from each other.
CASES = {
    1: (b"\n", r"\n"), 3: (b"\\n", r"\\n"),
    5: (b"\xff", r"\xFF"), 7: (b"\\xFF", r"\\xFF"),
    9: (b"%FF", "%FF"), 11: (b"%0A", "%0A"),
    13: ("\u200b".encode(), r"\u{200B}"), 15: (b"\\u{200B}", r"\\u{200B}"),
}
MODULES = ("app", "desktop", "exchange", "harbor_observer", "session_bus", "filenames")


def modules():
    folder = Path("/usr/lib/sky-gallery/gallery")
    return {key: sha256((folder/(key+".py")).read_bytes()).hexdigest() for key in MODULES}


class NamesJourney(MirrorJourney):
    def prepare(self):
        self.archive_names = [p.relative_to(self.photos) for p in self.paths]
        self.labels = [p.name for p in self.paths]
        for index, (raw, label) in CASES.items():
            source = self.paths[index]
            target = source.with_name("picked-02-"+os.fsdecode(raw)+".jpg")
            require(not os.path.lexists(target), "unexpected existing fixture")
            self.paths[index] = source.rename(target)
            self.labels[index] = "picked-02-"+label+".jpg"
        # Harbor sorts files by their lowercased visible name, then the raw path.
        self.order = sorted(range(20), key=lambda i: (self.labels[i].lower(), os.fsencode(self.paths[i])))
        self.record("prepared", originals=self.originals(), modules=modules())

    def originals(self):
        self.unchanged()
        require(set(self.photos.glob("*/*")) == set(self.paths), "unexpected files in test folders")
        return [[os.fsencode(p.name).hex(), sha256(p.read_bytes()).hexdigest()] for p in self.paths]

    def row(self, index):
        labels = selected(self.harbor, True)[:2]
        if labels == [self.labels[index], str(self.paths[index].parent)]:
            # Record only the two observed synthetic labels, omitting the run path.
            return [labels[0], labels[1].rsplit("/", 1)[-1]]
        return None

    def search(self, query, first):
        key = self.seat.key
        key("ctrl", "f", pause=.25)
        for char in query:
            key(char, pause=.04)
        key("Return", pause=.9)
        key("Tab")
        key("Down")
        return wait(lambda: self.row(first), "focused "+query+" row")

    def shot(self, name, index, **details):
        first = self.row(index)
        require(first, "Harbor lost focus before screenshot")
        path = self.out/(name+".png")
        run("grim", "-l", "1", str(path))
        pixel = screenshot_pixel(1440, 270)
        last = self.row(index)
        require(first == last, "focused row changed during capture")
        self.record(name, before=first, after=last, pixel=pixel,
                    screenshot=sha256(path.read_bytes()).hexdigest(), **details)

    def step(self, n, position):
        index = self.order[position]
        direction = "Down" if n <= 19 else "Up"
        start = time.monotonic_ns()
        self.seat.key(direction, pause=.05)
        wait(lambda: self.row(index), f"focused row {position}")
        observed = time.monotonic_ns()
        receipt = wait(lambda: self.event("peer", start, index=position), f"receipt {position}")
        number = self.painted(position, index, start)
        self.shot(f"key-{n:02}", index, key=direction, start=start, observed=observed,
                  position=position, serial=receipt["serial"], received=receipt["ns"], number=number)

    def outside(self):
        start = time.monotonic_ns()
        self.search("unused", 20)
        self.seat.key("Down")
        wait(lambda: self.row(21), "second excluded photograph")
        notice = "所选图片不在本次列表中，保留当前图片"

        def visible():
            return next((obj.get_name() for obj in nodes(self.viewer_app)
                         if obj.get_role() == Atspi.Role.LABEL and obj.get_name() == notice
                         and obj.get_state_set().contains(Atspi.StateType.SHOWING)), None)

        message = wait(visible, "out-of-selection notification", 4)
        seen = time.monotonic_ns()
        time.sleep(.9)
        require(not self.event("request", start) and not self.event("peer", start)
                and match(screenshot_pixel(1440, 270), self.rows[self.order[8]]["rgb"]),
                "outside row changed the photograph")
        self.shot("outside", 21, start=start, observed=seen, notice=message)

    def present(self):
        self.prepare()
        key = self.seat.key
        mirror = self.mirror()
        log = self.out/"mirror.log"
        wait(lambda: "[Output] resized to 1920x1080" in log.read_text(), "Mirror output")
        key("alt", "g", pause=.35)
        wait(lambda: "layout set to Grid" in log.read_text(), "Mirror grid")
        harbor = self.start("harbor", ["/usr/bin/sky-harbor", "--file-manager", "--new-window",
                                       "--", str(self.photos)])
        self.harbor = wait(lambda: application(harbor.pid), "Harbor on AT-SPI")
        wait(lambda: count_tabs(self.harbor) == 1, "Harbor tab")
        time.sleep(.5)
        first = self.search("picked", 0)
        key("ctrl", "a")
        copied = time.monotonic_ns()
        key("ctrl", "c", pause=.32)
        self.record("copy", first=first, start=copied)
        self.capture("filtered")
        command = ["env", "WAYLAND_DISPLAY="+self.env["WAYLAND_DISPLAY"], "GTK_A11Y=atspi",
                   self.viewer, "--", self.paths[0]]
        self.gallery = Process(command, self.log("viewer"))
        self.children.append(self.gallery.proc)
        self.viewer_app = wait(lambda: application(self.gallery.proc.pid), "Gallery on AT-SPI")
        wait(lambda: self.event("paint"), "initial paint")
        wait(lambda: self.event("scan_end", index=0, count=15), "initial directory")
        wait(lambda: match(screenshot_pixel(1440, 270), self.rows[0]["rgb"]), "opening image")
        self.record("paste", pixel=screenshot_pixel(1440, 270))
        key("ctrl", "v")
        begin = self.events[-1]["ns"]
        wait(lambda: self.event("selection", begin, count=20, index=0), "Harbor clipboard transfer")
        self.painted(0, 0, begin)
        self.capture("anchored")
        key("ctrl", "g", pause=.55)
        self.capture("consent")
        key("Tab")
        key("Return", pause=.35)
        wait(lambda: self.event("follow", begin, active=True), "explicit consent")
        key("alt", "1", pause=.35)
        key("Home", pause=.24)
        wait(lambda: self.row(0), "first focused row")
        self.shot("ready", 0)
        # Every selected file is visited. Return to the literal byte FF image.
        for n, position in enumerate([*range(1, 20), *range(18, 7, -1)], 1):
            self.step(n, position)
        self.outside()
        key("alt", "2", pause=.35)
        key("ctrl", "g")
        wait(lambda: self.event("follow", begin, active=False), "stop following")
        self.capture("detached")
        self.gallery.read()
        key("ctrl", "w", pause=.4)
        require(self.gallery.proc.wait(timeout=8) == 0, "Gallery exit")
        key("alt", "1", pause=.22)
        key("ctrl", "q", pause=.35)
        require(harbor.wait(timeout=8) == 0, "Harbor exit")
        run("swaymsg", "-q", f"[pid={mirror.pid}] kill")
        require(mirror.wait(timeout=10) == 0, "Mirror exit")
        # Use portable archive names. The original bytes and digests stay in
        # the two manifests, including for the ten photos outside the transfer.
        for source, relative in zip(self.paths, self.archive_names, strict=True):
            target = self.out/"inputs"/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.open("rb") as stream, target.open("xb") as copy:
                shutil.copyfileobj(stream, copy)
        self.record("finished", status=0, preserved=30, originals=self.originals(), modules=modules())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--installed", action="store_true", required=True)
    args = parser.parse_args()
    NamesJourney(args.output, args.installed).run()
