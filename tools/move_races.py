"""Move generated pictures while other processes replace names or edit them.

The barriers determine when a second process acts. The storage calls, desktop
permission check, recovery records, directory sync and rollback are real.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
from unittest.mock import patch

from PIL import Image


CASES = ("rename-swap", "rename-blocked", "rename-read", "rename-sync", "rename-folder",
         "trash-swap", "trash-blocked")
WRITER = """
import hashlib, json, os, sys
from pathlib import Path

phase = sys.argv[1]
current, target = Path("photo.png"), Path("batch-001.png")
other = Path("../second.png").read_bytes()
newest = Path("../third.png").read_bytes()
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def create(path, data):
    with path.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
if phase in ("before", "read"):
    path = current if phase == "before" else target
    initial = digest(path)
    path.rename("moved.png")
    create(path, other)
    assert digest(Path("moved.png")) == initial
elif phase == "occupied":
    initial = None
    path = current
    create(path, newest)
elif phase == "sync":
    path = target
    initial = digest(path)
    with path.open("r+b") as out:
        out.write(other)
        out.truncate()
        out.flush()
        os.fsync(out.fileno())
elif phase == "folder":
    initial = digest(target)
    folder = Path.cwd()
    folder.rename(folder.with_name("detached"))
    folder.mkdir(mode=0o700)
    path = folder/current
    create(path, other)
    create(folder/target, newest)
else:
    raise RuntimeError(phase)
print(json.dumps(dict(phase=phase, pid=os.getpid(), initial=initial, after=digest(path))))
"""


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_one(base, case):
    from gallery import storage

    folder = base/case
    folder.mkdir(mode=0o700)
    current, target = folder/"photo.png", folder/"batch-001.png"
    current.write_bytes((base/"first.png").read_bytes())
    row, = storage.batch_plan([current], None, "batch-")
    require(row.target == target and not row.conflict, "invalid initial plan")
    records = []

    def run(phase):
        process = sp.run([sys.executable, "-IB", "-c", WRITER, phase], cwd=folder,
                         capture_output=True, text=True, check=True, timeout=12)
        result = json.loads(process.stdout)
        require(result["pid"] != os.getpid() and result["phase"] == phase, "writer identity")
        records.append(result)

    move, read, sync = storage._rename, storage._hash, storage._sync_dir

    def moving(*args, **kwargs):
        if records or not case.endswith(("-swap", "-blocked")):
            return move(*args, **kwargs)
        run("before")
        move(*args, **kwargs)
        if case.endswith("-blocked"):
            run("occupied")

    def reading(fd):
        digest = read(fd)
        if case == "rename-read" and not records and target.exists():
            run("read")
        return digest

    def syncing(directory):
        sync(directory)
        if case in ("rename-sync", "rename-folder") and not records and target.exists():
            run(case.split("-")[1])

    with (patch.object(storage, "_rename", moving), patch.object(storage, "_hash", reading),
          patch.object(storage, "_sync_dir", syncing)):
        if case.startswith("trash-"):
            try:
                storage.checked_trash(current, row.expected)
            except storage.SaveError as error:
                code = error.code
            else:
                code = "unexpected success"
        else:
            outcome, = storage.process_batch([row], "rename")
            require(outcome.status == "失败" and not outcome.stamp, "false successful rename")
            code = outcome.code
    require(records, "missed real intervention")
    files = {p.name: sha(p) for p in folder.iterdir()}
    return dict(case=case, code=code, writers=records, files=files)


def run(base, installed):
    library = Path("/usr/lib/sky-gallery") if installed else Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(library))
    from gallery import storage, trash
    from gallery.engine import binary
    require(os.getuid() == os.geteuid() != 0 and (binary() == "/usr/bin/sky-gallery") == installed
            and all(Path(module.__file__).resolve() == library/"gallery"/(name+".py")
                    for module, name in ((storage, "storage"), (trash, "trash"))), "wrong application")
    stamp = None
    if installed:
        require(os.environ.get("GALLERY_TEST_GUEST") == "dedicated" and os.uname().nodename == "gallery-lab"
                and os.getuid() == 1000 and base.parent == Path.home()/"runs" and base.resolve() == base
                and re.fullmatch("move-real-[0-9a-z-]+", base.name)
                and sp.check_output(["systemd-detect-virt"], text=True).strip() == "qemu",
                "private Arch guest required")
        stamp = dict(source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(),
                     version=sp.check_output(["pacman", "-Q", "sky-gallery"], text=True).split()[1])
    base.mkdir(mode=0o700)
    (base/"profile").mkdir(mode=0o700)
    os.environ.update(HOME=str(base), XDG_DATA_HOME=str(base/"profile"))
    hashes = []
    for n, label in enumerate(("first", "second", "third")):
        image = Image.new("RGB", (135+7*n, 83+3*n), (50, 50+60*n, 150))
        image.paste((236, 75, 63), (9+n, 3, 30+n, 44))
        output = base/(label+".png")
        image.save(output)
        hashes.append(sha(output))
    report = dict(build=stamp, controller=os.getpid(), inputs=hashes,
                  modules={name: sha(library/"gallery"/name) for name in ("storage.py", "trash.py")}, cases=[])
    for case in CASES:
        result = check_one(base, case)
        report["cases"].append(result)
        (base/"events.json").write_text(json.dumps(report, indent=2))
        print(case, result["code"], flush=True)
    require([e["code"] for e in report["cases"]] ==
            ["WRITE-CHANGED", "WRITE-MOVE-CONFLICT", "WRITE-MOVE-CONFLICT", "WRITE-CHANGED",
             "WRITE-CHANGED", "WRITE-CHANGED", "WRITE-TRASH-CONFLICT"], "unexpected conflict result")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    run(args.folder.absolute(), args.installed)
