"""Recheck the independent screen receipts, saved edits and minute coverage of one soak."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median

from PIL import Image


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def rows(file):
    return [json.loads(line) for line in file.read_text().splitlines()]


def verify_activity(folder, log, inputs):
    order = inputs["photos"]
    first = log[0]
    require(first["event"] == "begin" and first["flips"] == first["cycles"] == 0, "start")
    require(all(a["ns"] < b["ns"] for a, b in zip(log, log[1:])), "activity timestamps")
    stage = ["export", "module", "module", "large", "damaged-recovered", "cycle-complete"]
    held = 0
    i = index = cycles = 0
    seen, request = set(), 0
    direction = 1
    finish = None
    for e in log[1:]:
        kind = e["event"]
        if finish:
            require(kind == "released" and e["cache"] == 0, "activity after finish")
            continue
        if kind == "flip":
            require(not held and cycles == i//first["interval"]+1, "missing mix")
            if not 0 <= index+direction < len(order):
                direction *= -1
            index += direction
            i += 1
            require(e["flips"] == i and e["index"] == index and e["request"] > request, "flip identity")
            request = e["request"]
            require(len(e["rgb"]) == 3 and all(abs(a-b) <= 4 for a, b in zip(e["rgb"], order[index]["rgb"]))
                    and e["contrast"] >= 15, "wrong image")
        elif kind == "mixed-complete":
            require(not held and e["flips"] == i >= first["target"]
                    and cycles == e["cycles"] == 1+i//first["interval"], "mixed totals")
            finish = e
        else:
            require(kind == stage[held] and i == cycles*first["interval"], "cycle ordering")
            if kind == "export":
                target = folder/"桌面试图"/f"循环-{cycles:04}.png"
                require(e["saved"] and hashlib.sha256(target.read_bytes()).hexdigest() == e["digest"],
                        "export digest")
                with Image.open(target) as im:
                    require(im.size == (640, 960) and hashlib.sha256(
                        im.convert("RGBA").tobytes()).hexdigest() == e["pixels"], "draft mismatch")
            elif kind == "module":
                require(e["enabled"] is (held == 2), "wrong module state")
            elif kind == "large":
                require(e["name"] in inputs["large"] and e["area"][-1] == 1, "large region")
                seen.add(e["name"])
            elif kind == "cycle-complete":
                cycles += 1
                require(e["cycles"] == cycles, "cycle number")
            held = (held+1) % len(stage)
    require(finish is not None, "no completion receipt")
    elapsed = (finish["ns"]-first["ns"])/1e9
    require(elapsed >= first["seconds"] and abs(finish["elapsed"]-elapsed) < .5, "incorrect duration")
    return dict(seconds=round(elapsed, 2), flips=i, cycles=cycles, large=sorted(seen), start=first["ns"],
                end=finish["ns"], released=log[-1]["event"] == "released")


def verify_resources(samples, mixed):
    start, end = mixed["start"], mixed["end"]
    require(samples and samples[0]["ns"] <= start and samples[-1]["ns"] > end-60*10**9, "monitor span")
    require(all(s["index"] == i and 0 <= s["cache"] <= s["cache_limit"]
                and 0 <= s["thumbnails"] <= s["thumb_limit"]
                and s["rss"] > 0 and s["threads"] > 0 and s["handles"] > 0 and s["cpu_ms"] >= 0
                and 0 <= s["ns"]-s["ui_ns"] < 60*10**9 for i, s in enumerate(samples)), "resource record")
    require(all(0 < b["ns"]-a["ns"] < 60*10**9 for a, b in zip(samples, samples[1:])), "sampling gap")
    by_minute = {}
    for sample in samples:
        if start <= sample["ns"] <= end:
            minute = (sample["ns"]-start)//(60*10**9)
            by_minute.setdefault(minute, []).append(sample)
    require(all(k in by_minute for k in range((end-start)//(60*10**9))), "missing minute")
    fields = ["rss", "threads", "handles", "cpu_ms", "cache", "thumbnails", "jobs"]
    peak = {key: max(s[key] for s in samples) for key in fields}
    # Report comparable quiescent observations separately from active codec processes.
    periods = []
    for section in range(8):
        stable = [s for s in samples if s["processes"] == 1 and s["tabs"] == 1 and not s["jobs"]
                  and start <= s["ns"] < end and 8*(s["ns"]-start)//(end-start) == section]
        periods.append(dict(n=len(stable), **({k: median(s[k] for s in stable)
                            for k in ("rss", "threads", "handles", "cache")} if stable else {})))
    return dict(samples=len(samples), minutes=len(by_minute), peak=peak, settled_eighths=periods)


def verify_unused(samples, before, after):
    require(before == after and before["packages"].get("sky-gallery-video")
            and len(before["log"]) == len(before["media"]) == 64, "package transactions or manifest changed")
    require(samples and all(s.get("unused") == before["packages"]["sky-gallery-video"]
            and s.get("selected") is False and s.get("manifest") == before["media"] for s in samples),
            "unused module disappeared or was selected")


def review(folder, qualification=True):
    events = json.loads((folder/"events.json").read_text())
    setup = events[0]
    require(setup["event"] == "setup" and setup["installed"] is True and len(setup["source"]) == 40,
            "installed source")
    require(events[-1] == {"event": "finished", "status": 0}, "application exit")
    inputs = json.loads((folder/"inputs.json").read_text())
    require(len(inputs["photos"]) >= 3 and len(inputs["large"]) == 4, "fixture lists")
    activity = rows(folder/"activity.jsonl")
    mixed = verify_activity(folder, activity, inputs)
    samples = rows(folder/"resources.jsonl")
    statistics = verify_resources(samples, mixed)
    if qualification or (folder/"packages-before.json").is_file():
        before = json.loads((folder/"packages-before.json").read_text())
        after = json.loads((folder/"packages-after.json").read_text())
        verify_unused(samples, before, after)
        version = setup["package"].removeprefix("sky-gallery ")
        require(len(before["packages"]) == 13 and set(before["packages"].values()) == {version}
                and len(before["inventory"]) == 64, "inconsistent installed batch")
        statistics["unused_module"] = "sky-gallery-video"
    status = events[-2]
    require(status["flips"] == mixed["flips"] and status["cycles"] == mixed["cycles"], "summary")
    if qualification:
        require(not setup["pilot"] and status["kind"] == "qualification" and setup["processors"] == 4
                and mixed["seconds"] >= 28800 and mixed["flips"] >= 10000 and mixed["released"]
                and statistics["minutes"] >= 480 and len(mixed["large"]) == 4, "not a full eight-hour run")
        require(all(s["n"] for s in statistics["settled_eighths"]), "missing idle observations")
    return dict(source=setup["source"], package=setup["package"], pilot=setup["pilot"],
                mixed=mixed, resources=statistics)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("journey", type=Path)
    parser.add_argument("--inspect-pilot", action="store_true")
    args = parser.parse_args()
    print(json.dumps(review(args.journey, not args.inspect_pilot), indent=2))
