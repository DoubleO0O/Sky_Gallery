"""Exercise libinput -> Wayland gestures -> GTK with two kernel contact slots."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess as sp
import time

from gtk_journey import check
from view_journey import Viewport


def touchpads():
    devices = json.loads(sp.check_output(["swaymsg", "-r", "-t", "get_inputs"], timeout=7))
    return [d for d in devices if d.get("type") == "touchpad"]


class Pinch(Viewport):
    def zoom_pan(self):
        win, canvas = self.win, self.win.canvas
        check(self.wayland and os.getuid() == 1000 and not touchpads(), "require empty guest touchpad seat")
        self.seat.point(843, 475, center=True)
        yield from self.delay(.3)
        check(canvas.pointer, "active canvas")
        pad = Path(__file__).with_name("virtual_pad.py").resolve()
        with sp.Popen(["sudo", "-n", "/usr/bin/python3", "-IB", pad], stdin=sp.PIPE, stdout=sp.PIPE,
                      text=True) as proc:
            try:
                check(proc.stdout.readline().strip() == "ready", "kernel device creation")
                yield from self.wait(touchpads, "libinput touchpad", 8)
                device, = touchpads()
                check(device["name"] == "Sky Gallery Lab Touchpad" and device["vendor"] == 0xfeed
                      and device["product"] == 0x5201 and device.get("libinput"), "unexpected input")
                self.record("touchpad", type=device["type"], name=device["name"], vendor=device["vendor"],
                            product=device["product"], driver="libinput", slots=2)
                yield from self.delay(.6)
                self.state("start")
                for name in ("expand", "contract"):
                    before = canvas.scale()
                    proc.stdin.write(name+"\n")
                    proc.stdin.flush()
                    start = time.monotonic()
                    scales = [before]
                    while time.monotonic()-start < 1.65:
                        current = canvas.scale()
                        if current != scales[-1]:
                            scales.append(current)
                        yield
                    check(proc.stdout.readline().strip() == name, "gesture completion")
                    self.record(name, scales=scales, seconds=time.monotonic()-start)
                    self.state(name+"-end")
                    yield from self.capture(name+"-view")
                    direction = 1 if name == "expand" else -1
                    check(len(scales) >= 8 and all((b-a)*direction > 0 for a, b in zip(scales, scales[1:]))
                          and direction*math.log(scales[-1]/before) > .25, "missing or discontinuous gesture")
                yield from self.key("0")
                yield from self.wait(lambda: not win.view.zoom and canvas.scale() == 1, "return to fit", 5)
                self.state("fit")
                yield from self.capture("restored")
            finally:
                proc.stdin.close()
                if proc.poll() is None:
                    proc.wait(timeout=6)
            check(proc.returncode == 0, "test device")
        yield from self.wait(lambda: not touchpads(), "guest device removed", 8)
        self.record("disconnected", devices=len(touchpads()))

    def pair(self):
        yield from self.frame(0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    Pinch(args.evidence, args.installed).run()
