"""Re-run private evidence readers against one pinned build. Never publish or install.

Only explicitly named groups are read. A partial run is useful for investigating
gaps but cannot stand in for the separate defect and delivery review.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from acceptance import CASES, ROOT, render
from delivery_inputs import markdown, review as check_build
from payloads import regular_bytes
from record_base import check_pair
from record_modules import approved_input, decode, digest, require


def keys(prefix, *numbers):
    return {f"{prefix}-{number:02}" for number in numbers}


COVERAGE = {
    "layout": (keys("U2", *range(1, 8)) | keys("U3", 1, 2, 10, 18, 19)
               | keys("U4", 1, 2, 3, 11, 13, *range(15, 23)) | keys("U5", 1, 2, 4, 7, 8, 10, 11, 12)
               | {"I3-10"}),
    "inspect": keys("U7", 1, *range(4, 12), *range(13, 20)) | {"U4-14"},
    "library": keys("U4", 7, 12) | keys("U5", 13, 14, 15) | keys("U6", *range(1, 10), 11),
    "media": keys("U3", 11, 12, 13, 14, 16),
    "load": {"U3-20"},
    "edit": keys("U8", 2, 13, 16, 17),
    "edits": keys("U8", *range(1, 12), 14, 15, 18, 19, 20, 21),
    "open": keys("U1", *range(1, 9)) | keys("U5", 3, 5, 6) | {"U3-03", "M1-01", "PKG-03"},
    "view": keys("U3", 4, 5, 6, 7, 8, 15, 17) | keys("U4", 4, 5, 6, 8, 9, 10) | {"U2-08"},
    "details": keys("U7", 2, 3, 12) | keys("M1", 3, 7) | keys("U6", 10, 14),
    "formats": {k for k in CASES if re.fullmatch(r"F[1-5]-\d\d-\d+-(?:V|X)", k)},
    "limits": keys("SAFE", *range(13, 26)),
    "writes": (keys("U8", 12, 22, 23) | keys("SAFE", *range(1, 6), *range(7, 13)) | keys("U6", 12, 13)),
    "save_races": keys("SAFE", *range(26, 30), 33, 34),
    "move_races": keys("SAFE", 30, 31, 32),
    "access": keys("SAFE", 35, 36),
    "profiles": keys("SAFE", *range(37, 42)),
    "cache_races": keys("SAFE", 42, 43, 44),
    "browsing": keys("SAFE", 45, 46),
    "precision": {"U7-20", "U8-24", "SAFE-47"},
    "filenames": {"U1-13", "U6-15", "SAFE-48"},
    "selection": {"U1-14", "SAFE-49"},
    "scope": {"SAFE-50"},
    "organizer": {"U6-16", "U6-17"},
    "volume": {"U2-09", "U6-18", "U6-19"},
    "migration": keys("U6", 20, 21, 22),
    "compounds": {"SAFE-51", "SAFE-52"},
    "devices": {"U3-09", "U5-09", "M3-09"},
    "disconnect": {"SAFE-06", "PERF-12", "PERF-13"},
    "large": keys("PERF", 9, 10, 11),
    "performance": keys("PERF", *range(1, 8)),
    "endurance": {"PERF-08", "M2-14"},
    "catalogue": keys("I4", *range(1, 8)) | keys("PKG", 12, 13, 14) | {"M1-08"},
    "modules": ({"U1-12"} | keys("F0", *range(1, 13)) | keys("M1", 2, 4, 5, 6) | keys("M2", *range(5, 12), 13)
                | keys("M3", 1, 3, 4, 6, 9) | keys("M4", *range(1, 20)) | keys("PKG", 1, 2, 9)),
    "transfer": keys("M2", 2, 3, 4) | keys("M3", 2, 5, 7, 8) | keys("M4", 3, 13),
    "restarts": keys("M4", 15, 16, 17) | {"M2-12", "PKG-05", "U1-10"},
    "lifecycle": keys("U1", 9, 11) | keys("PKG", 4, 6, 7, 8) | {"M2-01"},
    "trip": keys("I1", 1, 2) | keys("I2", *range(1, 6)) | keys("I3", *range(1, 5)),
    "peers": keys("I1", 3, 4) | keys("I2", 6, 7, 8, 9, 12, 13),
    "peer_names": {"I3-11"},
    "marks": keys("I2", 10, 11),
    "kms": keys("I3", *range(5, 10)) | {"PKG-10"},
    "installed": {"DEL-03"},
    "rebuild": {"PKG-01", "PKG-02", "DEL-01"},
    "guide": {"DEL-04", "U5-16", "M2-15"},
}
# Each pair is ordered as (prerequisite, final check), not by run order.
JOINT = {
    "M3-09": ("modules", "devices"),
    "U8-02": ("edit", "edits"),
    **{k: ("modules", "transfer") for k in keys("M4", 3, 13)},
    **{k: ("modules", "restarts") for k in keys("M4", 15, 16, 17)},
    **{k: ("modules", "rebuild") for k in keys("PKG", 1, 2)},
}
# Only these four module checks explicitly stop before the separate full trial.
PARTIAL = keys("M4", 15, 16, 17) | {"M3-09"}
VISUAL = {"layout": keys("U5", 1, 2, 4, 7), "open": {"U5-06"}, "endurance": COVERAGE["endurance"]}
ARITY = {"writes": 2, "devices": 3, "disconnect": 2, "endurance": 2, "restarts": 3,
         "lifecycle": 2, "peers": 3, "kms": 2}
TAG = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")
SHA = re.compile("[0-9a-f]{64}")


def matches(regex, text):
    return type(text) is str and re.fullmatch(regex, text) is not None


def config(plan):
    required = {"schema", "build", "source", "proof", "inputs", "repositories", "runs", "inspected", "sky_linux"}
    require(type(plan) is dict and required <= plan.keys() <= required | {"exports", "provisioning"}
            and type(plan["schema"]) is int and plan["schema"] == 1
            and matches("[1-9][0-9]{0,6}", plan["build"]) and matches("[0-9a-f]{40}", plan["source"])
            and matches(SHA, plan["proof"]) and matches(TAG, plan["inputs"])
            and matches(TAG, plan["repositories"]) and plan["sky_linux"] in ("unknown", "unavailable"),
            "invalid candidate plan")
    runs, inspected = plan["runs"], plan["inspected"]
    require(type(runs) is dict and runs.keys() <= COVERAGE.keys()
            and type(inspected) is dict and inspected.keys() <= (VISUAL.keys() & runs.keys()),
            "unknown group or visual review")
    for group, tags in runs.items():
        # A fresh login may be necessary to activate the system's Polkit agent.
        # Its entire dialogue and both profile checks must share one directory.
        sizes = (1, 2) if group == "modules" else (ARITY.get(group, 1),)
        require(type(tags) is list and len(tags) in sizes and all(matches(TAG, t) for t in tags),
                "invalid run arguments for "+group)
        if group in inspected:
            require(inspected[group] == tags[0], "visual review from a different group")
        if group == "lifecycle":
            require(matches("[1-9][0-9]*", tags[0]) and int(tags[0]) < int(plan["build"]), "previous release")
        if group in ("kms", "restarts", "modules"):
            require(len(set(tags)) == len(tags), "repeated session directory")
        if group == "endurance":
            require(group in inspected and runs.get("performance") == [tags[1]], "review trends and matched sample set")
    exports = plan.get("exports", {})
    needed = ({"current"} if "rebuild" in runs else set()) | ({"current", "prior"} if "guide" in runs else set())
    require(type(exports) is dict and exports.keys() == needed, "missing or unexpected export")
    for pair in exports.values():
        require(type(pair) is list and len(pair) == 2 and matches(TAG, pair[0]) and matches(SHA, pair[1]),
                "expected private rehearsal directory and trusted manifest SHA-256")
    if "prior" in needed:
        require(all(a != b for a, b in zip(exports["current"], exports["prior"])), "same rollback input")
    if "provisioning" in plan:
        pins = plan["provisioning"]
        require({"installed", "rebuild", "guide"} <= runs.keys() and type(pins) is dict
                and pins.keys() == {plan["build"]+s for s in ("a", "b")}
                and all(matches(SHA, pin) for pin in pins.values()) and len(set(pins.values())) == 2,
                "expected separate provisioning receipts for both clean seats")


def verify_group(group, rows, ref, inspected):
    require(group in COVERAGE and isinstance(rows, dict) and (group != "endurance" or inspected),
            "unreviewed or unknown result group")
    wanted = COVERAGE[group] - (set() if inspected else VISUAL.get(group, set()))
    require(rows.keys() == wanted, "incomplete or unexpected case set in "+group)
    render(rows)
    for key, (identity, actual, status, note) in rows.items():
        require(identity == ref and " · " in actual and actual.rsplit(" · ", 1)[1].strip()
                and note.strip(), "unidentified evidence "+key)
        if group == "modules" and key in PARTIAL:
            require(status != "通过", "module-only run cannot cover "+key)


def combine(groups):
    """Intersect joint results. A failed check cannot be hidden by a later pass."""
    seen = defaultdict(dict)
    candidates = set()
    for group, rows in groups.items():
        require(group in COVERAGE and rows.keys() <= COVERAGE[group], "foreign ledger row")
        render(rows)
        for key, data in rows.items():
            seen[key][group] = data
            candidates.add(data[0])
    require(len(candidates) <= 1, "mixed builds")
    output = {}
    for key, by_group in seen.items():
        if key not in JOINT:
            require(len(by_group) == 1, "unreviewed overlap")
            output[key] = next(iter(by_group.values()))
            continue
        first, last = JOINT[key]
        for state in ("失败", "阻塞"):
            bad = next((r for r in by_group.values() if r[2] == state), None)
            if bad:
                output[key] = bad
                break
        else:
            if first not in by_group or last not in by_group:
                missing, = set((first, last))-by_group.keys()
                ref, detail, _, note = next(iter(by_group.values()))
                output[key] = [ref, detail, "未测", "尚缺 "+missing+" 组 · "+note]
                continue
            a, b = by_group[first], by_group[last]
            ok = b[2] == "通过" and (a[2] == "通过" or key in PARTIAL and a[2] == "未测")
            output[key] = [b[0], b[1], "通过" if ok else "未测", b[3]+"。另核 "+a[1]]
    render(output)
    return output


def retain_problems(prior, observed, candidate):
    """A partial rerun may not silently clear a failure from this same build."""
    render(prior)
    result = dict(observed)
    for key, row in prior.items():
        if row[0] != candidate or row[2] not in ("失败", "阻塞") or key in ("DEL-05", "DEL-06"):
            continue
        require(key not in observed or observed[key][2] != "通过", "reconcile conflicting results for "+key)
        if key not in observed or observed[key][2] == "未测" or (row[2] == "失败" and observed[key][2] == "阻塞"):
            result[key] = row
    return result


def _export(root, plan, role):
    name, pin = plan["exports"][role]
    folder = root/"evidence"/name
    require(folder.resolve() == folder and folder.is_dir() and digest(folder/"SHA256SUMS") == pin,
            "untrusted export "+role)
    if role == "current":
        require(digest(folder/"BUILD.json") == plan["proof"], "rehearsal is for another candidate")
    return folder, pin


def check_rehearsal(root, plan, approval):
    """Join the two parts of one clean rehearsal by their actual receipts, not their directory tags."""
    runs = plan["runs"]

    def receipt(group, path):
        folder = root/"evidence"/(group+"-real-"+runs[group][0])
        return decode(regular_bytes(folder/path, 1024**2))

    build = receipt("rebuild", "before.json")
    events = receipt("guide", "journey/events.json")
    require(isinstance(build, dict) and isinstance(events, list) and events
            and isinstance(events[0], dict) and events[0].get("event") == "start", "missing rehearsal start")
    guide = events[0]
    require(build.get("manifest") == guide.get("current") == approval, "different rehearsal export")
    require(build.get("identity") and build["identity"] == guide.get("guest")
            and build.get("boot") and build["boot"] == guide.get("boot"), "different clean rehearsal session")
    require(build.get("inventory") and build["inventory"] == guide.get("packages"),
            "different clean rehearsal packages")
    if "installed" in runs:
        installed = receipt("installed", "before.json")
        require(isinstance(installed, dict) and installed.get("boot") and installed["boot"] != build["boot"],
                "clean rehearsal reused original installation boot")
        if "provisioning" in plan:
            check_pair(root, plan["build"], plan["provisioning"], installed, build)


def _read_group(root, plan, group, proof):
    # The names here are fixed by COVERAGE and not arbitrary user module names.
    require(group in COVERAGE, "unknown group")
    build, args = plan["build"], plan["runs"][group]
    checked = group in plan["inspected"]
    if group in ("layout", "inspect", "library", "media", "load", "edit"):
        import record_ui
        return record_ui.review(root, build, args[0], group, reviewed_layout=checked)
    if group in ("trip", "large", "transfer"):
        import record_desktop
        return record_desktop.review(root, build, args[0], group)
    reader = import_module("record_"+group).review
    if group == "modules":
        return reader(root, build, *args, desktop=True)
    if group in ("open", "endurance"):
        return reader(root, build, *args, reviewed=checked)
    if group == "restarts":
        return reader(root, build, args)
    if group in ("installed", "catalogue"):
        return reader(root, build, *args, proof, plan["proof"])
    if group == "rebuild":
        return reader(root, build, *args, *_export(root, plan, "current"))
    if group == "guide":
        current = _export(root, plan, "current")
        older = _export(root, plan, "prior")
        lifecycle = plan["runs"].get("lifecycle")
        if "rebuild" in plan["runs"]:
            check_rehearsal(root, plan, current[1])
        return reader(root, build, *args, *current, *older, expected_previous=lifecycle[0] if lifecycle else None)
    return reader(root, build, *args)


def approved_build(root, plan):
    folder = root/"evidence"/("delivery-inputs-"+plan["inputs"])
    proof = folder/"BUILD.json"
    databases = root/"cache"/plan["repositories"]
    require(databases.resolve() == databases and databases.is_dir(), "unexpected build inputs")
    build = approved_input(proof, plan["proof"])
    require(plan["source"] == build["source"] and build["version"].endswith("-"+plan["build"]),
            "unexpected source or package version")
    # This recreates the archived sources and rechecks all 13 original packages,
    # their .BUILDINFO files and the independently supplied repository snapshot.
    recreated = check_build(root, plan["build"], plan["source"], databases)
    require(build == recreated and (folder/"DEPENDENCY_LOCK.md").read_text() == markdown(build),
            "dependency list or build inputs differ")
    return build, proof


def evaluate(root, plan):
    config(plan)
    build, proof = approved_build(root, plan)
    candidate = build["candidate"]
    groups = {}
    for group in sorted(plan["runs"]):
        print("Checking", group, *plan["runs"][group], file=sys.stderr, flush=True)
        result = _read_group(root, plan, group, proof)
        verify_group(group, result, candidate, group in plan["inspected"])
        groups[group] = result
    rows = combine(groups)
    require(digest(proof) == plan["proof"], "build metadata changed during checks")
    require(markdown(build) == (ROOT/"docs/DEPENDENCY_LOCK.md").read_text(encoding="utf-8"),
            "repository dependency report is out of date")
    evidence = proof.relative_to(root/"evidence").as_posix()
    rows["DEL-02"] = [candidate, f"复查 13 包、{len(build['dependencies'])} 项系统依赖或后端的构建版本、"
                      "使用位置、许可和包摘要 · "+evidence, "通过",
                      "项目许可未定，系统包不捆绑，见依赖锁定表"]
    if "catalogue" in groups and plan["sky_linux"] == "unavailable":
        require(rows["M1-08"][2] == "阻塞", "recheck distribution availability")
        rows["PKG-11"] = [candidate, "仅有 Arch 系统和本机批次预检记录 · "
                          +rows["M1-08"][1].rsplit(" · ", 1)[-1], "阻塞",
                          "无可用的 Sky Linux 候选。未在发行版上执行安装或升级"]
    previous = decode((ROOT/"docs/results.json").read_bytes())
    require(render(previous) == (ROOT/"docs/ACCEPTANCE.md").read_text(encoding="utf-8"),
            "historical ledger is out of date")
    rows = retain_problems(previous, rows, candidate)
    render(rows)
    return build, groups, rows


def encoded(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2)+"\n").encode("utf-8")


def summarize(plan, build, groups, rows):
    unknown = sorted(CASES.keys()-rows.keys())
    counts = Counter(row[2] for row in rows.values())
    counts["未测"] += len(unknown)
    return dict(schema=1, approved=False, candidate=build["candidate"], source=build["source"],
                version=build["version"], proof=plan["proof"], packages=build["packages"],
                plan_sha256=sha256(encoded(plan)).hexdigest(),
                counts={k: counts[k] for k in ("通过", "失败", "阻塞", "未测")},
                groups={k: sha256(encoded(v)).hexdigest() for k, v in groups.items()},
                missing_groups=sorted(COVERAGE.keys()-groups.keys()), absent=unknown,
                outstanding=sorted(k for k in CASES if k not in rows or rows[k][2] != "通过"),
                results_sha256=sha256(encoded(rows)).hexdigest())


def review_path(root, tag):
    require(matches(TAG, tag), "new review group required")
    out = root/"evidence"/("qualification-"+tag)
    require(out.parent.resolve() == out.parent and not out.is_symlink(), "redirected review directory")
    return out


def verify_review(root, tag, plan, build, groups, rows):
    out = review_path(root, tag)
    report = summarize(plan, build, groups, rows)
    entries = {"plan": plan, **groups, "results": rows, "summary": report}
    require(out.is_dir() and {p.name for p in out.iterdir()} == {k+".json" for k in entries},
            "incomplete or unexpected review files")
    for name, obj in entries.items():
        path, expected = out/(name+".json"), encoded(obj)
        require(not path.is_symlink() and path.is_file() and path.stat().st_size == len(expected)
                and path.read_bytes() == expected, "changed review receipt "+name)
    return report


def save_review(root, tag, plan, build, groups, rows):
    out = review_path(root, tag)
    require(not out.exists(), "review directory already exists")
    report = summarize(plan, build, groups, rows)
    out.mkdir(mode=0o700)
    for name, obj in [("plan", plan), *sorted(groups.items()), ("results", rows), ("summary", report)]:
        with (out/(name+".json")).open("xb") as stream:
            stream.write(encoded(obj))
    return verify_review(root, tag, plan, build, groups, rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="private evidence root")
    parser.add_argument("plan", type=Path, help="reviewed run map and independent build pins")
    parser.add_argument("tag", help="new private output group")
    parser.add_argument("--verify", action="store_true", help="replay all inputs and compare without writing")
    args = parser.parse_args()
    home = args.root.resolve(strict=True)
    require(not args.plan.is_symlink() and args.plan.is_file() and 0 < args.plan.stat().st_size <= 65536,
            "invalid plan")
    data = decode(args.plan.read_bytes())
    operation = verify_review if args.verify else save_review
    result = operation(home, args.tag, data, *evaluate(home, data))
    print(result["candidate"], result["counts"], "groups", len(result["groups"]),
          "missing checks", len(result["outstanding"]), "NOT APPROVED", flush=True)
