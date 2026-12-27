"""Stop at a real package boundary in the disposable guest and verify a later boot.

The operator separately powers off only the named lab VM after 'ready' succeeds.
No shutdown commands, package-lock manipulation or production repository changes.
"""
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
import arch_faults as lab
from arch_faults import require

BOOT = Path("/proc/sys/kernel/random/boot_id")


def save(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    parent = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


def prepare_profile(folder):
    for key in ("CACHE", "DATA", "CONFIG", "STATE"):
        name = f"XDG_{key}_HOME"
        os.environ[name] = str(folder/name)
    for key in list(os.environ):
        if key.lower().endswith("_proxy"):
            os.environ.pop(key)
    # GTK applies the environment locale again on startup. Preserve UTF-8
    # for the existing journal, sample names and Chinese recovery receipts.
    os.environ["LC_ALL"] = "C.UTF-8"


def boot():
    return BOOT.read_text().strip()


def identity():
    source, version, _, payload, checksum = lab.INFO
    return dict(source=source, version=version, size=len(payload), extra=checksum,
                index=hashlib.sha256(lab.DB.read_bytes()).hexdigest())


def all_packages():
    from gallery.formats import MODULES
    packages = ["sky-gallery", *(m.package for m in MODULES.values())]
    report = lab.read("pacman", "-Q", *packages)
    require(len(packages) == 13 and sorted(report.splitlines()) ==
            sorted(p+" "+lab.INFO[1] for p in packages), "unequal installed package versions")
    lab.verify_integrity(packages)
    return len(packages)


def start(folder, case):
    from gallery import settings
    from gallery.transactions import Control, resolve, cache_dir
    require(not lab.LOCK.exists() and lab.installed() == lab.INFO[1], "package manager busy or missing input")
    folder.mkdir(mode=0o700)
    settings.write({"formats": ["png", "qoi"], "features": [], "mode": "tab"})
    setup = dict(case=case, boot=boot(), build=identity(), packages=all_packages(),
                 images=lab.verify(), start=lab.count(), client=os.getpid())
    save(folder/"before.json", setup)
    lab.inventory().perform(resolve("extra", "remove"), Control(), lambda *_: None, lab.HELPER)
    require(not lab.installed() and lab.verify(False) == ["raster"], "missing clean baseline")

    def marker(stages, received, requests):
        require(stages[-1] == lab.CRASH[case] and not lab.LOCK.exists(), "unsafe hold")
        if case == 16:
            prefix = (cache_dir()/(lab.INFO[4]+".part")).read_bytes()
            require(0 < len(prefix) == received < setup["build"]["size"]
                    and prefix == lab.INFO[3][:received], "reported bytes do not survive")
        else:
            lab.wait_until(lambda: lab.count() == setup["start"]+1 and not lab.LOCK.exists()
                           and lab.installed() == lab.INFO[1], 60, "waiting for real package commit")
        require(lab.count() == setup["start"]+int(case != 16), "unexpected installation count")
        journal = lab.inventory().journal_path
        entry = json.loads(journal.read_text())
        require(entry["key"] == "extra" and entry["stage"] == stages[-1]
                and entry["previous"] == "" and entry["target"] == lab.INFO[1], "journal phase")
        marker = dict(boot=boot(), case=case, stages=stages, bytes=received, requests=requests,
                      journal=entry, commits=lab.count()-setup["start"], held=case != 15)
        save(folder/"holding.json", marker)
        print(json.dumps(marker, ensure_ascii=False), flush=True)

    if case == 15:
        proc = sp.run([sys.executable, "-IB", HERE, "client", folder, str(case)],
                      timeout=90, start_new_session=True)
        require(proc.returncode == 73, "client did not exit during commit")
        result = json.loads((folder/"interrupted.json").read_text())
        lab.wait_until(lambda: not lab.LOCK.exists() and lab.count() == setup["start"]+1, 60, "pacman active")
        marker(result["stages"], result["progress"][-1][0], result["requests"])
        return

    stages, requests = [], []

    def hold(stage, received, _rate):
        if not stages or stages[-1] != stage:
            stages.append(stage)
        if stage == lab.CRASH[case] and (case != 16 or received):
            marker(stages, received, requests)
            # Do not run a privileged action after an expired hold.
            time.sleep(900)
            os._exit(74)

    with lab.mirror(lab.INFO[3], case, requests) as url:
        plan = lab.make_plan(url)
        require(plan.download == setup["build"]["size"], "not a real transfer")
        lab.inventory().perform(plan, Control(), hold, lab.HELPER)
    raise RuntimeError("unreached hold")


def inspect(folder, case, *, rebooted):
    from gallery.transactions import cache_dir
    setup, mark = (json.loads((folder/name).read_text()) for name in ("before.json", "holding.json"))
    require(setup["case"] == mark["case"] == case and setup["boot"] == mark["boot"]
            and (boot() != mark["boot"]) == rebooted and setup["build"] == identity(), "boot or build")
    require(not lab.LOCK.exists() and lab.count() == setup["start"]+mark["commits"]
            and lab.installed() == ("" if case == 16 else lab.INFO[1]), "package state")
    require(json.loads(lab.inventory().journal_path.read_text()) == mark["journal"], "journal changed")
    if case == 16:
        prefix = (cache_dir()/(lab.INFO[4]+".part")).read_bytes()
        require(len(prefix) == mark["bytes"] and prefix == lab.INFO[3][:len(prefix)], "partial changed")
    if not rebooted and mark["held"]:
        os.kill(setup["client"], 0)
        require(str(HERE).encode() in Path(f"/proc/{setup['client']}/cmdline").read_bytes(), "wrong client")
    return setup, mark


if __name__ == "__main__":
    lab.guard()
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("start", "ready", "client", "verify"))
    p.add_argument("folder", type=Path)
    p.add_argument("case", type=int, choices=tuple(lab.CRASH))
    args = p.parse_args()
    root = args.folder.resolve()
    require(root.parent == Path.home()/"runs" and re.fullmatch("restart-[a-z0-9-]+", root.name)
            and not args.folder.is_symlink(), "private run directory")
    if args.action != "start":
        require(root.stat().st_uid == os.getuid() and not root.stat().st_mode & 0o077, "unsafe profile")
    sys.path.insert(0, str(lab.LIB))
    lab.INFO = lab.package_info()
    prepare_profile(root)
    if args.action == "start":
        start(root, args.case)
    elif args.action == "client":
        setup = json.loads((root/"before.json").read_text())
        require(args.case == setup["case"] == 15 and setup["boot"] == boot() and setup["build"] == identity()
                and setup["client"] == os.getppid() and not lab.LOCK.exists()
                and not lab.installed(), "unexpected client")
        lab.attempt(15, root)
        raise RuntimeError("client did not exit")
    elif args.action == "ready":
        inspect(root, args.case, rebooted=False)
        print("READY", args.case, boot(), flush=True)
    else:
        # Load and validate the installed registry before the GUI driver
        # exposes the source checkout for its sample generators.
        setup, mark = inspect(root, args.case, rebooted=True)
        from restart_journey import verify
        verify(root, setup, mark, boot())
        require(all_packages() == 13 and lab.count() == setup["start"]+1 and not lab.LOCK.exists()
                and not lab.inventory().journal_path.exists(), "unclear final state")
