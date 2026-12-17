"""Rebuild the exact delivered inputs as a non-root user in a second, fresh Arch test guest.

No system transactions are performed. Install base-devel and the declared build,
check and core dependencies from the matching signed package set beforehand.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import pwd
import re
import shutil
import stat
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from payloads import approved_bytes, command, manifest, regular_bytes, require, verify

LOCK = Path("/var/lib/pacman/db.lck")
MARKER = Path("/etc/gallery-clean-identity")
SKY = re.compile(r"sky-(?:gallery|harbor|mirror)(?:-.+)?")
REQUIRED = {"core", "build", "check"}


def sha(path):
    with path.open("rb") as stream:
        return sha256(stream.read()).hexdigest()


def inputs(root, approved):
    listing = root/"SHA256SUMS"
    require(root.is_dir() and not root.is_symlink() and listing.is_file() and not listing.is_symlink()
            and 0 < listing.stat().st_size < 65536, "expected a private export")
    text = approved_bytes(listing, approved, 65535)
    expected = {}
    for line in text.decode().splitlines():
        checksum, sep, name = line.partition("  ")
        require(sep and re.fullmatch("[0-9a-f]{64}", checksum) and name and name.isprintable()
                and name not in expected and name != "SHA256SUMS" and "\\" not in name
                and all(x not in ("", ".", "..") for x in name.split("/")), "unsafe manifest")
        expected[name] = checksum
    directories = {str(p) for name in expected for p in PurePosixPath(name).parents if str(p) != "."}
    observed = {}
    for path in root.rglob("*"):
        key = path.relative_to(root).as_posix()
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            require(key in directories, "unexpected directory")
        elif key != "SHA256SUMS":
            require(key in expected and stat.S_ISREG(mode) and 0 < path.stat().st_size <= 32*1024**2,
                    "extra file, link or special member")
            observed[key] = sha256(regular_bytes(path, 32*1024**2)).hexdigest()
    require(expected and observed == expected, "changed or missing files")
    return expected


def export_json(root, sums, name):
    def unique(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), "duplicate export field")
        return data
    require(name in ("BUILD.json", "PAYLOADS.json") and name in sums, "missing export record")
    return json.loads(approved_bytes(root/name, sums[name], 1024**2), object_pairs_hook=unique)


def export_build(root, sums):
    proof = export_json(root, sums, "BUILD.json")
    manifest(proof)
    require(all(sums.get("packages/"+name) == digest for name, digest in proof["packages"].items()),
            "packages do not match the approved export")
    return proof


def source_names(version):
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-[1-9][0-9]*", version), "invalid version")
    return {"PKGBUILD", "SOURCE_COMMIT", "SOURCE_DATE_EPOCH", "SHA256SUMS",
            "sky-gallery-"+version.rsplit("-", 1)[0]+".tar.gz"}


def clean_packages(lines, records):
    found = {}
    for line in lines:
        name, sep, version = line.partition(" ")
        require(name and sep and version and " " not in version and name not in found and not SKY.fullmatch(name),
                "pre-existing Gallery, desktop peer or invalid package inventory")
        found[name] = version
    values = {}
    for row in records:
        name = row["name"]
        if name in found or REQUIRED.intersection(row["used_by"]):
            require(found.get(name) == row["version"] and name not in values, "missing or different dependency "+name)
            values[name] = found[name]
    return values


def environment(root, epoch, user):
    env = dict(USER=user, LOGNAME=user, PATH="/usr/bin", LANG="C.UTF-8", LC_ALL="C.UTF-8", TZ="UTC",
               CARGO_BUILD_JOBS="2", MAKEFLAGS="-j2", CARGO_NET_OFFLINE="true",
               SOURCE_DATE_EPOCH=str(epoch), PYTHONDONTWRITEBYTECODE="1")
    for key in ("HOME", "CARGO_HOME", "TMPDIR", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                "XDG_STATE_HOME"):
        path = root/key.lower()
        path.mkdir(mode=0o700)
        env[key] = str(path)
    return env


def guard(batch, out):
    require(os.geteuid() == os.getuid() == 1000 and os.getenv("GALLERY_TEST_GUEST") == "dedicated"
            and os.uname().nodename == "gallery-lab" and Path("/etc/arch-release").is_file()
            and os.uname().machine == "x86_64" and command("systemd-detect-virt") == ["qemu"]
            and MARKER.is_file() and not MARKER.is_symlink() and MARKER.stat().st_uid == 0
            and not MARKER.stat().st_mode & 0o022 and re.fullmatch(r"sg-clean-[a-z0-9-]+", MARKER.read_text().strip()),
            "dedicated clean Arch VM required")
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    require(home == Path.home() == home.resolve() and out.is_absolute() and batch.is_absolute()
            and out.parent == home/"runs" and out.parent.resolve() == out.parent
            and batch.parent == home and batch.resolve() == batch and not out.exists() and not out.is_symlink()
            and re.fullmatch(r"rebuild-real-[0-9a-z-]+", out.name), "unshared new workspace required")
    require(not os.getenv("DISPLAY") and not os.getenv("WAYLAND_DISPLAY") and not LOCK.exists()
            and shutil.disk_usage(out.parent).free > 1024**3, "busy system or insufficient space")
    for item in ("/usr/bin/sky-gallery", "/usr/lib/sky-gallery", "/usr/share/doc/sky-gallery",
                 "/usr/bin/sky-harbor", "/usr/bin/sky-mirror", home/".config/sky-gallery",
                 home/".local/share/sky-gallery", home/".local/state/sky-gallery"):
        require(not os.path.lexists(item), "not a clean environment")


def save(path, data):
    with path.open("x", encoding="utf-8") as out:
        print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True), file=out)


def run(batch, approval, out):
    guard(batch, out)
    sums = inputs(batch, approval)
    proof = export_build(batch, sums)
    names = manifest(proof)
    original = verify(proof, batch/"packages")
    require(original == export_json(batch, sums, "PAYLOADS.json"), "wrong packaged files")
    require(set(proof["sources"]) == source_names(proof["version"]) and
            all(sums["source/"+name] == sha256sum for name, sha256sum in proof["sources"].items()),
            "source set differs")
    before = command("pacman", "-Q")
    system = clean_packages(before, proof["dependencies"])
    require(any(line.startswith("base-devel ") for line in before), "base-devel required")
    out.mkdir(mode=0o700)
    work = out/"work"
    work.mkdir(mode=0o700)
    env = environment(out, proof["epoch"], pwd.getpwuid(os.getuid()).pw_name)
    for name, checksum in proof["sources"].items():
        target = work/name
        with target.open("xb") as copy:
            copy.write(approved_bytes(batch/"source"/name, checksum))
        require(sha(target) == checksum, "incorrect copy")
    require((work/"SOURCE_COMMIT").read_text().strip() == proof["source"]
            and (work/"SOURCE_DATE_EPOCH").read_text().strip() == str(proof["epoch"]), "incorrect source identity")
    before_log = Path("/var/log/pacman.log")
    trace = sha(before_log)
    setup = dict(source=proof["source"], version=proof["version"], identity=MARKER.read_text().strip(),
                 boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(), uid=os.getuid(),
                 inputs=sums, manifest=approval, dependencies=system, compiler=command("rustc", "--version"),
                 tool=command("makepkg", "--version")[0], log=trace, inventory=before, offline_cargo=True)
    save(out/"before.json", setup)
    with (out/"makepkg.log").open("xb") as log:
        for args, timeout in ((["sha256sum", "-c", "SHA256SUMS"], 30),
                              (["makepkg", "--noconfirm", "--cleanbuild"], 1800)):
            sp.run(args, cwd=work, env=env, stdin=sp.DEVNULL, stdout=log, stderr=sp.STDOUT,
                   timeout=timeout, check=True)
    require(not LOCK.exists() and command("pacman", "-Q") == before and sha(before_log) == trace,
            "the system changed during the build")
    require(inputs(batch, approval) == sums and all(sha(work/p) == h for p, h in proof["sources"].items()),
            "original inputs changed")
    with (work/"packages.sha256").open("x") as out_list:
        for filename in sorted(names.values()):
            print(f"{sha(work/filename)}  {filename}", file=out_list)
    checked = sp.check_output([sys.executable, "-IB", HERE/"package_check.py", work],
                              env=env, stdin=sp.DEVNULL, timeout=90)
    audit = json.loads(checked)
    save(out/"rebuild-audit.json", audit)
    result = verify(proof, batch/"packages", rebuilt=work)
    require(audit == dict(commit=proof["source"], version=proof["version"], packages=result["rebuilt"]),
            "independent source review disagrees")
    save(out/"comparison.json", result)
    save(out/"after.json", dict(boot=setup["boot"], inventory=before, log=trace, manifest=approval,
                               makepkg=sha(out/"makepkg.log"), report=sha(out/"comparison.json"), status=0))
    print(f"{len(names)} packages, {result['file_count']} identical files. System unchanged.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delivery", type=Path)
    parser.add_argument("approved", help="SHA-256 of separately approved top-level SHA256SUMS")
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.delivery, args.approved, args.out)
