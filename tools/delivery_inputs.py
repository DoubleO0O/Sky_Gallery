"""Cross-check the source inputs, all split packages and Arch license declarations.

Run in the trusted Gallery checkout. Only the explicitly named ancestor is
accepted. No installation, source checkout, signing or network access is used.
"""
import argparse
from collections import defaultdict
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from acceptance import ROOT
from payloads import approved_bytes, decompress, package_files, regular_bytes
from record_modules import decode, digest, require, verified_archives


# Also list backends reached through bindings or helpers, beyond direct dependencies.
BACKENDS = ("at-spi2-core cairo ffmpeg glib2 lcms2 libjpeg-turbo libpng libtiff libvips zstd").split()


def read_fields(data):
    fields = defaultdict(list)
    for line in data.decode().splitlines():
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition(" = ")
        require(sep and value and re.fullmatch("[a-z0-9_]+", key), "invalid control field")
        fields[key].append(value)
    return dict(fields)


def verify_source_set(folder, commit, version, epoch):
    tarball = "sky-gallery-"+version.rsplit("-", 1)[0]+".tar.gz"
    expected = {"PKGBUILD", tarball, "SOURCE_COMMIT", "SOURCE_DATE_EPOCH"}
    manifest = regular_bytes(folder/"SHA256SUMS", 65536)
    found = {}
    for line in manifest.decode().splitlines():
        sha, sep, name = line.partition("  ")
        require(sep and name in expected and name not in found and re.fullmatch("[0-9a-f]{64}", sha),
                "invalid source checksum")
        raw = approved_bytes(folder/name, sha)
        if name == "SOURCE_COMMIT":
            require(raw == (commit+"\n").encode(), "different source")
        elif name == "SOURCE_DATE_EPOCH":
            require(raw == f"{epoch}\n".encode(), "different source date")
        found[name] = sha
    require(set(found) == expected, "missing source inputs")
    return found | dict(SHA256SUMS=sha256(manifest).hexdigest())


def git(*args):
    return sp.check_output(["git", "--no-optional-locks", *args], cwd=ROOT, timeout=60)


def stamp_mode(folder, commit, version, approved=None):
    stem = "sky-gallery-"+version.rsplit("-", 1)[0]
    path = folder/(stem+".tar.gz")
    data = regular_bytes(path) if approved is None else approved_bytes(path, approved)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        stamps = [m for m in archive if m.name == stem+"/SOURCE_COMMIT"]
        require(len(stamps) == 1 and stamps[0].isfile() and stamps[0].size == 41
                and archive.extractfile(stamps[0]).read() == (commit+"\n").encode()
                and stamps[0].mode in (0o664, 0o775), "invalid archived source stamp")
        return "--legacy-executable-stamp" if stamps[0].mode == 0o775 else "regular"


def audit_snapshot(folder, source, audit):
    """Run the original checker against private copies, including for older releases."""
    stem = "sky-gallery-"+audit["version"].rsplit("-", 1)[0]
    with tempfile.TemporaryDirectory(prefix="gallery-recheck-") as tmp:
        base = Path(tmp)
        with tarfile.open(fileobj=io.BytesIO(source), mode="r:gz") as archive:
            require(all((m.isdir() or m.isfile()) and (m.name == stem or m.name.startswith(stem+"/"))
                        for m in archive), "source archive members")
            archive.extractall(base, filter="data")
        pinned = base/stem
        copy = base/"packages"
        copy.mkdir(mode=0o700)
        for name, checksum in audit["packages"].items():
            require(re.fullmatch(r"sky-gallery(-[a-z]+)?-"+re.escape(audit["version"])+r"-x86_64\.pkg\.tar\.zst",
                                 name), "unrecognized package name")
            (copy/name).write_bytes(approved_bytes(folder/name, checksum))
        (copy/"SOURCE_COMMIT").write_bytes(approved_bytes(folder/"SOURCE_COMMIT",
                                             sha256((audit["commit"]+"\n").encode()).hexdigest(), 41))
        (copy/"packages.sha256").write_bytes(regular_bytes(folder/"packages.sha256", 65536))
        result = sp.check_output([sys.executable, "-IB", pinned/"tools/package_check.py", copy],
                                 cwd=pinned, stdin=sp.DEVNULL, timeout=120)
        require(decode(result) == audit, "package review does not reproduce")


def recreate(folder, commit, version, build, audit):
    require(re.fullmatch("[0-9a-f]{40}", commit) and git("rev-parse", "--verify", commit+"^{commit}").strip()
            == commit.encode(), "not a commit")
    git("merge-base", "--is-ancestor", commit, "HEAD")
    epoch = int(git("show", "-s", "--format=%ct", commit))
    hashes = verify_source_set(folder, commit, version, epoch)
    script = "packaging/arch/source.sh"
    name = "sky-gallery-"+version.rsplit("-", 1)[0]+".tar.gz"
    mode = stamp_mode(folder, commit, version, hashes[name])
    with tempfile.TemporaryDirectory(prefix="gallery-review-") as tmp:
        base = Path(tmp)
        fresh = base/"fresh"
        sp.run(["bash", script, fresh, commit, build, mode], cwd=ROOT, check=True, stdout=sp.DEVNULL, timeout=90)
        require(verify_source_set(fresh, commit, version, epoch) == hashes, "recreated source differs")
        # Compare using the pinned tree, including its original bundled guides.
        audit_snapshot(folder, approved_bytes(fresh/name, hashes[name]), audit)
    return hashes, epoch, mode


def package_controls(archive, name, version, recipe, epoch, approved):
    controls = {}
    with decompress(approved_bytes(archive, approved)) as stream:
        package_files(stream, controls)
    require(all(len(controls[k]) <= 1024**2 for k in (".PKGINFO", ".BUILDINFO")), "large control member")
    info, build = (read_fields(controls[k]) for k in (".PKGINFO", ".BUILDINFO"))
    require(all(d["pkgname"] == [name] and d["pkgver"] == [version] and d["pkgbase"] == ["sky-gallery"]
                and d["builddate"] == [str(epoch)] for d in (info, build))
            and info["arch"] == build["pkgarch"] == ["x86_64"] and info["license"] == ["LicenseRef-Undeclared"]
            and build["pkgbuild_sha256sum"] == [recipe] and build["buildtool"] == ["makepkg"]
            and "check" in build["buildenv"] and "!check" not in build["buildenv"], "package build identity")
    return info, build


def repository_records(cache, required, *, archives=False):
    records, databases = {}, {}
    # Read only the package description members. Signatures are verified by pacman at install time.
    for repo in ("core", "extra"):
        data = regular_bytes(cache/(repo+".db"), 64*1024**2)
        databases[repo] = sha256(data).hexdigest()
        with tarfile.open(fileobj=io.BytesIO(data), mode="r|*") as archive:
            for item in archive:
                if not item.isfile() or not item.name.endswith("/desc"):
                    continue
                require(0 < item.size <= 1024**2, "invalid package description")
                values = {}
                for section in archive.extractfile(item).read().decode().strip().split("\n\n"):
                    header, *lines = section.splitlines()
                    require(header not in values, "duplicate package description field")
                    values[header] = lines
                name, = values["%NAME%"]
                if name not in required:
                    continue
                require(name not in records, "ambiguous dependency source")
                version, = values["%VERSION%"]
                checksum, = values["%SHA256SUM%"]
                records[name] = dict(name=name, version=version, sha256=checksum,
                                     licenses=values.get("%LICENSE%", []), repo=repo)
                if archives:
                    filename, = values["%FILENAME%"]
                    arch, = values["%ARCH%"]
                    records[name].update(filename=filename, arch=arch)
    return records, databases


def dependency_lock(roles, installed, records):
    require(len(installed) == len(set(installed)), "duplicate installed package")
    result = []
    for name in sorted(roles):
        row = records.get(name)
        require(row and row["name"] == name and row["repo"] in {"core", "extra"}
                and re.fullmatch(r"[0-9a-f]{64}", row["sha256"]) and row["licenses"]
                and all(s and s.isprintable() for s in row["licenses"]), "missing dependency metadata for "+name)
        expected = [name+"-"+row["version"]+"-"+arch for arch in ("x86_64", "any")]
        require(sum(first in installed for first in expected) == 1, "dependency version differs for "+name)
        result.append(dict(row, used_by=sorted(roles[name])))
    return result


def review(root, number, approved_commit, cache):
    (ref, commit, version, _, folder, suffix), packages = verified_archives(root, number)
    require(commit == approved_commit, "wrong candidate source")
    audit = dict(commit=commit, version=version, packages=packages)
    sources, epoch, mode = recreate(folder, commit, version, number, audit)
    roles = defaultdict(set)
    inventory = None
    for file in sorted(packages):
        name = file.removesuffix(suffix)
        info, build = package_controls(folder/file, name, version, sources["PKGBUILD"], epoch, packages[file])
        if inventory is None:
            inventory = build["installed"]
        require(inventory == build["installed"], "different build environments")
        for dep in info["depend"]:
            if dep == "sky-gallery="+version and name != "sky-gallery":
                continue
            roles[dep].add("core" if name == "sky-gallery" else name.removeprefix("sky-gallery-"))
        for dep in info.get("optdepend", ()):
            dep = dep.split(": ", 1)[0]
            if dep != "sky-gallery-raster":
                roles[dep].add("optional")
        for dep in info.get("makedepend", ()):
            roles[dep].add("build")
        for dep in info.get("checkdepend", ()):
            roles[dep].add("check")
    for dep in BACKENDS:
        roles[dep].add("backend")
    records, databases = repository_records(cache, roles)
    entries = dependency_lock(roles, inventory, records)
    return dict(schema=1, source=commit, epoch=epoch, version=version, candidate=ref, sources=sources,
                generator=digest(ROOT/"packaging/arch/source.sh"), stamp_mode=mode,
                packages=packages, license="LicenseRef-Undeclared", repositories=databases,
                prior_gallery=any(p.startswith("sky-gallery-") for p in inventory), dependencies=entries)


def markdown(report):
    lines = ["# 本次构建的依赖与许可核对", "",
             f"源码 `{report['source']}`，Arch x86_64 版本 `{report['version']}`。",
             "项目许可尚未指定。LicenseRef-Undeclared 表示尚无发行授权。下表使用 Arch 软件仓的包声明，"
             "没有代替上游法律文本，也未授予再分发权。", "",
             "直接依赖来自各包的 .PKGINFO。所有条目均以同批 .BUILDINFO 中的版本和配套 core 与 extra "
             "数据库交叉核对。core 表示必需运行库，optional 表示系统可选依赖，build 和 check 表示构建或测试，"
             "backend 表示另核对的图形或解码后端。其余标识为可选包的短名。此表不等同于系统内所有传递依赖。", "",
             "交付目录不捆绑这些第三方系统包。由本机 pacman 从可信且一致的来源安装。"
             "HEVC 等编码的专利与使用条件因地区而异。涉及 GPL、AGPL、LGPL、特殊许可或另行捆绑时，"
             "发行前须逐项核对版权声明、源码提供义务、链接方式和运行条件。测试签名材料及外部样本不随包提供。", "",
             "| Arch 包 | 构建时版本 | 使用位置 | 许可声明 | 仓库 |",
             "|---|---|---|---|---|"]
    for row in report["dependencies"]:
        licenses = "、".join(row["licenses"]).replace("|", "\\|")
        roles = "、".join(row["used_by"])
        lines.append(f"| {row['name']} | {row['version']} | {roles} | {licenses} | {row['repo']} |")
    lines.extend(["", "## 校验信息", "",
                  "下列 SHA-256 用于核对文件。校验文件不能替代可信来源、系统签名和安装授权。"
                  "本机交付目录的 BUILD.json 还记录了各系统依赖在仓库中的包摘要。", "",
                  "| 文件 | SHA-256 |", "|---|---|"])
    for name, sha in sorted(report["repositories"].items()):
        lines.append(f"| {name}.db | `{sha}` |")
    for entries in (report["sources"], report["packages"]):
        for name, sha in sorted(entries.items()):
            lines.append(f"| {name} | `{sha}` |")
    return "\n".join(lines)+"\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path, help="private evidence root")
    parser.add_argument("build")
    parser.add_argument("commit", help="trusted full Gallery source commit")
    parser.add_argument("out", type=Path, help="new private report directory")
    parser.add_argument("--repositories", type=Path, help="matching frozen pair of core.db and extra.db")
    args = parser.parse_args()
    receipt = review(args.root.resolve(), args.build, args.commit, args.repositories or args.root/"cache/arch")
    args.out.mkdir(mode=0o700)
    (args.out/"BUILD.json").write_text(json.dumps(receipt, indent=2, ensure_ascii=False, sort_keys=True)+"\n")
    (args.out/"DEPENDENCY_LOCK.md").write_text(markdown(receipt), encoding="utf-8")
    print(receipt["candidate"], len(receipt["dependencies"]), "dependencies, prior Gallery:", receipt["prior_gallery"])
