"""Verify the editor's saved files independently of the Gallery decoder and edit history."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from PIL import Image, ImageChops, ImageStat

from acceptance import render
from record_modules import digest, read, require, verified_build
from record_ui import events_for, session


SCREENS = "text-canvas arrow-canvas brush-canvas mosaic-canvas flatten-review still-review".split()
SEQUENCE = ("inputs crop resize adjust horizontal vertical clockwise text-canvas text arrow-canvas arrow "
            "brush-canvas brush mosaic-canvas mosaic history restored low high web print flatten-review "
            "flatten still-review still intact finished").split()
FORMATS = {"low": "jpeg", "high": "jpeg", "flatten": "jpeg", "web": "webp", "print": "tiff"}
INK = (246, 81, 65)


def sha(img):
    return hashlib.sha256(img.convert("RGBA").tobytes()).hexdigest()


def shape(image, original, bounds, minimum):
    difference = ImageChops.difference(image, original)
    left, top, right, bottom = bounds
    actual = difference.getbbox()
    require(actual and actual[0] >= left and actual[1] >= top and actual[2] <= right and actual[3] <= bottom,
            "changes outside annotation")
    require(sum(n for n, color in image.crop(bounds).getcolors(100000) if color == INK) >= minimum, "annotation")


def verify(root, events):
    require([e["event"] for e in events] == SEQUENCE and events[-1]["status"] == 0, "operation sequence")
    items = {e["event"]: e for e in events}
    grid = root/"原图与副本"
    names = ("色板.png", "透明.png", "动画.gif")
    originals = {p: digest(grid/p) for p in names}
    require(originals == items["inputs"]["originals"] == items["intact"]["originals"]
            and len(set(originals.values())) == 3, "changed input")
    with Image.open(grid/names[0]) as source:
        require(source.format == "PNG" and source.size == (384, 256), "reference")
        original = source.convert("RGB")
    require(items["inputs"]["pattern"] == sha(original)
            and original.tobytes() == bytes(c for y in range(256) for x in range(384)
                                           for c in ((x*3+y) % 217, (x+2*y) % 226, 40+((x//2) ^ y) % 165)),
            "reference pixels")
    with Image.open(grid/names[1]) as tagged:
        require(tagged.format == "PNG" and tagged.size == original.size and tagged.info["icc_profile"]
                and tagged.getexif()[270] == "Synthetic colour grid"
                and tagged.getchannel("A").getextrema() == (0, 255), "tagged input")
        flattened = Image.new("RGB", original.size, "white")
        flattened.paste(tagged, mask=tagged.getchannel("A"))
    outputs = {}
    files = set(names)
    for case in (v for v in SEQUENCE if v not in SCREENS + ["inputs", "intact", "history", "finished"]):
        event = items[case]
        ext = FORMATS.get(case, "png")
        src = names[1 if case == "flatten" else 2 if case == "still" else 0]
        name = case+"."+ext
        path = grid/name
        require(event["source"] == src and event["original"] == originals[src] and event["file"] == name
                and not path.is_symlink() and event["sha256"] == digest(path)
                and event["bytes"] == path.stat().st_size, "receipt "+case)
        files.add(name)
        with Image.open(path) as image:
            require(image.format == event["format"] == ext.upper() and list(image.size) == event["size"]
                    and image.width*image.height <= 384*256 and getattr(image, "n_frames", 1) == 1, "format "+case)
            require(270 not in image.getexif() and not image.info.get("icc_profile"), "unexpected metadata")
            require(event["reopened"] == sha(image), "reopened pixels "+case)
            if ext in ("png", "tiff"):
                require(event["before"] == event["reopened"], "lossless export "+case)
            outputs[case] = image.convert("RGB")
    require(len(outputs) == 17 and {p.name for p in grid.iterdir()} == files, "unexpected or missing file")
    ref = Image.Transpose
    right = original.transpose(ref.ROTATE_270)
    second = right.transpose(ref.FLIP_LEFT_RIGHT)
    last = second.transpose(ref.ROTATE_90)
    expected = dict(crop=original.crop((37, 19, 235, 166)), horizontal=original.transpose(ref.FLIP_LEFT_RIGHT),
                    vertical=original.transpose(ref.FLIP_TOP_BOTTOM), clockwise=right, print=original, restored=last,
                    adjust=original.point(lambda c: c//2), resize=original.resize((243, 162), Image.Resampling.LANCZOS))
    for key, img in expected.items():
        require(outputs[key].size == img.size and outputs[key].tobytes() == img.tobytes(), key+" pixels")
    states = list(map(sha, [original, right, second, last]))
    require(items["history"]["states"] == [states[i] for i in (0, 1, 2, 3, 2, 1, 0, 1, 2, 3)]
            and items["restored"]["operations"] == ["rotate", "flip", "rotate"], "history order")
    shape(outputs["text"], original, (60, 58, 350, 134), 180)
    require(items["text"]["args"] == [[64, 64, "天空 Gallery", 32, [*INK, 255]]], "text position")
    arrow, brush = outputs["arrow"], outputs["brush"]
    shape(arrow, original, (44, 128, 305, 160), 1300)
    require(all(arrow.getpixel(p) == INK for p in ((48, 144), (145, 144), (302, 144), (283, 151), (283, 137))),
            "arrow head and shaft")
    shape(brush, original, (34, 48, 322, 199), 1750)
    require(all(brush.getpixel(p) == INK for p in ((40, 54), (80, 122), (120, 190), (164, 124),
                                                    (208, 58), (262, 124), (315, 191))), "brush path")
    mosaic = outputs["mosaic"]
    box = (52, 50, 220, 186)
    require(items["mosaic"]["args"] == [[52, 50, 168, 136, 18]]
            and ImageChops.difference(original, mosaic).getbbox() == box, "mosaic extent")
    blocks = mosaic.crop(box)
    require(len(set(blocks.tobytes())) > 20 and blocks.getcolors(63) and len(blocks.getcolors(63)) >= 55
            and len(blocks.crop((1, 1, 17, 17)).getcolors()) == 1, "mosaic blocks")
    error = {k: sum(ImageStat.Stat(ImageChops.difference(outputs[k], original)).mean)/3
             for k in ("low", "high", "web")}
    require(items["low"]["quality"] == 18 and items["high"]["quality"] == 96
            and items["low"]["bytes"] < items["high"]["bytes"]
            and 0 < error["high"] < error["low"] < 22 and error["web"] < 14, "compression vs quality")
    require(all(items[k]["before"] == states[0] for k in ("low", "high", "web", "print")), "transcode source")
    with Image.open(grid/names[2]) as movie:
        require(movie.format == "GIF" and movie.n_frames == 2 and items["still"]["part"] in (0, 1)
                and "只保留当前动画帧" in items["still"]["notes"], "animation warning")
        movie.seek(items["still"]["part"])
        require(sha(movie) == sha(outputs["still"]), "selected frame")
    notes = items["flatten"]["notes"]
    require(all(s in notes for s in ("JPEG 不支持透明度", "白色", "ICC 配置不会写入", "不会复制 EXIF", "有损压缩"))
            and min(outputs["flatten"].getpixel((48, 48))) >= 250
            and max(ImageStat.Stat(ImageChops.difference(outputs["flatten"], flattened)).mean) < 5,
            "loss notes or compositing")
    return items["low"]["bytes"], items["high"]["bytes"], error


def review(root, build, run):
    require(re.fullmatch("[a-z0-9-]+", run), "evidence group")
    ref, source, version, *_ = verified_build(root, build)
    name = "edits-real-"+run
    folder = root/"evidence"/name
    session(folder)
    events, facts = events_for(folder/"journey", dict(source=source, version=version), SCREENS)
    require(facts["inputs"]["seat"] == "wayland", "actual pointer events required")
    low, high, error = verify(folder/"journey", events)
    checks = {
        1: "从 (37,19) 精确裁出 198×147，复开逐像素一致",
        2: "顺时针旋转 90°，落盘后 256×384 像素映射一致",
        3: "水平、垂直各导出一张，逐像素核对",
        4: "锁定比例宽 243 自动得高 162，复开尺寸与像素正确",
        5: f"JPEG 质量 18 和 96 分别 {low}、{high} 字节，平均绝对误差 {error['low']:.2f} 和 {error['high']:.2f}",
        6: "PNG、JPEG、WebP、TIFF 文件头、复开像素及损失范围正确",
        7: "实际点选写入中英文字，复开检查墨色面积及范围",
        8: "实际拖出箭头，复查起点、线段、两侧箭翼和尖端",
        9: "四点折线，复开核对拐点、线段和两端",
        10: "168×136 选区形成色块，外部像素未变",
        11: "亮度 50%，逐通道核对全部源像素减半",
        14: "连续撤销三次，每步与独立参考一致，最后恢复初始像素",
        15: "连续重做三次，各步像素摘要及最终文件一致",
        18: "JPEG 确认前提示铺白，复开核对透明区、其余颜色及原件",
        19: "两帧动画导出前提示仅当前帧，复开与所选帧相同",
        20: "导出前提示原 ICC 不写入，核实源有配置且副本不含配置",
        21: "导出前提示不复制 EXIF，核实原件保留描述、副本未携带",
    }
    rows = {f"U8-{key:02}": [ref, result+" · "+name+"/journey/events.json", "通过",
                              "开发实装，最终候选重跑"] for key, result in checks.items()}
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.run), ensure_ascii=False, indent=2))
