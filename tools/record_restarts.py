"""Cross-check the three boot transitions against immutable package and UI evidence."""
import argparse
import json
from pathlib import Path
import re
import uuid

from acceptance import render
from record_modules import read, require, verified_build
from record_ui import events_for, session

PHASES = {15: "安装中", 16: "下载中", 17: "验证中"}


def transition(case, setup, mark, ui, stamp, size, extra):
    before = ui["offline-start"]
    old, new = before["previous"], before["current"]
    require(str(uuid.UUID(old)) == old and str(uuid.UUID(new)) == new and old != new
            and old == setup["boot"] == mark["boot"], "machine did not reboot")
    require(before["before"] == mark and mark["case"] == setup["case"] == case, "case or marker mismatch")
    require(setup["build"] == before["build"] and setup["packages"] == 13
            and setup["images"] == ["raster", "extra"] and setup["start"] >= 0, "reboot baseline")
    build = setup["build"]
    require(build["source"] == stamp["source"] and build["version"] == stamp["version"]
            and build["size"] == size and build["extra"] == extra
            and re.fullmatch("[0-9a-f]{64}", build["index"]), "wrong artifacts")
    require(mark["journal"] == dict(schema=2, key="extra", stage=PHASES[case], action="install",
                                    previous="", target=stamp["version"]), "incorrect journal")
    commits = int(case != 16)
    status = "retry" if case == 16 else "verified"
    require(mark["commits"] == before["commits"] == commits and before["status"] == status
            and mark["held"] == (case != 15) and mark["stages"][-1] == PHASES[case]
            and mark["stages"].count("安装中") == commits, "unexpected package manager outcome")
    require(before["verified_first_image"] and before["interfaces"] == ["lo"], "offline first image")
    require(mark["requests"] == [{"offset": 0, "range": "", "validator": ""}], "first request")
    diag = ui["diagnostic"]
    copied = diag["copied"]
    require(set(copied) == {"module", "stage", "code", "details", "next"}
            and copied["details"] == {"recovery": status} and copied["module"] == "extra"
            and copied["stage"] == PHASES[case] and copied["code"] == "M-RESTART" and copied["next"]
            and all(t in diag["message"] for t in (copied["stage"], copied["code"], copied["next"]))
            and diag["retry"] == (case == 16), "unverified recovery message")
    if case == 16:
        offset = mark["bytes"]
        retry = ui["manual-retry"]
        require(0 < offset == retry["offset"] < size == retry["total"]
                and retry["requests"] == [dict(range=f"bytes={offset}-", offset=offset, validator='"original"')],
                "incorrect partial download")
    else:
        require(mark["bytes"] == size and "manual-retry" not in ui, "duplicate request")
    require(ui["verified"] == dict(event="verified", images=["raster", "extra"], commits=1,
                                   startup_replay=False, unchanged=True, journal=False, signed=True),
            "incomplete recovery")
    return old, new


def review(root, build, runs):
    ref, source, version, extra, artifacts, suffix = verified_build(root, build)
    stamp = dict(source=source, version=version)
    size = (artifacts/("sky-gallery-extra"+suffix)).stat().st_size
    rows, boots = {}, set()
    for case, run in zip(PHASES, runs, strict=True):
        require(re.fullmatch(r"[a-z0-9-]+", run), "evidence directory")
        folder = root/"evidence"/run
        session(folder)
        setup, mark = (read(folder/"before"/name) for name in ("before.json", "holding.json"))
        events, ui = events_for(folder/"journey", stamp, ["offline", "recovery", "extra", "sibling"])
        require([e["event"] for e in events] == ["offline-start", "offline", "diagnostic", "recovery",
                *(["manual-retry"] if case == 16 else []), "extra", "sibling", "verified", "finished"],
                "restart event order")
        _, current = transition(case, setup, mark, ui, stamp, size, extra)
        require(current not in boots, "boot reused")
        boots.add(current)
        if case == 15:
            crash = read(folder/"before"/"interrupted.json")
            require(crash["stages"] == mark["stages"] and crash["diagnostic"]["stage"] == "安装中"
                    and crash["diagnostic"]["code"] == "M-RESTART", "client did not exit during installation")
        action = {15: "客户端在安装中退出，系统正常完成一次提交，重启后核验成功",
                  16: f"下载中重启，未自动安装，手动续传偏移 {mark['bytes']}，只安装一次",
                  17: "系统提交后、程序验证前重启，重新核验成功，未重复安装"}[case]
        path = run+"/journey/events.json"
        note = "隔离 Arch 来宾正常关机重启，不模拟突然掉电"
        rows[f"M4-{case}"] = [ref, action+"，M-RESTART 剪贴板与 PNG、QOI 通过 · "+path, "通过", note]
        if case == 16:
            rows["U1-10"] = [ref, "重启后应用仅有回环网络，手动重试前已显示正确 PNG · "+path, "通过", note]
        if case == 17 and (folder/"offline-boot.json").exists():
            host = read(folder/"offline-boot.json")
            require(host == dict(boot=current, restricted=True, repository_unavailable=True,
                                 external_unreachable=True, packages=13, unchanged=13), "offline boot")
            rows["PKG-05"] = [ref, "外网隔离启动，仓不可达，13 包完整，实图已验证 · "+path, "通过", note]
    rows["M2-12"] = [ref, "三次独立启动按实际版本对账，均无重复提交 · "+"、".join(runs),
                     "通过", "核对三个不同的启动标识和中断阶段"]
    render(rows)
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("build")
    p.add_argument("runs", nargs=3, help="Separate evidence directory names, ordered by M4-15, 16, 17")
    args = p.parse_args()
    print(json.dumps(review(args.root, args.build, args.runs), ensure_ascii=False, indent=2, sort_keys=True))
