"""Measure time until known pixels actually reach the dedicated Wayland output."""
import argparse
from collections import defaultdict
from contextlib import contextmanager, nullcontext
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import time

from bench_support import Process, ViewerMeter, file_cache, press, private_seat, quantiles, screen


def elapsed(start, end):
    return round((end-start)/1e6, 2)


def matched(observed, expected):
    return max(abs(a-b) for a, b in zip(observed, expected)) <= 4


def observe(viewer, index, sample, start, reference=False, require_full=True):
    row = {"start_ns": start, "index": index}
    reads, stamps = [], []
    while elapsed(start, time.monotonic_ns()) < 30000:
        viewer.read()
        events = [e for e in viewer.events if e["ns"] >= start]
        paints = [e for e in events if e["event"] == "paint" and e["index"] == index]
        if not reference and not paints:
            time.sleep(.003)
            continue
        full = reference or not paints[-1]["preview"]
        if not full and "visible_ms" in row:
            time.sleep(.006)
            continue
        t, rgb, detail = screen()
        stamps.append(t)
        reads.append([elapsed(start, t), rgb, detail])
        if not matched(rgb, sample["rgb"]):
            continue
        if "visible_ms" not in row:
            row.update(visible_ms=elapsed(start, t), rgb=rgb, contrast=detail)
            if not reference:
                prefetched = any(e["event"] == "prefetch" and e["index"] == index and e["ns"] < start
                                 and e["number"] == paints[0]["number"]-1 for e in viewer.events)
                row.update(hit=paints[0]["hit"], paint_ms=elapsed(start, paints[0]["ns"]),
                           prefetched=prefetched and paints[0]["hit"],
                           preview=paints[0]["preview"], pixels=paints[0]["width"]*paints[0]["height"])
                inputs = [e for e in events if e["event"] == "request"]
                if inputs:
                    row["dispatch_ms"] = elapsed(start, inputs[0]["ns"])
                for stage in ("python", "imports", "startup", "widgets", "loaded"):
                    if event := next((e for e in events if e["event"] == stage), None):
                        row[stage + "_ms"] = elapsed(start, event["ns"])
        if full:
            if not reference:
                if (paints[-1]["width"], paints[-1]["height"]) != (4000, 3000):
                    raise AssertionError("wrong full image size")
                if detail < 15:
                    # The same centre colour can still belong to the previous
                    # low resolution surface. Wait for the fine lines as well.
                    continue
                row["detail_paint_ms"] = elapsed(start, paints[-1]["ns"])
                row.update(full_ms=elapsed(start, t), full_contrast=detail)
        if full or not require_full:
            if viewer.meter is not None:
                row.update(checks=reads, checks_ns=stamps, end_ns=t, **viewer.meter.sample("after"))
                return row
            samples = viewer.usage.copy()
            usage = [s for s in samples if start <= s["ns"] <= t]
            baseline = next((s["cpu_ms"] for s in reversed(samples) if s["ns"] < start), 0)
            row.update(checks=reads, peak_rss=max((s["rss"] for s in usage), default=None),
                       cpu_ms=(usage[-1]["cpu_ms"]-baseline if usage else None))
            return row
    raise TimeoutError((row, reads[-5:], viewer.events[-6:]))


def verify_inputs(folder):
    manifest = json.loads((folder/"manifest.json").read_text())
    if not 3 <= len(manifest) <= 180:
        raise ValueError("Unexpected sample count")
    for index, sample in enumerate(manifest):
        if sample["name"] != f"{index:03} 山景.jpg" or sample["source"] != "tools/photos.py":
            raise ValueError("Use the original test set")
        path = folder/sample["name"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != sample["sha256"]:
            raise ValueError("Fixture hash mismatch")
    return manifest


@contextmanager
def invocation(out, run, command, log, reference, metered):
    viewer = None
    try:
        with ViewerMeter() if metered else nullcontext() as meter:
            viewer = Process(command, log, not reference, meter=meter)
            try:
                yield viewer
            except BaseException:
                sp.run(["grim", "-l", "1", str(out/"failure.png")], timeout=5)
                raise
            finally:
                viewer.close()
    finally:
        if viewer is not None:
            (out/f"events-{run:03}.json").write_text(json.dumps(viewer.events))
            usage = meter.receipt if metered else viewer.usage
            (out/f"usage-{run:03}.json").write_text(json.dumps(usage))


def benchmark(args):
    private_seat()
    out = args.evidence
    out.mkdir(mode=0o700)
    manifest = verify_inputs(args.photos)
    files = [str(args.photos/s["name"]) for s in manifest]
    reference = args.viewer == "imv"
    executable = {"dev": "target/debug/sky-gallery", "installed": "/usr/bin/sky-gallery",
                  "imv": "/usr/bin/imv-wayland"}[args.viewer]
    environment = {"program": args.viewer, "image_count": len(files),
                   "mem": Path("/proc/meminfo").read_text().splitlines()[0], "vcpus": os.cpu_count(),
                   "versions": sp.check_output(["pacman", "-Q", "gtk4", "imv", "sway", "grim", "wtype"],
                                               text=True).splitlines(),
                   "disk": sp.check_output(["lsblk", "-d", "-o", "NAME,ROTA,SIZE"], text=True),
                   "renderer": os.environ["GSK_RENDERER"], "compositor": os.environ["WLR_RENDERER"]}
    environment.update(boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                       kernel=os.uname().release, uid=os.getuid(), utc_ns=time.time_ns(),
                       manifest=hashlib.sha256((args.photos/"manifest.json").read_bytes()).hexdigest())
    if args.viewer != "dev":
        environment.update(source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(),
                           package=sp.check_output(["pacman", "-Q", "sky-gallery"], text=True).strip(),
                           cpu_source="cgroup-v2/cpu.stat:usage_usec")
    (out/"environment.json").write_text(json.dumps(environment, indent=2))
    (out/"manifest.json").write_bytes((args.photos/"manifest.json").read_bytes())
    groups = defaultdict(list)
    with (out/"measurements.jsonl").open("x") as raw, (out/"viewer.log").open("xb") as log:
        def record(row):
            raw.write(json.dumps(row)+"\n")
            raw.flush()
            groups[row["group"]].append(row)
            print({k: v for k, v in row.items() if k not in ("checks", "checks_ns", "start_ns")}, flush=True)

        for run in range(args.starts):
            initial = file_cache(Path(files[0]), run % 2 == 0)
            with invocation(out, run, [executable, *files], log, reference, args.viewer != "dev") as viewer:
                row = observe(viewer, 0, manifest[0], viewer.start, reference)
                record(dict(row, **initial, group="launch-"+initial["file_cache"], run=run, pid=viewer.proc.pid))
                if run != args.starts-1:
                    continue
                index, direction = 0, 1
                for step in range(args.flips):
                    if not 0 <= index+direction < len(files):
                        direction = -direction
                    index += direction
                    if viewer.meter is not None:
                        viewer.meter.sample("before")
                    start = press("Right" if direction > 0 else "Left")
                    row = observe(viewer, index, manifest[index], start, reference)
                    bucket = ("reference" if reference else "prefetch" if row["prefetched"] else
                              "cache" if row["hit"] else "miss")
                    record(dict(row, group="flip-"+bucket, number=step+1))
    groups["launch-all"] = [r for key, group in groups.items() if key.startswith("launch-") for r in group]
    summary = {key: {field: quantiles([row[field] for row in rows if row.get(field) is not None])
                     for field in ("visible_ms", "full_ms", "peak_rss", "cpu_ms")}
               for key, rows in groups.items()}
    (out/"summary.json").write_text(json.dumps(summary, indent=2))
    (out/"completed.json").write_text(json.dumps(dict(utc_ns=time.time_ns(), boot=environment["boot"])))
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--viewer", choices=("dev", "installed", "imv"), default="installed")
    parser.add_argument("--starts", type=int, default=30)
    parser.add_argument("--flips", type=int, default=200)
    args = parser.parse_args()
    if args.starts < 1 or args.flips < 0:
        parser.error("At least one new process is required")
    benchmark(args)
