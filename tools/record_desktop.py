"""Audit a real installed desktop run before transcribing any acceptance decisions."""
import argparse
import json
from pathlib import Path
import re
import statistics

from acceptance import render
from record_modules import read, require, screenshots, verified_build


def audit_peers(path, events, version):
    versions = (path/"versions.txt").read_text().splitlines()
    require("sky-gallery "+version in versions and any(v.startswith("sky-harbor ") for v in versions)
            and any(v.startswith("sky-mirror ") for v in versions), "desktop versions")
    by_name = {e["event"]: e for e in events}
    setup = by_name["setup"]
    require(setup["photos"] == 30 and setup["matches"] == 20, "test set size")
    inputs = read(path/"fixtures.json")
    require(len(inputs) == 30 and len({row["sha256"] for row in inputs}) == 30
            and {row["directory"] for row in inputs} == {0, 1}
            and [s["index"] for s in inputs] == list(range(30)), "unique inputs")
    selected = by_name["selection"]
    require(selected["source"] == "Harbor" and selected["anchor"] == 6 and selected["count"] == 20
            and selected["order"] == "filename", "anchor and order")
    expected = [*range(1, 19), *range(17, 5, -1)]
    receipts = read(path/"receipts.json")
    viewer = read(path/"viewer.json")
    acks = [(e["index"], e["serial"], e["ns"]) for e in viewer if e["event"] == "peer"]
    require(len(receipts) == 30 and [r[0] for r in receipts] == list(range(30))
            and [r[1] for r in receipts] == expected, "30 actual changes")
    previous = 0
    for i, index, start, number, end in receipts:
        require(previous < number and start < end and (index, number, end) in acks, f"receipt {i}")
        previous = number
    trace = by_name["thirty-directions"]
    require(trace["actual"] == expected and trace["focus"] == "Harbor" and trace["final"] == 6,
            "last selection")
    painted = [e for e in viewer if e["event"] == "paint" and receipts[-1][2] <= e["ns"] < trace["ns"]]
    require(painted and painted[-1]["index"] == 6 and painted[-1]["count"] == 20, "last visible frame")
    cross = by_name["cross-slot"]
    require(cross["returned"] and cross["harbor_index"] == 6, "cross-slot selection")
    capture = sorted(range(20), key=lambda i: inputs[i]["date"], reverse=True)
    require(capture != list(range(20)), "exercise two different orders")
    for name, order in (("harbor-order", list(range(20))), ("gallery-capture-order", capture)):
        e = by_name[name]
        require(e["actual_order"] == order and e["both_boundaries"] and e["at"] == 6, name)
    require([(e["attempt"], e["tabs"], e["actual"]) for e in events if e["event"] == "reveal"]
            == [(1, 2, capture[6]), (2, 2, capture[6])], "locate without duplicate tabs")
    require(events[-1]["event"] == "finished" and events[-1]["status"] == 0
            and events[-1]["preserved"] == 30, "normal exit and original digests")
    require(by_name["mirror"]["wl_seat"] and by_name["mirror"]["xdg"]
            and all(by_name[name]["screenshot"] for name in
                    ("01-filtered", "02-anchored", "03-follow", "04-final", "05-sorted", "06-reused")),
            "nested compositor and screen proof")
    return {
        "I1-01": "已核 Harbor 版本、搜索、剪贴板顺序、选中行与定位接口",
        "I1-02": "已核 Mirror Nested 席位、四格快捷键与聚焦行为",
        "I2-01": ("Harbor 传回文件名顺序，只有 Gallery 另行完成 EXIF 倒序", "阻塞",
                  "当前受测 Harbor 未提供拍摄时间倒序的有序选择"),
        "I2-02": ("文件名次序下第 7 张前进到第 8 张，屏幕颜色正确", "未测", "等待 Harbor 自身的日期顺序"),
        "I2-03": ("文件名次序下后退到第 7 张，屏幕颜色正确", "未测", "等待 Harbor 自身的日期顺序"),
        "I2-04": ("两种顺序各遍历 20 张且边界不越界", "未测", "日期倒序来自 Gallery，待对端传入"),
        "I2-05": "两次反向定位均选中原件并保持两个目录标签",
        "I3-01": "Nested 四格第一格 Harbor、第二格 Gallery，核对实际画面",
        "I3-02": "向下 18 次、向上 12 次，选中行和 30 个唯一回执逐一对应",
        "I3-03": "最后第 7 张颜色正确，延迟复核未遭覆盖，主格持有键盘焦点",
        "I3-04": "切至 Gallery 前进、后退，回到 Harbor 仍选中第 7 张",
    }


def audit_large(path, events, _version):
    by_name = {e["event"]: e for e in events}
    before, after = (by_name["resources"][k] for k in ("before", "after"))
    samples = read(path/"resources.json")
    require(events[-1] == {"event": "verified", "inputs": 4, "unchanged": True}
            and by_name["finished"]["status"] == 0, "complete large image run")
    require(len(samples) == by_name["resources"]["samples"]
            and max(row["rss"] for row in samples) == by_name["resources"]["peak_tree_rss"] < 1536 << 20,
            "memory record")
    require(by_name["setup"]["pressure"] and int(after["bytes_high"]) <= 512 << 20
            and after["high"] > before["high"] and after["oom_kill"] == before["oom_kill"], "throttling")
    require(by_name["setup"]["idle"] and by_name["idle"]["cache_bytes"] == 0
            and by_name["idle"]["tasks"] == 0, "idle")
    require(by_name["injected-gio-warning"]["overview_preserved"] and by_name["cancelled"]["recovered"]
            and by_name["changed-source-refused"]["original_view"], "guard and recovery")
    overview = [e for e in events if e["event"] == "overview"]
    require({e["name"] for e in overview} == {"large.jpg", "large.png", "large.tif", "rotated.jpg"}
            and all(max(e["overview"]) <= 2304 and sorted(e["size"]) == [8000, 12000] for e in overview),
            "overview dimensions")
    lines = [e for e in events if e["event"] == "screen-lines"]
    require(len(lines) == 4 and all(e["samples"] == 120 and e["contrast"] > 110 for e in lines),
            "visible detail")
    from PIL import Image
    for event in lines:
        with Image.open(path/(event["name"]+".png")) as image:
            require(image.size == (1920, 1080), "screen size")
            strip = [(960+i, 540) if event["orientation"] == 1 else (960, 540+i) for i in range(-60, 60)]
            require(statistics.pstdev(image.getpixel(xy)[0] for xy in strip) > 110, "screenshot contrast")
    colors = [e for e in events if e["event"] == "screen-color"]
    require(len(colors) == 5 and all(max(abs(a-b) for a, b in zip(e["rgb"], e["expected"])) <= 4
                                     for e in colors), "pan and recovery")
    return {
        "PERF-09": "空闲回收后缓存字节和待处理任务均为 0，画面保留",
        "PERF-10": "四张 9600 万像素图在原大各核对 120 个屏幕像素，含方向、平移、并排和迟到拒绝",
        "PERF-11": (f"内核限流 {after['high']-before['high']} 次，未发生 OOM 终止，原件摘要不变。"
                    "另注入 GIO 通知并恢复细节"),
    }


TESTS = {"trip": audit_peers, "large": audit_large}


def review(root, build, run, group):
    require(re.fullmatch(r"[a-z0-9-]+", run) and group in TESTS, "run or group")
    ref, commit, version, *_ = verified_build(root, build)
    stem = f"{group}-real-{run}/journey"
    path = root/"evidence"/stem
    events = read(path/"events.json")
    require(events[0]["event"] == "setup" and events[0]["source"] == commit
            and events[0]["installed"] is True, "installed source")
    screenshots(path, events)
    rows = {}
    for case, detail in TESTS[group](path, events, version).items():
        text, state, note = detail if isinstance(detail, tuple) else (detail, "通过", "开发实装，最终候选重跑")
        rows[case] = [ref, text+" · "+stem+"/events.json", state, note]
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("private_root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    parser.add_argument("group", choices=TESTS)
    args = parser.parse_args()
    print(json.dumps(review(args.private_root, args.build, args.run, args.group),
                     ensure_ascii=False, indent=2, sort_keys=True))
