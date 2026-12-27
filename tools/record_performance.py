"""Recompute Arch / Wayland timings from screen samples and ordered viewer events."""
import argparse
from collections import defaultdict
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
import json
import math
from pathlib import Path
import re
import statistics

from PIL import Image

from acceptance import render
from arch_faults import clean_integrity
from payloads import NAMES, regular_bytes
from record_modules import decode, digest, read, require, verified_build
from record_ui import session, events_for


def host_time(value):
    require(isinstance(value, str)
            and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                             r"(?:\.[0-9]{1,7})?(?:Z|\+00:00)", value), "expected UTC sample")
    return datetime.fromisoformat(value)


def read_host_samples(path, config):
    """Validate every sample before either reader selects counters for its report."""
    integers = ("Load", "FreeMB", "FreeCommitMB", "VMBytes")
    expected = {"UTC", "CPUSeconds", "SpaceE", *integers}
    try:
        raw = regular_bytes(path/"host.csv", allow_empty=True)
        with io.StringIO(raw.decode("utf-8-sig"), newline="") as stream:
            reader = csv.reader(stream, strict=True)
            header = next(reader, [])
            require(header.count("SpaceE") == 1, "missing or duplicate disk column")
            rows = [dict(zip(header, cells, strict=True)) for cells in reader]
    except csv.Error as error:
        raise ValueError("malformed host CSV") from error
    require(rows and all(re.fullmatch("[0-9]+", r["SpaceE"]) for r in rows),
            "missing or invalid disk sample")
    require(len(header) == len(expected) and set(header) == expected, "unexpected host columns")
    times, cpu = [], []
    for number, row in enumerate(rows, 1):
        times.append(host_time(row["UTC"]).timestamp())
        space = int(row["SpaceE"])
        if space < 15 * 2**30:
            raise ValueError(f"host disk reserve below 15 GiB at sample {number} "
                             f"({row['UTC']}, {space} bytes)")
        require(all(re.fullmatch("[0-9]+", row[k]) for k in integers)
                and int(row["Load"]) <= 100 and int(row["VMBytes"]) > 0, "invalid host counters")
        require(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", row["CPUSeconds"]), "invalid VM CPU time")
        cpu.append(Decimal(row["CPUSeconds"]))
    if "seat" in config:
        require(host_time(config["utc"]) <= host_time(rows[0]["UTC"]), "sample predates monitor")
    require(cpu[-1] > cpu[0] and all(b >= a for a, b in zip(cpu, cpu[1:])), "inconsistent VM CPU time")
    return rows, min(int(r["SpaceE"]) for r in rows), times


def stats(values):
    values = sorted(x for x in values if x is not None)
    require(all(math.isfinite(x) for x in values), "non-finite measurement")
    if not values:
        return dict(n=0)
    return dict(n=len(values), p50=values[math.ceil(.5*len(values))-1], p95=values[math.ceil(.95*len(values))-1],
                max=values[-1])


def matches(rgb, expected):
    return len(rgb) == len(expected) == 3 and all(abs(a-b) <= 4 for a, b in zip(rgb, expected))


def pixels(row, sample, reference):
    reads = row["checks"]
    require(0 < len(reads) < 12000 and reads[0][0] > 0
            and all(a[0] < b[0] for a, b in zip(reads, reads[1:])), "screen sample order")
    visible = next((s for s in reads if matches(s[1], sample["rgb"])), None)
    require(visible == [row["visible_ms"], row["rgb"], row["contrast"]], "first correct content")
    if reference:
        require("full_ms" not in row and visible == reads[-1], "unknown reference refinement")
    else:
        require(reads[-1] == [row["full_ms"], reads[-1][1], row["full_contrast"]]
                and matches(reads[-1][1], sample["rgb"]) and reads[-1][2] >= 15
                and 0 <= row["paint_ms"] <= row["visible_ms"] <= row["full_ms"]
                and row["paint_ms"] <= row["detail_paint_ms"] <= row["full_ms"], "detail not displayed")


def paint(row, events, number, *, metered=True):
    start = row["start_ns"]
    index = row["index"]

    def elapsed(record):
        return round((record["ns"]-start)/1e6, 2)

    requests = [e for e in events if e["event"] == "request" and e["number"] == number]
    paints = [e for e in events if e["event"] == "paint" and e["number"] == number]
    require(len(requests) == 1 and requests[0]["index"] == index and requests[0]["ns"] >= start and paints
            and requests[0]["ns"] <= paints[0]["ns"] and elapsed(requests[0]) == row["dispatch_ms"]
            and all(e["index"] == index and not e["edited"] and e["part"] == 0 for e in paints),
            "wrong request or frame")
    first = paints[0]
    full = [e for e in paints if not e["preview"] and (e["width"], e["height"]) == (4000, 3000)
            and e["ns"] >= first["ns"] and elapsed(e) == row["detail_paint_ms"]]
    require(elapsed(first) == row["paint_ms"] and first["hit"] == row["hit"]
            and first["preview"] == row["preview"]
            and first["width"]*first["height"] == row["pixels"] and full, "paint identity or timing")
    if metered:
        # Directory runs only record elapsed screen times, already checked by pixels().
        visible = next(ns for ns, check in zip(row["checks_ns"], row["checks"]) if check[0] == row["visible_ms"])
        require(first["ns"] <= visible and any(e["ns"] <= row["end_ns"] for e in full),
                "screen sample predates paint")
    prefetched = first["hit"] and any(e["event"] == "prefetch" and e["number"] == number-1
                                      and e["ns"] < start and e["index"] == index for e in events)
    require(row["prefetched"] == prefetched, "prefetch completion")
    return "prefetch" if prefetched else "cache" if first["hit"] else "miss"


def resource_trace(receipt, pid, groups):
    """Review a single viewer's empty-to-closed CPU counter independently of its measurements."""
    require(isinstance(receipt, dict) and receipt["source"] == "cgroup-v2/cpu.stat:usage_usec"
            and type(pid) is int and pid > 0 and type(receipt["pid"]) is int and receipt["pid"] == pid
            and re.fullmatch(r"sky-gallery-bench-[a-zA-Z0-9_-]+\.scope", receipt["scope"])
            and re.fullmatch(r"gallery-viewer-[0-9a-f]{24}", receipt["group"])
            and receipt["group"] not in groups and receipt["removed"] is True, "viewer cgroup identity")
    groups.add(receipt["group"])
    samples = receipt["samples"]
    require(len(samples) >= 3 and samples[0]["kind"] == "empty" and samples[-1]["kind"] == "closed"
            and samples[0]["cpu_usec"] == 0 and samples[-1]["cpu_usec"] > 0
            and all(s["rss"] == s["processes"] == 0 for s in (samples[0], samples[-1]))
            and all(type(s[k]) is int and s[k] >= 0 for s in samples for k in ("ns", "rss", "cpu_usec", "processes"))
            and all(s["kind"] in ("before", "tick", "after") and s["processes"] > 0
                    for s in samples[1:-1])
            and all(0 < a["ns"] < b["ns"] and a["cpu_usec"] <= b["cpu_usec"]
                    for a, b in zip(samples, samples[1:])), "invalid viewer CPU trace")
    return samples


def operation_resources(row, samples, cursor):
    """Use the actual pre/post readings, including flips shorter than the periodic tick."""
    begin, end = row["start_ns"], row["end_ns"]
    first, last = row["first_sample"], row["last_sample"]
    require(all(type(t) is int for t in (begin, end, first, last)) and 0 < begin < end
            and 0 <= cursor == first < last < len(samples)-1, "resource sample boundaries")
    stamps = row["checks_ns"]
    require(stamps and len(stamps) == len(row["checks"]) and stamps[-1] == end
            and all(type(t) is int and begin < t and round((t-begin)/1e6, 2) == r[0]
                    for t, r in zip(stamps, row["checks"]))
            and all(a < b for a, b in zip(stamps, stamps[1:])), "unmatched screen timestamps")
    before, after = samples[first], samples[last]
    require(before["kind"] == ("empty" if first == 0 else "before")
            and after["kind"] == "after" and before["ns"] <= begin < end <= after["ns"]
            and all(s["kind"] == "tick" for s in samples[first+1:last]),
            "incorrect resource sampling window")
    peak = max(s["rss"] for s in samples[first:last+1])
    require(type(row["peak_rss"]) is int and row["peak_rss"] == peak > 0
            and type(row["cpu_ms"]) in (int, float)
            and row["cpu_ms"] == (after["cpu_usec"]-before["cpu_usec"])/1000, "resource measurements")
    return last+1


def viewer(folder, program, stamp):
    session(folder)
    root = folder/"journey"
    env = read(root/"environment.json")
    manifest = read(root/"manifest.json")
    complete = read(root/"completed.json")
    require(env["program"] == program and env["uid"] == 1000 and env["vcpus"] == 4
            and env["source"] == stamp["source"] and env["package"] == "sky-gallery "+stamp["version"]
            and env["renderer"] == "cairo" and env["compositor"] == "pixman"
            and env["cpu_source"] == "cgroup-v2/cpu.stat:usage_usec"
            and 7_700_000 <= int(env["mem"].split()[1]) <= 8_388_608
            and re.search(r"^sda\s+0\s+", env["disk"], re.M)
            and complete["boot"] == env["boot"] and complete["utc_ns"] > env["utc_ns"], "environment")
    require(len(manifest) == env["image_count"] == 12 and digest(root/"manifest.json") == env["manifest"]
            and len({tuple(s["rgb"]) for s in manifest}) == 12
            and all(s["source"] == "tools/photos.py" and s["name"] == f"{i:03} 山景.jpg"
                    and (s["width"], s["height"]) == (4000, 3000) and re.fullmatch("[a-f0-9]{64}", s["sha256"])
                    for i, s in enumerate(manifest)), "fixture identity")
    rows = [decode(line) for line in (root/"measurements.jsonl").read_text().splitlines()]
    launches = [r for r in rows if "run" in r]
    require(len(launches) >= 30 and len(rows)-len(launches) >= 200 and rows[:len(launches)] == launches
            and len({r["pid"] for r in launches}) == len(launches)
            and all(0 < a["start_ns"] < b["start_ns"] for a, b in zip(rows, rows[1:])), "trial population")
    groups = defaultdict(list)
    meters = set()
    scope, previous_close = None, 0
    reference = program == "imv"
    index, direction = 0, 1
    for i, row in enumerate(rows):
        if i < len(launches):
            events = read(root/f"events-{i:03}.json")
            receipt = read(root/f"usage-{i:03}.json")
            samples = resource_trace(receipt, row["pid"], meters)
            require(scope is None or receipt["scope"] == scope, "unmatched viewer scope")
            require(previous_close < samples[0]["ns"], "overlapping viewer cgroups")
            scope, previous_close = receipt["scope"], samples[-1]["ns"]
            cursor = 0
            require(row["run"] == i and row["pid"] > 0 and 0 <= row["resident"] <= row["pages"]
                    and row["pages"] > 0 and row["index"] == 0, "launch identity")
            cache = "cold" if not row["resident"] else "hot" if row["resident"] == row["pages"] else "partial"
            require(row["file_cache"] == cache and row["group"] == "launch-"+cache, "file page residency")
            number = 1
        else:
            number = i-len(launches)+2
            if not 0 <= index+direction < len(manifest):
                direction *= -1
            index += direction
            require(row["number"] == number-1 and row["index"] == index, "wrong image sequence")
        pixels(row, manifest[index], reference)
        cursor = operation_resources(row, samples, cursor)
        group = "reference" if reference else paint(row, events, number)
        if number > 1:
            require(row["group"] == "flip-"+group, "incorrect bucket")
        if i < len(launches)-1 or i == len(rows)-1:
            require(cursor == len(samples)-1, "unused resource samples")
        groups[row["group"]].append(row)
    groups["launch-all"] = launches
    summary = {name: {k: stats(r.get(k) for r in rows) for k in ("visible_ms", "full_ms", "peak_rss", "cpu_ms")}
               for name, rows in groups.items()}
    require(summary == read(root/"summary.json") and {"launch-cold", "launch-hot"} <= groups.keys()
            and all(g["peak_rss"]["n"] and g["cpu_ms"]["n"] for g in summary.values()), "recomputed summary")
    return env, complete, summary, manifest


def package_checks(lines, runs=1):
    """Find complete pacman blocks without discarding additional bad rows or warnings."""
    require(not any(re.match(r"\s*(?:warning|error|fatal):", line, re.I) for line in lines),
            "package inspection warning")
    indices = [i for i, line in enumerate(lines)
               if re.search(r"^\s*sky-gallery[^:\s]*:|\b(?:total|altered) files?\b", line, re.I)]
    require(len(indices) == runs*len(NAMES), "package inspection count")
    starts = indices[::len(NAMES)]
    for start in starts:
        require(clean_integrity(lines[start:start+len(NAMES)], NAMES), "package inspection results")
    return starts


def host_config(path):
    cfg = decode(regular_bytes(path/"host.json", 65536))
    require(type(cfg["cpu"]) is int and cfg["cpu"] == 4 and type(cfg["memory"]) is int and cfg["memory"] == 8192
            and cfg["disk"] == "SSD" and cfg["bus"] == "NVMe" and cfg["hypervisor"] == "WHPX"
            and type(cfg["pid"]) is int and cfg["pid"] > 0 and cfg.get("probe", False) is False
            and ("seat" not in cfg or "probe" in cfg),
            "expected the dedicated measurement VM, not a sampler probe")
    if "storage" in cfg:
        require(isinstance(cfg["storage"], str) and re.fullmatch("[0-9a-f]{64}", cfg["storage"]),
                "invalid storage identity")
    if {"seat", "probe", "startedUtc", "startedFileTime", "storage"}.intersection(cfg):
        require(all(isinstance(cfg.get(k), str) and cfg[k].strip() for k in ("seat", "tag", "startedFileTime"))
                and re.fullmatch("[1-9][0-9]{0,18}", cfg["startedFileTime"]), "missing host launch identity")
        start = host_time(cfg.get("startedUtc"))
        # FILETIME stores 100 ns ticks. The monitor prints the same time truncated to microseconds.
        elapsed = start-datetime(1601, 1, 1, tzinfo=timezone.utc)
        require(elapsed // timedelta(microseconds=1) == int(cfg["startedFileTime"]) // 10
                and start <= host_time(cfg.get("utc")), "host process and monitor start times")
    return cfg


def guest_checks(path, setup, sample_hash, filename="guest.txt"):
    """Bind the measured run to one guest inspection and the named 12 MP input."""
    lines = regular_bytes(path/filename, 65536).decode().splitlines()
    start, = package_checks(lines)
    boots = [i for i, line in enumerate(lines)
             if re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", line)]
    require(len(boots) == 1 and boots[0] >= 2, "ambiguous guest boot")
    pos = boots[0]
    memory = setup.get("mem", setup.get("memory"))
    require(lines[pos-1:pos+3] == ["1000", setup["boot"], "4", memory]
            and setup.get("memory", memory) == memory
            and re.fullmatch(r"MemTotal:\s+[0-9]+ kB", memory)
            and 7_700_000 <= int(memory.split()[1]) <= 8_388_608
            and [line for line in lines if line.startswith("MemTotal:")] == [memory]
            and ("kernel" not in setup or lines[pos-2] == setup["kernel"]), "guest environment")
    require([line for line in lines if re.fullmatch("[0-9a-f]{40}", line)] == [setup["source"]],
            "guest build identity")
    # The same receipt can also include the 96 MP manifest. Matching a digest
    # anywhere in the file would accept a different photo set.
    name = "fixtures/photos01/manifest.json"
    require(re.fullmatch("[0-9a-f]{64}", sample_hash)
            and [line for line in lines if name in line] == [sample_hash+"  "+name], "guest photo manifest")
    return lines, pos, start


def guest_window(path, setup, sample_hash, start, end, large_hash=None):
    """Check the two pacman inspections on either side of a timed guest run."""
    cfg = host_config(path)
    before = guest_checks(path, setup, sample_hash)
    large = "fixtures/large01/manifest.json"
    post = path/"guest-after.txt"
    # The original, single-boot captures predate seat IDs and the large manifest.
    if ("cpu_source" not in setup and not {"seat", "probe", "startedUtc", "startedFileTime"}.intersection(cfg)
            and not post.exists() and not post.is_symlink()
            and not any(large in line for line in before[0])):
        return cfg
    require("seat" in cfg and isinstance(cfg["seat"], str) and cfg["seat"].strip(), "missing measurement seat")
    require(post.is_file(), "missing final guest inspection")
    after = guest_checks(path, setup, sample_hash, "guest-after.txt")

    def timestamp(line):
        return datetime.strptime(line, "%a %b %d %H:%M:%S UTC %Y").replace(tzinfo=timezone.utc).timestamp()

    def identity(lines, boot, packages):
        # Disk usage and the observation times can change. The kernel, installed
        # packages, measured tools and both named sets of images must not.
        require(boot == 3 and lines[packages-1] == setup["source"], "guest inspection order")
        storage = [line.split() for line in lines[boot+3:packages-1]]
        require(len(storage) >= 4 and storage[0] == "Filesystem Size Used Avail Use% Mounted on".split()
                and len(storage[1]) == 6 and re.fullmatch(r"/dev/sda(?:[1-9][0-9]*)?", storage[1][0])
                and storage[1][-1] == "/" and storage[2] == ["NAME", "ROTA", "SIZE"]
                and all(len(row) == 3 for row in storage[3:]), "guest disk inventory")
        system = [row for row in storage[3:] if row[0] == "sda"]
        require(len(system) == 1 and system[0][1] == "0"
                and ("disk" not in setup or storage[2:] == [s.split() for s in setup["disk"].splitlines()]),
                "guest system disk differs from benchmark")
        offset = packages+len(NAMES)
        versions = lines[offset:offset+6]
        require([v.partition(" ")[0] for v in versions] == ["sway", "gtk4", "imv", "grim", "wtype", "python-pillow"]
                and all(re.fullmatch(r"\S+ \S+", v) for v in versions)
                and ("versions" not in setup or sorted(versions[:5]) == sorted(setup["versions"])),
                "guest tool versions")
        require(len(lines) == offset+9 and lines[-3] == sample_hash+"  fixtures/photos01/manifest.json"
                and re.fullmatch("[0-9a-f]{64}  "+re.escape(large), lines[-2])
                and [line for line in lines if large in line] == [lines[-2]]
                and (large_hash is None or lines[-2] == large_hash+"  "+large), "guest large manifest")
        return lines[boot-2], storage[1][:2], storage[2:], lines[packages:-1]

    require(identity(*before) == identity(*after), "guest installation or inputs changed")
    # date -u has whole-second resolution. Accept a check in the same second.
    first, last = before[0], after[0]
    require(timestamp(first[0]) <= timestamp(first[-1]) <= start < end
            and math.floor(end) <= timestamp(last[0]) <= timestamp(last[-1]), "guest inspection window")
    return cfg


def host(path, env, finish):
    require(isinstance(env.get("kernel"), str) and env["kernel"].strip(), "missing measured kernel")
    config = guest_window(path, env, env["manifest"], env["utc_ns"]/1e9, finish/1e9)
    rows, _, times = read_host_samples(path, config)
    require(len(rows) > 5 and times[0] <= env["utc_ns"]/1e9 < finish/1e9 <= times[-1]
            and all(0 < b-a <= 20 for a, b in zip(times, times[1:])), "host coverage")
    return stats(int(r["Load"]) for r in rows)


def scan_finish(folder, boot, large_start):
    receipt = read(folder/"completed.json")
    begin, end = receipt["started_utc_ns"], receipt["utc_ns"]
    require(receipt["boot"] == boot and receipt["events_sha256"] == digest(folder/"events.json")
            and all(type(t) is int for t in (large_start, begin, end))
            and 0 < large_start < begin < end, "held scan completion")
    return end


def directory_timing(row, events, sample):
    pixels(row, sample, False)
    steps = ("request", "scan_begin", "scan_end")
    scan = [e for e in events if e["event"] in steps]
    require(tuple(e["event"] for e in scan) == steps, "expected a single directory scan")
    request, begin, end = scan
    require(row["count"] == end["count"] == 10000 and row["index"] == end["index"] == 0
            and request["number"] == begin["number"] == 1 and request["count"] == 1
            and request["ns"] < begin["ns"] <= end["ns"]
            and all(round((e["ns"]-row["start_ns"])/1e6, 2) == row[field] for e, field in
                    zip(scan, ("request_ms", "scan_start_ms", "scan_end_ms"), strict=True)),
            "10,000-item scan order")
    # The UI replaces the initial one-file list when it emits scan_end.
    count, previous = 1, 0
    for event in events:
        if event["event"] not in (*steps, "paint"):
            continue
        require(type(event["ns"]) is int and event["ns"] >= previous, "directory event order")
        previous = event["ns"]
        if event is end:
            count = end["count"]
        if event["event"] == "paint":
            require(event["number"] == 1 and event["count"] == count, "unrelated directory frame")
    paint(row, events, 1, metered=False)


def scan_screen(image, expected):
    # Sample the same fine lines and center as bench_support.screen().
    pixel = image.crop((960, 540, 961, 541)).convert("RGB").getpixel((0, 0))
    stripe = image.crop((610, 540, 665, 541)).convert("L").tobytes()
    require(matches(pixel, expected) and statistics.pstdev(stripe) >= 15, "wrong scan screen or preview")


def directory(folder, scan, env, sample, stamp):
    session(folder)
    root = folder/"journey"
    identity = read(root/"identity.json")
    require(identity["boot"] == env["boot"] and identity["source"] == stamp["source"]
            and identity["image"] == sample["sha256"], "large directory identity")
    row = read(root/"measurements.json")
    directory_timing(row, read(root/"events.json"), sample)
    session(scan)
    sequence, ui = events_for(scan/"journey", stamp, ("blocked", "complete"))
    show, done = ui["visible"], ui["enumerated"]
    require([e["event"] for e in sequence] == ["blocked", "visible", "complete", "enumerated", "finished"]
            and show["blocked"] and show["boot"] == env["boot"] and show["uid"] == 1000
            and show["count"] == 1 and show["pixels"] == 12_000_000 and matches(show["rgb"], sample["rgb"])
            and show["source"] == done["source"] == sample["sha256"]
            and done["count"] == 10000 and done["index"] == 0, "held scan")
    for name in ("blocked", "complete"):
        with Image.open(scan/"journey"/(name+".png")) as img:
            scan_screen(img, sample["rgb"])
    finish = scan_finish(scan/"journey", env["boot"], identity["utc_ns"])
    return row, identity["utc_ns"], finish


def review(root, build, run):
    require(re.fullmatch("[a-z0-9-]+", run), "group name")
    ref, source, version, *_ = verified_build(root, build)
    stamp = dict(source=source, version=version)
    name = "bench-real-"+run
    base = root/"evidence"
    env, end, table, samples = viewer(base/(name+"-gallery"), "installed", stamp)
    other, finished, imv, reference = viewer(base/(name+"-imv"), "imv", stamp)
    require(samples == reference and end["utc_ns"] < other["utc_ns"]
            and all(v == other[k] for k, v in env.items() if k not in ("program", "utc_ns")), "unmatched reference")
    large, large_start, last = directory(base/(name+"-large"), base/("scan-real-"+run), env, samples[0], stamp)
    require(finished["utc_ns"] < large_start, "overlapping measurements")
    load = host(base/name, env, last)

    def pair(data, bucket):
        group = data[bucket]["visible_ms"]
        return f"{group['n']} 次 p50/p95 {group['p50']:.2f}/{group['p95']:.2f} ms"

    pid = table["launch-all"]
    hit = table["flip-prefetch"]
    report = {
        1: f"4 vCPU、8 GiB、NVMe SSD、1920×1080、Cairo 与 Pixman，宿主 CPU p50/p95 {load['p50']}/{load['p95']}%",
        2: f"进程冷启 {pair(table, 'launch-all')}，完整清晰 p95 {pid['full_ms']['p95']:.2f} ms",
        3: f"文件冷 {pair(table, 'launch-cold')}，热 {pair(table, 'launch-hot')}，各组核对 CPU 与峰值内存",
        4: f"共 {sum(v['visible_ms']['n'] for k, v in table.items() if k.startswith('flip-'))} 次，预取命中 {pair(table, 'flip-prefetch')}",
        5: f"未命中 {pair(table, 'flip-miss')}，完整清晰 p95 {table['flip-miss']['full_ms']['p95']:.2f} ms",
        6: f"万图目录首幅正确可见 {large['visible_ms']:.2f} ms，另阻塞枚举先核对完整画面，再解除并读到 10000 项",
        7: f"同机同图 imv 首图 {pair(imv, 'launch-all')}，翻图 {pair(imv, 'flip-reference')}，仅测首次正确可见",
    }
    rows = {}
    for i, message in report.items():
        ok = {2: pid["visible_ms"]["p95"] <= 1500, 4: hit["visible_ms"]["p95"] <= 150}.get(i, True)
        evidence = {1: name+"/host.csv", 6: "scan-real-"+run+"/journey/events.json",
                    7: name+"-imv/journey/measurements.jsonl"}.get(i, name+"-gallery/journey/measurements.jsonl")
        rows[f"PERF-{i:02}"] = [ref, message+" · "+evidence, "通过" if ok else "失败",
                               "软件渲染，详见测试报告" if ok else "超过预算，定位后重测"]
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.run), ensure_ascii=False, indent=2))
