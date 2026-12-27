"""Exchange generated images while a separate writer owns an open original.

The two hooks only schedule the other process, after a real digest or a
successful renameat2. Neither fabricates a syscall result or a save error.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import select
import subprocess
import sys
from unittest.mock import patch

from PIL import Image

CASES = ("held", "displaced", "published", "copy")
WRITER = """
import hashlib, json, os, sys
from pathlib import Path

case = sys.argv[1]
source = Path("current.png")
foreign = Path("../second.png").read_bytes()
def sha(data):
    return hashlib.sha256(data).hexdigest()
with source.open("r+b", buffering=0) as held:
    original = os.fstat(held.fileno())
    print("ready", flush=True)
    if sys.stdin.buffer.read() != b"proceed":
        sys.exit(2)
    path = Path("copy.png") if case == "copy" else source
    before = path.stat()
    same = os.path.samestat(original, before)
    if same:
        raise RuntimeError("no published file")
    prior = path.read_bytes()
    if case == "held":
        held.write(foreign)
        held.truncate()
        os.fsync(held.fileno())
        after = os.pread(held.fileno(), len(foreign), 0)
    elif case == "displaced":
        temporary, = Path.cwd().glob(".sky-gallery-*.part")
        if not os.path.samestat(temporary.lstat(), original):
            raise RuntimeError("not the original")
        temporary.rename("moved.png")
        with temporary.open("xb") as out:
            out.write(foreign)
        after = temporary.read_bytes()
    elif case == "published":
        path.write_bytes(foreign)
        after = path.read_bytes()
    elif case == "copy":
        path.write_bytes(bytes([prior[0] ^ 1])+prior[1:])
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        after = path.read_bytes()
    else:
        raise RuntimeError("case")
    print(json.dumps(dict(case=case, pid=os.getpid(), before=sha(prior), after=sha(after),
          bytes_before=len(prior), bytes_after=len(after), distinct=not same,
          mtime_unchanged=before.st_mtime_ns == path.stat().st_mtime_ns)), flush=True)
"""


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exercise(base, case):
    from gallery import storage
    from gallery.edits import Edit, apply_edits
    from gallery.engine import decode

    folder = base/case
    folder.mkdir(mode=0o700)
    current = folder/"current.png"
    current.write_bytes((base/"first.png").read_bytes())
    first = current.stat()
    draft = apply_edits(decode(current), [Edit("rotate", (90,))])
    overwrite = case != "copy"
    target = current if overwrite else folder/"copy.png"
    marker = "original-read" if overwrite else "output-moved"
    writer = []

    with subprocess.Popen([sys.executable, "-IB", "-c", WRITER, case], cwd=folder,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        try:
            require(select.select([child.stdout], [], [], 12)[0] and child.stdout.readline() == b"ready\n",
                    "second process did not open the original")

            def intervene():
                require(not writer and child.poll() is None, "second write repeated")
                data, _ = child.communicate(input=b"proceed", timeout=15)
                require(child.returncode == 0, "second process did not finish")
                reply = json.loads(data)
                require(reply["pid"] == child.pid != os.getpid() and reply["case"] == case
                        and reply["distinct"], "writer receipt")
                writer.append(reply)

            real_digest = hashlib.file_digest

            def measured(stream, *args, **kwargs):
                result = real_digest(stream, *args, **kwargs)
                if (not writer and os.path.samestat(first, os.fstat(stream.fileno()))
                        and not os.path.samestat(current.stat(), first)):
                    intervene()
                return result

            real_move = storage._rename

            def moved(*args, **kwargs):
                real_move(*args, **kwargs)
                intervene()

            barrier = (patch.object(hashlib, "file_digest", measured) if overwrite
                       else patch.object(storage, "_rename", moved))
            with barrier:
                try:
                    storage.export(current, target, draft, replace_source=overwrite)
                except storage.SaveError as error:
                    code = error.code
                else:
                    code = "success"
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    require(len(writer) == 1, "missed writer")
    names = {p.name: digest(p) for p in folder.iterdir() if p.is_file() and not p.is_symlink()}
    return dict(case=case, barrier=marker, error=code, writer=writer[0], files=names)


def run(folder, installed):
    library = Path("/usr/lib/sky-gallery") if installed else Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(library))
    from gallery import storage
    from gallery.engine import binary
    require(os.getuid() != 0 and Path(storage.__file__).resolve() == library/"gallery/storage.py"
            and (binary() == "/usr/bin/sky-gallery") == installed, "unexpected application")
    stamp = None
    if installed:
        require(os.getenv("GALLERY_TEST_GUEST") == "dedicated" and os.uname().nodename == "gallery-lab"
                and folder.parent == Path.home()/"runs" and os.getuid() == 1000
                and subprocess.check_output(["systemd-detect-virt"], text=True).strip() == "qemu",
                "dedicated test machine required")
        stamp = dict(source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(),
                     version=subprocess.check_output(["pacman", "-Q", "sky-gallery"], text=True).split()[1])
    folder.mkdir(mode=0o700)
    first = Image.new("RGB", (317, 197), (26, 90, 153))
    first.paste((225, 193, 42), (8, 9, 22, 81))
    first.save(folder/"first.png")
    Image.new("RGB", (187, 131), (77, 154, 63)).save(folder/"second.png")
    report = dict(build=stamp, controller=os.getpid(), storage=digest(Path(storage.__file__)),
                  originals=[digest(folder/n) for n in ("first.png", "second.png")], cases=[])
    for case in CASES:
        result = exercise(folder, case)
        report["cases"].append(result)
        (folder/"events.json").write_text(json.dumps(report, indent=2))
        print(case, result["error"], flush=True)
    require([r["error"] for r in report["cases"]] == ["WRITE-CHANGED"] + ["WRITE-CONFLICT"]*3,
            "unexpected save result")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--installed", action="store_true")
    args = p.parse_args()
    run(args.folder.resolve(), args.installed)
