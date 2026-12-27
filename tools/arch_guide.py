"""Follow the offline guide on a disposable, initially Gallery-free Arch test seat.

Only run after the clean build. Compare the printed instructions with a fixed
argument list. Never execute text from HTML, the manifest or the README.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess as sp
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from arch_rebuild import LOCK, MARKER, SKY, clean_packages, export_build, export_json, inputs, sha
from payloads import approved_bytes, command, installed_file, manifest, regular_bytes, require, safe_name, verify

CORE, RASTER = "sky-gallery", "sky-gallery-raster"
PAIR = [CORE, RASTER]
PROMPT = "请在“格式与组件”中启用 PNG，所需组件为“常规图像”"
SAMPLES = ("01 云海 #1.png", "02 山谷 (青).png")
COLORS = ((255, 226, 159), (232, 249, 221))
SOURCE = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT")
BINARY = Path("/usr/bin/sky-gallery")
ENTRY = Path("/usr/share/applications/io.github.DoubleO0O.SkyGallery.desktop")


def actions():
    return {"install": ("install", PAIR), "missing": ("detach", [CORE]), "repair": ("repair", PAIR),
            "rollback": ("install", PAIR), "upgrade": ("install", PAIR), "remove": ("remove", [])}


def commands(folder, build, *, prior=False, sums=None):
    def document(name):
        path = folder/name
        raw = regular_bytes(path) if sums is None else approved_bytes(path, sums[name])
        return raw.decode("utf-8")

    mapping = manifest(build)
    path = {name: "./packages/"+mapping[name] for name in PAIR}
    check = "sha256sum -c SHA256SUMS"
    recheck = "(cd packages && sha256sum -c packages.sha256)"
    listing = "pacman -Qq | grep -E '^sky-gallery(-|$)'"
    install = f"sudo pacman -U {path[CORE]} {path[RASTER]}"
    repair = "sudo pacman -U "+path[RASTER]
    launch = "sky-gallery -- './samples/01 云海 #1.png'"
    remove = "sudo pacman -R sky-gallery-raster sky-gallery"
    html = document("index.html")
    text = document("README.txt").partition("\n本批记录\n")[0]
    printed = re.findall(r"<pre><code[^>]*>(.*?)</code></pre>", html, re.S)
    plain = [line[4:] for line in text.splitlines() if line.startswith("    ")]
    # Only the original 25 rehearsal predates the local repair instructions.
    legacy = prior and build["version"] == "0.1.0-25"
    require(plain == [check, recheck, listing, install, launch, *([] if legacy else ["pacman -Q sky-gallery", repair]),
                      remove] and printed == [check+"\n"+recheck, install, launch, *([] if legacy else [repair]),
                                             listing, remove], "plain and HTML instructions must agree")
    return {key: shlex.split(value) for key, value in dict(
        install=install, detach="sudo pacman -R sky-gallery-raster", repair=repair, remove=remove, open=launch).items()}


def paired(current, old):
    manifest(current)
    manifest(old)
    versions = [b["version"].rsplit("-", 1) for b in (current, old)]
    require(versions[0][0] == versions[1][0] and int(versions[0][1]) > int(versions[1][1])
            and current["source"] != old["source"]
            and not set(current["packages"].values()).intersection(old["packages"].values()),
            "expected distinct Gallery releases")


def read_export(folder, approval, prior=False):
    initial = inputs(folder, approval)
    build = export_build(folder, initial)
    expected = verify(build, folder/"packages")
    require(expected == export_json(folder, initial, "PAYLOADS.json"), "incorrect payload inventory")
    controls = commands(folder, build, prior=prior, sums=initial)
    require({n for n in initial if n.startswith("samples/")} == {"samples/"+s for s in SAMPLES}, "sample folder")
    return build, controls, initial


def preflight(folder, approval, sums):
    require(inputs(folder, approval) == sums, "export contents changed")
    results = []
    for source, name in ((folder, "SHA256SUMS"), (folder/"packages", "packages.sha256")):
        check = sp.run(["/usr/bin/sha256sum", "-c", name], cwd=source, capture_output=True,
                       env={"LC_ALL": "C.UTF-8", "PATH": "/usr/bin"}, check=True, timeout=15)
        rows = check.stdout.decode().splitlines()
        expected = {p if source == folder else p.removeprefix("packages/") for p in sums
                    if source == folder or (p.startswith("packages/") and p.endswith(".pkg.tar.zst"))}
        # GNU coreutils 9.12 quotes the two sample paths. Compare complete
        # receipts for either version without unquoting arbitrary shell text.
        samples = {"samples/"+s for s in SAMPLES}
        plain = {n+": OK" for n in expected}
        quoted = {("'"+n+"'" if n in samples else n)+": OK" for n in expected}
        require(not check.stderr and len(rows) == len(expected) and set(rows) in (plain, quoted),
                "incomplete checksum check")
        results.append(len(rows))
    return results


def state():
    require(not LOCK.exists(), "package manager busy")
    rows = command("pacman", "-Q")
    selected = {name: ver for name, ver in (s.split(" ", 1) for s in rows) if SKY.fullmatch(name)}
    unrelated = [s for s in rows if s.split(" ", 1)[0] not in selected]
    mime = {kind: sp.check_output(["/usr/bin/xdg-mime", "query", "default", kind],
            timeout=10, text=True).strip() for kind in ("image/png", "image/jpeg")}
    require(set(mime.values()) == {"imv.desktop"}, "default viewer changed")
    return selected, hashlib.sha256("\n".join(unrelated).encode()).hexdigest(), mime


def guard(out, folders):
    home = Path.home()
    require(os.getenv("GALLERY_TEST_GUEST") == "dedicated" and os.getenv("GALLERY_RUN")
            and os.getuid() == os.geteuid() == 1000 and not out.exists()
            and not out.is_symlink() and home.resolve() == home and HERE.is_relative_to(home/"dev")
            and Path("/etc/arch-release").is_file() and command("systemd-detect-virt") == ["qemu"]
            and MARKER.is_file() and not MARKER.is_symlink() and MARKER.stat().st_uid == 0
            and not MARKER.stat().st_mode & 0o022 and re.fullmatch("sg-clean-[0-9a-z-]+", MARKER.read_text().strip()),
            "requires the dedicated clean Arch guest and a new private seat")
    from bench_support import private_seat
    require(private_seat()/"journey" == out, "wrong evidence directory")
    require(all(f.resolve() == f and f.parent == home and f.stat().st_uid == os.getuid()
                and not f.stat().st_mode & 0o077 for f in folders) and not folders[0].samefile(folders[1]),
            "private home copies required")
    local = command("pacman-conf", "LocalFileSigLevel")
    require(not LOCK.exists() and not any(os.path.lexists(p) for p in (BINARY, ENTRY, SOURCE, "/usr/lib/sky-gallery"))
            and "PackageRequired" in command("pacman-conf", "SigLevel")
            and any(s in local for s in ("PackageOptional", "PackageRequired"))
            and not {"PackageNever", "PackageTrustAll"}.intersection(local), "unclean system or signing policy")
    config = Path(os.environ["XDG_CONFIG_HOME"])
    require(config.parent == out.parent and not list(config.glob("sky-gallery*")), "fresh private preferences required")
    with (config/"mimeapps.list").open("x") as stream:
        stream.write("[Default Applications]\nimage/png=imv.desktop\nimage/jpeg=imv.desktop\n")


def package_inputs(args, folder, sums):
    if args[2] == "-U":
        for name in args[3:]:
            require(re.fullmatch(r"\./packages/sky-gallery(?:-raster)?-[\d.]+-\d+-x86_64\.pkg\.tar\.zst", name),
                    "unexpected local package")
            approved_bytes(folder/name, sums[name[2:]])


def installed_payloads(root, files, names):
    """Check each installed byte and mode before the first launch at this stage."""
    require(set(names) <= set(PAIR) and all(files.get(n) for n in names), "missing installation record")
    for package in names:
        for name, expected in files[package].items():
            path = root/name
            require(safe_name(name) and path.resolve() == path and installed_file(path) == expected,
                    "installed payload differs")


def operation(phase, args, folder, version, out, sums):
    require(args[:2] == ["sudo", "pacman"] and args[2] in ("-U", "-R"), "unexpected operation")
    specific = [RASTER] if phase in ("missing", "repair") else PAIR
    package_inputs(args, folder, sums)
    preview = sp.run(["/usr/bin/pacman", args[2], "--print", "--print-format", "%n %v", "--noconfirm",
                      "--", *args[3:]], cwd=folder, capture_output=True, timeout=45, check=True)
    plan = preview.stdout.decode().splitlines()
    require(sorted(plan) == [n+" "+version for n in specific] and not LOCK.exists(), "transaction scope changed")
    package_inputs(args, folder, sums)
    with (out/(phase+".log")).open("xb") as log:
        sp.run(["/usr/bin/sudo", "-n", "/usr/bin/pacman", "--noconfirm", "--noprogressbar", args[2],
                "--", *args[3:]], cwd=folder, timeout=180, stdin=sp.DEVNULL, stdout=log, stderr=sp.STDOUT,
               check=True)
    return plan


def run(out, current, approval, previous, older):
    guard(out, (current, previous))
    os.environ.update(PATH="/usr/bin", LC_ALL="C")
    batch = read_export(current, approval)
    prior = read_export(previous, older, prior=True)
    paired(batch[0], prior[0])
    inventory = command("pacman", "-Q")
    deps = clean_packages(inventory, batch[0]["dependencies"])
    selected, others, mime = state()
    require(not selected, "pre-existing Sky installation")
    out.mkdir(mode=0o700)
    start = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    events = []

    def record(event, **fields):
        events.append(dict(event=event, time=time.monotonic_ns(), **fields))
        (out/"events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2))
        print(event, flush=True)

    record("start", uid=os.getuid(), boot=start, guest=MARKER.read_text().strip(), current=approval, previous=older,
           selected=selected, unrelated=others, mime=mime, dependencies=deps, packages=inventory,
           signatures=command("pacman-conf", "SigLevel"), local=command("pacman-conf", "LocalFileSigLevel"))
    for phase, (key, names) in actions().items():
        rollback = phase == "rollback"
        (build, plan, sums), folder, pin = (prior, previous, older) if rollback else (batch, current, approval)
        checks = preflight(folder, pin, sums)
        version, source = build["version"], build["source"]
        require(state() == (selected, others, mime), "intervening system change")
        if phase == "repair":
            require(command("pacman", "-Q", CORE) == [CORE+" "+version], "different installed core")
        printed = operation(phase, plan[key], folder, version, out, sums)
        selected = dict.fromkeys(names, version)
        require(state() == (selected, others, mime), "unexpected package or association change")
        if names:
            installed_payloads(Path("/"), export_json(folder, sums, "PAYLOADS.json")["files"], names)
            require(SOURCE.read_text().strip() == source and ENTRY.is_file() and
                    "Exec=sky-gallery -- %F" in ENTRY.read_text().splitlines(), "different installed program")
            integrity = command("pacman", "-Qkk", *names)
            require(len(integrity) == len(names)
                    and all(s.endswith(", 0 altered files") for s in integrity), "installed integrity")
            from guide_journey import view
            page = view(out, phase, folder, plan["open"])
        else:
            require(not any(os.path.lexists(p) for p in (BINARY, ENTRY, SOURCE, "/usr/lib/sky-gallery")),
                    "remaining application")
            page, integrity = None, []
        require(state() == (selected, others, mime) and inputs(folder, pin) == sums,
                "viewer changed package or source files")
        record(phase, source=source, manifest=pin, checked=checks, command=plan[key], preview=printed, version=version,
               installed=selected, unrelated=others, mime=mime, integrity=integrity, desktop=page,
               transaction=sha(out/(phase+".log")))
    require(Path("/proc/sys/kernel/random/boot_id").read_text().strip() == start
            and command("pacman", "-Q") == inventory and inputs(current, approval) == batch[2]
            and inputs(previous, older) == prior[2], "final system or input changed")
    record("finished", status=0, boot=start, originals=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("current", type=Path)
    p.add_argument("approval")
    p.add_argument("previous", type=Path)
    p.add_argument("older")
    a = p.parse_args()
    run(a.out, a.current, a.approval, a.previous, a.older)
