"""Independently verify login, file movement, replacement and draft recovery evidence."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess as sp
import tarfile
import uuid

from PIL import Image

from acceptance import render
from record_modules import approved_bytes, digest, read, require, screenshots, verified_archives, verified_build
from record_open import ordered
from record_ui import session


HARBOR_SOURCES = {
    "06": "bf1d6e3e5441571e6247322247965cd38528bdd3",
    "07": "8841f392ad50b9c54d5c41c2e985795d1cd02d1e",
}
MIRROR = "0.1.0.r1797439758.g9970ac9d54437e18db07dce0ef0dee531595de70-1"
HARBOR_PACKAGES = {
    "01": ("0.1.1.r8.g7afd29dacadf-1", "80c7af74c51bc8a4c86238eb76d5e652a8a6cdee0079aaa708487c4215c2aedf"),
    "02": ("0.1.1.r10.g9d286111cacd-1", "aa86083a9ac2c65b3584e0ded18887aca9dd14f987cb221a23288bb932190354"),
    "03": ("0.1.1.r11.g78881ab5ea74-1", "52d6031b2148e918b77cd3f66e0d132bd97309a1a099903fc49f133c1c84f375"),
    "04": ("0.1.1.r12.gd1238e4135cd-1", "f9c969cbf4f36e3d2a3089a0644e269209dc7ccc9289dd7b11c977ebcd75fba0"),
    "05": ("0.1.1.r13.gee1a0edd86a6-1", "d9b46b8356fb3f26bc516c8d34b34fe0c63afeccaa07115f160f85100a3f8f81"),
    "06": ("0.1.1.r14.gbf1d6e3e5441-1", "3c07cf45d3ca3fc17fc5707a908389ac4ede127839651f1647e68c935519bf98"),
    "07": ("0.1.1.r33.g8841f392ad50-1", "d829217ecf0b2618e99ccbf1583b781dca53a1d893614324a647810d54926be0"),
}
PREVIOUS = {11: "01", 12: "01", 14: "01", 17: "02", 22: "03", 23: "03", 24: "03", 25: "03"}
REVIEWED = PREVIOUS | dict.fromkeys(range(26, 35), "06") | {35: "07"}


def client_inputs(version):
    match = re.fullmatch(r"0\.1\.0-([1-9][0-9]*)", version)
    require(match and int(match[1]) in REVIEWED, "unreviewed viewer version")
    series = REVIEWED[int(match[1])]
    return ((series, "sky-harbor", *HARBOR_PACKAGES[series]),
            ("01", "sky-mirror", MIRROR, "477c4d8d708644561acd681d2aef74975401d3ce0e55ac59b12c295935903094"))


def version_rows(lines, version):
    versions = {"sky-gallery": version} | {n: v for _, n, v, _ in client_inputs(version)}
    actual = [s for s in lines if s.split(" ", 1)[0] in versions]
    require(sorted(actual) == sorted(k+" "+v for k, v in versions.items()), "missing, duplicate or mixed versions")
    return versions


def verify_receipts(before, after, stamp, events, versions, hashes):
    times = [before["ns"], *(e["ns"] for e in events), after["ns"]]
    require(len(events) >= 2 and all(type(t) is int and t > 0 for t in times)
            and all(a < b for a, b in zip(times, times[1:])), "peer receipt order")
    boot = before["boot"]
    identity = uuid.UUID(boot)
    require(identity.int and str(identity) == boot, "invalid client boot")
    inputs = client_inputs(stamp["version"])
    series = inputs[0][0]
    require(series in HARBOR_SOURCES and versions == {"sky-gallery": stamp["version"]}
            | {name: version for _, name, version, _ in inputs}, "unreviewed client combination")
    expected = dict(versions=versions, owners={name: name for name in versions}, binaries=hashes,
                    source=stamp["source"], harbor=HARBOR_SOURCES[series], boot=boot)
    for row in (before, after):
        require(row == dict(expected, ns=row["ns"]), "peer installation changed")


def binary_digest(path, name, approved):
    compressed = approved_bytes(path, approved, 32*1024**2)
    raw = sp.check_output(["zstd", "-dc"], input=compressed, timeout=30)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        member, = [m for m in archive if m.name == "usr/bin/"+name]
        require(member.isreg() and member.mode == 0o755 and member.uid == member.gid == 0
                and 0 < member.size < 32*1024*1024, "invalid binary")
        return hashlib.sha256(archive.extractfile(member).read()).hexdigest()


def check_clients(root, folder, stamp, events, version_file):
    version = stamp["version"]
    versions = version_rows(version_file.read_text().splitlines(), version)
    inputs = client_inputs(version)
    archives = {}
    for series, name, ver, sha in inputs:
        package = root/"integration"/("inputs-"+series)/(name+"-"+ver+"-x86_64.pkg.tar.zst")
        archives[name] = (package, sha)
    build = version.rsplit("-", 1)[1]
    if int(build) in PREVIOUS:
        # Only the explicitly listed historical runs predate binary receipts.
        for package, sha in archives.values():
            approved_bytes(package, sha, 32*1024**2)
        return
    identity, checksums = verified_archives(root, build)
    _, commit, installed, _, packages, suffix = identity
    require(stamp["source"] == commit and installed == version, "unmatched viewer")
    core = "sky-gallery"+suffix
    archives["sky-gallery"] = (packages/core, checksums[core])
    hashes = {name: binary_digest(path, name, sha) for name, (path, sha) in archives.items()}
    before, after = (read(folder/("clients-"+phase+".json")) for phase in ("before", "after"))
    verify_receipts(before, after, stamp, events, versions, hashes)
    return before["boot"]


def clients(root, folder, stamp, sequence):
    session(folder)
    p = folder/"journey"
    events = read(p/"events.json")
    require([e["event"] for e in events] == sequence.split(), "event sequence")
    require([e["ns"] for e in events] == sorted({e["ns"] for e in events}), "clock order")
    require(events[0]["installed"] is True and events[0]["source"] == stamp["source"]
            and events[-1]["status"] == 0 and events[-1]["preserved"] == 30, "installation or exit")
    check_clients(root, p, stamp, events, p/"versions.txt")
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


def byte_handoff(ui, trace, rows):
    record = ui["byte-open"]
    require(ui["foreign-direct"].get("byte_rejected") is True and record["reused"] is True
            and record["names"] == [b"02-\xff.jpg".hex(), b"02-\\xff.jpg".hex()]
            and record["hashes"] == [rows[i]["sha256"] for i in (2, 5)], "unverified byte handoff")
    steps = [e for e in trace if e["event"] in ("request", "paint") and e["ns"] > ui["local-reveal"]["ns"]]
    requests = [e for e in steps if e["event"] == "request"]
    require(len(requests) == 2 and all(type(e.get(k)) is int for e in steps
                                        for k in ("number", "index", "count", "ns"))
            and 0 < requests[0]["number"] < requests[1]["number"]
            and requests[0]["ns"] < ui["05-byte"]["ns"] < requests[1]["ns"]
            < ui["06-literal"]["ns"] < record["ns"], "wrong byte request order")
    for index, name in enumerate(("05-byte", "06-literal")):
        request = requests[index]
        paints = [e for e in steps if e["event"] == "paint" and request["ns"] < e["ns"] < ui[name]["ns"]]
        require(paints and all((e["index"], e["count"], e["number"]) == (index, 2, request["number"])
                               for e in [request, *paints]), "missing or stale byte handoff frame")


def logins(root, folder, stamp):
    byte_names = int(stamp["version"].rsplit("-", 1)[1]) >= 27
    extra = "05-byte 06-literal byte-open " if byte_names else ""
    p, events, ui, trace, rows = clients(root, folder, stamp,
        "setup separate foreign-reveal 01-foreign foreign-open 02-logins 03-offline offline foreign-direct "
        "same-open 04-local-0 local-reveal 04-local-1 local-reveal "+extra+"finished")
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
    expected = [(0, 2), (0, 2), (1, 2)]
    if byte_names:
        byte_handoff(ui, trace, rows)
        expected += [(0, 2), (1, 2)]
        for name, index in (("05-byte", 2), ("06-literal", 5)):
            pixel(p, name, 960, rows[index]["rgb"])
        log = (p/"byte-gallery.log").read_bytes()
        require(not any(key in log for key in (b"Traceback", b"02-", b"gallery-handoff-")), "handoff log")
    require([e["accepted"] for e in trace if e["event"] == "reveal"] == [False, False, True, True]
            and [(e["index"], e["count"]) for e in trace if e["event"] == "request"]
            == expected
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
