"""Recompute the 16-bit ramp and compare real screen pixels, copies and source metadata."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import tarfile
import zipfile

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, screenshots, verified_build
from record_save_races import regular
from record_ui import session

MODULES = ("codec_document", "codec_region", "edit_ui", "edits", "engine", "inspection", "storage", "worker")
DEEP = ("gray.png", "little.tif", "big.tiff", "archive.cbz")
COMMENTS = ("label.png", "label.jpeg", "label.tiff")
LABEL = b"Synthetic image note 687"
SHOTS = ("01-precision", "02-export", "03-rotated", "04-comment")
SEQUENCE = ("setup", "01-precision", "display-gray.png", "guard-gray.png", "02-export", "copy-gray.png",
            "03-rotated", "display-little.tif", "guard-little.tif", "copy-little.tif", "display-big.tiff",
            "guard-big.tiff", "copy-big.tiff", "display-archive.cbz", "04-comment", "copy-label.png",
            "copy-label.jpeg", "copy-label.tiff", "intact", "finished")


def screen(path, size, rotated=False):
    with Image.open(regular(path)) as picture:
        require(picture.format == "PNG" and picture.size == size, "unexpected display")
        rgb = picture.convert("RGB")
    if rotated:
        rgb = rgb.transpose(Image.Transpose.ROTATE_90)
    # At 100% zoom each displayed level occupies exactly two columns.
    row = b"".join(bytes([i])*6 for i in range(256))
    data = rgb.tobytes()
    stride = rgb.width*3
    first = data.find(row)
    require(first >= 0 and first % 3 == 0 and first % stride+len(row) <= stride
            and data.count(row) == 256 and all(data.startswith(row, first+y*stride) for y in range(256)),
            "incomplete visible gradient")


def check_ramp(path, index):
    data = path.read_bytes()
    if index == 0:
        require(data.startswith(b"\x89PNG\r\n\x1a\n") and data[24:26] == b"\x10\0", "not grayscale 16-bit PNG")
    else:
        require(data[:2] == (b"II" if index == 1 else b"MM"), "wrong TIFF byte order")
    with Image.open(path) as picture:
        require(picture.format == ("PNG" if index == 0 else "TIFF") and picture.size == (512, 256),
                "wrong gradient size")
        if index:
            require(picture.tag_v2[258] == (16,), "wrong TIFF samples")
        column = [level*256+delta for level in range(256) for delta in (0, 255)]
        integers = picture.convert("I")
        samples = integers.get_flattened_data() if hasattr(integers, "get_flattened_data") else integers.getdata()
        require(list(samples) == column*256, "raw samples differ")


def check_copy(path, entry, source, deep):
    require(entry["source"] == digest(source) and entry["output"] == digest(path)
            and entry["overwrite"] is (not deep) and "元数据" in entry["notes"]
            and "文字说明" in entry["notes"] and LABEL.decode() not in entry["notes"]
            and LABEL not in path.read_bytes(), "wrong copy, overwrite or metadata warning")
    with Image.open(path) as picture:
        require(picture.format == "PNG" and path.read_bytes()[24] == 8, "unexpected output precision")
        actual = picture.convert("RGBA").tobytes()
        size = picture.size
    if deep:
        require(all(t in entry["notes"] for t in ("16 位", "8 位", "不能覆盖")), "missing precision disclosure")
        expected = b"".join(bytes([y//2]*3+[255])*256 for y in range(512))
        require(size == (256, 512), "rotated size")
    else:
        with Image.open(source) as label:
            require(label.size == size == (128, 80) and label.format == source.suffix[1:].upper()
                    and label.format in ("PNG", "JPEG", "TIFF"), "unexpected label image")
            if label.format == "TIFF":
                description = label.tag_v2.get(270)
            elif label.format == "JPEG":
                description = label.info.get("comment")
            else:
                description = label.info.get("Description")
            require(description in (LABEL, LABEL.decode()), "missing original description")
            expected = label.convert("RGBA").tobytes()
    require(actual == expected and sha256(actual).hexdigest() == entry["pixels"], "wrong reopened pixels")


def check_precision(folder, stamp, modules):
    if stamp is None:
        require(not (folder/"installed.json").exists(), "expected development evidence")
    else:
        require(read(regular(folder/"installed.json")) == stamp, "wrong installation")
    events = read(regular(folder/"events.json"))
    require(tuple(e["event"] for e in events) == SEQUENCE and events[-1]["status"] == 0, "unfinished exercise")
    seen = {e["event"]: e for e in events}
    grid = folder/"precision"
    require(not folder.is_symlink() and not grid.is_symlink() and set(p.name for p in grid.iterdir())
            == {*DEEP, *COMMENTS, *(name+"-copy.png" for name in (*DEEP[:3], *COMMENTS))}, "unexpected files")
    originals = {name: digest(regular(grid/name)) for name in (*DEEP, *COMMENTS)}
    require(seen["setup"]["modules"] == modules and set(modules) == set(MODULES)
            and all(re.fullmatch("[0-9a-f]{64}", v) for v in modules.values())
            and seen["setup"]["originals"] == seen["intact"]["originals"] == originals, "application or inputs")
    gradient = sha256(b"".join(bytes([i]*3+[255])*2 for i in range(256))*256).hexdigest()
    for i, name in enumerate(DEEP):
        display = seen["display-"+name]
        require(display["pixels"] == gradient and display["bins"] == [512]*768
                and "16 位" in display["label"] and "8 位" in display["label"]
                and display["route"] == ("libvips · PNG", "libvips · TIFF", "libvips · TIFF", "归档只读条目")[i],
                "incorrect display or histogram")
        if i == 3:
            with zipfile.ZipFile(grid/name) as archive:
                png = (grid/DEEP[0]).read_bytes()
                require(archive.namelist() == ["image.png"] and archive.getinfo("image.png").file_size == len(png)
                        and archive.read("image.png") == png, "different archive entry")
        else:
            check_ramp(grid/name, i)
            guard = seen["guard-"+name]
            require(guard["code"] == "WRITE-DEPTH" and guard["original"] == originals[name],
                    "missing overwrite protection")
    for name in (*DEEP[:3], *COMMENTS):
        check_copy(regular(grid/(name+"-copy.png")), seen["copy-"+name], grid/name, name in DEEP)
    size = (1920, 1080) if stamp else (1440, 900)
    screenshots(folder, events)
    require(len({seen[s]["screenshot"] for s in SHOTS}) == 4, "duplicate screen")
    for name in SHOTS:
        path = regular(folder/(name+".png"))
        with Image.open(path) as picture:
            require(picture.format == "PNG" and picture.size == size, "unexpected screen")
            picture.verify()
        with Image.open(path) as picture:
            require(picture.convert("RGB").getcolors(32) is None, "empty screen")
    screen(folder/"01-precision.png", size)
    screen(folder/"03-rotated.png", size, rotated=True)


def review(root, number, tag):
    require(re.fullmatch("[a-z0-9-]+", tag), "run identifier")
    ref, source, version, _, packages, _ = verified_build(root, number)
    project = "sky-gallery-"+version.rsplit("-", 1)[0]
    with tarfile.open(packages/(project+".tar.gz"), "r:gz") as package:
        require(package.extractfile(project+"/SOURCE_COMMIT").read().decode().strip() == source, "source mismatch")
        modules = {m: sha256(package.extractfile(project+"/gallery/"+m+".py").read()).hexdigest() for m in MODULES}
    folder = root/"evidence"/("precision-real-"+tag)
    session(folder)
    check_precision(folder/"journey", dict(source=source, version=version), modules)
    location = " · "+folder.name+"/journey/events.json"
    rows = {
        "U7-20": [ref, "四种输入的 256 级灰阶和三个通道直方图相同，原大画面逐行核实"+location,
                  "通过", "显示取高 8 位，不代表 16 位屏幕输出"],
        "U8-24": [ref, "三种文字说明均在导出前提示会丢失，原图完整，三个 PNG 副本复开像素相符"+location,
                  "通过", "副本无原图说明"],
        "SAFE-47": [ref, "三张 16 位原图未显示覆盖按钮，写入层拒绝覆盖，旋转后另存为 8 位副本逐像素正确"+location,
                    "通过", "原件逐一检查样本值和摘要"],
    }
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("group")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.group), ensure_ascii=False, indent=2))
