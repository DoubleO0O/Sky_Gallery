"""Bind an installed uninterrupted soak to host, guest, edits and software manifests."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import statistics

from PIL import Image

from acceptance import ROOT, render
from endurance_report import review as recheck
from payloads import NAMES, approved_bytes, decompress, package_files, regular_bytes
from record_modules import decode, digest, read, require, screenshots, verified_archives
from record_performance import guest_checks, guest_window, host_config, package_checks, read_host_samples, stats
from record_ui import session

SECOND = 10**9
MINUTE = 60*SECOND
TOOLS = "arch_session.sh arch_endurance.sh endurance.py endurance_report.py bench_support.py".split()


def rows(path):
    return [decode(line) for line in path.read_text().splitlines()]


def integers(row, names):
    return all(type(row.get(k)) is int and row[k] >= 0 for k in names.split())


def progress_checks(activity, session_log, driver_log, limit):
    """The driver tees the viewer output. On a mix boundary it prints after the entire cycle."""
    def progress(text):
        values = []
        for line in text.splitlines():
            if not line.startswith('{"flips"'):
                continue
            row = decode(line)
            require(set(row) == {"flips", "cycles", "seconds", "cache"}
                    and integers(row, "flips cycles seconds cache") and row["cache"] <= limit,
                    "invalid progress receipt")
            values.append(row)
        return values

    start = activity[0]
    expected = []
    for row in activity[1:]:
        if row["event"] not in ("flip", "cycle-complete") or not row["flips"] or row["flips"] % 24:
            continue
        boundary = row["flips"] % start["interval"] == 0
        if boundary == (row["event"] == "cycle-complete"):
            expected.append(row)
    printed = progress(session_log)
    require(printed and printed == progress(driver_log) and len(printed) == len(expected),
            "missing or inconsistent viewer progress")
    for item, row in zip(printed, expected):
        # The print follows the record and truncates the runtime to whole seconds.
        offset = row["ns"]-start["ns"]-item["seconds"]*SECOND
        require((item["flips"], item["cycles"]) == (row["flips"], row["cycles"])
                and -SECOND <= offset < SECOND, "progress does not match operation")


def screen_receipts(activity):
    previous = None
    for row in activity:
        require(integers(row, "ns"), "invalid activity timestamp")
        if row["event"] != "flip":
            continue
        require(integers(row, "index request") and row["request"] > 0
                and len(row["rgb"]) == 3 and all(type(v) is int and 0 <= v <= 255 for v in row["rgb"])
                and type(row["contrast"]) in (float, int) and 15 <= row["contrast"] <= 127.5,
                "invalid navigation or screen reading")
        if previous and row["cycles"] == previous["cycles"]:
            require(row["request"] == previous["request"]+1, "navigation gap within a cycle")
        previous = row


def sample_types(samples):
    fields = "index ns ui_ns rss cpu_ms processes threads handles tabs jobs drafts cache thumbnails cache_limit thumb_limit"
    require(samples and all(integers(s, fields) and type(s["elapsed"]) in (int, float)
                            and math.isfinite(s["elapsed"]) and s["elapsed"] >= 0
                            and (s["cache_limit"], s["thumb_limit"]) == (192 << 20, 24 << 20)
                            for s in samples), "unexpected resource units or cache limits")


def counters(activity):
    flips = cycles = 0
    for row in activity:
        flips += int(row["event"] == "flip")
        cycles += int(row["event"] == "cycle-complete")
        require(integers(row, "flips cycles") and (row["flips"], row["cycles"]) == (flips, cycles),
                "inconsistent running counters")


def release_state(activity):
    require(len(activity) >= 2 and [row["event"] for row in activity[-2:]] == ["mixed-complete", "released"]
            and sum(e["event"] == "released" for e in activity) == 1, "not a single idle release")
    status = activity[-1]
    usage = status["usage"]
    require(integers(usage, "ns processes threads handles rss") and integers(status, "cache")
            and status["cache"] == 0 and usage["processes"] == 1
            and min(usage[k] for k in ("threads", "handles", "rss")) > 0
            and activity[-2]["ns"] <= usage["ns"] < status["ns"], "invalid release or child still active")
    return dict(seconds=round((status["ns"]-activity[-2]["ns"])/SECOND, 2),
                **{k: usage[k] for k in ("rss", "threads", "handles", "processes")})


def minute_samples(samples, activity, mixed):
    start, end = mixed["start"], mixed["end"]
    minutes = (end-start)//MINUTE
    require(minutes > 0 and samples and activity and activity[-1]["event"] == "released",
            "missing resource trace or release")
    # The monitor starts just before the first photo and stops on window close.
    # A complete set of mixed minutes alone can hide a lost idle tail. A late
    # reading after the release cannot stand in for monitoring during the wait.
    first = samples[0]
    released = activity[-1]["ns"]
    origin = first["ns"]-first["elapsed"]*SECOND
    require(start-MINUTE < origin <= first["ns"] <= start
            and end <= released and samples[-1]["ns"] < released+MINUTE
            and any(released-MINUTE < s["ns"] <= released for s in reversed(samples)),
            "resource clock does not cover startup through idle release")
    require(all(
        abs((s["ns"]-first["ns"])/SECOND-(s["elapsed"]-first["elapsed"])) < 1
        and s["processes"] > 0 and s["tabs"] in (1, 2) and s["jobs"] >= 0 and s["drafts"] >= 0
        for s in samples), "incorrect process sample or elapsed time")
    counts = Counter((s["ns"]-start)//MINUTE for s in samples)
    switches = Counter((e["ns"]-start)//MINUTE for e in activity if e["event"] == "flip")
    require(all(counts[m] and switches[m] for m in range(minutes)), "minute without activity or samples")
    return dict(minute_count=minutes, min_samples=min(counts[m] for m in range(minutes)),
                min_flips=min(switches[m] for m in range(minutes)),
                max_gap=round(max(b["ns"]-a["ns"] for a, b in zip(samples, samples[1:]))/SECOND, 3))


def comparable_windows(samples, mixed):
    """Keep workload and cache bytes constant, without inferring a leak from an RSS peak."""
    start, end = mixed["start"], mixed["end"]
    groups = defaultdict(lambda: [[] for _ in range(8)])
    for s in samples:
        if (start <= s["ns"] < end and s["processes"] == s["tabs"] == 1
                and not s["jobs"] and not s["drafts"] and not s["thumbnails"]):
            groups[s["cache"]][8*(s["ns"]-start)//(end-start)].append(s)
    require(groups, "no settled samples")

    def rank(cache):
        # Prefer complete coverage, then a well-sampled weakest period. Never
        # choose a baseline based on how favourable the resource trend looks.
        counts = [len(group) for group in groups[cache]]
        return sum(bool(n) for n in counts), min(counts), sum(counts), -cache

    cache = max(groups, key=rank)
    periods = []
    for group in groups[cache]:
        order = sorted(s["rss"] for s in group)
        periods.append(dict(n=len(group), **(dict(min=order[0], rss=statistics.median(order), max=order[-1],
                        handles=statistics.median(s["handles"] for s in group),
                        threads=statistics.median(s["threads"] for s in group)) if group else {})))
    return dict(fixed_cache=cache, eighths=periods)


def require_comparable(summary):
    """Check coverage before registration. The reviewer still assesses the trends."""
    periods = summary.get("eighths")
    require(integers(summary, "fixed_cache") and summary["fixed_cache"] <= 192 << 20
            and isinstance(periods, list) and len(periods) == 8, "missing fixed-cache baseline or periods")
    for index, period in enumerate(periods, 1):
        require(isinstance(period, dict) and integers(period, "n") and period["n"] > 0
                and all(type(period.get(k)) in (int, float) and math.isfinite(period[k]) and period[k] > 0
                        for k in ("min", "rss", "max", "handles", "threads"))
                and period["min"] <= period["rss"] <= period["max"],
                f"missing or invalid comparable resources in period {index}/8")


def image_checks(folder, activity, inputs, manifest):
    photos, large = inputs["photos"], inputs["large"]
    require(photos == manifest and len(photos) == len({tuple(p["rgb"]) for p in photos}) == 12
            and all((p["width"], p["height"]) == (4000, 3000) and p["source"] == "tools/photos.py"
                    and re.fullmatch("[0-9a-f]{64}", p["sha256"]) for p in photos), "12 MP input set")
    require(set(large) == {"large.jpg", "rotated.jpg", "large.png", "large.tif"}
            and all(v["source"] == [12000, 8000] and v["orientation"] == (6 if k == "rotated.jpg" else 1)
                    and re.fullmatch("[0-9a-f]{64}", v["sha256"]) for k, v in large.items()), "96 MP input set")
    files = folder/"桌面试图"
    require([row["name"] for row in inputs["edits"]] == ["01 云海 #1.png", "02 山谷 (青).png"]
            and all(digest(files/row["name"]) == row["sha256"] for row in inputs["edits"]), "edit sources")
    with Image.open(files/"01 云海 #1.png") as original:
        expect = original.transpose(Image.Transpose.ROTATE_270).convert("RGBA").tobytes()
    expected_hash = hashlib.sha256(expect).hexdigest()
    exports = [e for e in activity if e["event"] == "export"]
    require(exports and len(exports) == len(list(files.glob("循环-*.png"))), "unexpected exports")
    for i, event in enumerate(exports):
        target = files/f"循环-{i:04}.png"
        require(not target.is_symlink() and event["pixels"] == expected_hash, "changed export evidence")
        with Image.open(target) as image:
            require(image.format == "PNG" and image.size == (640, 960)
                    and image.convert("RGBA").tobytes() == expect, "rotated image mismatch")
    blocks = [e for e in activity if e["event"] == "large"]
    require(len(blocks) == len(exports), "incomplete cycle")
    for n, event in enumerate(blocks):
        k = event["name"]
        x, y, w, h, scale = event["area"]
        width, height = (8000, 12000) if large[k]["orientation"] == 6 else (12000, 8000)
        require(k == list(large)[n % 4] and 0 <= x <= width//2 < x+w <= width
                and 0 <= y <= height//2 < y+h <= height and scale == 1, "missing cursor region")
    expected = photos[next(e["index"] for e in reversed(activity) if e["event"] == "flip")]["rgb"]
    with Image.open(folder/"mixed.png") as image:
        require(image.format == "PNG" and image.size == (1920, 1080), "final capture geometry")
        pixel = image.convert("RGB").getpixel((960, 540))
        stripe = image.crop((610, 540, 665, 541)).convert("L").tobytes()
        require(all(abs(a-b) <= 4 for a, b in zip(pixel, expected)) and statistics.pstdev(stripe) >= 15,
                "incorrect final display or preview")
    return dict(exports=len(exports), pixels_per_export=640*960, large=dict(Counter(e["name"] for e in blocks)))


def journey_checks(folder, result, manifest, driver_log, inputs):
    activity = rows(folder/"activity.jsonl")
    samples = rows(folder/"resources.jsonl")
    events = read(folder/"events.json")
    require([r["event"] for r in events] == ["setup", "mixed", "mixed", "finished"]
            and events[1].get("screenshot") and integers(events[0], "pid processors") and events[0]["pid"] > 0
            and read(folder/"installed.json") == {"source": result["source"],
                                                  "version": result["package"].split()[1]}, "installed run identity")
    require(integers(activity[0], "seconds target interval")
            and (activity[0]["seconds"], activity[0]["target"], activity[0]["interval"]) == (28800, 11520, 120),
            "different qualification parameters")
    counters(activity)
    screen_receipts(activity)
    sample_types(samples)
    progress_checks(activity, (folder.parent/"test.log").read_text(), driver_log, samples[0]["cache_limit"])
    require(integers(events[2], "flips cycles") and type(events[2]["elapsed"]) in (float, int)
            and abs(events[2]["elapsed"] - (activity[-1]["ns"]-activity[0]["ns"])/SECOND) < 1,
            "viewer elapsed time does not include idle release")
    screenshots(folder, events)
    settings = read(folder/"XDG_CONFIG_HOME/sky-gallery/settings.json")
    require("video" not in settings["features"] and {"qoi", "jpeg", "png"} <= set(settings["formats"]),
            "module choices not restored")
    return dict(release=release_state(activity), coverage=minute_samples(samples, activity, result["mixed"]),
                comparable=comparable_windows(samples, result["mixed"]),
                images=image_checks(folder, activity, inputs, manifest))


def driver(log, setup, names, result):
    lines = log.splitlines()
    require(lines[-1] == "qualification-exit=0" and lines[2] == setup["boot"]
            and re.fullmatch("driver=[1-9][0-9]*", lines[1]) and lines[1] != "driver="+str(setup["pid"]),
            "missing successful driver exit or changed boot")
    for n, tool in enumerate(TOOLS, 3):
        require(lines[n] == digest(ROOT/"tools"/tool)+"  tools/"+tool, "different test driver "+tool)
    before, after = package_checks(lines, runs=2)
    report = log[log.rindex('\n{\n')+1:log.rindex('\n}\n')+2]
    require(names == set(NAMES) and before == 3+len(TOOLS) and after > before+len(names)
            and after+len(names) == len(lines)-2-len(report.splitlines())
            and lines[before:before+len(names)] == lines[after:after+len(names)],
            "package integrity before and after")
    require("Traceback (most recent call last)" not in log and "AssertionError" not in log
            and json.loads(report) == result,
            "endurance report differs from driver")
    def stamp(s):
        return datetime.strptime(s, "%a %b %d %H:%M:%S UTC %Y").replace(tzinfo=timezone.utc).timestamp()
    start, end = stamp(lines[0]), stamp(lines[-2])
    require(end > start and abs((end-start)-result["mixed"]["seconds"]) < 180, "wall clock duration")
    return start, end


def host_samples(path, start, end, setup, sample_hash, large_hash=None):
    config = guest_window(path, setup, sample_hash, start, end, large_hash)
    samples, free_disk_min, times = read_host_samples(path, config)
    require(len(samples) >= 480 and times[0] <= start and times[-1] >= end
            and times[-1]-times[0] >= 28800 and all(0 < b-a < 60 for a, b in zip(times, times[1:])),
            "host monitoring span")
    return dict(samples=len(samples), cpu=stats(int(s["Load"]) for s in samples),
                free_disk_min=free_disk_min,
                free_commit_min=min(int(s["FreeCommitMB"]) for s in samples),
                max_gap=round(max(b-a for a, b in zip(times, times[1:])), 3))


def match_machine(benchmark, soak, env, setup, sample_hash):
    """A fixture digest alone cannot identify the installed build or the test machine."""
    require(env["program"] == "installed" and env["manifest"] == sample_hash
            and env["source"] == setup["source"] and env["package"] == setup["package"]
            and env["vcpus"] == setup["processors"] == 4, "different benchmark or installation")
    first, second = host_config(benchmark), host_config(soak)
    guest_checks(benchmark, env, sample_hash)
    seat = first.get("seat")
    require(seat == second.get("seat") and (seat is None or isinstance(seat, str) and seat.strip()),
            "different measurement seats")
    require(first.get("storage") == second.get("storage"), "missing or different host storage")
    if env["boot"] == setup["boot"]:
        # A host process number can be reused. Compare the launch stamps too
        # when present. Older paired captures have a launch tag but no seat.
        require(first.get("tag") and all(first.get(k) == second.get(k)
                for k in ("pid", "tag", "startedFileTime", "startedUtc"))
                and env["mem"] == setup["memory"], "different VM launch for this boot")
    else:
        # A copied guest preserves its seat and the entire virtual disk inventory.
        # Earlier captures without a storage receipt can only prove one launch.
        require(seat is not None and "storage" in first, "cannot match guest and storage after reboot")


def collect(root, build, run, bench):
    require(all(re.fullmatch("[a-z0-9-]+", part) for part in (run, bench)), "run")
    (ref, commit, version, _, artifacts, suffix), packages = verified_archives(root, build)
    names = {name.removesuffix(suffix) for name in packages}
    evidence = root/"evidence"
    name = "soak-full-"+run
    base = evidence/name
    monitor = evidence/("soak-host-"+run)
    try:
        session(base)
    except ValueError:
        # An operator may have closed the viewer after the sampler refused a
        # run. Surface that record without suppressing the desktop failure.
        if (monitor/"host.csv").is_file() and (monitor/"host.json").is_file():
            read_host_samples(monitor, host_config(monitor))
        raise
    folder = base/"journey"
    result = recheck(folder)
    video = "sky-gallery-video"+suffix
    with decompress(approved_bytes(artifacts/video, packages[video])) as stream:
        expected = package_files(stream)["usr/lib/sky-gallery/modules/video.json"]["sha256"]
    inventory = read(folder/"packages-before.json")
    require(inventory == read(folder/"packages-after.json") and inventory["media"] == expected
            and all(re.fullmatch("[0-9a-f]{64}", inventory[k]) for k in ("inventory", "log")),
            "unverified idle module or package receipts")
    require(result == read(folder/"report.json") and result["source"] == commit and result["pilot"] is False
            and result["package"] == "sky-gallery "+version and len(names) == 13
            and inventory["packages"] == dict.fromkeys(names, version),
            "cross-build data or report discrepancy")
    setup = read(folder/"events.json")[0]
    driver_log = (root/"logs"/(name+".log")).read_text()
    benchmark = evidence/("bench-real-"+bench+"-gallery")/"journey"
    manifest = regular_bytes(benchmark/"manifest.json", 1024*1024)
    sample_hash = hashlib.sha256(manifest).hexdigest()
    env = read(benchmark/"environment.json")
    match_machine(evidence/("bench-real-"+bench), monitor, env, setup, sample_hash)
    inputs = read(folder/"inputs.json")
    extra = journey_checks(folder, result, decode(manifest), driver_log, inputs)
    start, end = driver(driver_log, setup, names, result)
    # large_photos.py writes this exact object with two-space indentation.
    large_hash = hashlib.sha256(json.dumps(inputs["large"], indent=2).encode()).hexdigest()
    measured = setup | {key: env[key] for key in ("kernel", "versions", "cpu_source", "disk") if key in env}
    extra["host"] = host_samples(monitor, start, end, measured, sample_hash, large_hash)
    return ref, name, result | extra


def review(root, build, run, bench, reviewed=False):
    ref, name, combined = collect(root, build, run, bench)
    if not reviewed:
        return combined
    require_comparable(combined["comparable"])
    life, usage = combined["mixed"], combined["resources"]
    path = name+"/journey/"
    rows_out = {
        "M2-14": [ref, f"视频组件在 {usage['samples']} 次采样中始终已安装且未启用，清单和包事务记录未变 · "
                  +path+"resources.jsonl", "通过", "独立检查运行前后 13 包完整性及个人设置"],
        "PERF-08": [ref, f"单次连续 {life['seconds']:.2f} 秒，{life['flips']} 次切换、{life['cycles']} 轮混合操作，"
                    f"{combined['coverage']['minute_count']} 整分钟有采样，导出逐像素一致，空闲释放 · "
                    +path+"report.json", "通过", "已人工复核各时段稳定负载趋势及宿主日志，详见测试报告"],
    }
    render(rows_out)
    return rows_out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    parser.add_argument("bench")
    parser.add_argument("--reviewed", action="store_true",
                        help="Emit rows only after reviewing all periods, host and guest logs, and the final screen.")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.run, args.bench, args.reviewed), ensure_ascii=False, indent=2))
