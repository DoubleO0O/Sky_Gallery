"""Review a private Arch first-run and offline browser runs against the same verified export."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import uuid

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from acceptance import CASES, render
from arch_guide import COLORS, PAIR, PROMPT, RASTER, SAMPLES, actions, paired, read_export
from arch_rebuild import clean_packages
from offline_guide import MODULES
from payloads import directories, require
from record_modules import digest, read, verified_build
from record_ui import session

STEPS = ("install", "missing", "repair", "rollback", "upgrade", "remove")
BROWSERS = ("chrome", "edge")
SCREENS = [(1380, 950, True), (780, 1000, True), (390, 850, True), (320, 720, True), (1100, 800, False)]


def check_operation(stage, text):
    expected = {"install": "installing", "missing": "removing", "repair": "installing",
                "rollback": "downgrading", "upgrade": "upgrading", "remove": "removing"}
    sections = text.split(":: Processing package changes...")
    require(len(sections) == 2 and "error:" not in text, "incomplete package operation "+stage)
    names = [RASTER] if stage in ("missing", "repair") else PAIR
    actual = re.findall(r"^(\w+ing) ([\w.+-]+)\.\.\.$", sections[1], re.M)
    require(sorted(actual) == sorted((expected[stage], n) for n in names), "unexpected package actions "+stage)


def browsers(root, tag, folder, repair):
    pins = {name: digest(folder/name) for name in ("index.html", "README.txt", "SHA256SUMS", "BUILD.json",
            "docs/CANDIDATE.html", "docs/CANDIDATE.json", *("samples/"+n for n in SAMPLES))}
    command = " ".join(repair)
    for name, exe in zip(BROWSERS, ("chrome.exe", "msedge.exe"), strict=True):
        path = root/"evidence"/("browser-"+name+"-"+tag)
        report = read(path/"report.json")
        require(report["browser"] == exe and re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", report["version"])
                and report["hashes"] == pins and report["events"] == [] and len(report["checks"]) == 5,
                "different guide, browser or external request")
        for row, (width, height, scripting) in zip(report["checks"], SCREENS, strict=True):
            require(row == dict(width=width, height=height, scripting=scripting, sections=9, images=2,
                                repair=command, cases=len(CASES)), "incomplete offline check")
            for stage in ("open", "status", "repair", *(["options"] if scripting else [])):
                file = path/f"{width}-{stage}.png"
                require(not file.is_symlink() and file.is_file(), "missing browser capture")
                with Image.open(file) as shot:
                    require(shot.format == "PNG" and shot.size == (width, height), "incorrect browser window")
                    shot.verify()


def desktop(folder, stage, data, launch, sums):
    require(data["command"] == launch and data["status"] == 0 and type(data["pid"]) is int and data["pid"] > 1
            and data["log"] == digest(folder/(stage+"-app.log")), "wrong launch or exit")
    require(not any(t in (folder/(stage+"-app.log")).read_text(errors="replace")
                    for t in ("Traceback", *SAMPLES, "CRITICAL", "Segmentation fault")), "desktop diagnostics")
    expected = "组件和实际样本检查通过。" if stage == "repair" else PROMPT if stage == "missing" else ""
    require(data["message"] == expected, "missing visible prompt or sample verification")
    controls = None
    if stage == "repair":
        controls = dict(summary="重新检测完成。已应用的选择中，1 个通过样本验证，0 个未安装，0 个故障。",
                        actions=[("验证" if key == "raster" else "安装")+m.title for key, m in MODULES.items()])
    require(data["controls"] == controls, "missing refresh completion or ambiguous repair button")
    names = ["missing"] if stage == "missing" else ["first", "second", "back"]
    if stage == "repair":
        names.append("verified")
    require(len(data["captures"]) == len(names) and len(data["samples"]) == (0 if stage == "missing" else 3),
            "incomplete journey")
    for index, name in enumerate(names):
        capture = folder/(stage+"-"+name+".png")
        require(not capture.is_symlink() and data["captures"][index] == {"name": capture.name, "sha256": digest(capture)},
                "different capture")
        with Image.open(capture) as im:
            require(im.format == "PNG" and im.size == (1920, 1080), "unexpected desktop size")
            if name in ("missing", "verified"):
                im.verify()
                continue
            photo = int(name == "second")
            area = im.crop((948, 528, 972, 552)).convert("RGB")
            require(area.getcolors() == [(576, COLORS[photo])], "different landscape on screen")
        require(data["samples"][index] == dict(key=("", "Right", "Left")[index], rgb=list(COLORS[photo]),
                title=SAMPLES[photo]+" — Sky Gallery", input=sums["samples/"+SAMPLES[photo]]), "wrong photo or order")
    return data["pid"]


def review(root, number, tag, current, approval, previous, older):
    require(re.fullmatch("[a-z0-9-]+", tag) and approval != older, "two separate exports")
    ref, commit, version, _, _, _ = verified_build(root, number)
    batch = read_export(current, approval)
    prior = read_export(previous, older, prior=True)
    paired(batch[0], prior[0])
    require((batch[0]["candidate"], batch[0]["source"], batch[0]["version"]) == (ref, commit, version)
            and batch[0]["packages"] == read(root/"logs"/f"pkg-audit-{number}.log")["packages"],
            "different candidate")
    old_number = prior[0]["version"].rsplit("-", 1)[1]
    require(verified_build(root, old_number)[0] == prior[0]["candidate"]
            and read(root/"logs"/f"pkg-audit-{old_number}.log") == dict(commit=prior[0]["source"],
                version=prior[0]["version"], packages=prior[0]["packages"]), "unverified prior build")
    browsers(root, tag, current, batch[1]["repair"])
    name = "guide-real-"+tag
    seat = root/"evidence"/name
    session(seat)
    folder = seat/"journey"
    events = read(folder/"events.json")
    require([r["event"] for r in events] == ["start", *STEPS, "finished"]
            and all(a["time"] < b["time"] for a, b in zip(events, events[1:])), "guide sequence")
    start, end = events[0], events[-1]
    require(start["current"] == approval and start["previous"] == older and start["uid"] == 1000
            and start["selected"] == {} and re.fullmatch("sg-clean-[0-9a-z-]+", start["guest"])
            and str(uuid.UUID(start["boot"])) == start["boot"] and start["signatures"]
            and "PackageRequired" in start["signatures"]
            and any(s in start["local"] for s in ("PackageOptional", "PackageRequired"))
            and not {"PackageNever", "PackageTrustAll"}.intersection(start["local"])
            and start["mime"] == {"image/png": "imv.desktop", "image/jpeg": "imv.desktop"}, "initial conditions")
    require(start["dependencies"] == clean_packages(start["packages"], batch[0]["dependencies"])
            and start["unrelated"] == hashlib.sha256("\n".join(start["packages"]).encode()).hexdigest()
            and end["status"] == 0 and end["originals"] is True and end["boot"] == start["boot"], "system changed")
    pids = set()
    for stage, event in zip(STEPS, events[1:-1], strict=True):
        old = stage == "rollback"
        build, plan, sums = prior if old else batch
        path = previous if old else current
        pin = older if old else approval
        selected = build["version"]
        key, after = actions()[stage]
        names = [RASTER] if stage in ("missing", "repair") else PAIR
        require(event["command"] == plan[key] and event["source"] == build["source"] and event["manifest"] == pin
                and event["checked"] == [len(sums), 13] and sorted(event["preview"]) == [n+" "+selected for n in names]
                and event["version"] == selected and event["installed"] == dict.fromkeys(after, selected)
                and event["unrelated"] == start["unrelated"] and event["mime"] == start["mime"],
                "unexpected plan or state "+stage)
        log = folder/(stage+".log")
        require(event["transaction"] == digest(log), "changed transaction log")
        check_operation(stage, log.read_text())
        files = read(path/"PAYLOADS.json")["files"]
        sizes = {n: len(files[n])+len(directories(files[n])) for n in after}
        require(event["integrity"] == [f"{n}: {sizes[n]} total files, 0 altered files" for n in after],
                "incomplete package verification")
        if after:
            pid = desktop(folder, stage, event["desktop"], plan["open"], sums)
            require(pid not in pids, "expected a fresh process")
            pids.add(pid)
        else:
            require(event["desktop"] is None, "unexpected application after removal")
    rows = {"DEL-04": [ref, "两种浏览器各五种离线条件。干净 Arch 从交付目录首装、双图往返、移除和修复常规组件、"
                       "回退、升级、卸载均复核 · "+name+"/journey/events.json", "通过",
                       "仅用生成图演练回退，旧开发包 "+prior[0]["version"]+" 不用于覆盖。浏览器记录组 "+tag]}
    rows["U5-16"] = [ref, "通过辅助功能定位验证常规图像，十二个动作均含组件名 · "+name+"/journey/events.json",
                     "通过", "核对最小安装的一项验证与十一项安装操作"]
    rows["M2-15"] = [ref, "重新检测完成，已选一项实际样本验证通过，手动再次验证成功 · "+name+"/journey/events.json",
                     "通过", "常规图像单独移除再恢复，未安装时有明确提示"]
    render(rows)
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("number")
    p.add_argument("tag")
    p.add_argument("current", type=Path)
    p.add_argument("approval")
    p.add_argument("previous", type=Path)
    p.add_argument("older")
    a = p.parse_args()
    print(json.dumps(review(a.root, a.number, a.tag, a.current, a.approval, a.previous, a.older),
                     ensure_ascii=False, indent=2))
