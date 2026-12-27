"""Reconcile installed launch, drag, desktop entry, accessibility and screen observations."""
import argparse
import json
from pathlib import Path
import re

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, verified_build
from record_ui import events_for, session


NAMES = ["-星空 #17% '月' \"光\".png", "黄昏 海面.png", "蓝色.png", "不在多选范围.png"]
COLORS = [(35, 91, 191), (218, 114, 32), (61, 172, 137), (174, 54, 77)]
ENTRIES = [f"0{i} 天空 #{i}%.png" for i in range(1, 4)]
SWATCHES = [(29, 125, 206), (231, 153, 59), (151, 67, 159)]


def capture(folder, name, expected, x=960):
    with Image.open(folder/(name+".png")) as screen:
        region = screen.crop((x-80, 460, x+80, 620)).convert("RGB")
        require(region.getcolors() == [(160*160, expected)], "screen pixels "+name)


def originals(folder, names, colors, size, ui):
    paths = [folder/name for name in names]
    require(not folder.is_symlink() and set(folder.iterdir()) == set(paths)
            and all(p.is_file() and not p.is_symlink() for p in paths), "files")
    require(ui["setup"]["hashes"] == ui["preserved"]["hashes"] == [digest(p) for p in paths]
            and ui["preserved"]["default"] == "imv.desktop", "originals or association changed")
    for path, expected in zip(paths, colors, strict=True):
        with Image.open(path) as image:
            require(image.format == "PNG" and image.size == size
                    and image.convert("RGB").getcolors() == [(size[0]*size[1], expected)], "fixture")


def ordered(folder, stamp, names, captures):
    session(folder)
    journey = folder/"journey"
    require(not (journey/"process.json").exists(), "development run")
    events, ui = events_for(journey, stamp, captures.split())
    require([e["event"] for e in events] == names.split(), "event sequence")
    return journey, ui


def opened(folder, stamp):
    folder, ui = ordered(folder, stamp,
        "setup standalone argv special buttons key-0 key-1 key-2 key-3 key-4 key-5 ordered chooser chosen "
        "selected after-chooser desktop desktop-launch desktop-next toolbar-chooser toolbar-chosen "
        "toolbar-selected preserved finished",
        "special ordered chooser selected desktop-launch toolbar-chooser toolbar-selected")
    originals(folder/"只读 相册 #A%", NAMES, COLORS, (720, 480), ui)
    entry = Path(__file__).resolve().parents[1]/"packaging/arch/io.github.DoubleO0O.SkyGallery.desktop"
    setup, standalone = ui["setup"], ui["standalone"]
    require(setup["installed"] is True and setup["uid"] == 1000 and setup["locale"] == "zh_CN.UTF-8"
            and setup["modes"] == [0o444]*4 and setup["directory"] == 0o555
            and setup["desktop"] == digest(entry) and "Exec=sky-gallery -- %F" in entry.read_text().splitlines(),
            "entry, permissions or locale")
    require(standalone["peers"] == [] and standalone["processes"] > 0
            and all(standalone["buses"][s] > 0 for s in ("user", "system")), "peer snapshot")
    first, second = ui["argv"]["pid"], ui["desktop"]["pid"]
    require(first != second and min(first, second) > 1, "desktop process")
    for event, i in (("argv", 0), *[(f"key-{n}", v) for n, v in enumerate((0, 2, 1, 1, 2, 0))],
                     ("chosen", 2), ("after-chooser", 1), ("desktop", 1), ("desktop-next", 0),
                     ("toolbar-chosen", 3)):
        row = ui[event]
        expected = second if event.startswith(("desktop", "toolbar")) else first
        require(row["index"] == i and tuple(row["rgb"]) == COLORS[i] and row["pid"] == expected
                and row["title"] == NAMES[i]+" — Sky Gallery", "selection "+event)
    for name, i in (("special", 0), ("ordered", 0), ("selected", 2), ("desktop-launch", 1), ("toolbar-selected", 3)):
        capture(folder, name, COLORS[i])
    buttons = ui["buttons"]
    labels = "打开图片 上一张 下一张 缩小 放大 适应窗口 向右旋转 切换全屏 轻编辑 图片信息 切换收藏 移到回收站 更多命令和搜索 关闭"
    require(buttons["names"] == [n["name"] for n in buttons["details"]]
            and [n.split()[0] for n in buttons["names"]] == labels.split()
            and all(n["focusable"] is True and n["role"] in ("button", "toggle button")
                    for n in buttons["details"]), "unique accessible buttons")
    log = folder/"viewer.log"
    require(ui["preserved"]["log"] == digest(log) and not log.read_bytes(), "unexpected viewer log")


def manager(folder, stamp):
    folder, ui = ordered(folder, stamp,
        "setup browser context open-with right-click opened drag-start selected drag drop dropped "
        "step-0 step-1 step-2 step-3 preserved finished",
        "browser context open-with opened selected drag dropped")
    originals(folder/"拖放 相册", ENTRIES, SWATCHES, (480, 360), ui)
    require(re.fullmatch(r"thunar \d[\d.-]+", ui["setup"]["version"]), "file manager")
    for file, wanted in (("files", ENTRIES[2:]), ("selection", ENTRIES[:2])):
        observed = [row["name"] for row in read(folder/(file+".json")) if row["role"] == "table cell"
                    and row["selected"] and row["name"].endswith(".png")]
        require(observed == wanted, "selected rows")
    require(ui["drag-start"]["selected"] == ENTRIES[:2] and any(
        row["name"] == "天空画廊" and row["role"] == "menu item" and row["rect"][2] > 1
        for row in read(folder/"actions.json")), "open-with target")
    pid = ui["right-click"]["pid"]
    for key, index in zip(("right-click", "drop", "step-0", "step-1", "step-2", "step-3"),
                          (2, 0, 0, 1, 1, 0), strict=True):
        row = ui[key]
        require(row["index"] == index and tuple(row["rgb"]) == SWATCHES[index]
                and row["pid"] == pid > 1 and row["center"] == [1440, 540], "drag selection "+key)
    for name, index in (("opened", 2), ("selected", 2), ("dropped", 0)):
        capture(folder, name, SWATCHES[index], 1440)
    return ui["setup"]["version"]


def review(root, build, run, reviewed=False):
    require(re.fullmatch("[a-z0-9-]+", run), "run")
    ref, source, version, *_ = verified_build(root, build)
    stamp = dict(source=source, version=version)
    direct, files = "open-real-"+run, "manager-real-"+run
    opened(root/"evidence"/direct, stamp)
    manager_version = manager(root/"evidence"/files, stamp)
    cases = {
        "U1-01": "右键第三行，通过打开方式启动天空画廊，屏幕为第三张紫图，默认仍为 imv",
        "U1-02": "普通用户从中文相册按相对路径打开，标题和图像一致",
        "U1-03": "传入第一、三、二张，双向遍历不混入第四张",
        "U1-04": "选中前两行跨窗口拖至画布，顺序、两端、中心色和原件正确",
        "U1-05": "点击顶部打开，通过系统选择器打开原多选以外的第四张",
        "U1-06": "空格目录和文件名在键盘与桌面入口均完整保留",
        "U1-07": "首个相对文件名含前导短横线、引号、井号和百分号，命中原图，无额外文件",
        "U1-08": "目录 0555，四张图 0444，选择与翻图成功，目录及原件摘要不变",
        "U3-03": "三项命令行列表和两项拖入列表到达两端后继续按键，未越界",
        "U5-03": "首个进程全程键盘，Ctrl+O 选择后翻图，Ctrl+W 正常退出",
        "U5-05": "AT-SPI 实际枚举 14 个可见按钮，名称唯一且均能聚焦",
        "M1-01": "启动前用户与系统总线、进程均无 Sky 服务，普通用户可独立打开与切换图片",
        "PKG-03": "以普通用户经 GIO 启动已安装桌面项，核对独立进程、两张图的标题与中心色",
    }
    if reviewed:
        cases["U5-06"] = "检查中文标题、系统文件选择器、打开方式菜单和文件名，未见缺字方框"
    rows = {}
    for key, description in cases.items():
        via_manager = key in ("U1-01", "U1-04")
        name = files if via_manager else direct
        note = manager_version if via_manager else "独立中文 Wayland 会话，原 PNG 关联保持 imv"
        rows[key] = [ref, description+" · "+name+"/journey/events.json", "通过", note]
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    parser.add_argument("--reviewed", action="store_true", help="Chinese text manually checked on screen")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.run, args.reviewed), ensure_ascii=False, indent=2))