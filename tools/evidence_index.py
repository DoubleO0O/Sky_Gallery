"""Replay an approved plan and link its primary receipts in a private, offline index."""
import argparse
from collections import defaultdict
from hashlib import sha256
from html import escape
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from acceptance import CASES, ROOT, current_cases, read_results
from delivery import compare_evidence
from endurance_plot import STYLE, plot
from offline_guide import integrity
from payloads import approved_bytes, regular_bytes, require
from qualification import JOINT, TAG, evaluate, review_path, verify_review
from record_modules import decode


def locations(key, row):
    """Expand only the receipt conventions emitted by the installed-run readers."""
    _, separator, tail = row[1].rpartition(" · ")
    names = tail.split("、")
    require(separator and all(names) and len(set(names)) == len(names), "missing or duplicate receipt")
    if key == "M2-12":
        require(len(names) == 3, "expected three restart sessions")
        names = [name+"/journey/events.json" for name in names]
    if key in ("U6-20", "U6-21", "U6-22"):
        folder, first = names[0].split("/")
        names = [folder+"/"+step+"/receipt.json" for step in [first, *names[1:]]]
    result = []
    for name in names:
        path, marker, fragment = name.partition("#")
        require(re.fullmatch(r"(?:[a-zA-Z0-9][a-zA-Z0-9_-]*/)+[a-zA-Z0-9_-]+\.(?:jsonl?|csv|txt|log)", path),
                "unexpected private receipt path for "+key)
        if marker:
            require(path.endswith("/results.json") and re.fullmatch(r"F[1-5]-\d\d-\d+", fragment)
                    and key in (fragment+"-X", fragment+"-V"), "incorrect matrix key")
        result.append((path if path.startswith("logs/") else "evidence/"+path, fragment))
    return result


def endurance_locations(root, tag, key, primary):
    """Expose the records behind the trend and the idle-package decision, from the same run."""
    require(isinstance(tag, str) and TAG.fullmatch(tag), "invalid endurance run")
    run = f"evidence/soak-full-{tag}/"
    journey = run+"journey/"
    host = f"evidence/soak-host-{tag}/"
    if key == "M2-14":
        names = [journey+name for name in ("resources.jsonl", "packages-before.json", "packages-after.json")]
    else:
        require(key == "PERF-08", "unexpected endurance case")
        names = [journey+name for name in ("report.json", "resources.jsonl", "activity.jsonl",
                                          "inputs.json", "events.json")]
    require(primary == [(names[0], "")], "endurance receipt differs from plan")
    if key == "PERF-08":
        names.extend([run+"test.log", f"logs/soak-full-{tag}.log",
                      host+"host.json", host+"host.csv", host+"guest.txt"])
        # The original single-boot trace has no second inspection. guest_window
        # has already validated whether that historical exception applies.
        if "seat" in decode(regular_bytes(root/host/"host.json", 65536)):
            names.append(host+"guest-after.txt")
    return [(name, "") for name in names]


def receipt_links(root, groups, rows, *, endurance_tag=None):
    """Keep both halves of a joint check, including prerequisites marked incomplete."""
    refs, pins, matrices = defaultdict(list), {}, {}
    for key, row in rows.items():
        sources = [(name, groups[name][key]) for name in JOINT.get(key, groups)
                   if name in groups and key in groups[name]]
        # Derived rows and retained failures may have no group in this replay.
        if not any(entry[1] == row[1] for _, entry in sources):
            sources.append(("results", row))
        for group, entry in sources:
            paths = locations(key, entry)
            if group == "endurance":
                paths = endurance_locations(root, endurance_tag, key, paths)
            for path, fragment in paths:
                if path not in pins:
                    data = regular_bytes(root/path)
                    pins[path] = sha256(data).hexdigest()
                    if fragment:
                        matrices[path] = decode(data)
                if fragment:
                    require(isinstance(matrices.get(path), dict) and fragment in matrices[path],
                            "missing matrix record "+fragment)
                refs[key].append((group, path, fragment))
    return refs, pins


def page(tag, pin, ledger, candidate, refs, pins, trend=""):
    state = current_cases(ledger, candidate)
    style = (HERE/"offline_guide.css").read_text(encoding="utf-8") + """
body {max-width: 62rem; padding-block: 2rem}
summary, code {overflow-wrap: anywhere}
details {padding: .4rem 0}
nav {gap: 1.2rem; flex-wrap: wrap; padding: 1rem 0}
li {margin-block: .6rem}
li code {display: block; color: var(--muted); font-size: .8rem}
"""
    if trend:
        style += STYLE
    out = [f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src '{integrity(style)}'; base-uri 'none'">
<title>天空画廊 · 本地验收证据</title><style>{style}</style></head>
<body id="top"><main><h1>本地验收证据</h1><p><code>{escape(candidate)}</code></p>
<p class="warning">仅供本机复核。原始记录可能包含本地环境信息，请勿公开。此索引不代表放行。</p>
<p>共 {len(CASES)} 项，关联 {len(pins)} 份主要记录。展开编号查看文件及 SHA-256。
按编号查找时可用 Ctrl+F。格式记录请在 JSON 内查找所列的键。DEL-05、DEL-06 单列人工决定。</p>
<p><a href="evidence/qualification-{tag}/plan.json">复验计划</a>　<code>{pin}</code></p><nav>"""]
    sections = [s for s in ("阻塞", "失败", "未测", "通过") if state["counts"][s]]
    for index, status in enumerate(sections):
        out.append(f'<a href="#part-{index}">{status} {state["counts"][status]}</a>')
    if trend:
        out.append('<a href="#trend">内存趋势</a>')
    out.append("</nav>")
    if trend:
        out.append(trend)
    for index, status in enumerate(sections):
        out.append(f'<section id="part-{index}"><h2>{status}</h2>')
        for key, (value, actual, note) in state["rows"].items():
            if value != status:
                continue
            out.append(f'<details id="{key}"><summary>{key}　{escape(CASES[key][1])}</summary>')
            out.append(f"<p>{escape(actual)}</p><p>{escape(note)}</p>")
            if key in refs:
                out.append("<ul>")
                for group, path, fragment in refs[key]:
                    label = "　键 "+fragment if fragment else ""
                    out.append(f'<li>{escape(group)}　<a href="{path}">{path}</a>{label}<code>{pins[path]}</code></li>')
                out.append("</ul>")
            out.append("</details>")
        out.append('<p><a href="#top">返回页首</a></p></section>')
    return "\n".join([*out, "</main></body></html>", ""])


def create(root, tag, pin, verify=False):
    require(not root.is_relative_to(ROOT), "use the private lab outside the checkout")
    directory = review_path(root, tag)
    plan = decode(approved_bytes(directory/"plan.json", pin, 65536))
    build, groups, rows = evaluate(root, plan)
    report = verify_review(root, tag, plan, build, groups, rows)
    require(report["plan_sha256"] == pin, "different plan")
    ledger = read_results((ROOT/"docs/results.json").read_bytes())
    compare_evidence(ledger, rows, build["candidate"])
    run = plan["runs"]["endurance"][0] if "endurance" in groups else None
    refs, pins = receipt_links(root, groups, rows, endurance_tag=run)
    trend = plot(root, build, run, pins) if run else ""
    content = page(tag, pin, ledger, build["candidate"], refs, pins, trend).encode()
    path = root/("index-"+tag+".html")
    if not verify:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(content)
    require(regular_bytes(path) == content, "index or underlying receipts changed")
    return len(refs), len(pins), sha256(content).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="private evidence root")
    parser.add_argument("tag", help="existing verified run group")
    parser.add_argument("pin", help="independently recorded plan SHA-256")
    parser.add_argument("--verify", action="store_true", help="replay and compare the existing index without writing")
    args = parser.parse_args()
    cases, files, digest = create(args.root.resolve(strict=True), args.tag, args.pin, args.verify)
    print(f"index-{args.tag}.html  cases={cases}  receipts={files}  sha256={digest}")
