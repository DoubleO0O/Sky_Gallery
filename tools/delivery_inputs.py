"""Cross-check the source inputs, all split packages and Arch license declarations.

Run in the trusted Gallery checkout. Only the explicitly named ancestor is
accepted. No installation, source checkout, signing or network access is used.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from acceptance import ROOT
from record_modules import digest, read, require, verified_build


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
    manifest = folder/"SHA256SUMS"
    require(not manifest.is_symlink(), "source manifest link")
    found = {}
    for line in manifest.read_text().splitlines():
        sha, sep, name = line.partition("  ")
        require(sep and name in expected and name not in found and re.fullmatch("[0-9a-f]{64}", sha)
                and not (folder/name).is_symlink() and digest(folder/name) == sha, "invalid source checksum")
        found[name] = sha
    require(set(found) == expected and (folder/"SOURCE_COMMIT").read_bytes() == (commit+"\n").encode()
            and (folder/"SOURCE_DATE_EPOCH").read_bytes() == f"{epoch}\n".encode(), "different source")
    return found | dict(SHA256SUMS=digest(manifest))


def git(*args):
    return sp.check_output(["git", "--no-optional-locks", *args], cwd=ROOT, timeout=60)


def stamp_mode(folder, commit, version):
    stem = "sky-gallery-"+version.rsplit("-", 1)[0]
    with tarfile.open(folder/(stem+".tar.gz"), "r:gz") as archive:
        stamps = [m for m in archive if m.name == stem+"/SOURCE_COMMIT"]
        require(len(stamps) == 1 and stamps[0].isfile() and stamps[0].size == 41
                and archive.extractfile(stamps[0]).read() == (commit+"\n").encode()
                and stamps[0].mode in (0o664, 0o775), "invalid archived source stamp")
        return "--legacy-executable-stamp" if stamps[0].mode == 0o775 else "regular"


def recreate(folder, commit, version, build, audit):
    require(re.fullmatch("[0-9a-f]{40}", commit) and git("rev-parse", "--verify", commit+"^{commit}").strip()
            == commit.encode(), "not a commit")
    git("merge-base", "--is-ancestor", commit, "HEAD")
    epoch = int(git("show", "-s", "--format=%ct", commit))
    hashes = verify_source_set(folder, commit, version, epoch)
    script = "packaging/arch/source.sh"
    mode = stamp_mode(folder, commit, version)
    with tempfile.TemporaryDirectory(prefix="gallery-review-") as tmp:
        base = Path(tmp)
        fresh = base/"fresh"
        sp.run(["bash", script, fresh, commit, build, mode], cwd=ROOT, check=True, stdout=sp.DEVNULL, timeout=90)
        require(verify_source_set(fresh, commit, version, epoch) == hashes, "recreated source differs")
        checkout = base/"files"
        checkout.mkdir()
        # Compare using the pinned tree, including its original bundled guides.
        archive = fresh/("sky-gallery-"+version.rsplit("-", 1)[0]+".tar.gz")
        with tarfile.open(archive, "r:gz") as stream:
            require(all(m.isfile() or m.isdir() for m in stream), "links in source tree")
            stream.extractall(checkout, filter="data")
        pinned = checkout/archive.name.removesuffix(".tar.gz")
        result = sp.check_output([sys.executable, "-IB", pinned/"tools/package_check.py", folder],
                                 cwd=pinned, timeout=90)
        require(json.loads(result) == audit, "package review does not reproduce")
    return hashes, epoch


def package_controls(archive, name, version, recipe, epoch):
    controls = {}
    with sp.Popen(["zstd", "-dcq", "--", archive], stdout=sp.PIPE) as child:
        with child.stdout, tarfile.open(fileobj=child.stdout, mode="r|") as members:
            for entry in members:
                if entry.name not in {".PKGINFO", ".BUILDINFO"}:
                    continue
                require(entry.isfile() and entry.name not in controls and 0 < entry.size <= 1024**2,
                        "invalid package metadata member")
                controls[entry.name] = read_fields(members.extractfile(entry).read())
            while child.stdout.read(65536):
                pass
        require(not child.wait(), "invalid compressed package")
    require(set(controls) == {".PKGINFO", ".BUILDINFO"}, "missing package metadata")
    info, build = controls[".PKGINFO"], controls[".BUILDINFO"]
    require(all(d["pkgname"] == [name] and d["pkgver"] == [version] and d["pkgbase"] == ["sky-gallery"]
                and d["builddate"] == [str(epoch)] for d in (info, build))
            and info["arch"] == build["pkgarch"] == ["x86_64"] and info["license"] == ["LicenseRef-Undeclared"]
            and build["pkgbuild_sha256sum"] == [recipe] and build["buildtool"] == ["makepkg"]
            and "check" in build["buildenv"], "package build identity")
    return info, build


def repository_records(cache, required):
    records = {}
    # Read only the package description members. Signatures are verified by pacman at install time.
    for repo in ("core", "extra"):
        with tarfile.open(cache/(repo+".db"), "r|*") as archive:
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
    return records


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
    ref, commit, version, _, folder, suffix = verified_build(root, number)
    require(commit == approved_commit, "wrong candidate source")
    audit = read(root/"logs"/f"pkg-audit-{number}.log")
    sources, epoch = recreate(folder, commit, version, number, audit)
    roles = defaultdict(set)
    inventory = None
    for file in sorted(audit["packages"]):
        name = file.removesuffix(suffix)
        info, build = package_controls(folder/file, name, version, sources["PKGBUILD"], epoch)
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
    databases = {repo: digest(cache/(repo+".db")) for repo in ("core", "extra")}
    entries = dependency_lock(roles, inventory, repository_records(cache, roles))
    return dict(schema=1, source=commit, epoch=epoch, version=version, candidate=ref, sources=sources,
                generator=digest(ROOT/"packaging/arch/source.sh"), stamp_mode=stamp_mode(folder, commit, version),
                packages=audit["packages"], license="LicenseRef-Undeclared", repositories=databases,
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
