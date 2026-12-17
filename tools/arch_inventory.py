"""Capture only verified installed Gallery files on a dedicated Arch machine.

This uses a second reader (GNU tar) in addition to pacman and the descriptor-based
checks in payloads.py. No extraction, signing or package transaction takes place.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from arch_rebuild import LOCK, save, sha
from payloads import NAMES, command, require, safe_name, verify


def snapshot():
    require(not LOCK.exists(), "busy package manager")
    installed = command("pacman", "-Q")
    packages = [row for row in installed if row.startswith(("sky-gallery ", "sky-gallery-"))]
    return dict(boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                inventory=hashlib.sha256("\n".join(installed).encode()).hexdigest(),
                pacman_log=sha(Path("/var/log/pacman.log")), uid=os.getuid(), packages=packages)


def capture(proof, approved, packages, out):
    require(os.getuid() == os.geteuid() == 1000 and os.getenv("GALLERY_TEST_GUEST") == "dedicated"
            and os.uname().nodename == "gallery-lab" and Path("/etc/arch-release").is_file()
            and command("systemd-detect-virt") == ["qemu"], "only the private Arch test guest")
    home = Path.home()
    require(home.resolve() == home and out.parent == home/"runs" and out.resolve() == out
            and re.fullmatch("installed-real-[0-9a-z-]+", out.name) and not out.exists()
            and not out.is_symlink() and packages.resolve() == packages and packages.is_relative_to(home)
            and proof.resolve() == proof and proof.is_relative_to(home) and proof.is_file()
            and 0 < proof.stat().st_size <= 256*1024 and sha(proof) == approved, "private pinned inputs required")
    build = json.loads(proof.read_bytes())
    before = snapshot()
    require(before["packages"] == [name+" "+build["version"] for name in NAMES], "different installed versions")
    report = verify(build, packages, installed=True)
    names = sorted(name for group in report["files"].values() for name in group)
    require(len(set(names)) == len(names) == report["file_count"] and all(map(safe_name, names)),
            "overlapping or unexpected files")
    out.mkdir(mode=0o700)
    save(out/"before.json", before)
    save(out/"verified.json", report)
    save(out/"owners.json", {key: command("pacman", "-Qql", key) for key in NAMES})
    with (out/"capture.tar").open("xb") as stream:
        sp.run(["/usr/bin/tar", "--create", "--file=-", "--format=ustar", "--no-recursion",
                "--numeric-owner", "--", *names], cwd="/", env={"LC_ALL": "C", "PATH": "/usr/bin"},
               stdin=sp.DEVNULL, stdout=stream, timeout=30, check=True)
    require(sha(proof) == approved and verify(build, packages, installed=True) == report,
            "installation changed during second read")
    after = snapshot()
    require(before == after and not LOCK.exists(), "unexpected system change")
    checks = {name: sha(out/name) for name in ("verified.json", "owners.json", "before.json", "capture.tar")}
    save(out/"after.json", dict(system=after, proof=approved, files=checks, status=0))
    print(f"{len(NAMES)} installed packages and {len(names)} files captured, no package transaction.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("proof", type=Path)
    p.add_argument("approved", help="independently verified SHA-256 of BUILD.json")
    p.add_argument("packages", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    capture(args.proof, args.approved, args.packages, args.out)
