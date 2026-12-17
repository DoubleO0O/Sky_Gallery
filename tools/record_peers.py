"""Independently verify login, file movement, replacement and draft recovery evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, screenshots, verified_build
from record_open import ordered
from record_ui import session


HARBOR = "0.1.1.r11.g78881ab5ea74-1"
MIRROR = "0.1.0.r1797439758.g9970ac9d54437e18db07dce0ef0dee531595de70-1"
INPUTS = (
    ("03", "sky-harbor", HARBOR, "52d6031b2148e918b77cd3f66e0d132bd97309a1a099903fc49f133c1c84f375"),
    ("01", "sky-mirror", MIRROR, "477c4d8d708644561acd681d2aef74975401d3ce0e55ac59b12c295935903094"),
)


def clients(root, folder, stamp, sequence):
    session(folder)
    p = folder/"journey"
    events = read(p/"events.json")
    require([e["event"] for e in events] == sequence.split(), "event sequence")
    require([e["ns"] for e in events] == sorted({e["ns"] for e in events}), "clock order")
    require(events[0]["installed"] is True and events[0]["source"] == stamp["source"]
            and events[-1]["status"] == 0 and events[-1]["preserved"] == 30, "installation or exit")
    versions = (p/"versions.txt").read_text().splitlines()
    require("sky-gallery "+stamp["version"] in versions, "viewer version")
    for series, name, version, sha in INPUTS:
        binary = root/"integration"/("inputs-"+series)/(name+"-"+version+"-x86_64.pkg.tar.zst")
        require(name+" "+version in versions and digest(binary) == sha, "peer build")
    rows = read(p/"fixtures.json")
    require(len(rows) == len({x["sha256"] for x in rows}) == 30
            and [x["index"] for x in rows] == list(range(30))
            and all(x["directory"] == x["index"] % 2 and re.fullmatch("[a-f0-9]{64}", x["sha256"])
                    for x in rows), "two-folder fixtures")
    screenshots(p, events)
    trace = read(p/"viewer.json")
    require(all(a["ns"] <= b["ns"] for a, b in zip(trace, trace[1:])), "viewer timestamps")
    log = (p/"viewer.log").read_bytes()
    require(not any(word in log for word in (b"Traceback", b"picked-", b"unused-", b"renamed.jpg")),
            "private filename or error in viewer log")
    return p, events, {e["event"]: e for e in events}, trace, rows


def pixel(folder, name, x, color):
    with Image.open(folder/(name+".png")) as image:
        require(image.format == "PNG" and image.size == (1920, 1080), name+" display")
        region = image.crop((x-6, 534, x+6, 546)).convert("RGB")
        require(region.getcolors() == [(144, tuple(color))], name+" pixels")


def logins(root, folder, stamp):
    p, events, ui, trace, rows = clients(root, folder, stamp,
        "setup separate foreign-reveal 01-foreign foreign-open 02-logins 03-offline offline foreign-direct "
        "same-open 04-local-0 local-reveal 04-local-1 local-reveal finished")
    require(all(ui["separate"][k] is True for k in ("same_uid", "distinct_sessions", "shared_bus", "real_harbor")),
            "separate login conditions")
    remote, other = ui["foreign-reveal"], ui["foreign-open"]
    require(remote["accepted"] is False and remote["selected"] is False and remote["tabs"] == 1
            and other["isolated"] is True and other["primary_intact"] is True and other["forwarded"] is False,
            "foreign disclosure")
    require(ui["offline"]["retained"] and not ui["offline"]["started"]
            and ui["foreign-direct"]["rejected"] and ui["foreign-direct"]["retained"], "foreign or offline")
    require(ui["same-open"]["reused"] and ui["same-open"]["second"] == 5 and
            [(r["attempt"], r["unique"], r["tabs"], r["selected"]) for r in events if r["event"] == "local-reveal"]
            == [(1, True, 2, 5), (2, True, 2, 5)], "same-session reconnection")
    require([e["accepted"] for e in trace if e["event"] == "reveal"] == [False, False, True, True]
            and [(e["index"], e["count"]) for e in trace if e["event"] == "request"]
            == [(0, 2), (0, 2), (1, 2)]
            and not any(e["event"] == "request" and ui["separate"]["ns"] <= e["ns"] <= ui["foreign-direct"]["ns"]
                        for e in trace), "unexpected handoff")
    for scene, x, i in (("01-foreign", 1440, 0), ("02-logins", 480, 0), ("02-logins", 1440, 7),
                        ("03-offline", 960, 0), ("04-local-0", 480, 5), ("04-local-1", 480, 5)):
        pixel(p, scene, x, rows[i]["rgb"])


def changes(root, folder, stamp):
    p, events, ui, trace, rows = clients(root, folder, stamp,
        "setup 01-list import located 02-name harbor-rename 03-renamed located rename located located "
        "04-moved move 05-confirm 06-recycled recycle located 07-replaced 08-refused 09-reselected replace finished")
    labels = [(e["name"], e["tabs"]) for e in events if e["event"] == "located"]
    require(labels == [("picked-01#.jpg", 2), ("renamed.jpg", 2), ("picked-02#.jpg", 3),
                       ("renamed.jpg", 3), ("picked-02#.jpg", 3)], "file manager locations")
    require(ui["import"]["count"] == 20 and ui["import"]["index"] == 0
            and ui["rename"]["correct"] and ui["move"]["tabs"] == 3
            and all(ui[n]["same_inode"] for n in ("harbor-rename", "move"))
            and all(ui[n]["sha256"] == rows[0]["sha256"] for n in ("harbor-rename", "move", "recycle")),
            "file identity or scope")
    require(not ui["recycle"]["displayed"] and re.fullmatch("[a-f0-9]{64}", ui["recycle"]["recovery_info"]),
            "trash and display")
    replacement = ui["replace"]
    require(replacement["prior"] == rows[1]["sha256"] and replacement["new"] == rows[9]["sha256"]
            and not replacement["substituted"] and replacement["recovered"] and replacement["selected_again"],
            "replacement")
    require([(e["index"], e["across"], e["count"]) for e in trace if e["event"] == "relocated"]
            == [(0, False, 1), (0, True, 1)]
            and [(e["index"], e["draft"]) for e in trace if e["event"] == "changed"]
            == [(0, False), (1, False)] and [e["accepted"] for e in trace if e["event"] == "reveal"] == [True]*5
            and [(e["index"], e["count"]) for e in trace if e["event"] == "selection"] == [(0, 20), (0, 1)],
            "unexpected feedback, paint or event count")
    for scene in ("01-list", "03-renamed", "04-moved", "05-confirm"):
        pixel(p, scene, 1440, rows[0]["rgb"])
    panels = []
    for scene in ("06-recycled", "07-replaced", "08-refused"):
        # The centre contains the error explanation. Verify the visible
        # panel itself and both image margins, including the return visit.
        for x in (1170, 1710):
            pixel(p, scene, x, [29, 31, 36])
        with Image.open(p/(scene+".png")) as screen:
            panel = screen.crop((1210, 375, 1670, 740)).convert("RGB")
            require(panel.getpixel((230, 165)) == (29, 31, 36)
                    and sum(n for n, (r, g, b) in panel.getcolors(200000) if r > 160 and g > 160 and b > 160)
                    > 200, "missing explanatory text")
            # The focused button changes shade. Compare the icon, warning
            # and error code exactly, then check the active action separately.
            button = panel.crop((180, 204, 281, 253))
            require(sum(n for n, (r, g, b) in button.getcolors(5000) if b > 200 and b > r+60) > 2900,
                    "missing open action")
            panels.append(panel.crop((0, 0, 460, 204)).tobytes())
    require(panels[0] == panels[1] == panels[2], "different refusal explanations")
    pixel(p, "09-reselected", 1440, rows[9]["rgb"])


def conflict(folder, stamp):
    p, ui = ordered(folder, stamp, "conflict 01-conflict 02-explicit blocked-0 blocked-1 exported "
                    "03-recovered preserved finished", "01-conflict 02-explicit 03-recovered")
    photos = p/"桌面试图"
    refs = read(photos/"样本.json")
    src, other = (photos/r["name"] for r in refs)
    original = p/"留存原件.png"
    first, second = (r["sha256"] for r in refs)
    require(first != second and digest(original) == first == ui["conflict"]["original"] == ui["preserved"]["first"]
            and digest(src) == digest(other) == second == ui["conflict"]["replacement"]
            == ui["preserved"]["second"] == ui["preserved"]["replacement"] and ui["conflict"]["protected"],
            "preserved inputs")
    for n in ("blocked-0", "blocked-1"):
        require(ui[n]["protected"] and ui[n]["sha256"] == second, "occupied name")
    target = photos/"草稿恢复.png"
    require(digest(target) == ui["exported"]["sha256"] and ui["exported"]["size"] == [640, 960], "saved image")
    with Image.open(original) as start, Image.open(target) as recovered:
        expected = start.convert("RGBA").transpose(Image.Transpose.ROTATE_270).tobytes()
        require(recovered.size == (640, 960) and recovered.convert("RGBA").tobytes() == expected
                and hashlib.sha256(expected).hexdigest() == ui["conflict"]["frame"] == ui["exported"]["pixels"],
                "draft pixels")


def review(root, build, login_run, change_run, conflict_run):
    ref, commit, version, *_ = verified_build(root, build)
    stamp = dict(source=commit, version=version)
    rows = {}

    def add(run, prefix, cases):
        require(re.fullmatch("[a-z0-9-]+", run), "run ID")
        name = f"{prefix}-real-{run}"
        for case, detail in cases.items():
            rows[case] = [ref, detail+" · "+name+"/journey/events.json", "通过", "隔离 Arch 实装，人工生成图片"]
        return root/"evidence"/name

    logins(root, add(login_run, "session", {
        "I1-03": "同 UID 两次 PAM 登录共享总线，定位、启动转交与异会话直调全部隔离，核对两窗口像素",
        "I1-04": "对端退出后拒绝旧连接，重新启动两次均定位至新连接。另测失效进程描述符和换主",
        "I2-12": "退出 Harbor 后定位保持原图与列表，未自动启动对方，提示路径未发出",
    }), stamp)
    changes(root, add(change_run, "change", {
        "I2-06": "Harbor 改名后同一文件编号与摘要，Gallery 改名并反向定位到正确行",
        "I2-07": "跨目录剪切粘贴，画面未变，反向定位命中目标文件夹且只收到一次移动",
        "I2-08": "确认回收并核对恢复信息与原摘要，旧图撤下，可继续翻图",
        "I2-09": "同名替换不自动显示，离开再返回仍拒绝，Harbor 重新选择后才显示新内容",
    }), stamp)
    conflict(add(conflict_run, "conflict", {
        "I2-13": "替换原图后保留旋转草稿并提示，拒绝两个已有名称，另选目录保存新文件并逐像素复开",
    }), stamp)
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("login_run")
    parser.add_argument("change_run")
    parser.add_argument("conflict_run")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.login_run, args.change_run, args.conflict_run),
                     ensure_ascii=False, indent=2, sort_keys=True))
