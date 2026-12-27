"""Check real 2x Wayland output, source samples and toolbar image bounds."""
import argparse
import json
from pathlib import Path
import subprocess as sp

from PIL import Image, ImageChops

from gtk_journey import check
from layout_journey import sway
from view_journey import Viewport


class HiDPI(Viewport):
    def zoom_pan(self):
        win, canvas = self.win, self.win.canvas
        sway("output * mode 3840x2160 scale 2")
        yield from self.wait(lambda: canvas.get_scale_factor() == 2 and win.get_width() == 1920, "scale change")
        yield from self.delay(.65)
        output, = json.loads(sp.check_output(["swaymsg", "-r", "-t", "get_outputs"], timeout=6))
        current = output["current_mode"]
        check((current["width"], current["height"], output["scale"]) == (3840, 2160, 2)
              and output["rect"]["height"] == 1080, "real compositor output")
        (self.folder/"hidpi.json").write_text(json.dumps(output, ensure_ascii=False))
        yield from self.key("1")
        yield from self.wait(lambda: win.view.zoom == 1, "original size")
        boxes = {}
        for key, control in win.commands.controls.items():
            check(control.get_mapped() and control.get_sensitive(), "missing "+key)
            boxes[key] = self.rectangle(control)
        left, top, width, height = self.rectangle(canvas)
        ox, oy, scale = canvas.geometry()
        check(scale == 1 and min(ox, oy) > 0, "unexpected image geometry")
        origin = (left+round(ox), top+round(oy))
        self.record("scaled", rect=(left, top, width, height), origin=origin, icons=boxes,
                    scale=canvas.get_scale_factor(), zoom=win.zoom_text.get_text())
        self.seat.point(54, 320)
        yield from self.delay(.4)
        yield from self.capture("original")
        with Image.open(self.paths[0]) as image, Image.open(self.folder/"original.png") as screen:
            check(screen.size == (3840, 2160), "screen dimensions")
            a, b = (v*2 for v in origin)
            visible = screen.crop((a, b, a+1920, b+1280)).convert("RGB")
            expected = image.resize(visible.size, Image.Resampling.NEAREST)
            difference = ImageChops.difference(expected, visible).getbbox()
            self.record("comparison", size=visible.size, difference=difference)
            check(difference is None, "logical image samples")
            for i, (x, y) in enumerate(((39, 67), (401, 320), (480, 320), (744, 612))):
                self.seat.point(origin[0]+x, origin[1]+y, center=True)
                yield from self.delay(.25)
                check(canvas.pointer is not None, "pointer delivery")
                px, py = (int(v-round(offset)) for v, offset in zip(canvas.pointer, (ox, oy)))
                rgba = (*image.getpixel((px, py)), 255)
                label = win.pixel_text.get_text()
                self.record("pixel-"+str(i), xy=(px, py), rgba=rgba, label=label, target=(x, y))
                check((px, py) == (x, y) and label == f"{px}, {py}    #"+bytes(rgba).hex().upper(),
                      "wrong source coordinate or color")
        yield from self.capture("inspection")
        yield from self.click("next")
        yield from self.frame(1)
        yield from self.capture("second")

    def pair(self):
        sway("output * mode 1920x1080 scale 1")
        yield from self.wait(lambda: self.win.canvas.get_scale_factor() == 1 and self.win.get_width() == 1920,
                             "normal scale")
        yield from self.click("previous")
        yield from self.frame(0)
        yield from self.capture("restored")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    HiDPI(args.evidence, args.installed).run()
