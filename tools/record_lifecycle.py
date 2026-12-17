"""Independently check two package builds, pacman logs and fresh GTK processes."""
import argparse
import json
from pathlib import Path
import re

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, verified_build
from record_ui import events_for, session

CORE, RASTER = "sky-gallery", "sky-gallery-raster"
PHASES = "original rollback upgrade remove core minimum reinstall".split()


def builds_for(root, current, previous):
    result = {}
    for number in (previous, current):
        ref, source, version, _, _, suffix = verified_build(root, number)
        hashes = read(root/"logs"/f"pkg-audit-{number}.log")["packages"]
        result[number] = dict(source=source, version=version,
                              packages={name.removesuffix(suffix): sha for name, sha in hashes.items()})
    require(int(previous) < int(current) and result[previous]["source"] != result[current]["source"]
            and result[previous]["packages"].keys() == result[current]["packages"].keys(), "two distinct builds")
    return ref, result


def package_steps(folder, events, builds, current, previous):
    require([e["event"] for e in events] == ["input", *PHASES, "finished"]
            and events[-1] == dict(event="finished", status=0), "incomplete sequence")
    start = events[0]
    require(start["builds"] == builds and start["current"] == current and start["previous"] == previous,
            "archive or build mismatch")
    require(start["mime"]["image/png"] == start["mime"]["image/jpeg"] == "imv.desktop"
            and start["mime"]["inode/directory"] and re.fullmatch("[a-f0-9]{64}", start["other"]), "defaults")
    data = events[1]["data"]
    require(data["originals"] == start["originals"] and len(set(start["originals"])) == 2
            and all(re.fullmatch("[a-f0-9]{64}", sha) for sha in
                    (data["settings"], data["library"], *start["originals"])), "profile hashes")
    full = set(builds[current]["packages"])
    require({CORE, RASTER} <= full and len(full) == 13, "package set")
    verbs = {"rollback": "downgrading", "upgrade": "upgrading", "remove": "removing",
             "core": "installing", "minimum": "installing", "reinstall": "installing"}
    for row in events[1:-1]:
        phase = row["event"]
        selected = {"remove": set(), "core": {CORE}, "minimum": {CORE, RASTER}}.get(phase, full)
        expected = builds[previous if phase == "rollback" else current]["version"] if selected else ""
        require(row["count"] == len(selected) and row["version"] == expected and row["intact"] is True
                and row["packages"] == dict.fromkeys(selected, expected), "package state "+phase)
        require(row["mime"] == start["mime"] and row["other"] == start["other"]
                and row["data"] == data, "changed data or unrelated packages")
        if phase == "original":
            continue
        names = {"remove": full, "minimum": {RASTER}}.get(phase, selected)
        changes = {name: "reinstalling" if phase == "reinstall" and name in (CORE, RASTER)
                   else verbs[phase] for name in names}
        log = (folder/(phase+".log")).read_text()
        section = log.split(":: Processing package changes...")
        require(len(section) == 2, "package transaction count")
        actions = re.findall(r"^(\w+ing) ([\w.+-]+)\.\.\.$", section[1], re.M)
        require("error:" not in log and len(actions) == len(changes)
                and {package: verb for verb, package in actions} == changes, "pacman actions "+phase)
    return data


def review(root, current, previous, run):
    require(re.fullmatch(r"[a-z0-9-]+", run), "run")
    ref, builds = builds_for(root, current, previous)
    parent = root/"evidence"/("lifecycle-real-"+run)
    session(parent)
    folder = parent/"journey"
    data = package_steps(folder, read(folder/"events.json"), builds, current, previous)
    require(data["originals"] == [digest(folder/"sources"/name) for name in ("01 云海 #1.png", "02 山谷 (青).png")]
            and data["library"] == digest(folder/"profile/XDG_DATA_HOME/sky-gallery/library.sqlite3")
            and data["settings"] == digest(folder/"profile/XDG_CONFIG_HOME/sky-gallery/settings.json"),
            "final files differ")
    processes = set()
    for phase in PHASES:
        if phase == "remove":
            continue
        build = builds[previous if phase == "rollback" else current]
        stamp = {k: build[k] for k in ("source", "version")}
        captures = {"original": ["first", "photo"], "core": ["missing", "core"]}.get(phase, ["photo"])
        _, ui = events_for(folder/phase, stamp, captures)
        if phase == "core":
            require(ui["core-only"] == dict(event="core-only", codec=False, manual=True,
                                            component="常规图像", settings=False), "missing component")
            with Image.open(folder/"core-no-pillow.png") as im:
                require(im.size == (1920, 1080) and im.format == "PNG", "core launch")
                im.verify()
            continue
        if phase == "minimum":
            require(ui["minimal"] == dict(event="minimal", features=[],
                                          formats="bmp gif ico jpeg png tiff webp".split()), "minimal formats")
            continue
        entry = ui["preserved"]
        pid = entry["process"]
        require(isinstance(pid, int) and pid > 1 and pid not in processes and entry == dict(
                event="preserved", phase=phase, rating=3, favorite=True, formats=["jpeg", "png"],
                features=["library"], process=pid), "profile not verified")
        processes.add(pid)
    path = parent.name+"/journey/events.json"
    prev = builds[previous]
    note = f"开发构建 {prev['version']}（{prev['source'][:10]}），无历史正式版"
    facts = {"U1-09": "仅核心时用 PNG 核对缺失组件、安装入口和未安装状态",
             "U1-11": "七个阶段默认图像程序仍为 imv，目录默认程序未变",
             "M2-01": "仅核心且用户配置为空，实际首次探测常规图像为未安装并显示安装按钮",
             "PKG-04": "空配置选择 JPEG、PNG 和图库，收藏及三星在独立进程保留",
             "PKG-06": "整批升级 13 包，设置、数据库和两张原图摘要未变",
             "PKG-07": "整批回退 13 包，独立进程实图、收藏和三星正确",
             "PKG-08": "移除后仅核心、补常规组件再重装全套，其他包版本及个人数据未变"}
    rows = {k: [ref, value+" · "+path, "通过", note] for k, value in facts.items()}
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("current")
    parser.add_argument("previous")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.current, args.previous, args.run), ensure_ascii=False, indent=2))
