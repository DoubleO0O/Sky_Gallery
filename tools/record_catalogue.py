"""Recheck a pinned, installed Arch contract. No external consumers are simulated."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from acceptance import ROOT, render
from record_modules import original_packages, read, require

sys.path.insert(0, str(ROOT))
from gallery.formats import CORE_DEPENDENCIES, MODULES


def same(observed, expected, message):
    # JSON numbers, booleans and null must not compare as interchangeable in Python.
    require(json.dumps(observed, sort_keys=True) == json.dumps(expected, sort_keys=True), message)


def expected_catalogue(version, verified):
    entries = {}
    for key, module in MODULES.items():
        active = key in {"raster", "extra", "pages", "editor", "library"}
        formats = [f.key for f in module.formats]
        entries[key] = dict(package=module.package, title=module.title, dependencies=list(module.packages),
                            version=version, formats=formats, selected=active,
                            selected_formats=sorted({"png", "qoi", "pdf"}.intersection(formats)),
                            verified=verified, state=("启用" if verified else "待验证") if active else "已安装停用")
    return dict(schema=1, modules=entries, owns_first_login=False, read_only=True,
                core=dict(package="sky-gallery", version=version, dependencies=list(CORE_DEPENDENCIES)))


def check_catalogues(observations, checked, version):
    require(len(MODULES) == 12, "unexpected catalogue scope")
    same(observations, [expected_catalogue(version, False)]*3, "different or incomplete reads")
    same(checked, expected_catalogue(version, True), "wrong result after sample verification")


def check_transitions(steps):
    paths = (
        ("initial skipped skipped skipped continued", "skip offline online continue"),
        ("initial deferred deferred hinted hinted hinted hinted continued",
         "offline offline online online offline online continue"),
    )
    expected = []
    for states, events in paths:
        states = states.split()
        for before, event, after in zip(states[:-1], events.split(), states[1:], strict=True):
            expected.append(dict(before=before, event=event, schema=1, state=after,
                                 hint="inline" if (before, after) == ("deferred", "hinted") else "none",
                                 offer_catalogue=event == "continue", install=False, owns_first_login=False))
    same(steps, expected, "skip, consent or reconnect")


def dependency_pins(dependencies):
    """Use the candidate's exact direct dependencies, including shared packages."""
    expected = {"core": set(CORE_DEPENDENCIES), "extra": set(MODULES["extra"].packages)}
    by_role = {key: set() for key in expected}
    result, seen = {}, set()
    for row in dependencies:
        name, roles = row["name"], row["used_by"]
        require(isinstance(name, str) and name not in seen and row["repo"] in ("core", "extra")
                and isinstance(roles, list) and roles and all(isinstance(role, str) for role in roles)
                and len(roles) == len(set(roles)), "invalid or duplicate dependency")
        seen.add(name)
        for role in by_role:
            if role in roles:
                by_role[role].add(name)
                require(re.fullmatch("[a-zA-Z0-9._+:-]{1,100}", row["version"])
                        and re.fullmatch("[0-9a-f]{64}", row["sha256"]), "invalid dependency pin")
                result[name] = [row["version"], row["sha256"]]
    require(by_role == expected, "incomplete or additional catalogue dependencies")
    return result


def check_report(data, commit, version, core, extra, dependencies):
    require(data["source"] == commit and data["version"] == version and data["user"] == 1000
            and data["unchanged"] is True and data["scope"] == "installed-contract-only", "contract identity")
    prefs = dict(features=["editor", "library"], formats=["png", "qoi", "pdf"], private="private-test-content")
    require(data["prefs"] == hashlib.sha256(json.dumps(prefs).encode()).hexdigest()
            and all(re.fullmatch("[0-9a-f]{64}", data[k]) for k in ("packages", "log")), "read-only receipts")
    check_catalogues(data["catalogue"], data["checked"], version)
    check_transitions(data["transitions"])
    pins = data["pins"]
    require(set(pins) == {"sky-gallery", "sky-gallery-extra", *CORE_DEPENDENCIES, *MODULES["extra"].packages}
            and pins["sky-gallery"] == [version, core] and pins["sky-gallery-extra"] == [version, extra]
            and all(isinstance(v, list) and len(v) == 2 and re.fullmatch("[a-zA-Z0-9._+:-]{1,100}", v[0])
                    and re.fullmatch("[0-9a-f]{64}", v[1]) for v in pins.values()), "dependency pins")
    same({name: pins[name] for name in (*CORE_DEPENDENCIES, *MODULES["extra"].packages)},
         dependency_pins(dependencies), "dependency does not match the Arch repository snapshot")
    same(data["batch"], dict(schema=1, repository="gallery-lab", core=version, module="extra",
                             packages=["sky-gallery-extra"], install=False), "batch plan")
    codes = ["M-CHANGED", "M-CONFLICT", "M-CHANGED", "M-CONFLICT", "M-CONFLICT"]+["M-INPUT"]*6
    same(data["refusals"], [dict(schema=1, error=code) for code in codes], "incorrect refusal")


def python_results(trace):
    """Count unique verbose unittest successes, including the archived helper trace."""
    summaries = list(re.finditer(r"^Ran ([1-9][0-9]*) tests in [0-9.]+s\n\nOK$", trace, re.M))
    require(len(summaries) == 1 and len(re.findall(r"^Ran ", trace, re.M)) == 1, "incomplete suite")
    summary, = summaries
    # The first mixed-cache test emitted the helper's commit marker on stdout
    # between unittest's prefix and status. Only that exact pair is admissible.
    name = "test_mixed_batch_checks_cached_and_streamed_packages_before_install"
    header = f"{name} (test_pacman_cache.SystemCache.{name}) ... "
    lines = trace[:summary.start()].splitlines()
    seen = set()
    for i, line in enumerate(lines):
        if line == "ok":
            require(i > 0 and lines[i-1] == header+"SG-COMMIT", "unmatched test status")
        if not line.startswith("test_"):
            continue
        if line == header+"SG-COMMIT":
            require(i+1 < len(lines) and lines[i+1] == "ok", "incomplete helper test")
            line = header+"ok"
        result = re.fullmatch(r"(test_\w+) \(([\w.]+)\.\1\) \.\.\. ok", line)
        require(result and line not in seen, "duplicate or incomplete test")
        seen.add(line)
    require(len(seen) == int(summary[1]) and not re.search(r"^(?:test_|ok$)", trace[summary.end():], re.M),
            "incomplete suite")
    return len(seen)


def feature_matrix(trace, commit, version):
    lines = trace.splitlines()
    require(lines[:4] == ["+ cat /usr/share/doc/sky-gallery/SOURCE_COMMIT", commit,
                          "+ pacman -Q sky-gallery", "sky-gallery "+version], "feature log identity")
    require(all(re.search(r"^"+name+r" [0-9.]+ .*Arch Linux ", trace, re.M) for name in ("rustc", "cargo")),
            "Arch toolchain")
    marker = lines.index("+ cargo metadata --locked --offline --no-deps --format-version 1")
    same(json.loads(lines[marker+2]), [["sky-gallery", {"default": ["desktop"], "desktop": []}]],
         "reassess feature conflicts")
    commands = ["+ cargo fmt --check"]
    for flag in (" --no-default-features", " --all-features", ""):
        commands.extend(["+ cargo clippy --workspace --all-targets --locked"+flag+" -- -D warnings",
                         "+ cargo test --workspace --locked"+flag, "+ cargo build --workspace --locked"+flag])
    start = lines.index(commands[0])
    stop = lines.index("+ python3 tools/acceptance.py --check")
    require(marker < start < stop and [s for s in lines[start:stop] if s.startswith("+ cargo ")] == commands,
            "feature command sequence")
    indices = [lines.index(c) for c in commands] + [stop]
    for i, (a, b) in enumerate(zip(indices[1:], indices[2:])):
        block = lines[a+1:b]
        kind = "test" if i % 3 == 1 else "dev"
        require(sum(f"Finished `{kind}` profile" in line for line in block) == 1, "incomplete build")
        if kind == "test":
            require(sum(line.startswith("test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out;")
                        for line in block) == 1, "incomplete Rust tests")
    python = trace[trace.index("+ python3 -m unittest discover -s tests -v"):]
    require(not re.search(r"^(error[:\[]|FAILED|FAIL:|ERROR:)", trace, re.M), "incomplete suite")
    return python_results(python)


def review(root, build, run, proof, approved):
    require(re.fullmatch("[a-z0-9-]+", run), "run")
    info, _, suffix = original_packages(root, build, proof, approved)
    ref, commit, version = info["candidate"], info["source"], info["version"]
    evidence = f"catalogue-real-{run}/results.json"
    log = f"logs/features-real-{run}.log"
    check_report(read(root/"evidence"/evidence), commit, version, info["packages"]["sky-gallery"+suffix],
                 info["packages"]["sky-gallery-extra"+suffix], info["dependencies"])
    tests = feature_matrix((root/log).read_text(encoding="utf-8"), commit, version)
    rows = {}
    for i, text in enumerate((
        "Welcome 可调用同一只读入口，三次结果一致，12 份组件版本与选择正确",
        "Modules 契约可读取 12 份组件的依赖、格式、状态及实图探测结果",
        "系统设置契约区分系统安装、个人选择与样本验证，未更改偏好与包清单",
        "选择跳过后离线再联网均不提示，不触发安装",
        "两次离线均保留稍后继续状态，仅主动继续时提供目录",
        "重复离线和联网，只在首次恢复时返回一次内嵌提示",
        "四次目录响应和 11 次状态转换均不接管首登，无包操作，偏好不变",
    ), 1):
        rows[f"I4-{i:02}"] = [ref, text+" · "+evidence, "通过", "仅实装本机契约，外部服务待联调"]
    rows["M1-08"] = [ref, "Arch 临时签名仓同批计划通过，错源、错摘要、版本与依赖冲突被拒 · "+evidence,
                     "阻塞", "缺少 Sky Linux 候选及发行版核准矩阵，未验发行版事务"]
    for key, label in (("PKG-12", "最小"), ("PKG-13", "完整")):
        rows[key] = [ref, label+"特性格式、Clippy、2 项 Rust 测试及构建通过 · "+log, "通过",
                     f"另核对默认特性及 Arch 上 {tests} 项 Python 测试"]
    rows["PKG-14"] = [ref, "Cargo 元数据仅 desktop 一个开关，默认开启，关闭与全开均通过 · "+log,
                      "通过", "无互斥特性组合，如新增特性需重新审查"]
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    parser.add_argument("proof", type=Path)
    parser.add_argument("approved", help="independently verified SHA-256 of BUILD.json")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.run, args.proof, args.approved), ensure_ascii=False, indent=2))
