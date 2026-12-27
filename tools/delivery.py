"""Build a local, unapproved candidate from audited inputs and a pinned public review revision."""
import argparse
from datetime import datetime, timezone
import gzip
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tarfile
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from acceptance import CASES, ROOT, STATUS, current_cases, read_results, render
from delivery_inputs import git, markdown, verify_source_set
from offline_guide import create, integrity
from payloads import approved_bytes, manifest, regular_bytes, require, verify
from record_modules import decode, digest

DOCS = {f"docs/{name}.md" for name in ("ACCEPTANCE", "DEPENDENCIES", "DEPENDENCY_LOCK", "GUIDE",
                                      "HANDOFF", "INTEGRATION", "TEST_REPORT")} | {"docs/results.json"}
CI_WORKFLOW = ".github/workflows/linux.yml"
HOST_SCRIPTS = {"tools/sample_host.ps1", "tests/test_sample_host.ps1"}


def source_member(name):
    return name == CI_WORKFLOW or name in HOST_SCRIPTS or name in DOCS or bool(re.fullmatch(
        r"(?:\.gitignore|\.gitattributes|README\.md|Cargo\.(?:lock|toml)|launcher\.py|src/[a-z_]+\.rs"
        r"|(?:gallery|tests|tools)/[a-zA-Z0-9_-]+\.(?:py|sh|css|rs)|tools/offline_guide\.(?:js|html)"
        r"|tests/(?:guide|evidence)_browser\.cjs|packaging/arch/(?:PKGBUILD.in|source.sh|package-helper"
        r"|io\.github\.DoubleO0O\.SkyGallery\.(?:desktop|svg|policy)))", name))


def case_page(status, revision):
    style = (HERE/"offline_guide.css").read_text(encoding="utf-8")
    style += """
body {max-width: 1030px}
.results {display:flex;flex-wrap:wrap;gap:.6rem 1.6rem;margin-top:1.8rem}
h1 {font-size:2rem}
details {padding:.3rem 0}
details:first-of-type {margin-top:1rem}
summary {overflow-wrap:anywhere}
details p {max-width:47rem;margin:.5rem 0}
details strong {display:inline-block;margin-right:.7rem}
body > main > section {padding:1.4rem 0}
.results span {color:var(--muted)}
.results a {text-decoration:underline;text-underline-offset:.2em;font-weight:620;color:var(--blue)}
"""
    headers = [f'<a href="#state-{i}">{s} {status["counts"][s]}</a>' if status["counts"][s]
               else f'<span>{s} 0</span>' for i, s in enumerate(STATUS)]
    parts = [f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src '{integrity(style)}'; base-uri 'none'">
<title>天空画廊本批验收清单</title><style>{style}</style></head><body>
<header id="top"><a href="../index.html">返回离线手册</a><a href="ACCEPTANCE.md">逐项历史记录</a></header>
<main><h1>本批验收清单</h1>
<p class="warning">开发候选，未批准放行。仍需审查所有严重缺陷、完整证据和分发条件。</p>
<p>本批标识依次为源码、版本、核心包与其他位图包的短摘要。</p>
<p><code>{escape(status['candidate'])}</code></p>
<p>仅统计本批实测。只在其他构建通过的项目归入本批未测。展开每项可查看前提、期望、实际结果与复测说明。
原始记录存放在独立实验区，包内仅有脱敏索引。复核代码提交 <code>{revision}</code>。</p>
<nav class="results" aria-label="共 {len(CASES)} 项">{''.join(headers)}</nav>"""]
    for index, state in enumerate(STATUS):
        if not status["counts"][state]:
            continue
        parts.append(f'<section id="state-{index}"><h2>{state} {status["counts"][state]} 项</h2>')
        for key, (value, observed, note) in status["rows"].items():
            if value != state:
                continue
            setup, action, expected = CASES[key]
            expanded = " open" if state in ("失败", "阻塞") else ""
            parts.append(f'<details id="{key}"{expanded}><summary>{key}　{escape(action)}</summary>')
            for title, text in (("前提", setup), ("期望", expected), ("实际", observed), ("复测", note)):
                if text != "—":
                    parts.append(f"<p><strong>{title}</strong>{escape(text)}</p>")
            parts.append("</details>")
        parts.append('<p><a href="#top">回到清单顶部</a></p></section>')
    return ("\n".join(parts)+"\n</main></body></html>\n").encode()


def validate_names(data):
    require(data and len(data) == len({name.casefold() for name in data}), "empty or ambiguous name")
    for name in data:
        require(name and name.isprintable() and not re.search(r'[\\:*?"<>|]', name), "invalid name")
        for part in name.split("/"):
            require(part and not part.endswith((".", " ")) and part not in (".", "..")
                    and not re.fullmatch(r"(?i:con|prn|nul|aux|com\d|lpt\d)(?:\..*)?", part),
                    "unsafe path component")


def digest_set(data):
    validate_names(data)
    return "".join(f"{sha256(body).hexdigest()}  {name}\n" for name, body in sorted(data.items())).encode()


def write_files(out, data):
    validate_names(data)
    out.mkdir(mode=0o700)
    for name, body in sorted(data.items()):
        target = out/name
        target.parent.mkdir(exist_ok=True, parents=True)
        with target.open("xb") as stream:
            stream.write(body)


def inventory_directory(out, data):
    validate_names(data)
    require(out.is_dir() and not out.is_symlink(), "not an export folder")
    folders = {str(p) for name in data for p in PurePosixPath(name).parents if str(p) != "."}
    seen = set()
    for path in out.rglob("*"):
        name = path.relative_to(out).as_posix()
        require(not path.is_symlink(), "link in export")
        if path.is_dir():
            require(name in folders, "extra directory")
            continue
        require(name in data and regular_bytes(path, len(data[name])) == data[name], "new or changed file")
        seen.add(name)
    require(seen == set(data), "missing files")


def archive_bytes(data, epoch):
    validate_names(data)
    when = datetime.fromtimestamp(epoch, timezone.utc).timetuple()[:6]
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", allowZip64=False) as bundle:
        for name, body in sorted(data.items()):
            entry = zipfile.ZipInfo(name, when)
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            bundle.writestr(entry, body, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return output.getvalue()


def archive(path, data, epoch):
    raw = archive_bytes(data, epoch)
    with path.open("xb") as stream:
        stream.write(raw)


def check_archive(path, data, epoch):
    # A ZIP reader can ignore a prefix, bytes after the directory or changes to
    # local headers. Compare the complete export, then unpack the same snapshot.
    expected = archive_bytes(data, epoch)
    raw = regular_bytes(path, len(expected))
    require(raw == expected, "archive bytes differ")
    with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
        require(bundle.namelist() == sorted(data) and not bundle.comment, "unexpected archive members")
        for entry in bundle.infolist():
            contents = data[entry.filename]
            require(not entry.extra and not entry.comment and not entry.flag_bits & 1
                    and entry.external_attr >> 16 == stat.S_IFREG | 0o644
                    and entry.file_size == len(contents) and bundle.read(entry) == contents, "archive differs")


def fixed_file(path, max_size=16 << 20):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and 0 < st.st_size <= max_size, "unexpected source input")
    return path.read_bytes()


def review_tree(revision, source):
    require(re.fullmatch(r"[a-f0-9]{40}", revision)
            and git("rev-parse", "--verify", revision+"^{commit}").strip().decode() == revision,
            "provide the verified public review commit")
    git("merge-base", "--is-ancestor", source, revision)
    # Review-only changes must never change the program whose bytes were tested.
    changes = git("diff", "--name-only", source, revision, "--").decode().splitlines()
    require(all(p.startswith(("tools/", "tests/")) or p in DOCS-{"docs/GUIDE.md", "docs/DEPENDENCIES.md"}
                or p in ("README.md", "packaging/arch/source.sh", CI_WORKFLOW)
                for p in changes), "runtime differs from candidate")
    raw = git("archive", "--format=tar", revision)
    contents = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as files:
        for member in files:
            if member.isdir():
                continue
            require(source_member(member.name) and member.name not in contents and member.isfile()
                    and 0 < member.size <= 1000000, "unexpected review source")
            text = files.extractfile(member).read()
            require("\0" not in text.decode("utf-8") and text == fixed_file(ROOT/member.name), "unreviewed change")
            contents[member.name] = text
    require(DOCS <= contents.keys(), "unverified review documentation")
    require(set(git("ls-tree", "-r", "--name-only", revision).decode().splitlines()) == contents.keys(),
            "archive filters changed review inputs")
    return {name: contents[name] for name in DOCS}, gzip.compress(raw, compresslevel=9, mtime=0)


def packable_inputs(build, folder):
    mapping = manifest(build)
    sources = verify_source_set(folder, build["source"], build["version"], build["epoch"])
    require(sources == build["sources"], "wrong source inputs")
    payload = verify(build, folder)
    packages = {name: fixed_file(folder/name) for name in mapping.values()}
    require({name: sha256(body).hexdigest() for name, body in packages.items()} == build["packages"],
            "packages changed while reading")
    sums = fixed_file(folder/"packages.sha256")
    require(sums == digest_set(packages), "invalid package checksum list")
    packages["packages.sha256"] = sums
    data = {"packages/"+name: body for name, body in packages.items()}
    for name, expected in sources.items():
        body = fixed_file(folder/name)
        require(sha256(body).hexdigest() == expected, "source changed while reading")
        data["source/"+name] = body
    return data, payload


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if "id" in values:
            require(values["id"] not in self.ids, "duplicate document identifier")
            self.ids.add(values["id"])
        if "href" in values:
            self.links.append(values["href"])
        if "src" in values:
            require(tag == "img" and values["src"].startswith("data:image/png;base64,"), "external media")


def check_links(data):
    for filename in ("index.html", "docs/CANDIDATE.html"):
        page = Links()
        page.feed(data[filename].decode())
        page.close()
        for link in page.links:
            if link.startswith("#"):
                require(link[1:] in page.ids, "missing anchor")
            elif filename == "docs/CANDIDATE.html":
                require(link in ("../index.html", "ACCEPTANCE.md"), "unexpected link")
                require(("index.html" if link == "../index.html" else "docs/"+link) in data, "missing report")
            else:
                require(link in data, "external or missing guide reference")


def encoded(data):
    return (json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True)+"\n").encode()


def manual_review(status):
    """Report the two human decisions separately. Never infer sign-off from a replay."""
    manual = {k: status["rows"][k][0] for k in ("DEL-05", "DEL-06")}
    require(manual["DEL-06"] != "通过" or status["counts"]["通过"] == len(CASES),
            "ledger claims final sign-off with outstanding cases")
    return manual


def compare_evidence(ledger, observed, candidate):
    """Historic runs may stay in the guide, but must never become current evidence."""
    manual = manual_review(current_cases(ledger, candidate))
    current = {key: row for key, row in ledger.items() if row[0] == candidate and key not in manual}
    changed = sorted(k for k in current.keys() | observed.keys() if current.get(k) != observed.get(k))
    require(not changed, "ledger differs from independent replay: "+", ".join(changed))
    return manual


def match_rehearsal(folder, pin, data):
    """Keep the exact user-facing inputs tested in Arch and both browsers."""
    from arch_rebuild import inputs

    tested = inputs(folder, pin)
    require(set(data) == set(tested) | {"SHA256SUMS"}, "different rehearsal file list")
    reports = {"docs/ACCEPTANCE.md", "docs/results.json", "docs/CANDIDATE.html", "docs/CANDIDATE.json",
               "docs/TEST_REPORT.md", "docs/INTEGRATION.md", "docs/HANDOFF.md", "verification/review.tar.gz"}
    for name in tested.keys()-reports-{"README.txt"}:
        require(sha256(data[name]).hexdigest() == tested[name], "differs from rehearsal: "+name)

    def instructions(text, report):
        # Only the review source revision is expected to change in this file.
        revision = decode(report)["review"]
        require(isinstance(revision, str) and re.fullmatch("[0-9a-f]{40}", revision), "rehearsal revision")
        marker = f"\n    verification/review.tar.gz   复核代码与文档，提交 {revision}\n".encode()
        require(text.count(marker) == 1, "rehearsal revision in README")
        return text.split(marker)

    def original(name):
        return approved_bytes(folder/name, tested[name])

    require(instructions(original("README.txt"), original("docs/CANDIDATE.json"))
            == instructions(data["README.txt"], data["docs/CANDIDATE.json"]), "README differs from rehearsal")


def replay_evidence(root, tag, pin, data):
    """Re-read the named private evidence. Keep the plan and raw files outside the ZIP."""
    import qualification

    directory = qualification.review_path(root, tag)
    plan = decode(approved_bytes(directory/"plan.json", pin, 65536))
    qualification.config(plan)
    require(plan["proof"] == sha256(data["BUILD.json"]).hexdigest(), "different export build")
    build, groups, rows = qualification.evaluate(root, plan)
    report = qualification.verify_review(root, tag, plan, build, groups, rows)
    require(report["plan_sha256"] == pin and build == decode(data["BUILD.json"]), "different review inputs")
    manual = compare_evidence(read_results(data["docs/results.json"]), rows, build["candidate"])
    if "guide" in groups:
        name, rehearsal_pin = plan["exports"]["current"]
        match_rehearsal(root/"evidence"/name, rehearsal_pin, data)
    return dict(plan_sha256=pin, summary_sha256=sha256(qualification.encoded(report)).hexdigest(),
                groups=len(groups), rows=len(rows), manual=manual)


def collect(folder, proof, expected, revision):
    raw = fixed_file(proof)
    require(sha256(raw).hexdigest() == expected, "untrusted build manifest")
    build = json.loads(raw)
    data, payload = packable_inputs(build, folder)
    docs, snapshot = review_tree(revision, build["source"])
    require(docs["docs/DEPENDENCY_LOCK.md"].decode() == markdown(build), "different dependency report")
    results = read_results(docs["docs/results.json"])
    require(render(results) == docs["docs/ACCEPTANCE.md"].decode(), "ledger out of date")
    pins = manifest(build)
    sums = [build["packages"][pins[name]][:12] for name in ("sky-gallery", "sky-gallery-extra")]
    ref = " / ".join((build["source"][:10], build["version"], *sums))
    require(ref == build["candidate"], "different ledger key")
    status = current_cases(results, ref)
    manual_review(status)
    require(status["rows"]["DEL-02"][0] == "通过", "dependency ledger belongs to a different build")
    status.update(review=revision, source=build["source"], version=build["version"])
    data.update(docs)
    data.update({"BUILD.json": raw, "PAYLOADS.json": encoded(payload), "docs/CANDIDATE.json": encoded(status),
                 "docs/CANDIDATE.html": case_page(status, revision), "verification/review.tar.gz": snapshot})
    with tempfile.TemporaryDirectory(prefix="gallery-export-") as tmp:
        create(build, Path(tmp))
        for name in ("README.txt", "index.html", "samples/01 云海 #1.png", "samples/02 山谷 (青).png"):
            data[name] = fixed_file(Path(tmp)/name)
    where = f"""
本批记录
    docs/CANDIDATE.html     可离线展开的本批验收清单
    docs/CANDIDATE.json     同一清单的机器可读版本
    docs/ACCEPTANCE.md      含历史复测记录，不能跨批继承
    PAYLOADS.json           安装包内的文件、权限和摘要

复建程序
    source/                 制作原候选的五份输入，勿用复核源码替换
    verification/review.tar.gz   复核代码与文档，提交 {revision}

在隔离的 Arch 系统，先读 source/PKGBUILD，在 source 目录核对 sha256sum -c SHA256SUMS。
以普通账号设置 export SOURCE_DATE_EPOCH=$(cat SOURCE_DATE_EPOCH)，再执行 makepkg -s。
安装依赖前请核对同批软件源及授权。保留旧包和原始证据。另建空目录解开复核源码。
复核源码内的 docs/HANDOFF.md 说明审计和复测方法。仅从 Git 重建归档时需另备相应 Git 历史。
"""
    data["README.txt"] += where.encode()
    check_links(data)
    data["SHA256SUMS"] = digest_set(data)
    return data, build["epoch"], status


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, help="audited makepkg output including original inputs")
    p.add_argument("proof", type=Path, help="verified BUILD.json")
    p.add_argument("expected", help="independent SHA-256 of BUILD.json")
    p.add_argument("revision", help="full reviewed Git commit used for verification sources")
    p.add_argument("out", type=Path, help="new private directory outside this repository")
    p.add_argument("--verify", action="store_true", help="compare existing folder and ZIP without writing")
    p.add_argument("--evidence", nargs=3, metavar=("LAB", "TAG", "PLAN_SHA256"),
                   help="replay a pinned private qualification and match all current rows except manual sign-off")
    args = p.parse_args()
    root = args.out.resolve()
    require(args.out.name and not args.out.is_symlink() and not root.is_relative_to(ROOT)
            and not root.is_relative_to(args.folder.resolve()), "use a separate delivery location")
    data, epoch, status = collect(args.folder, args.proof, args.expected, args.revision)
    checks = {}
    if args.evidence:
        lab, tag, pin = args.evidence
        checks["evidence"] = replay_evidence(Path(lab).resolve(strict=True), tag, pin, data)
    bundle = root.with_name(root.name+".zip")
    if not args.verify:
        if root.exists() or bundle.exists() or bundle.is_symlink():
            raise FileExistsError("an export already exists")
        write_files(root, data)
        archive(bundle, data, epoch)
    inventory_directory(root, data)
    check_archive(bundle, data, epoch)
    print(json.dumps(dict(approved=False, counts=status["counts"], files=len(data),
                          manifest=digest(root/"SHA256SUMS"), zip=digest(bundle), **checks), ensure_ascii=False))


if __name__ == "__main__":
    main()
