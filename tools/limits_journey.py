"""Exercise bounded, synthetic decoder inputs on a dedicated seat. No files are extracted."""
import argparse
import io
from pathlib import Path
import secrets
import subprocess
import zipfile

from PIL import Image
from gtk_journey import Journey, check, digest


class Legacy(zipfile.ZipInfo):
    def _encodeFilenameFlags(self, *args):
        return self.filename.encode("gb18030"), self.flag_bits


def archive(entries):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as data:
        for name, content in entries:
            data.writestr(name, content)
    return output.getvalue()


def fixtures(folder):
    folder.mkdir()
    good = folder/"reference.png"
    Image.new("RGB", (96, 64), (41, 134, 211)).save(good)
    small = good.read_bytes()
    (folder/"parent.zip").write_bytes(archive([("images/../unused.png", small)]))
    (folder/"nested.zip").write_bytes(archive([("reference.png", small), ("other.zip", archive([("safe.png", small)]))]))
    with zipfile.ZipFile(folder/"quota.zip", "x", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        with z.open("padding.dat", "w") as stream:
            block = bytes(1024*1024)
            for _ in range(97):
                stream.write(block)
        z.writestr("safe.png", small)
    with zipfile.ZipFile(folder/"quota.zip") as z:
        check(z.getinfo("padding.dat").file_size == 97*1024*1024, "real expanded size")
    # A normal single-colour 1-bit image above the decoder's pixel budget.
    Image.new("1", (16001, 10000)).save(folder/"pixels.png", compress_level=1)
    frames = [Image.new("RGB", (4, 4), ("#4134bf", "#ffd064")[n % 2]) for n in range(1025)]
    frames[0].save(folder/"frames.gif", save_all=True, append_images=frames[1:], duration=50)
    with Image.open(folder/"frames.gif") as img:
        check(img.n_frames == 1025, "frame fixture")
    (folder/"external.svg").write_text('<svg width="96" height="64" xmlns="http://www.w3.org/2000/svg">'
                                       '<image href="reference.png" width="96" height="64"/></svg>')
    (folder/"legacy.zip").write_bytes(archive([(Legacy("测试.png"), small)]))
    # Only an inert, executable-marked text entry accompanies the image.
    marked = zipfile.ZipInfo("ignore-me")
    marked.create_system = 3
    marked.external_attr = 0o100755 << 16
    (folder/"marked.zip").write_bytes(archive([(marked, b"inert test entry\n"), ("safe.png", small)]))
    for cmd in (["-p"+secrets.token_hex(16), "-mem=AES256", "private.zip"], ["-v128b", "-mx=0", "split.zip"]):
        code = subprocess.run(["7z", "a", "-tzip", *cmd, good.name], cwd=folder, timeout=20,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        check(code == 0, "7z fixture")
    with zipfile.ZipFile(folder/"private.zip") as z:
        check(z.infolist()[0].flag_bits & 1, "encryption flag")
    parts = sorted(folder.glob("split.zip.*"))
    check(len(parts) > 1 and parts[0].suffix == ".001", "split fixture")
    with zipfile.ZipFile(io.BytesIO(b"".join(p.read_bytes() for p in parts))) as z:
        check(z.read("reference.png") == small, "reassembled content")
    return good, {p.name: digest(p) for p in sorted(folder.iterdir())}


CASES = {"split.zip.001": "SG-VOLUME", "parent.zip": "SG-ARCHIVE-PATH", "quota.zip": "SG-LIMIT",
         "pixels.png": "SG-LIMIT", "frames.gif": "SG-LIMIT", "nested.zip": "SG-NESTED",
         "external.svg": "SG-EXTERNAL", "private.zip": "SG-ENCRYPTED", "legacy.zip": "SG-ENCODING",
         "marked.zip": None}


class Limits(Journey):
    def exercise(self):
        from gallery.app import Window
        from gallery.engine import ERRORS
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "initial")
        folder = self.folder/"limits"
        good, original = fixtures(folder)
        self.record("created", inputs=original)
        failures = []
        for name, code in CASES.items():
            source = folder/name
            win.accept([source, good], exact=True)
            yield from self.wait(lambda: not win.pending and win.view.current == source, "load "+name)
            frame = win.canvas.frame
            error = win.explanation.get_text() if win.prompt.get_visible() else ""
            if code:
                ok = not frame and code in error and ERRORS[code] in error
            else:
                ok = bool(frame and not error and frame.info["parts"] == 1 and frame.info["item"] == "safe.png"
                          and frame.pixel(48, 32) == (41, 134, 211, 255))
            if not ok:
                failures.append(name)
            yield from self.capture("case-"+name.replace(".", "-"))
            win.navigate(1)
            yield from self.wait(lambda: win.view.current == good and not win.pending, "recovery "+name)
            check(win.canvas.frame and win.canvas.frame.pixel(48, 32) == (41, 134, 211, 255)
                  and not win.prompt.get_visible(), "recovery pixel")
            self.record(name, ok=ok, error=error, source=digest(source), recovery=digest(good),
                        recovered=win.canvas.frame.pixel(48, 32), item=frame.info.get("item") if frame else None)
            check({p.name: digest(p) for p in folder.iterdir()} == original and not (self.folder/"unused.png").exists(),
                  "unexpected files or changed input")
        self.record("intact", inputs=original, failures=failures)
        check(not failures, "unexpected result "+str(failures))
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    Limits(args.evidence, args.installed).run()
