"""Verify metadata, ICC, RAW routes and histograms against independent reference pixels."""
import argparse
import json
from pathlib import Path
import subprocess as sp
from PIL import Image

from gtk_journey import Journey, check, digest


def prepare(folder):
    jpg, png = folder/"拍摄参数.jpg", folder/"透明色彩.png"
    Image.new("RGB", (420, 280), (125, 132, 175)).save(jpg)
    sp.run(["/usr/bin/vendor_perl/exiftool", "-overwrite_original", "-EXIF:Make=Sky Test",
            "-EXIF:Model=Sample 2", "-EXIF:DateTimeOriginal=2020:02:03 07:08:09",
            "-FNumber=4", "-ExposureTime=0.005", "-FocalLength=50", "-ISO=200",
            "-GPSLatitude=12.125", "-GPSLatitudeRef=S", "-GPSLongitude=34.375", "-GPSLongitudeRef=W",
            "-XMP:Title=Blue", "-IPTC:Keywords=Cold", "-Orientation#=6", str(jpg)], check=True,
           stdout=sp.DEVNULL)
    profiles = Path("/usr/share/ghostscript/iccprofiles")
    image = Image.new("RGBA", (600, 480), (96, 132, 171, 91))
    image.paste((128, 205, 0, 255), (300, 0, 600, 240))
    image.paste((186, 80, 39, 210), (0, 240, 300, 480))
    image.paste((100, 125, 40, 0), (300, 240, 600, 480))
    image.save(png, icc_profile=(profiles/"a98.icc").read_bytes())
    reference = sp.check_output(["magick", str(png), "-profile", str(profiles/"srgb.icc"),
                                 "-depth", "8", "rgba:-"])
    return jpg, png, reference


def descendants(widget):
    child = widget.get_first_child()
    while child:
        yield child
        yield from descendants(child)
        child = child.get_next_sibling()


class Inspection(Journey):
    def exercise(self):
        from gallery.app import Window
        from gallery.inspection import field_groups
        from gallery import settings
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: bool(win.canvas.frame), "initial image")
        self.focus("Sky Gallery")
        yield from self.wait(win.is_active, "active")
        yield from self.key("i")
        yield from self.wait(lambda: win.inspector and win.inspector.widget.get_visible(), "inspector")
        panel = win.inspector
        yield from self.wait(lambda: panel.bins, "initial histogram")
        check(not any(k in dict(field_groups(panel.frame)) for k in ("EXIF", "IPTC", "XMP", "GPS")),
              "invented properties")
        win.split.set_position(win.split.get_width()-345)
        jpg, png, reference = prepare(self.files)
        win.accept([jpg, png], exact=True)
        yield from self.wait(lambda: not win.pending and panel.bins, "EXIF")
        groups = {k: dict(v) for k, v in field_groups(panel.frame)}
        check(groups["EXIF"]["相机型号"] == "Sample 2" and groups["EXIF"]["快门"] == "1/200 s"
              and groups["EXIF"]["光圈"] == "ƒ/4" and groups["EXIF"]["ISO"] == "200"
              and groups["EXIF"]["焦距"] == "50 mm" and groups["EXIF"]["拍摄时间"] == "2020:02:03 07:08:09",
              "camera values")
        check(groups["图像"]["显示尺寸"] == "280 × 420" and "90°" in groups["图像"]["方向"], "orientation")
        check(groups["IPTC"]["关键词"] == "Cold" and groups["XMP"]["标题"] == "Blue", "IPTC and XMP")
        check(groups["GPS"] == {"纬度": "-12.125", "经度": "-34.375"}, "hemispheres")
        gps = next(w for w in descendants(panel.fields) if isinstance(w, self.Gtk.Expander))
        check(not gps.get_expanded(), "revealed GPS by default")
        self.record("exif-iptc-xmp-icc-gps", file=digest(jpg), camera_fields=len(groups["EXIF"]))
        yield from self.capture("01-properties")
        yield from self.key("Right")
        yield from self.wait(lambda: win.view.index == 1 and panel.bins, "color")
        check(panel.frame.info["color"] == "ICC → sRGB", "color conversion absent")
        pixels = panel.frame.rgba
        check(len(pixels) == len(reference), "reference length")
        maximum = max(abs(a-b) for a, b in zip(pixels, reference))
        check(maximum <= 2, f"color mismatch ({maximum})")
        check(pixels[3::4] == reference[3::4], "alpha changed")
        for channel in range(3):
            expected = [0]*256
            for n in pixels[channel::4]:
                expected[n] += 1
            check(panel.bins[channel*256:(channel+1)*256] == expected, "histogram")
        yield from self.capture("02-profile")
        for index, name in enumerate(("white", "black"), 1):
            panel.background.set_selected(index)
            yield from self.capture(f"0{index+2}-"+name)
            check(win.canvas.background == name, "transparency preference")
        check(digest(self.folder/"03-white.png") != digest(self.folder/"04-black.png"), "background change")
        ox, oy, s = win.canvas.geometry()
        win.pixel(ox+12.5*s, oy+16.5*s)
        check(win.pixel_text.get_text() == "12, 16    #"+pixels[:4].hex().upper(), "pixel inspection")
        self.record("icc-reference", file=digest(png), maximum_channel_error=maximum,
                    checked_pixels=len(reference)//4, alpha="exact", bins=len(panel.bins))
        panel.icc.set_active(False)
        yield from self.wait(lambda: not win.pending and panel.bins, "unmanaged image")
        check(panel.frame.pixel(12, 16) == (96, 132, 171, 91) and panel.frame.info["color"] == "未转换",
              "original image")
        panel.icc.set_active(True)
        yield from self.wait(lambda: panel.frame and panel.bins and panel.frame.rgba == pixels, "reapply ICC")
        panel.chart.set_active(False)
        check(not panel.graph.get_visible(), "chart not collapsed")
        win.show_histogram()
        yield from self.wait(lambda: bool(panel.bins), "chart search")
        yield from self.wait(lambda: settings.read().get("background") == "black", "saved transparency")
        check(settings.read().get("information") and abs(settings.read().get("side_width", 0)-345) < 3,
              "saved inspector")
        samples = json.loads((self.matrix/"manifest.json").read_text())
        for key in ("F3-14-1", "F3-15-1", "F3-01-1"):
            row = samples[key]
            source = self.matrix/key/("valid."+row["suffix"])
            win.accept([source], exact=True)
            yield from self.wait(lambda: not win.pending, "professional image", 60)
            check(panel.frame, "no professional image")
            if row["suffix"] in ("hdr", "exr"):
                check(panel.frame.info["hdr"] == "SDR 映射" and "SDR 映射" in win.details.get_text(),
                      "missing SDR disclosure")
                self.record(row["suffix"], display=panel.frame.info["hdr"])
            else:
                check(list(panel.frame.info["source"]) == row["dimensions"] and not panel.frame.info["raw_preview"],
                      "raw geometry")
                check(panel.raw.get_visible(), "cannot switch raw modes")
                panel.raw.set_selected(1)
                yield from self.wait(lambda: not win.pending, "camera thumbnail")
                check(list(panel.frame.info["source"]) == row["preview"] and "内嵌预览" in win.details.get_text(),
                      "embedded preview")
                panel.raw.set_selected(0)
                yield from self.wait(lambda: not win.pending, "develop RAW", 60)
                check(list(panel.frame.info["source"]) == row["dimensions"] and "实际显影" in win.details.get_text(),
                      "RAW demosaic")
                self.record("raw", source=row["dimensions"], embedded=row["preview"])
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--matrix", type=Path, required=True)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    case = Inspection(args.evidence, args.installed)
    case.matrix = args.matrix
    case.run()
