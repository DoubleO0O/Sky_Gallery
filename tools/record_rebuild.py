"""Independently reconcile a fresh makepkg run with the approved original files."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from acceptance import render
from arch_rebuild import clean_packages, inputs, source_names
from delivery_inputs import verify_source_set
from payloads import NAMES, inventory, manifest, require, verify
from record_modules import digest, read, verified_build


def environment_matches(packages, listed):
    expected = {row.replace(" ", "-", 1) for row in packages}
    recorded = {x.rsplit("-", 1)[0] for x in listed if x.endswith(("-any", "-x86_64"))}
    require(expected and len(expected) == len(packages) == len(listed) == len(recorded)
            and expected == recorded, "makepkg recorded a different installation")


def build_log(text, version):
    require(not re.search(r"^(?:==> ERROR:|OK \(|FAILED|test result: FAILED)", text, re.M), "failed or skipped checks")
    required = [*(re.escape(name)+": OK" for name in sorted(source_names(version)-{"SHA256SUMS"})),
                "==> Making package: sky-gallery "+re.escape(version)+r" \(.+\)",
                r"\s+sky-gallery-"+re.escape(version.rsplit("-", 1)[0])+r"\.tar\.gz \.\.\. Passed",
                r"==> Starting build\(\)\.\.\.", r"==> Starting check\(\)\.\.\.",
                r"test result: ok\. ([1-9]\d*) passed; 0 failed; 0 ignored;.*",
                r"Ran ([1-9]\d*) tests in [\d.]+s", "OK",
                "==> Finished making: sky-gallery "+re.escape(version)+r" \(.+\)"]
    steps = []
    for pattern in required:
        matches = list(re.finditer("^"+pattern+"$", text, re.M))
        require(len(matches) == 1, "missing or repeated build stage "+pattern)
        steps.append(matches[0])
    require([stage.start() for stage in steps[4:]] == sorted(stage.start() for stage in steps[4:])
            and max(stage.start() for stage in steps[:4]) < steps[4].start(), "makepkg stages out of order")
    packages = list(re.finditer(r'^==> Creating package "([^"]+)"\.\.\.$', text, re.M))
    require(sorted(p[1] for p in packages) == NAMES and steps[-2].start() < packages[0].start()
            and packages[-1].start() < steps[-1].start(), "unexpected split packages")
    return int(steps[-4][1]), int(steps[-3][1])


def source_audit(work, proof):
    """Only run the reviewed source already matched to the approved input hashes."""
    stem = "sky-gallery-"+proof["version"].rsplit("-", 1)[0]
    with tempfile.TemporaryDirectory(prefix="gallery-recheck-") as tmp:
        root = Path(tmp)
        with tarfile.open(work/(stem+".tar.gz"), "r:gz") as archive:
            require(all((m.isdir() or m.isfile()) and (m.name == stem or m.name.startswith(stem+"/"))
                        for m in archive), "source archive members")
            archive.extractall(root, filter="data")
        script = root/stem/"tools/package_check.py"
        return json.loads(subprocess.check_output([sys.executable, "-IB", script, work], cwd=root/stem, timeout=120))


def review(root, number, tag, folder, approval):
    require(re.fullmatch(r"[0-9a-z-]+", tag), "run group")
    ref, source, version, _, original, _ = verified_build(root, number)
    hashes = inputs(folder, approval)
    proof = read(folder/"BUILD.json")
    require((proof["source"], proof["version"], proof["candidate"]) == (source, version, ref)
            and proof["packages"] == read(root/"logs"/f"pkg-audit-{number}.log")["packages"], "unmatched original")
    source_hashes = verify_source_set(original, source, version, proof["epoch"])
    require(source_hashes == proof["sources"] and all(hashes["source/"+name] == checksum
            for name, checksum in source_hashes.items()), "wrong approved source")
    key = "rebuild-real-"+tag
    evidence = root/"evidence"/key
    work = (evidence/"work").resolve()
    require(work == evidence.resolve()/"work" and not evidence.is_symlink(), "unexpected test location")
    start, end = read(evidence/"before.json"), read(evidence/"after.json")
    require(start["uid"] == 1000 and start["source"] == source and start["version"] == version
            and start["manifest"] == approval and start["inputs"] == hashes and start["offline_cargo"] is True
            and re.fullmatch(r"sg-clean-[0-9a-z-]+", start["identity"]) and str(uuid.UUID(start["boot"])) == start["boot"]
            and start["tool"].startswith("makepkg ") and len(start["compiler"]) == 1
            and start["compiler"][0].startswith("rustc ") and re.fullmatch("[0-9a-f]{64}", start["log"]),
            "fresh system identity")
    require(clean_packages(start["inventory"], proof["dependencies"]) == start["dependencies"]
            and any(row.startswith("base-devel ") for row in start["inventory"]), "build environment")
    require(end == dict(boot=start["boot"], inventory=start["inventory"], log=start["log"], manifest=approval,
                        makepkg=digest(evidence/"makepkg.log"), report=digest(evidence/"comparison.json"), status=0),
            "system or receipt changed")
    require(verify_source_set(work, source, version, proof["epoch"]) == source_hashes, "different inputs at rebuild")
    counts = build_log((evidence/"makepkg.log").read_text(), version)
    require(build_log((root/"logs"/f"makepkg-{number}.log").read_text(), version) == counts,
            "different number of tests")
    new_audit = source_audit(work, proof)
    require(new_audit == read(evidence/"rebuild-audit.json"), "source audit differs")
    report = verify(proof, original, rebuilt=work)
    require(report == read(evidence/"comparison.json") and new_audit == dict(
        commit=source, version=version, packages=report["rebuilt"]), "local comparison differs")
    require(verify(proof, folder/"packages") == read(folder/"PAYLOADS.json"), "original payload listing changed")
    _, _, _, installed = inventory(proof, work, rebuild=True)
    environment_matches(start["inventory"], installed)
    require(report["build_environment_sha256"] == sha256("\n".join(installed).encode()).hexdigest(),
            "recorded environment changed")
    mapping = manifest(proof)
    same = sum(report["rebuilt"][name] == proof["packages"][name] for name in mapping.values())
    summary = f"独立 Arch 无已装 Gallery 或联动程序，{counts[0]} 项 Rust、{counts[1]} 项 Python 通过"
    found = f"{len(mapping)} 包 {report['file_count']} 个文件的内容、长度、权限与属主均和原批相同"
    note = f"原批与新批有 {same} 份压缩包逐字节相同，构建环境记录单列，继续使用原候选"
    rows = {
        "DEL-01": [ref, summary+"，"+found+" · "+key+"/comparison.json", "通过", note],
        "PKG-01": [ref, summary+"，核心源码和执行文件复核通过 · "+key+"/makepkg.log", "通过", note],
        "PKG-02": [ref, "重新编译全部选装包，逐一核对组件清单与探测文件 · "+key+"/rebuild-audit.json", "通过", note],
    }
    render(rows)
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("build")
    p.add_argument("tag")
    p.add_argument("folder", type=Path)
    p.add_argument("approval", help="independently verified SHA-256 of SHA256SUMS")
    args = p.parse_args()
    print(json.dumps(review(args.root.resolve(), args.build, args.tag, args.folder.resolve(), args.approval),
                     ensure_ascii=False, indent=2))
