"""Recheck two independent Mirror KMS logins, real inputs and optional media removal."""
import argparse
import json
from pathlib import Path
import re

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, screenshots, verified_build
from record_peers import check_clients


KEYS = (
    "grid next previous reveal second close-view next next-tab new-window stack next-card previous "
    "previous-card next next-card save-session tab accept second exit-seat",
    "restore-session tab accept second next-tab next next-tab third stack next-card exit-seat",
)
POINTS = ((320, 200), (960, 200), (320, 600), (960, 600))
DISCONNECT = re.compile(r"Gdk-Message: \d{2}:\d{2}:\d{2}\.\d{3}: "
                        r"(?:Lost connection to Wayland compositor\.|Error (?:flushing display|reading events "
                        r"from display): (?:Broken pipe|Connection reset by peer))\n?")


def login_pair(first, second):
    # logind restarts its numeric sequence at boot. Each *pair* reuses a
    # saved profile without a reboot. A different pair can run on another boot.
    require(first[0] and first[0] == second[0] and first != second
            and all(re.fullmatch(r"[1-9][0-9]*", row[1]) for row in (first, second)),
            "expected separate PAM logins within one boot")
    return {first, second}


def logout_status(folder, events, exits, again, *, current):
    expected = [None]*4 if again else [None, None, None, 0, None, 0, 0]
    clients = {2: "manager", (3 if again else 4): "gallery-0" if again else "gallery-1"}
    require(isinstance(exits, list) and len(exits) == len(expected)
            and all(type(code) is int and code in (0, 1) for code in exits)
            and all(code == 0 for i, code in enumerate(exits) if i not in clients),
            "unexpected process exit")
    if current:
        require([e["event"] for e in events[-3:]] == ["logout-ready", "key", "logout"]
                and events[-2].get("action") == "exit-seat"
                and sum(e["event"] == "logout-ready" for e in events) == 1
                and events[-3].get("processes") == expected
                and all(code is None or type(code) is int for code in events[-3]["processes"])
                and events[-1].get("exits") == exits and all(type(n) is int for n in events[-1]["exits"]),
                "missing live clients or inconsistent exits before cleanup")
    else:
        require(exits == ([0, 0, 1, 1] if again else [0, 0, 1, 0, 1, 0, 0]), "legacy process exit")
    for index, name in clients.items():
        log = (folder/(name+".log")).read_text()
        require(DISCONNECT.fullmatch(log) if exits[index] else not log, "unexplained client exit")


def screens(path, events, rows):
    screenshots(path, events)
    actual = {}
    for event in events:
        if "screenshot" not in event:
            continue
        name = event["event"]
        with Image.open(path/(name+".png")) as image:
            require(image.format == "PNG" and image.size == (1280, 800) and name not in actual, "KMS geometry")
            rgb = image.convert("RGB")
            pixels = [list(rgb.getpixel(point)) for point in POINTS]
        require(pixels == event["pixels"], "capture receipt")
        actual[name] = pixels
    require(actual["01-desktop"] == [[15, 17, 23]]*4, "private pixels at login")

    def photo(name, slot, index):
        require(all(abs(x-y) <= 3 for x, y in zip(actual[name][slot], rows[index]["rgb"], strict=True)),
                "wrong photo "+name)

    for previous, event in zip(events, events[1:]):
        if event["event"] == "visible":
            photo(previous["event"], event["slot"], event["index"])
    return actual, photo


def verify_stack(data, again):
    grid = data["workspaces"][0]
    main, front, other = (6, 7, 9) if again else (1, 3, 4)
    require(grid["layout"] == "Grid" and data["current_workspace"] == 0
            and data["focus"] == {"workspace": 0, "slot": 1, "window": front}
            and [s["content"] for s in grid["slots"]] == [
                {"Single": main}, {"Stack": {"windows": [front, other], "active": 0}}, "Empty", "Empty"],
            "saved layout")
    require(all(s["content"] == "Empty" for w in data["workspaces"][1:] for s in w["slots"]),
            "unaccounted windows")


def login(root, folder, commit, version, again, usb):
    p = folder/"journey"
    events = read(p/"events.json")
    setup, kms = events[:2]
    require(setup["event"] == "setup" and setup["again"] is again and setup["removable"] is usb
            and setup["source"] == commit and re.fullmatch("[0-9]+", setup["session"]), "invalid setup")
    require(kms["event"] == "kms" and kms["drm"] is True and kms["private_socket"] is True
            and (kms["width"], kms["height"]) == (1280, 800), "wrong seat")
    require(all(a["ns"] < b["ns"] for a, b in zip(events, events[1:])), "event order")
    by_name = {r["event"]: r for r in events}
    require([r["action"] for r in events if r["event"] == "key"] == KEYS[again].split(), "keyboard receipts")
    require(events[-1]["event"] == "logout" and events[-1]["status"] == 0
            and events[-1]["saved"] == digest(p/"saved.json"), "Mirror did not save")
    verify_stack(read(p/"saved.json"), again)
    seat = dict(s.split("=", 1) for s in (folder/"seat.txt").read_text().splitlines())
    require(seat == dict(Id=setup["session"], User="1000", Seat="seat0", TTY="tty8", Remote="no", Active="yes"),
            "not a local PAM login")
    boot = check_clients(root, p, dict(source=commit, version=version), events, folder/"versions.txt")
    protocols = (p/"protocols.txt").read_text()
    mirror = (p/"mirror.log").read_text()
    require(all(name in protocols for name in ("sky-mirror-kms-0", "wl_seat", "xdg_wm_base"))
            and all(s in mirror for s in ("seat=seat0 DRM=", "1280x800", "独立会话已初始化", "已保存会话到"))
            and "panicked" not in mirror, "expected direct KMS connection")
    logout_status(p, events, read(p/"exits.json"), again, current=int(version.rsplit("-", 1)[1]) >= 34)
    rows = read(p/"fixtures.json")
    require(len(rows) == len({r["sha256"] for r in rows}) == 30 and
            all(row["index"] == i and row["directory"] == i % 2 and len(row["rgb"]) == 3
                for i, row in enumerate(rows)), "photo identity")
    observed, photo = screens(p, events, rows)
    trace = read(p/"viewer-0.json")
    require(all(a["ns"] <= b["ns"] for a, b in zip(trace, trace[1:])), "viewer event order")
    requests = [e for e in trace if e["event"] == "request"]
    if not again:
        expected = [0, 1, 0, 6, 7, 8, 7, 10, 10, 7, 6, 10, 11, 6, 6]
        require([e["index"] for e in events if e["event"] == "visible"] == expected, "card pixels")
        require([e["index"] for e in requests] == [0, 1, 0] and by_name["located"]["index"] == 0
                and by_name["preserved"]["count"] == 30 and by_name["rebound"]["stage"] == 2, "close/reopen")
        require(re.findall(r"Assigned window (\d+) to workspace 0, slot (\d)", mirror)
                == [("1", "0"), ("2", "1"), ("3", "1"), ("4", "2"), ("5", "2")]
                and "Marked window 2 dead" in mirror and "Moved window 4 in workspace 0 from slot 2 to slot 1" in mirror
                and re.findall(r"slot=1, (Next|Prev): (\d+) -> (\d+)", mirror)
                == [("Next", "4", "3"), ("Prev", "3", "4"), ("Next", "4", "3")], "Mirror focus")
        after = read(p/"viewer-1.json")
        require([e["index"] for e in after if e["event"] == "paint"] == [0, 1, 0, 1, 0, 0, 1],
                "reopened navigation")
        saved, = [r for r in after if r["event"] == "session_saved"]
        opt = by_name["opted-in"]
        require(saved["items"] == 6 and saved["windows"] == 2 and opt["tabs"] == [2, 1]
                and opt["positions"] == [0, 0, 1] and by_name["16-consent"]["ns"] < saved["ns"] < opt["ns"],
                "save permission")
    else:
        empty = by_name["empty-layout"]
        require("保留活动窗口=0" in mirror and "跳过 3 个" in mirror
                and empty["mapped"] == 0 and not empty["relaunched"] and not empty["restored_cards"]
                and by_name["unopened"]["requests"] == 0, "unrequested restore")
        require([e["index"] for e in requests] == [0, 1, 0, 1, 0]
                and [e["valid"] for e in trace if e["event"] == "loaded"] == [True, True, not usb, True, True],
                "restored requests")
        receipt, = [r for r in trace if r["event"] == "session_restored"]
        require(receipt["windows"] == 2 and receipt["tabs"] == 3 and receipt["unavailable"] == int(usb)
                and by_name["04-consent"]["ns"] < requests[0]["ns"] < receipt["ns"] < by_name["05-resumed"]["ns"]
                and by_name["continued"]["stacked"] is False and by_name["manual-placement"]["explicit"] is True,
                "restored state")
        require("Assigned window 9 to workspace 0, slot 2" in mirror
                and "Moved window 9 in workspace 0 from slot 2 to slot 1" in mirror
                and "Next: 9 -> 7" in mirror, "manual placement")
        for name, slot, i in (("05-resumed", 1, 6), ("05-resumed", 2, 11), ("07-next", 1, 9),
                              ("08-retained", 1, 6), ("09-user-stack", 1, 11), ("10-user-visible", 1, 6)):
            photo(name, slot, i)
        if usb:
            require(by_name["offline"]["message"] == "SG-OFFLINE" and not by_name["offline"]["displayed"]
                    and observed["06-offline"][1] != rows[8]["rgb"], "offline record")
            photo("06-offline", 2, 11)
        else:
            photo("06-tab", 1, 8)
    return by_name, rows, (boot, setup["session"])


def review(root, build, normal, detached):
    ref, commit, version, *_ = verified_build(root, build)
    sessions = set()
    for usb, run in enumerate((normal, detached)):
        require(re.fullmatch("[a-z0-9-]+", run), "run")
        first, second = [root/"evidence"/(name+run) for name in ("kms-real-", "kms-again-")]
        a, photos, initial = login(root, first, commit, version, False, bool(usb))
        b, again, resumed = login(root, second, commit, version, True, bool(usb))
        if initial[0] is None and resumed[0] is None and int(build) < 26:
            # The earliest archived trials had no binary or boot receipts.
            sessions.update((initial, resumed))
        else:
            sessions.update(login_pair(initial, resumed))
        require(photos == again and b["setup"]["previous"] == a["logout"]["saved"]
                and a["logout"]["ns"] < b["setup"]["ns"] and a["opted-in"]["digest"] == b["unopened"]["digest"]
                and re.fullmatch("[0-9a-f]{64}", a["opted-in"]["digest"]), "login continuity")
        if usb:
            start, end = read(first/"medium.json")
            require(start["capacity"] == 64*1024*1024 and start["filesystem"] == "ext4" and start["media"] == "usb"
                    and re.fullmatch("[a-f0-9]{64}", start["volume"]) and start["action"] == "start"
                    and end == dict(action="end", unmounted=True), "fixture")
            drop = dict(action="drop", block_absent=True, link_absent=True, authorized=False, underlying_empty=True)
            require(read(second/"medium.json") == [start, drop, start | {"action": "attach"}, end], "real USB removal")
    require(len(sessions) == 4, "distinct PAM sessions")
    data = {}
    for key, detail, group in (
        ("PKG-10", "普通用户四次独立 KMS 登录，核对 DRM、协议、三个安装包、输入与屏幕", "real-"+normal),
        ("I3-05", "叠卡切换三次，键盘翻图只影响当前卡，返回仍为第 7 张", "real-"+normal),
        ("I3-06", "关闭窗口 2 后进程正常退出，新窗口 3 接收按键，位置与像素吻合", "real-"+normal),
        ("I3-07", "确认后恢复两个窗口、三个标签和观察位置。桌面跳过旧窗口，新窗口分居两格，手动叠卡后正确",
         "again-"+normal),
        ("I3-08", "专用虚拟 USB 在再次登录前断开，原标签显示 SG-OFFLINE，其他图片可用，重接核对同一卷",
         "again-"+detached),
        ("I3-09", "两次重登均无历史进程重启，空桌面和空画廊无旧图片，确认后才发出图像请求", "again-"+normal),
    ):
        remark = ("独立 KMS，分别核对合成器和客户端的退出状态，详见报告" if int(build) >= 34 else
                  "独立 KMS，退出合成器时仍连接的两个客户端报告显示断开，详见报告")
        reason = "P1 · 受测 Mirror 未提供跨登录的窗口重绑和自动叠卡" if key == "I3-07" else remark
        data[key] = [ref, detail+" · kms-"+group+"/journey/events.json", "阻塞" if key == "I3-07" else "通过", reason]
    render(data)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("normal")
    parser.add_argument("detached")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.normal, args.detached), ensure_ascii=False, indent=2))
