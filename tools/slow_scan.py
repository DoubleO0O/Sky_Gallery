"""Hold only enumeration, observe a full image, then finish the real 10,000-file scan."""
import argparse
import json
import os
from pathlib import Path
import threading
import time
from unittest.mock import patch

from PIL import Image

from benchmark import matched, verify_inputs
from gtk_journey import Journey, check, digest


class SlowScan(Journey):
    def exercise(self):
        from gallery.app import Window
        from gallery.loader import scan_directory
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "startup")
        sample = verify_inputs(self.photos)[0]
        path = self.large/sample["name"]
        check(self.wayland and self.large.resolve().parent.parent == Path.home()/"runs"
              and self.large.name == "large" and digest(path) == sample["sha256"], "large fixture")
        started, unblock = threading.Event(), threading.Event()

        def delayed(current, extensions):
            check(current == path, "unexpected request")
            started.set()
            check(unblock.wait(50), "enumeration not released")
            return scan_directory(current, extensions)

        with patch("gallery.app.scan_directory", delayed):
            try:
                win.accept([path])
                yield from self.wait(started.is_set, "enumeration")
                yield from self.wait(lambda: win.canvas.frame and not win.pending and
                                     not win.canvas.frame.info.get("preview"), "full frame")
                image = win.canvas.frame
                check((image.width, image.height) == (4000, 3000)
                      and list(image.pixel(2000, 1500)[:3]) == sample["rgb"], "incorrect frame")
                yield from self.capture("blocked")
                with Image.open(self.folder/"blocked.png") as shot:
                    rgb = shot.convert("RGB").getpixel((960, 540))
                check(win.view.files == [path] and not unblock.is_set() and matched(rgb, sample["rgb"]),
                      "wrong screen or list")
                self.record("visible", count=len(win.view.files), pixels=image.width*image.height,
                            rgb=rgb, source=digest(path), boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                            uid=os.getuid(), blocked=not unblock.is_set())
            finally:
                unblock.set()
        yield from self.wait(lambda: len(win.view.files) == 10000, "directory loaded")
        check(win.view.current == path and win.view.index == 0 and len(set(win.view.files)) == 10000
              and win.canvas.frame is image and digest(path) == sample["sha256"], "list changed selection")
        yield from self.capture("complete")
        self.record("enumerated", count=len(win.view.files), index=win.view.index, source=digest(path))
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--large", type=Path, required=True)
    args = parser.parse_args()
    started = time.time_ns()
    case = SlowScan(args.evidence, installed=True)
    case.large, case.photos = args.large, args.photos
    case.run()
    # A successful GTK exit, including both captures, ends the measured run.
    with (case.folder/"completed.json").open("x") as stream:
        json.dump(dict(started_utc_ns=started, utc_ns=time.time_ns(),
                       boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                       events_sha256=digest(case.folder/"events.json")), stream)
