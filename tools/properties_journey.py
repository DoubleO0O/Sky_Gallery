"""Read actual inspector controls in an independent process and inspect its default logs."""
import argparse
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import time

from PIL import Image
from open_journey import APP, Open, digest, prepare, surfaces
from peer_support import application, nodes, require, wait
from seat_input import Seat


class Properties(Open):
    def __init__(self, output, development=False):
        self.env = prepare(output)
        self.out, self.events = output, []
        self.viewer = str(Path(os.environ["CARGO_TARGET_DIR"])/"debug/sky-gallery") if development else APP
        if development:
            (output/"process.json").write_text(json.dumps(dict(mode="development")))
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]) if development else "/usr/lib/sky-gallery")
        from gallery import settings
        settings.write(dict(formats=["jpeg", "png"], features=["metadata"], information=True, side_width=360))
        self.files = output/"不公开的试片"
        self.files.mkdir()
        self.paths = [self.files/name for name in ("取景.jpg", "底色.png", "取景副本.png", "底色副本.jpg",
                                                    "损坏.png", "再看.jpg")]
        jpg, png, false_png, false_jpeg, corrupt, recovery = self.paths
        Image.new("RGB", (640, 380), (104, 151, 70)).save(jpg, quality=95)
        sp.run(["/usr/bin/vendor_perl/exiftool", "-overwrite_original", "-EXIF:Make=Unit-Sample-SG7",
                "-GPSLatitude=12.125", "-GPSLatitudeRef=S", "-GPSLongitude=34.375", "-GPSLongitudeRef=W",
                "-XMP:Title=ContentStamp-SG7", "-IPTC:Keywords=PrivateSwatch-SG7", str(jpg)],
               check=True, stdout=sp.DEVNULL, timeout=12)
        Image.new("RGB", (608, 440), (95, 92, 169)).save(png)
        false_png.write_bytes(jpg.read_bytes())
        false_jpeg.write_bytes(png.read_bytes())
        corrupt.write_bytes(b"\x89PNG\r\n\x1a\nBrokenToken-SG7")
        recovery.write_bytes(jpg.read_bytes())
        self.hashes = [digest(p) for p in self.paths]
        self.record("setup", inputs=self.hashes, installed=self.viewer == APP, uid=os.getuid())

    def inspect(self, app, i):
        path = self.paths[i]
        fmt = "JPEG" if i in (0, 2, 5) else "PNG"
        count = path.stat().st_size
        wait(lambda: any(n.get("name") == path.name+" — Sky Gallery" and n.get("focused")
                         for n in surfaces()), "active item")
        time.sleep(.45)

        def inspect_labels():
            labels = {n.get_name() for n in nodes(app) if n.get_name()}
            if any("SG-" in text for text in labels):
                return labels
            if path.name in labels and "格式 "+fmt in labels and f"文件大小 {count:,} 字节" in labels:
                return labels
        labels = wait(inspect_labels, "inspector labels", 6)
        if i == 4:
            require(any("SG-DECODE" in text for text in labels), "corrupt input")
            self.record("invalid", code="SG-DECODE")
        else:
            detected = next((v[3:] for v in labels if v.startswith("格式 ")), "")
            length = next((v[5:] for v in labels if v.startswith("文件大小 ")), "")
            gps = any("GPS" in text and "展开" in text for text in labels)
            self.record("properties-"+str(i), detected=detected, displayed=length, bytes=count, gps=gps,
                        tagged="厂商 Unit-Sample-SG7" in labels, digest=digest(path))
            require(detected == fmt and length == f"{count:,} 字节" and gps == (fmt == "JPEG")
                    and ("厂商 Unit-Sample-SG7" in labels) == gps, "format, exact byte count or location control")
        self.capture("image-"+str(i))

    def run(self):
        require(not surfaces(), "private seat occupied")
        log_path = self.out/"viewer.log"
        with Seat() as self.seat, log_path.open("xb") as log:
            with sp.Popen([self.viewer, "--", *self.paths], env=self.env, stdout=log, stderr=sp.STDOUT) as process:
                try:
                    app = wait(lambda: application(process.pid), "viewer accessibility", 12)
                    for i in range(len(self.paths)):
                        if i:
                            self.seat.key("Right", pause=.3)
                        self.inspect(app, i)
                    self.seat.key("ctrl", "w")
                    require(process.wait(timeout=10) == 0 and not surfaces(), "close viewer")
                except BaseException:
                    self.capture("unexpected")
                    raise
                finally:
                    if process.poll() is None:
                        process.terminate()
        log = log_path.read_bytes()
        tags = ["Unit-Sample-SG7", "ContentStamp-SG7", "PrivateSwatch-SG7", "BrokenToken-SG7", "12.125",
                "34.375", "GPSLatitude", "GPSLongitude", str(self.files), self.files.name, *[p.name for p in self.paths]]
        files = []
        for key in ("XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
            root = Path(self.env[key])
            require(root.parent == self.out.parent, "isolated profile")
            base = root/"sky-gallery"
            if not base.exists():
                continue
            for path in base.rglob("*"):
                if path.is_file():
                    require(not path.is_symlink() and path.stat().st_size <= 1024*1024, "unexpected state")
                    files.append(path.read_bytes())
        for data in [log, *files]:
            require(not any(v.encode() in data or json.dumps(v)[1:-1].encode() in data for v in tags)
                    and not any(p.read_bytes() in data for p in self.paths)
                    and b"Traceback" not in data, "private information or error")
        require(self.hashes == [digest(p) for p in self.paths] and set(self.files.iterdir()) == set(self.paths),
                "originals")
        self.record("private", hashes=self.hashes, output=digest(log_path), bytes=len(log),
                    state_files=len(files), markers=len(tags))
        self.record("finished", status=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--development", action="store_true")
    options = parser.parse_args()
    Properties(options.evidence, options.development).run()