"""Rehearse signed Gallery-only upgrades, rollback and removal in the dedicated guest."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import time

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from arch_faults import LAB, LOCK, read, require
from bench_support import private_seat
from samples import generate

CORE = "sky-gallery"
RASTER = "sky-gallery-raster"
PACKAGES = [CORE, *(CORE+"-"+key for key in
             "archives design editor extra hdr library metadata modern pages raster raw video".split())]
DESKTOP = Path("/usr/share/applications/io.github.DoubleO0O.SkyGallery.desktop")
SOURCE = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT")
BINARY = Path("/usr/bin/sky-gallery")
PHASES = ("original", "rollback", "upgrade", "remove", "core", "minimum", "reinstall")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_inputs(build):
    folder = Path.home()/"gallery-repos"/("build-"+build)
    archive = Path.home()/"builds"/folder.name
    require(not folder.is_symlink() and folder.resolve().parent == LAB.parent, "package folder")
    version = "0.1.0-"+build
    source = (archive/"SOURCE_COMMIT").read_text().strip()
    require(re.fullmatch("[a-f0-9]{40}", source), "source identity")
    names = {f"{p}-{version}-x86_64.pkg.tar.zst" for p in PACKAGES}
    checksums = {k: v for v, k in (line.split() for line in (archive/"packages.sha256").read_text().splitlines())}
    require(names == checksums.keys() == {p.name for p in folder.glob("*.pkg.tar.zst")}, "package allowlist")
    files, digests = {}, {}
    for package in PACKAGES:
        path = folder/f"{package}-{version}-x86_64.pkg.tar.zst"
        sig = path.with_name(path.name+".sig")
        require(not path.is_symlink() and not sig.is_symlink() and sig.is_file() and
                sha(path) == checksums[path.name] == sha(archive/path.name), "artifact check")
        sp.run(["gpgv", "--keyring", "/etc/pacman.d/gnupg/pubring.gpg", sig, path],
               check=True, timeout=15, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        require(read("pacman", "-Qp", path) == f"{package} {version}", "package metadata")
        files[package], digests[package] = path, checksums[path.name]
    return dict(version=version, source=source, packages=digests), files


def inventory():
    rows = read("pacman", "-Q").splitlines()
    selected = dict(row.split() for row in rows if row.split()[0] in PACKAGES)
    others = [row for row in rows if row.split()[0] not in PACKAGES]
    return selected, hashlib.sha256("\n".join(others).encode()).hexdigest()


def mime():
    return {k: read("xdg-mime", "query", "default", k) for k in ("image/png", "image/jpeg", "inode/directory")}


def snapshot(root):
    config = root/"profile/XDG_CONFIG_HOME/sky-gallery/settings.json"
    data = root/"profile/XDG_DATA_HOME/sky-gallery/library.sqlite3"
    return dict(settings=sha(config), library=sha(data),
                originals=[sha(root/"sources"/x) for x in ("01 云海 #1.png", "02 山谷 (青).png")])


def run(root, current, previous):
    require(int(previous) < int(current) and LAB.resolve() == LAB.parent/("build-"+current), "active mirror")
    builds, packages = {}, {}
    for build in (current, previous):
        builds[build], packages[build] = verify_inputs(build)
    require(builds[current]["source"] != builds[previous]["source"], "two actual builds required")
    selected, other = inventory()
    require(selected == dict.fromkeys(PACKAGES, builds[current]["version"]) and not LOCK.exists(), "busy or mixed")
    root.mkdir(mode=0o700)
    refs = generate(root/"sources")
    config = Path(os.environ["XDG_CONFIG_HOME"])
    require(config.parent == root.parent and not (config/"mimeapps.list").exists(), "non-private profile")
    (config/"mimeapps.list").write_text("[Default Applications]\nimage/png=imv.desktop\nimage/jpeg=imv.desktop\n")
    initial = mime()
    require(initial["image/png"] == initial["image/jpeg"] == "imv.desktop", "independent image viewer")
    baseline = None
    events = []

    def record(event, **details):
        events.append(dict(event=event, **details))
        (root/"events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2))
        print(event, details.get("version", ""), details.get("count", ""), flush=True)

    record("input", current=current, previous=previous, builds=builds, other=other, mime=initial,
           originals=[r["sha256"] for r in refs])
    for phase in PHASES:
        require(not LOCK.exists() and inventory() == (selected, other), "unexpected concurrent modification")
        target = previous if phase == "rollback" else current
        version = builds[target]["version"]
        names = {"remove": [], "core": [CORE], "minimum": [CORE, RASTER]}.get(phase, PACKAGES)
        if phase != "original":
            require(snapshot(root) == baseline, "user files changed between phases")
            if phase == "remove":
                operation = ["-R", "--", *PACKAGES]
            else:
                requested = [RASTER] if phase == "minimum" else names
                operation = ["-U", "--", *(packages[target][name] for name in requested)]
            # The input directories are private to the test account. All 26
            # archives passed digest, detached signature and package-ID checks.
            with (root/(phase+".log")).open("xb") as output:
                sp.run(["sudo", "-n", "pacman", "--noconfirm", "--noprogressbar", *operation],
                       stdout=output, stderr=sp.STDOUT, timeout=240, check=True)
            require(snapshot(root) == baseline, "system operation changed user data")
        selected, untouched = inventory()
        require(selected == dict.fromkeys(names, version) and other == untouched and not LOCK.exists(),
                "wrong package set")
        require(mime() == initial, "default app changed")
        if not names:
            require(not any(p.exists() for p in (DESKTOP, SOURCE, BINARY)), "uninstalled files remain")
        else:
            require(SOURCE.read_text().strip() == builds[target]["source"] and DESKTOP.is_file(), "installed source")
            require(read("pacman", "-Qkk", *names).count("0 altered files") == len(names), "package integrity")
            if phase == "core":
                hidden_pillow(root, root/"sources"/refs[0]["name"])
            sp.run([sys.executable, "-B", HERE.with_name("lifecycle_journey.py"), root, phase, phase],
                   check=True, timeout=175)
            # SQLite may checkpoint on a clean exit. Check logical marks in
            # each fresh process and byte equality across the transaction.
            if phase not in ("core", "minimum"):
                after = snapshot(root)
                if baseline:
                    require(after["originals"] == baseline["originals"] and after["settings"] == baseline["settings"],
                            "launch changed preferences or originals")
                baseline = after
        require(snapshot(root) == baseline, "unexpected change")
        record(phase, count=len(names), version=version if names else "", packages=selected, other=untouched,
               mime=mime(), data=baseline, intact=True)
    record("finished", status=0)


def hidden_pillow(root, path):
    from PIL import Image
    site = Path(Image.__file__).resolve().parent
    require(site.name == "PIL" and site.parent.name == "site-packages" and site.is_relative_to("/usr/lib"),
            "unexpected dependency location")
    env = dict(os.environ, XDG_CONFIG_HOME=str(root/"no-codecs"), GTK_A11Y="none")
    cmd = ["bwrap", "--die-with-parent", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
           "--tmpfs", str(site), "--bind", root, root, "--bind", os.environ["XDG_RUNTIME_DIR"],
           os.environ["XDG_RUNTIME_DIR"], "--", BINARY, "--", path]
    with (root/"core-no-pillow.log").open("xb") as log, sp.Popen(cmd, stdout=log, stderr=log, env=env) as proc:
        def focused():
            tree = json.loads(read("swaymsg", "-t", "get_tree", "-r"))
            pending = [tree]
            while pending:
                row = pending.pop()
                if row.get("focused") and row.get("app_id") == "io.github.DoubleO0O.SkyGallery":
                    return row.get("name", "").startswith("01 云海")
                pending.extend(row.get("nodes", [])+row.get("floating_nodes", []))
            return False
        try:
            deadline = time.monotonic()+25
            while not focused():
                require(proc.poll() is None and time.monotonic() < deadline, "core could not start without Pillow")
                time.sleep(.1)
            time.sleep(.3)
            sp.run(["grim", "-l", "1", root/"core-no-pillow.png"], check=True, timeout=8)
            sp.run(["wtype", "-s", "200", "-M", "ctrl", "-k", "w", "-m", "ctrl", "-s", "150"],
                   timeout=6, check=True)
            require(proc.wait(timeout=10) == 0, "unexpected exit")
        finally:
            if proc.poll() is None:
                proc.terminate()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("current")
    p.add_argument("previous")
    args = p.parse_args()
    root = args.root.resolve()
    require(private_seat()/"journey" == root and os.getuid() == 1000 and HERE.is_relative_to(Path.home()/"dev")
            and read("systemd-detect-virt") == "qemu" and Path("/etc/gallery-pacman.conf").is_file()
            and "SigLevel = Required TrustedOnly" in Path("/etc/pacman.conf").read_text()
            and re.fullmatch("[1-9][0-9]*", args.current) and re.fullmatch("[1-9][0-9]*", args.previous),
            "dedicated signed guest required")
    os.environ["LC_ALL"] = "C"
    run(root, args.current, args.previous)
