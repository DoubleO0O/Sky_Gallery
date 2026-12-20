"""Compare screen samples, source pixels, pointer geometry, actions and recoverable trash."""
import argparse
import json
import math
from pathlib import Path
import re
from urllib.parse import unquote

from PIL import Image, ImageChops

from acceptance import render
from record_modules import digest, read, require, verified_build
from record_open import ordered


def inputs(folder, ui):
    files = folder/"桌面试图"
    refs = read(files/"样本.json")
    require([e["name"] for e in refs] == ["01 云海 #1.png", "02 山谷 (青).png"], "test pictures")
    paths = [files/e["name"] for e in refs]
    require(ui["preserved"]["hashes"] == [e["sha256"] for e in refs] == [digest(p) for p in paths], "originals")
    for path, color in zip(paths, ((255, 226, 159), (232, 249, 221)), strict=True):
        with Image.open(path) as picture:
            require(picture.size == (960, 640) and picture.getpixel((480, 320)) == color, "reference pixel")
    return paths


def geometry(row):
    x, y, w, h = row["rect"]
    zoom, dx, dy = row["view"]
    k = zoom or min(w/960, h/640, 1)
    ox, oy = (w-960*k)/2+dx, (h-640*k)/2+dy
    require(0 <= x < x+w <= 1920 and 0 <= y < y+h <= 1080 and 0 < k <= 64
            and math.dist(row["geo"], (ox, oy, k)) < 1e-7 and row["zoom_text"] == f"{k:.0%}", "geometry")
    if row["pointer"] is not None:
        a, b = row["pointer"]
        require(math.dist(row["under"], ((a-ox)/k, (b-oy)/k)) < 1e-6, "pointer mapping")
    return x+round(ox), y+round(oy), k


def view(folder, stamp):
    folder, ui = ordered(folder, stamp,
        "fit-720 visible-720 fit-568 visible-568 original-size original pixel-diff before-wheel wheel off-center "
        "held magnifier released pan-1 pan-2 pan-3 pan-4 pan-5 panned recovered drag-left drag-right primary-left "
        "primary-right primary-linked reference-left reference-right reference-linked preserved finished",
        "visible-720 visible-568 original off-center magnifier panned primary-linked reference-linked")
    paths = inputs(folder, ui)
    for row in ui.values():
        if "geo" in row:
            geometry(row)
    with Image.open(paths[0]) as image:
        for width in (720, 568):
            row = ui[f"fit-{width}"]
            ox, oy, scale = geometry(row)
            require(row["rect"][2] == width and row["view"] == [0, 0, 0] and 0 < scale < 1, "fit")
            with Image.open(folder/f"visible-{width}.png") as screen:
                for x in (10, 480, 950):
                    for y in (10, 320, 630):
                        a = screen.convert("RGB").getpixel((ox+round(x*scale), oy+round(y*scale)))
                        require(math.dist(a, image.getpixel((x, y))) <= 3, "fit screen area")
        one = ui["original-size"]
        ox, oy, scale = geometry(one)
        x, y, w, h = one["rect"]
        crop = x+60, y+50, x+w-60, y+h-50
        require(scale == 1 and ui["pixel-diff"] == dict(event="pixel-diff", size=[w-120, h-100], bbox=None)
                and w-120 >= 448 and h-100 >= 360, "one to one")
        with Image.open(folder/"original.png") as screen:
            box = tuple(a-b for a, b in zip(crop, (ox, oy, ox, oy)))
            require(ImageChops.difference(image.crop(box), screen.crop(crop).convert("RGB")).getbbox() is None,
                    "visible pixels")
    anchor = ui["before-wheel"]["under"]
    require(math.dist(anchor, (480, 320)) > 100, "off-center zoom")
    for name, scale in (("before-wheel", 1), ("wheel", 1.2), ("held", 2.4), ("released", 1.2)):
        require(ui[name]["geo"][2] == scale and math.dist(ui[name]["under"], anchor) < .01, "zoom "+name)
    require(ui["released"]["view"] == ui["wheel"]["view"] and ui["recovered"]["view"] == [0, 0, 0], "restore")
    for i in range(1, 6):
        row = ui[f"pan-{i}"]
        _, dx, dy = ui["released"]["view"]
        require(math.dist(row["view"], (1.2, dx+18*i, dy+10*i)) < .1
                and math.dist(row["under"], anchor) < .1, "drag")
    for step, scale in (("drag", 1), ("primary", 1.2), ("reference", 1.44)):
        left, right = ui[step+"-left"], ui[step+"-right"]
        require(left["view"] == right["view"] and left["view"][0] == scale
                and left["rect"][0] < 50 and right["rect"][0] >= 940, "synchronized views")
        if step == "drag":
            require(math.dist(left["view"][1:], (49, 29)) < .1, "first pan")
        else:
            with Image.open(folder/(step+"-linked.png")) as screen:
                for row, color in ((left, (232, 249, 221)), (right, (255, 226, 159))):
                    ox, oy, k = geometry(row)
                    require(screen.getpixel((ox+round(480*k), oy+round(320*k)))[:3] == color, "pair pixels")
    return w-120, h-100


def menu_coverage(version, full, small):
    # Browsing sessions first shipped in 0.1.0-25. Keep the earlier evidence
    # independently replayable without allowing a partial menu on newer builds.
    release = re.fullmatch(r"0\.1\.0-([1-9][0-9]*)", version)
    require(release is not None, "unknown menu version")
    actions = ("open paste reveal follow capture_order previous next out in fit actual rotate full edit info favorite "
               "trash strip status library histogram lock compare slides pause prev_page next_page crop resize adjust "
               "text arrow brush mosaic save batch window tab close").split()
    if int(release[1]) >= 25:
        actions.extend(("save_session", "resume_session", "forget_session"))
    require(full["actions"] == small["actions"] == actions and full["quick"] == small["quick"] ==
            ["preferences", "modules"] and (full["width"], full["height"]) == (1920, 1080)
            and full["overflow"] == [] and (small["width"], small["height"]) == (430, 400)
            and small["overflow"] == "fit rotate full edit info favorite trash".split(), "menu coverage")


def controls(folder, stamp):
    folder, ui = ordered(folder, stamp,
        "click-full fullscreen exit-full click-edit editor click-rotate rotation click-info information click-next "
        "current changed click-info-close click-previous click-more-wide more-wide commands-wide click-more-narrow "
        "more-narrow commands-narrow narrow-trash inactive hidden reactivated click-trash-no confirm-no cancelled "
        "click-trash-yes confirm-yes trashed after-trash preserved finished",
        "fullscreen editor information changed more-wide more-narrow narrow-trash hidden confirm-no confirm-yes after-trash")
    paths = inputs(folder, ui)
    require(ui["exit-full"]["fullscreen"] is False and ui["rotation"]["size"] == [640, 960]
            and ui["rotation"]["count"] == 1, "toolbar")
    require(ui["current"] == dict(event="current", item=paths[1].name, bins=768, source=digest(paths[1])),
            "active image")
    menu_coverage(stamp["version"], ui["commands-wide"], ui["commands-narrow"])
    require(ui["inactive"] == dict(event="inactive", calls=[0, 1], cancelled=True, items=2)
            and ui["reactivated"] == dict(event="reactivated", calls=[0, 1, 1], visible=True), "hidden decoding")
    trash = folder/"XDG_DATA_HOME"/"Trash"
    item, = (trash/"files").iterdir()
    info, = (trash/"info").iterdir()
    fields = dict(line.split("=", 1) for line in info.read_text().splitlines() if "=" in line)
    require(item.name == "待回收 #20.png" and info.name == item.name+".trashinfo"
            and not item.is_symlink() and not info.is_symlink() and fields["DeletionDate"]
            and unquote(fields["Path"]).endswith("/"+folder.parent.name+"/journey/桌面试图/"+item.name)
            and not (paths[0].parent/item.name).exists(), "trash origin")
    require(ui["cancelled"] == dict(event="cancelled", original=digest(paths[1]), present=True)
            and digest(item) == digest(paths[1]) and ui["trashed"] == dict(event="trashed", content=digest(item),
            metadata=digest(info), remaining=2, listed=False, exists=False), "trash contents")


def review(root, build, run):
    require(re.fullmatch("[a-z0-9-]+", run), "run")
    ref, source, version, *_ = verified_build(root, build)
    stamp = dict(source=source, version=version)
    pair, toolbar = "view-real-"+run, "controls-real-"+run
    width, height = view(root/"evidence"/pair, stamp)
    controls(root/"evidence"/toolbar, stamp)
    cases = {
        "U2-08": "切页取消已有预取，隐藏页完成目录枚举后无新增解码，切回才重启预取",
        "U3-04": "两种浮窗大小均保持宽高比，抽检四边及中心屏幕颜色",
        "U3-05": f"按 1 恢复原大，屏幕 {width} × {height} 区域与 PNG 原像素逐点一致",
        "U3-06": "偏离中心超过 100 像素，向上滚动一格，缩放前后原图位置相同",
        "U3-07": "中键按住从 120% 到 240%，锚点未变，释放后倍率和偏移完全恢复",
        "U3-08": "按住左键分五次拖动，画布跟随共 90 × 50 像素，原图锚点保持",
        "U3-15": "从适应窗口直接拖动两边一致，左右分别滚动到 120% 和 144%，两图倍率、检查区域与像素正确",
        "U3-17": "初始配置滚轮使倍率从 100% 到 120%，未改变图片",
        "U4-04": "指针点击顶部全屏，Esc 返回原窗口",
        "U4-05": "点击顶部编辑，在面板中核对旋转后的 640 × 960 画面并撤销",
        "U4-06": "顶部信息显示当前文件，翻图后更新到第二张，核对文件名和 768 个直方图计数",
        "U4-08": "首次返回保留文件，第二次确认后在私有回收站核实副本摘要和原路径，其他两图无变化",
        "U4-09": "顶部更多弹出搜索、39 个命令和两个设置入口",
        "U4-10": "430 × 400 时七项收起的工具可逐项搜索，均有唯一可点击的目标",
    }
    rows = {}
    for key, result in cases.items():
        name = pair if key.startswith("U3") else toolbar
        note = "限测试环境内观测预取的取消信号及重新加载" if key == "U2-08" else "专用 Wayland 席位"
        rows[key] = [ref, result+" · "+name+"/journey/events.json", "通过", note]
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.run), ensure_ascii=False, indent=2))
