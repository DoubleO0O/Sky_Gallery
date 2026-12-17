"""Compare trusted Gallery package bytes with a clean rebuild or dedicated Arch installation.

Use a separately authenticated BUILD.json. This read-only tool checks file equality
and ownership. It never installs packages or replaces pacman's signature policy.
"""
import argparse
from collections import defaultdict
from hashlib import sha256
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import selectors
import stat
import subprocess as sp
import tarfile
import tempfile
import time

APP = "io.github.DoubleO0O.SkyGallery"
LIB = "usr/lib/sky-gallery/"
DOC = "usr/share/doc/sky-gallery/"
CONTROLS = {".BUILDINFO", ".PKGINFO", ".MTREE"}
EXECUTABLES = {"usr/bin/sky-gallery", LIB+"package-helper"}
FIXED = EXECUTABLES | {
    LIB+"launcher.py", DOC+"GUIDE.md", DOC+"DEPENDENCIES.md", DOC+"SOURCE_COMMIT",
    f"usr/share/applications/{APP}.desktop", f"usr/share/icons/hicolor/scalable/apps/{APP}.svg",
    f"usr/share/polkit-1/actions/{APP}.policy",
}
PROBES = dict(archives="zip", design="svg", editor="png", extra="qoi", hdr="hdr", library="png",
              metadata="jpg", modern="apng", pages="pdf", raster="png", raw="dng", video="avi")
MODULES = {"sky-gallery-"+key: {LIB+f"modules/{key}.{ext}" for ext in ("json", probe)}
           for key, probe in PROBES.items()}
NAMES = sorted({"sky-gallery", *MODULES})
SAMPLES = set().union(*MODULES.values())
MAX_SIZE = 16*1024**2
MAX_TAR = 40*1024**2


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def regular_bytes(path, limit=MAX_SIZE, *, allow_empty=False):
    """Take a bounded snapshot, rejecting links, special files and concurrent edits."""
    initial = path.lstat()
    require(stat.S_ISREG(initial.st_mode) and path.absolute() == path.resolve(), "expected a regular input")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        before = os.fstat(stream.fileno())
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and os.path.samestat(initial, before)
                and (allow_empty or before.st_size > 0) and before.st_size <= limit, "invalid input file or size")
        raw = stream.read(limit+1)
        after = os.fstat(stream.fileno())
    require(len(raw) == before.st_size == after.st_size and before.st_ctime_ns == after.st_ctime_ns
            and before.st_mtime_ns == after.st_mtime_ns, "input changed while reading")
    return raw


def approved_bytes(path, approved, limit=MAX_SIZE):
    require(isinstance(approved, str) and re.fullmatch("[0-9a-f]{64}", approved), "invalid input digest")
    try:
        raw = regular_bytes(path, limit)
    except OSError as error:
        raise ValueError("approved input unavailable") from error
    require(sha256(raw).hexdigest() == approved, "untrusted input")
    return raw


def decompress(compressed):
    """Give zstd only the snapshot. Bound both window memory and total output."""
    output = io.BytesIO()
    with tempfile.TemporaryFile() as source, selectors.DefaultSelector() as selector:
        source.write(compressed)
        source.seek(0)
        with sp.Popen(["zstd", "-dcq", "-M64MB"], stdin=source, stdout=sp.PIPE, stderr=sp.DEVNULL) as child:
            deadline = time.monotonic()+15
            try:
                selector.register(child.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline-time.monotonic()
                    require(remaining > 0 and selector.select(remaining), "package decompression timed out")
                    chunk = os.read(child.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    require(output.tell()+len(chunk) <= MAX_TAR, "expanded package too large")
                    output.write(chunk)
                require(not child.wait(timeout=max(0, deadline-time.monotonic())) and output.tell(),
                        "error decoding package")
            finally:
                if child.poll() is None:
                    child.kill()
    output.seek(0)
    return output


def safe_name(path):
    return (path in FIXED or path in SAMPLES
            or bool(re.fullmatch(LIB+r"gallery/(?:[a-z_][a-z_0-9]*\.py|style\.css)", path)))


def directories(files):
    return {str(parent) for name in files for parent in PurePosixPath(name).parents if str(parent) != "."}


def record(data, mode, uid, gid):
    return dict(sha256=sha256(data).hexdigest(), size=len(data), mode=mode, uid=uid, gid=gid)


def package_files(stream, controls=None):
    """Read a raw tar stream, without ever unpacking a file onto disk."""
    files, metadata, dirs, seen = {}, {}, set(), set()
    size = 0
    with tarfile.open(fileobj=stream, mode="r|", ignore_zeros=True) as archive:
        for item in archive:
            name = item.name
            require(name not in seen and len(seen) < 256, "duplicate or excessive archive members")
            seen.add(name)
            require(item.uid == item.gid == 0, "unexpected owner")
            if item.isdir():
                require(item.mode == 0o755 and not item.size, "directory metadata")
                dirs.add(name)
                continue
            require(item.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and not item.sparse
                    and (safe_name(name) or name in CONTROLS), "unexpected member")
            size += item.size
            require(0 < item.size <= MAX_SIZE and size <= 32*1024**2, "invalid payload size")
            require(item.mode == (0o755 if name in EXECUTABLES else 0o644), "unexpected mode")
            data = archive.extractfile(item).read()
            require(len(data) == item.size, "truncated member")
            if name in CONTROLS:
                metadata[name] = data
            else:
                files[name] = record(data, item.mode, item.uid, item.gid)
    require(files and set(metadata) == CONTROLS and dirs == directories(files), "incomplete package")
    if controls is not None:
        controls.update(metadata)
    return files


def compare_files(expected, observed):
    require(expected and expected.keys() == observed.keys(), "different package set")
    for package, files in expected.items():
        other = observed[package]
        require(files and files.keys() == other.keys(), "different members in "+package)
        for name, values in files.items():
            require(safe_name(name) and values == other[name], "different payload: "+name)


def fields(body):
    entries = defaultdict(list)
    for line in body.decode().splitlines():
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition(" = ")
        require(sep and re.fullmatch("[a-z0-9_]+", key) and value, "bad metadata")
        entries[key].append(value)
    return dict(entries)


def manifest(data):
    require(data["schema"] == 1 and re.fullmatch("[a-f0-9]{40}", data["source"])
            and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-[1-9][0-9]*", data["version"])
            and re.fullmatch("[a-f0-9]{64}", data["sources"]["PKGBUILD"])
            and type(data["epoch"]) is int and data["epoch"] > 0, "invalid build identity")
    mapping = {key: f"{key}-{data['version']}-x86_64.pkg.tar.zst" for key in NAMES}
    require(set(data["packages"]) == set(mapping.values())
            and all(re.fullmatch("[a-f0-9]{64}", sha) for sha in data["packages"].values()), "package set")
    return mapping


def check_metadata(build, name, metadata):
    package = fields(metadata[".PKGINFO"])
    info = fields(metadata[".BUILDINFO"])
    for row in (package, info):
        require(row["pkgname"] == [name] and row["pkgbase"] == ["sky-gallery"]
                and row["pkgver"] == [build["version"]] and row["builddate"] == [str(build["epoch"])],
                "different package identity")
    require(package["arch"] == info["pkgarch"] == ["x86_64"] and info["buildtool"] == ["makepkg"]
            and info["pkgbuild_sha256sum"] == [build["sources"]["PKGBUILD"]]
            and "check" in info["buildenv"] and "!check" not in info["buildenv"], "different build inputs")
    installed = info["installed"]
    require(installed and len(installed) == len(set(installed)), "invalid build environment")
    return {key: value for key, value in package.items() if key != "packager"}, installed


def inventory(build, folder, rebuild=False):
    mapping = manifest(build)
    require(not folder.is_symlink() and {p.name for p in folder.glob("*.pkg.tar.zst")} == set(mapping.values()),
            "unexpected set of candidates on disk")
    files, metadata, sums, environment = {}, {}, {}, None
    for key, filename in mapping.items():
        path = folder/filename
        compressed = regular_bytes(path)
        sums[filename] = sha256(compressed).hexdigest()
        require(rebuild or sums[filename] == build["packages"][filename], "unexpected package digest")
        controls = {}
        with decompress(compressed) as stream:
            files[key] = package_files(stream, controls)
        if key in MODULES:
            require(set(files[key]) == MODULES[key], "wrong module members")
        else:
            require(FIXED <= files[key].keys() and not SAMPLES.intersection(files[key])
                    and files[key][DOC+"SOURCE_COMMIT"]["sha256"] == sha256((build["source"]+"\n").encode()).hexdigest(),
                    "wrong core contents")
        metadata[key], installed = check_metadata(build, key, controls)
        if environment is None:
            environment = installed
        require(environment == installed, "inconsistent build environments")
    if rebuild:
        require(not any(p.startswith("sky-gallery-") for p in environment), "Gallery present during rebuild")
    return files, metadata, sums, environment


def command(program, *args):
    run = sp.run(["/usr/bin/"+program, *args], capture_output=True, check=True, timeout=45,
                 env={"LC_ALL": "C", "PATH": "/usr/bin"})
    require(not run.stderr, "system diagnostic from "+program)
    return run.stdout.decode().splitlines()


def installed_file(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        attrs = os.fstat(stream.fileno())
        require(stat.S_ISREG(attrs.st_mode) and 0 < attrs.st_size <= MAX_SIZE and attrs.st_nlink == 1,
                "invalid installed file")
        data = stream.read(MAX_SIZE+1)
        final = os.fstat(stream.fileno())
        require(len(data) == attrs.st_size and attrs.st_ctime_ns == final.st_ctime_ns, "file changed")
        return record(data, stat.S_IMODE(attrs.st_mode), attrs.st_uid, attrs.st_gid)


def private_trees(root, files):
    """Do not scan shared /usr directories. Check all descendants of Gallery's two private trees."""
    for base in (LIB.rstrip("/"), DOC.rstrip("/")):
        expected = {entry for entry in files if entry.startswith(base+"/")}
        wanted = expected | {entry for entry in directories(expected) if entry.startswith(base+"/")}
        pending, seen = [base], set()
        while pending:
            current = pending.pop()
            for path in (root/current).iterdir():
                name = path.relative_to(root).as_posix()
                require(name in wanted and not path.is_symlink(), "unexpected private file or link")
                if path.is_dir():
                    pending.append(name)
                seen.add(name)
        require(seen == wanted, "private tree omitted files")


def installed_inventory(build, expected):
    require(os.getuid() == os.geteuid() == 1000 and os.getenv("GALLERY_TEST_GUEST") == "dedicated"
            and os.uname().nodename in {"gallery-lab", "gallery-clean"}
            and Path("/etc/arch-release").is_file() and command("systemd-detect-virt") == ["qemu"],
            "requires a dedicated Arch guest")
    lock = Path("/var/lib/pacman/db.lck")
    require(not lock.exists(), "active transaction")
    db = command("pacman", "-Q")
    wanted = {name+" "+build["version"] for name in NAMES}
    actual = {s for s in db if s.startswith(("sky-gallery ", "sky-gallery-"))}
    require(actual == wanted, "wrong installed packages")
    checks = command("pacman", "-Qkk", *NAMES)
    require(len(checks) == len(NAMES) and all(re.fullmatch(re.escape(name)+r": [1-9]\d* total files, 0 altered files",
                                                         line) for name, line in zip(NAMES, checks)),
            "pacman integrity failure")
    result = {}
    root = Path("/")
    for key in NAMES:
        files = expected[key]
        dirs = directories(files)
        owned = command("pacman", "-Qql", key)
        require(len(owned) == len(dirs)+len(files)
                and set(owned) == {"/"+d+"/" for d in dirs} | {"/"+f for f in files}, "ownership list "+key)
        for folder in sorted(dirs):
            attrs = (root/folder).lstat()
            require(stat.S_ISDIR(attrs.st_mode) and attrs.st_uid == 0 and not attrs.st_mode & 0o022,
                    "unsafe installation parent")
        result[key] = {name: installed_file(root/name) for name in files}
    private_trees(root, set().union(*result.values()))
    require(not lock.exists() and db == command("pacman", "-Q"), "package inventory changed")
    return result, checks


def verify(build, folder, rebuilt=None, installed=False):
    original, package, sums, environment = inventory(build, folder)
    report = dict(schema=1, source=build["source"], version=build["version"], packages=sums, files=original,
                  file_count=sum(map(len, original.values())), mode="original")
    if rebuilt is not None:
        require(not installed and not folder.samefile(rebuilt), "separate rebuild required")
        other, details, hashes, clean = inventory(build, rebuilt, rebuild=True)
        compare_files(original, other)
        require(package == details, "different package metadata")
        report.update(mode="rebuild", rebuilt=hashes, prior_gallery=False, build_environment_equal=environment == clean,
                      build_environment_sha256=sha256("\n".join(clean).encode()).hexdigest())
    if installed:
        real, checks = installed_inventory(build, original)
        compare_files(original, real)
        report.update(mode="installed", pacman=checks)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="trusted BUILD.json")
    parser.add_argument("packages", type=Path, help="original 13 packages")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--installed", action="store_true", help="verify dedicated guest files and pacman database")
    group.add_argument("--rebuild", type=Path, help="independently rebuilt packages, without Gallery installed")
    args = parser.parse_args()
    result = verify(json.loads(args.build.read_bytes()), args.packages, args.rebuild, args.installed)
    print(json.dumps(result, sort_keys=True, indent=2))
