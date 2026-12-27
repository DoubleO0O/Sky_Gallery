"""Open a generated JPEG with a decodable MP4 attachment and save a still copy."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess

from PIL import Image
from gtk_journey import Journey, check, digest


def fixture(folder):
    plain, clip, photo = (folder/name for name in ("单张.jpg", "附件.mp4", "动态照片.jpg"))
    with Image.open(folder/"桌面试图"/"01 云海 #1.png") as image:
        image.convert("RGB").save(plain, progressive=True, quality=92)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-f", "lavfi", "-i",
                    "testsrc2=s=96x64:r=5", "-frames:v", "5", "-c:v", "mpeg4", "-threads", "1",
                    "-movflags", "+faststart", clip], check=True, timeout=15)
    data, video = plain.read_bytes(), clip.read_bytes()
    xmp = (b'http://ns.adobe.com/xap/1.0/\0<x:xmpmeta xmlns:x="adobe:ns:meta/">'
           b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
           b'<rdf:Description xmlns:GCamera="http://ns.google.com/photos/1.0/camera/" '
           b'GCamera:MicroVideo="1" GCamera:MicroVideoVersion="1" GCamera:MicroVideoOffset="'
           + str(len(video)).encode("ascii")+b'"/></rdf:RDF></x:xmpmeta>')
    photo.write_bytes(data[:2]+b"\xff\xe1"+struct.pack(">H", len(xmp)+2)+xmp+data[2:]+video)
    return plain, clip, photo


def video_hash(photo, clip):
    data = photo.read_bytes()[-clip.stat().st_size:]
    check(data == clip.read_bytes(), "video changed")
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-i", "pipe:0",
                                   "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
                                  input=data, timeout=15)
    stride = 96*64*3
    check(len(raw) == 5*stride and len(set(raw[i:i+stride] for i in range(0, len(raw), stride))) == 5,
          "missing or duplicated frames")
    return hashlib.sha256(raw).hexdigest()


class Compound(Journey):
    def exercise(self):
        from gallery.app import Window
        from gallery.edits import Edit
        from gallery.storage import SaveError, export

        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "first frame")
        plain, clip, photo = fixture(self.folder)
        before = digest(photo)
        frames = video_hash(photo, clip)
        self.record("setup", original=before, video=digest(clip), frames=frames, plain=digest(plain))
        for path in (plain, photo):
            win.accept([path], exact=True)
            yield from self.wait(lambda: win.view.current == path and not win.pending and win.canvas.frame
                                 and not win.canvas.frame.info.get("preview"), "full image")
            frame = win.canvas.frame
            check(frame.info["format"] == "JPEG" and frame.info["jpeg_single"] == (path == plain),
                  "wrong container")
            if path == photo:
                win.editor.apply(Edit("rotate", (90,)))
                yield from self.wait(lambda: win.view.edits and not win.editor.busy, "rotation")
                draft = win.canvas.frame
                check((draft.width, draft.height) == (frame.height, frame.width), "wrong edit")
                try:
                    export(photo, photo, draft, replace_source=True)
                except SaveError as error:
                    check(error.code == "WRITE-COMPOUND" and digest(photo) == before, "unsafe refusal")
                else:
                    raise RuntimeError("compound file overwritten")
            win.editor.save()
            yield from self.wait(lambda: self.top("另存与压缩"), "save dialog")
            dialog = self.top("另存与压缩")
            yield from self.wait(dialog.submit.get_mapped, "visible save dialog")
            check(dialog.overwrite.get_visible() == (path == plain), "overwrite control")
            if path == plain:
                yield from self.capture("01-plain")
                dialog.close()
                yield from self.wait(win.is_active, "return to window")

        notes = dialog.notes.get_text()
        check(dialog.notes.get_mapped() and "视频" in notes and "不能覆盖" in notes, "attachment warning")
        target = self.folder/"静态副本.png"
        dialog.name.set_text(target.name)
        yield from self.capture("02-locked")
        check(not target.exists() and digest(photo) == before, "premature write")
        dialog.submit.emit("clicked")
        yield from self.wait(lambda: not win.saving and not win.pending and win.view.current == target
                             and win.canvas.frame, "copy reopened")
        with Image.open(target) as output:
            check(output.format == "PNG" and output.convert("RGBA").tobytes() == draft.rgba
                  and win.canvas.frame.rgba == draft.rgba, "saved pixels")
        after = video_hash(photo, clip)
        check(after == frames and digest(photo) == before, "original changed")
        self.record("preserved", original=digest(photo), frames=after, note=notes,
                    blocked="WRITE-COMPOUND", output=digest(target), pixels=hashlib.sha256(draft.rgba).hexdigest())
        yield from self.capture("03-copy")
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    Compound(args.folder, args.installed).run()
