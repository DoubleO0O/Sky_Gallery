"""Check installed GUI journey evidence. Only explicit manual review credits visual judgments."""
import argparse
from pathlib import Path
import json
import re

from PIL import Image

from acceptance import render
from journey_steps import check_log, exact, ordered
from payloads import regular_bytes
from record_modules import digest, read, require, screenshots, verified_build


def session(folder):
    outputs = read(folder/"outputs.json")
    require(len(outputs) == 1 and outputs[0]["active"] and outputs[0]["name"].startswith("HEADLESS-")
            and tuple(outputs[0]["rect"][axis] for axis in ("width", "height")) == (1920, 1080), "display")
    versions = (folder/"versions.txt").read_text().splitlines()
    require(versions[-1] == "1000" and all(any(v.startswith(tool+" ") for v in versions)
            for tool in ("gtk4", "sway", "python-pillow", "bubblewrap")), "private desktop")
    log = (folder/"test.log").read_text(errors="replace")
    require("Traceback (most recent call last)" not in log and "AssertionError" not in log, "journey error")


def events_for(folder, stamp, captures=(), *, repeated=()):
    require(read(folder/"installed.json") == stamp, "installed package mismatch")
    events = read(folder/"events.json")
    require(events[-1] == {"event": "finished", "status": 0}, "unfinished GTK journey")
    seen = {}
    for e in events:
        name = e["event"]
        if name == "small-with-panes" and name in seen:
            # The geometry and its associated capture have the same label.
            require(set(e) == {"event", "screenshot"} and "screenshot" not in seen[name]
                    and "canvas" in seen[name], "ambiguous narrow window capture")
            seen[name] = {**seen[name], **e}
        else:
            require(name not in seen or name in repeated, "duplicate event "+name)
            seen[name] = e
    screenshots(folder, events)
    for name in captures:
        require(seen[name]["screenshot"], "missing capture "+name)
        with Image.open(folder/(name+".png")) as image:
            require(image.format == "PNG" and image.size == (1920, 1080), "wrong screen dimensions")
            image.verify()
    return events, seen


def layout(folder, stamp, reviewed):
    phases = {
        "initial": "dark-focus narrow search-crop crop search-save search-histogram histogram fullscreen "
                   "preferences light-1.25 light-1.5 light-2",
        "window": "two-windows", "tab": "tabs three-panels", "restore": "reopened small-with-panes",
        "default": "reset",
    }
    combined = read(folder/"events.json")
    require([row["phase"] for row in combined] == list(phases), "layout processes")
    detail = {}
    for row in combined:
        phase = row["phase"]
        events, detail[phase] = events_for(folder/phase, stamp, phases[phase].split(), repeated=("scaled",))
        require(row["events"] == events, "layout summary differs")
    start, windows, tabs, restored, reset = detail.values()
    require(start["default-replacement-and-drafts"]["tools"] == 12 and
            start["default-replacement-and-drafts"]["focus"] == "Button", "toolbar and focus")
    require(start["resize"] == dict(event="resize", width=430, height=400,
                                    visible=["open", "previous", "next", "out", "in"]), "overflow")
    scales = [(e["scale"], e["width"], e["height"]) for e in combined[0]["events"] if e["event"] == "scaled"]
    require(scales == [(1.25, 1536, 864), (1.5, 1280, 720), (2, 960, 540)], "fractional scaling")
    saved = start["window-preferences-saved"]
    require(saved["order"][:2] == ["previous", "open"] and saved["keys"] == 3, "reorder")
    require(windows["independent-windows"] == dict(event="independent-windows", windows=2, restored=True),
            "independent windows")
    for row in (tabs["panes"], restored["reopened-panes"]):
        require((row["left"], row["right"], row["bottom"]) == (325, 348, 152), "panel dimensions")
    small = restored["small-with-panes"]
    require(small["width"] == 430 and small["canvas"] >= 140 and small["right"] and not small["left"],
            "narrow panels")
    require(restored["reset"]["order"][:2] == ["open", "previous"] and reset["reopened-reset"]["defaults"],
            "layout reset")
    result = {
        "U2-01": "两次交换打开顺序，首次配置下单窗单页",
        "U2-02": "第二进程读到独立窗口选项，两个窗口保持不同图片",
        "U2-03": "第五进程重新读到替换选项，反向打开后单窗单页",
        "U2-04": "第三进程按标签偏好打开，两页分别保留",
        "U2-05": "旋转后打开外部列表自动保留草稿页，返回后像素和撤销正常",
        "U2-06": "两组反序列表用 Ctrl+PageUp、Ctrl+Tab 切换，索引及像素正确",
        "U2-07": "各标签保持独立倍率和偏移，回切逐一相等",
        "U3-01": "前进后第二张中心色和文件均正确",
        "U3-02": "后退返回第一张，中心色和文件均正确",
        "U3-10": "430×400 浮窗全屏后按 Esc 恢复宽度",
        "U3-18": "改翻图后第二进程在画布内外滚动切换文件",
        "U3-19": "在角落和画布中心反向滚动，均执行翻图",
        "U4-01": "点击顶部前后按钮，文件及中心色往返正确",
        "U4-02": "工具栏放大后适应窗口，恢复原倍率",
        "U4-03": "顶部旋转形成预览，保护草稿并撤销回原图",
        "U4-11": "左栏调整为 325，重开保持，窄屏隐藏后恢复",
        "U4-13": "右栏调整为 348，重启与宽窄切换后保持",
        "U4-15": "底栏 152，重启和窗口变化后保持",
        "U4-16": "状态栏关闭后跨进程保留，重置后显示",
        "U4-17": "把上一张移到打开之前，跨进程顺序一致",
        "U4-18": "紧凑样式与工具顺序在重开后仍生效",
        "U4-19": "恢复默认工具栏和面板，第五进程确认",
        "U4-20": "搜索裁剪，唯一命中并打开对应工具",
        "U4-21": "搜索压缩，唯一命中并打开另存与压缩对话框",
        "U4-22": "搜索直方图，唯一命中并展开图表",
        "U5-08": "430×400 进入三个搜索结果，属性区可见且画布保留至少 140 像素",
        "U5-10": "实际 F11 进入后 Esc 返回原浮窗",
        "U5-11": "检索框输入 r、i 和方向键未改变图片、编辑或侧栏",
        "U5-12": "五次进程依次验证窗口行为、面板、主题和重置",
        "I3-10": "无 Mirror 的独立 Sway 桌面正常打开、显示并切换窗口",
    }
    if reviewed:
        result.update({"U5-01": "人工检查浅色标题、图标和属性面板对比度",
                       "U5-02": "人工检查深色标题、状态栏、搜索和工具栏",
                       "U5-04": "Tab 从画布移动至打开按钮，实际画面有可见蓝色焦点框",
                       "U5-07": "125% 和 150% 合成输出核对标题、工具和图像，未见裁切错位"})
    return result


def library(folder, stamp):
    events, ui = events_for(folder, stamp, "01-tag 02-filters 03-duplicates 04-library 05-player 06-adjusted".split(),
                            repeated=("pointer-resize",))
    _, fresh = events_for(folder/"reopened", stamp, ["07-restored"])
    mark, after, saved = ui["catalog-filter"], fresh["restored"], ui["saved"]
    require(ui["no-implicit-index"]["skipped_video"] and ui["no-implicit-index"]["strip"] >= 5, "no scan")
    require(mark["rating"] == after["rating"] == 4 and mark["favorite"] and after["favorite"]
            and mark["signed_color"] == after["color"] == "#397acc", "lost metadata")
    require(after["collections"] == 2 and after["items"] == 6 and after["roots"] == 1
            and saved["unchanged"] == 8 and after["process"] != saved["process"], "library restart")
    require((saved["left"], saved["strip"]) == (after["left"], after["strip"]) == (304, 132), "drag restore")
    drags = [e for e in events if e["event"] == "pointer-resize"]
    require([e["axis"] for e in drags] == [0, 1]
            and all(e["actual"] == e["target"] and abs(e["delta"]) >= 12 for e in drags), "pointer movement")
    require("1 组内容相同，1 对视觉相似" in ui["duplicates"]["summary"], "duplicate groups")
    play = ui["user-video-launch"]
    require(play["mime"].startswith("video/") and play["player"] == "ffplay" and play["prior_windows"] == 0,
            "explicit video launch")
    return {
        "U4-07": "顶部收藏经确认后生效，独立进程重开保留",
        "U4-12": "分别切换相册和标签，均只显示正确成员，取消后恢复六项",
        "U5-13": "含 AVI 的目录正常枚举，图片列表和缩略图排除视频",
        "U5-14": "选中视频选项后出现缩略图，未启动播放器",
        "U5-15": "点击前无播放窗口，点击后出现隔离 MIME 关联的 FFplay，重开未自动播放",
        "U6-01": "浏览、打开侧栏、拒绝索引，均未创建图库",
        "U6-02": "明确批准后只登记一个目录，五张图，选装视频后共六项",
        "U6-03": "建立相册、移出再加入，复开成员正确且源摘要不变",
        "U6-04": "命名标签、颜色 #397acc 和成员跨进程保留",
        "U6-05": "第二进程加载原图和同一图库，收藏仍在",
        "U6-06": "重开时记录和评分控件均为四星",
        "U6-07": "组合相册、标签、最低四星与收藏，仅返回目标项",
        "U6-08": "中文名称搜索只返回预期原件",
        "U6-09": "拍摄日期筛选仅返回带目标 EXIF 日期的样本",
        "U6-11": "一组相同和一对相似分别呈现，八项输入摘要均未改变",
    }


def inspect(folder, stamp):
    _, ui = events_for(folder, stamp, ["01-properties", "02-profile", "03-white", "04-black"])
    info, profile, raw = ui["exif-iptc-xmp-icc-gps"], ui["icc-reference"], ui["raw"]
    original = folder/"桌面试图"
    require(info["file"] == digest(original/"拍摄参数.jpg") and info["camera_fields"] >= 7, "test EXIF")
    require(profile["file"] == digest(original/"透明色彩.png") and profile["checked_pixels"] == 288000
            and profile["bins"] == 768 and 0 <= profile["maximum_channel_error"] <= 2
            and profile["alpha"] == "exact", "color reference")
    require(ui["03-white"]["screenshot"] != ui["04-black"]["screenshot"], "background")
    require(ui["exr"]["display"] == ui["hdr"]["display"] == "SDR 映射", "mapping")
    require(raw["source"] == [3474, 2314] and raw["embedded"] == [3456, 2304], "RAW paths")
    return {
        "U4-14": "单独收起直方图后图表隐藏，再次调用显示命令展开",
        "U7-01": "方向校正后的显示尺寸为 280×420，符合输入",
        "U7-04": "与 ExifTool 写入的 1/200 秒、ƒ/4、ISO 200、50 mm 逐项匹配",
        "U7-05": "方向 6 标明 90°，输出尺寸已交换",
        "U7-06": "EXIF 至少七项，逐项核对型号、拍摄时间及曝光参数",
        "U7-07": "IPTC 关键词与样本一致",
        "U7-08": "XMP 标题与样本一致",
        "U7-09": "有配置时界面标明 ICC 转为 sRGB，停用后标明未转换",
        "U7-10": "合成南纬及西经符号正确，定位区默认折叠",
        "U7-11": "无标签图未显示虚构的 EXIF、IPTC、XMP 或 GPS",
        "U7-13": "白底与黑底切换状态和屏幕均变化",
        "U7-14": "取样 12,16，坐标与十六进制 RGBA 一致",
        "U7-15": "独立统计 RGB 各 256 个区间，768 项全部相同",
        "U7-16": f"A98 转 sRGB 对照 288000 像素，最大通道误差 {profile['maximum_channel_error']}，透明度逐字节一致",
        "U7-17": "切到内嵌预览 3456×2304，明确标注来源",
        "U7-18": "切回实际显影 3474×2314，明确区分预览",
        "U7-19": "EXR 和 HDR 都显示 SDR 映射，不推断硬件 HDR",
    }


def media(folder, stamp):
    _, ui = events_for(folder, stamp, ["01-compare", "page-GIF", "page-ZIP", "page-多页PDF"])
    require(ui["lock-compare-slideshow"]["final"] == 1, "slideshow")
    for name in ("GIF", "PNG", "WEBP", "动态AVIF", "TIFF", "ZIP", "多页PDF", "RAR", "7Z", "CBZ", "CBR"):
        e = ui[name]
        plays = {"GIF": 3, "PNG": 2, "WEBP": 2, "动态AVIF": 3}.get(name, 0)
        time = e["rendered_ms"]
        require(e["order"] == [0, 1, 2]*max(plays, 1) and len(e["order"]) == len(time)
                and e["delays"] == ([100, 200, 300]*plays if plays else [0, 0, 0]), name)
        require(time[0] == 0 and all(b > a and b-a+5.1 >= delay for a, b, delay in
                                     zip(time, time[1:], e["delays"])), "frame interval")
    return {
        "U3-11": "F5 按一秒间隔到第二张，在边界自动停止",
        "U3-12": "四种动画播放、暂停后观察 400 毫秒，帧未前进",
        "U3-13": "逐页前后核对并恢复动画，帧序、循环与最小间隔通过",
        "U3-14": "并排画布左右图像中心色分别与两张参考图相符",
        "U3-16": "同尺寸连拍切换后倍率 2 与偏移 48、−12 保持",
    }


def edit(folder, stamp):
    _, ui = events_for(folder, stamp, ["01-edit", "02-export", "03-batch"])
    before = ui["draft-undo-redo-export"]
    files = folder/"桌面试图"
    require(ui["batch-export"]["count"] == 2 and before["original"] == digest(files/"01 云海 #1.png")
            and before["exported"] == digest(files/"另存结果.png"), "export identity")
    with Image.open(files/"01 云海 #1.png") as original, Image.open(files/"另存结果.png") as saved:
        rotated = original.convert("RGBA").transpose(Image.Transpose.ROTATE_270)
        require(saved.size == rotated.size and saved.convert("RGBA").tobytes() == rotated.tobytes(),
                "rotation pixels")
    for i, name in enumerate(("01 云海 #1.png", "02 山谷 (青).png"), start=1):
        with Image.open(files/name) as original, Image.open(files/f"画廊-{i:03}.png") as saved:
            require(saved.size == original.size and saved.convert("RGBA").tobytes() ==
                    original.convert("RGBA").tobytes(), "batch pixels")
    return {"U8-02": "实装另存后重新读取，640×960 的全部 RGBA 与独立旋转结果一致",
            "U8-13": "批量预览无冲突，两项成功并分别复开，全部 RGBA 对照通过",
            "U8-16": "带草稿关闭标签出现保护提示，取消后编辑仍在",
            "U8-17": "默认另存对话框生成独立副本，原件 SHA-256 保持"}


LOAD_SHOTS = ("00-unavailable", "01-before-scan", "02-after-navigation")


def load_steps(events):
    order = ("lazy-controls", LOAD_SHOTS[0], "early-gate-recovered", LOAD_SHOTS[1],
             "delayed-enumeration", LOAD_SHOTS[2], "latest-after-31", "finished")
    ui = ordered(events, order, LOAD_SHOTS)
    for name, fields in (
        ("lazy-controls", dict(editor=False, commands=False, transactions=False)),
        ("early-gate-recovered", dict(original_unchanged=True)),
        ("delayed-enumeration", dict(count=12)),
        ("latest-after-31", dict(index=1)),
    ):
        exact(ui[name], dict(event=name, **fields), "wrong loading step "+name)


def load(folder, stamp):
    events, _ = events_for(folder, stamp, LOAD_SHOTS)
    load_steps(events)
    check_log(regular_bytes(folder.parent/"test.log", 512*1024), events)
    return {"U3-20": "首图延后加载组件管理，禁用格式后可恢复，慢枚举时先出完整图，切换 31 次后核对 12 MP 实图中心像素"}


TESTS = {"layout": layout, "library": library, "inspect": inspect, "media": media, "edit": edit, "load": load}


def review(root, build, run, group, *, reviewed_layout=False):
    require(group in TESTS and re.fullmatch("[a-z0-9-]+", run), "run")
    ref, commit, version, *_ = verified_build(root, build)
    stamp = dict(source=commit, version=version)
    stem = f"{group}-real-{run}"
    path = root/"evidence"/stem
    session(path)
    rows = {}
    args = (reviewed_layout,) if group == "layout" else ()
    for case, result in TESTS[group](path/"journey", stamp, *args).items():
        rows[case] = [ref, result+" · "+stem+"/journey/events.json", "通过", "开发实装，最终候选重跑"]
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("private_root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    parser.add_argument("group", choices=TESTS)
    parser.add_argument("--reviewed-layout", action="store_true", help="Layout screenshots also inspected by eye")
    args = parser.parse_args()
    print(json.dumps(review(args.private_root, args.build, args.run, args.group,
                            reviewed_layout=args.reviewed_layout), ensure_ascii=False, indent=2, sort_keys=True))
