"""Observe missing composites and read-only browsing through the installed worker."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import shutil
import sys
import zipfile

sys.path.insert(0, "/usr/lib/sky-gallery")
from gallery.engine import DecodeError, binary, decode
from gallery.formats import identify
from fixture_matrix import COLORS, RGB, SIZE, digest, psd, run, xcf
from record_modules import require


def empty_project(target, kind):
    if kind in ("psd", "psb"):
        # Keep the header, section lengths and compression method but omit the
        # composite pixels. This checks absent image data, not every vendor file.
        target.write_bytes(psd(kind == "psb")[:-3*SIZE[0]*SIZE[1]])
    elif kind == "xcf":
        # Image properties followed by empty layer and channel lists.
        target.write_bytes(xcf()[:43]+bytes(8))
    elif kind == "kra":
        with zipfile.ZipFile(target, "x") as z:
            z.writestr(zipfile.ZipInfo("mimetype"), b"application/x-krita")
            z.writestr(zipfile.ZipInfo("maindoc.xml"), b'<DOC><IMAGE name="Sky" width="96" height="64"/></DOC>')
    else:
        raise ValueError(kind)


def missing(folder, kind, reference):
    path = folder/("no-composite."+kind)
    empty_project(path, kind)
    before = digest(path)
    try:
        decode(path, kind=kind)
    except DecodeError as err:
        code = str(err)
        require(code == "SG-PREVIEW" if kind == "kra" else code in ("SG-PREVIEW", "SG-DECODE"),
                kind+" unexpected failure "+code)
    else:
        raise ValueError(kind+" returned an image without renderable data")
    frame = decode(reference, kind="png")
    require(frame.pixel(48, 32) == (*RGB, 255) and digest(path) == before, kind+" recovery")
    return dict(code=code, sha256=before, recovery=True)


def inspect_archive(folder, path, expected):
    require(digest(path) == expected, "archive source")
    name = folder/path.suffix[1:]
    name.mkdir(mode=0o700)
    target = name/("图册 01"+path.suffix)
    shutil.copyfile(path, target)
    target.chmod(0o400)
    kind = identify(target).key
    frames = []
    libc = ctypes.CDLL(None, use_errno=True)
    watch = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    require(watch >= 0, "inotify")
    old = Path.cwd()
    try:
        os.chdir(name)
        # Observe creation, writes, deletion and rename including transient files.
        flags = 0x02 | 0x08 | 0x40 | 0x80 | 0x100 | 0x200
        require(libc.inotify_add_watch(watch, b".", flags) >= 0, "folder watch")
        for index in (0, 1, 2, 1, 0):
            frame = decode(target, kind=kind, part=index)
            item = frame.info["item"]
            require(frame.info["parts"] == 3 and frame.info["part"] == index
                    and frame.info["media"] == "archive" and Path(item).name == f"page{index}.png"
                    and frame.pixel(48, 32) == (*COLORS[index], 255), "entry or colour")
            frames.append(index)
        try:
            decode(target, kind=kind, part=3)
        except DecodeError as err:
            require(str(err) == "SG-PART", "entry past end")
        else:
            raise ValueError("archive out of bounds")
        try:
            changes = os.read(watch, 65536)
        except BlockingIOError:
            changes = b""
        require(not changes and list(name.iterdir()) == [target] and digest(target) == expected,
                "archive changed its directory")
    finally:
        os.chdir(old)
        os.close(watch)
    return dict(frames=frames, sha256=expected, mutations=0, past_end="SG-PART")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    require(os.getuid() != 0 and binary() == "/usr/bin/sky-gallery", "installed desktop user required")
    source = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT")
    folder = args.output.resolve()
    folder.mkdir(mode=0o700)
    dataset = args.matrix.resolve()
    manifest = json.loads((dataset/"manifest.json").read_text())
    report = dict(source=source.read_text().strip(), worker=binary(), version=run(
        "pacman", "-Q", "sky-gallery", capture=True).decode().split()[1], manifest=digest(dataset/"manifest.json"),
        missing={}, archives={})
    for kind in ("psd", "psb", "xcf", "kra"):
        row = missing(folder, kind, dataset/"F1-02-1/valid.png")
        report["missing"][kind] = row
        print(kind, row["code"], "recovered", flush=True)
    for key, info in manifest.items():
        if key.startswith("F5-"):
            report["archives"][key] = inspect_archive(folder, dataset/key/("valid."+info["suffix"]), info["good"])
            print(key, "five selections, no folder writes", flush=True)
    require(len(report["archives"]) == 5 and source.read_text().strip() == report["source"], "incomplete run")
    (folder/"edges.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
