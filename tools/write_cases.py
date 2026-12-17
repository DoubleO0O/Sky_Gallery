"""Storage failures under the dedicated Arch service's private mounts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
from unittest.mock import patch

from PIL import Image


def check(ok, step):
    if not ok:
        raise RuntimeError(step)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def exercise(root, installed):
    directory = Path("/usr/lib/sky-gallery") if installed else Path.cwd()
    sys.path.insert(0, str(directory))
    from gallery.engine import binary, decode
    from gallery import storage
    from gallery.storage import SaveError, checked_trash, export
    check((binary() == "/usr/bin/sky-gallery") == installed and
          Path(storage.__file__).resolve().parent == directory/"gallery", "unexpected worker or storage module")
    root.mkdir(mode=0o700)
    data = root/"profile"
    data.mkdir()
    os.environ.update(XDG_DATA_HOME=str(data), HOME=str(root))
    source = root/"不可丢失.png"
    Image.effect_noise((1200, 1000), 93).convert("RGB").save(source)
    original = digest(source)
    frame = decode(source, kind="png")
    records = []
    stamp = {}
    if installed:
        stamp["source"] = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip()
        stamp["version"] = sp.check_output(["pacman", "-Q", "sky-gallery"], text=True).split()[1]

    def record(case, **detail):
        row = dict(case=case, sha256=original, **detail)
        records.append(row)
        (root/"events.json").write_text(json.dumps(dict(build=stamp, events=records), indent=2))
        print(json.dumps(row), flush=True)

    def refuse(case, code, action):
        try:
            action()
        except SaveError as error:
            check(error.code == code, case+" unexpected result "+error.code)
            check(digest(source) == original, "original changed")
            record(case, code=error.code, unchanged=True)
        else:
            raise AssertionError("unexpected success "+case)

    size = shutil.disk_usage("/tmp").total
    check(size == 256 * 1024 and source.stat().st_size > size and os.statvfs("/mnt").f_flag & os.ST_RDONLY,
          "mount setup")
    record("initial", capacity=size, readonly=True, uid=os.getuid(), bytes=source.stat().st_size)
    for dest, expected in [(Path("/mnt/result.png"), "WRITE-READONLY"),
                           (Path("/tmp/result.png"), "WRITE-SPACE")]:
        refuse(expected, expected, lambda: export(source, dest, frame))
        check(not dest.exists() and not list(dest.parent.glob(".sky-gallery-*")), "incomplete output")

    encode = storage._encode

    def broken(stream, *args):
        encode(stream, *args)
        stream.truncate(6)
        temporary, = root.glob(".sky-gallery-*.part")
        check(os.path.samestat(temporary.stat(), os.fstat(stream.fileno())), "different temporary directory")

    target = root/"验证.png"
    with patch.object(storage, "_encode", broken):
        refuse("readback", "WRITE-VERIFY", lambda: export(source, target, frame))
    check(not target.exists() and not list(root.glob(".sky-gallery-*")), "invalid output committed")
    other = root/"旁观文件.png"
    other.write_bytes(source.read_bytes())
    target.symlink_to(other)
    refuse("link-target", "WRITE-EXISTS", lambda: export(source, target, frame))
    check(target.is_symlink() and digest(other) == original, "target link affected unrelated content")
    link = root/"输入链接.png"
    link.symlink_to(source)
    refuse("link-source", "WRITE-UNSAFE", lambda: export(link, root/"wrong.png", frame))
    check(link.is_symlink() and not (root/"wrong.png").exists(), "source link followed")

    # Terminate only this disposable writer after it verifies the temporary
    # image and before a requested exchange with its original. No signal is
    # directed at the desktop, helper or package manager.
    program = """
from pathlib import Path
import os, sys
sys.path.insert(0, sys.argv[1])
from gallery.engine import decode
from gallery.edits import Edit, apply_edits
from gallery.storage import export
path = Path(sys.argv[2])
draft = apply_edits(decode(path, kind='png'), [Edit('rotate', (90,))])
export(path, path, draft, replace_source=True, before_commit=lambda: os._exit(17))
"""
    child = sp.run([sys.executable, "-IB", "-c", program, directory, source], timeout=90)
    check(child.returncode == 17 and digest(source) == original, "interruption damaged original")
    leftover, = root.glob(".sky-gallery-*.part")
    recovered = decode(leftover, kind="png")
    check((recovered.width, recovered.height) == (1000, 1200), "residual is not the intended export")
    record("interrupted", exit=17, unchanged=True, residual=digest(leftover), rotated=[1000, 1200])

    # A regular file at the user's would-be Trash directory makes trash
    # unavailable without touching any system-wide location.
    barrier = data/"Trash"
    barrier.write_bytes(b"occupied")
    refuse("trash-unavailable", "WRITE-TRASH", lambda: checked_trash(source, frame.identity))
    check(barrier.read_bytes() == b"occupied", "existing entry replaced")
    barrier.rename(data/"saved-barrier")
    checked_trash(source, frame.identity)
    saved = data/"Trash/files"/source.name
    info = data/"Trash/info"/(source.name+".trashinfo")
    check(not source.exists() and digest(saved) == original and info.is_file(), "no recoverable trash entry")
    record("trash", recoverable=True, metadata=digest(info), original=source.name,
           inode_preserved=os.path.samestat(saved.stat(), saved.lstat()) and
           (saved.stat().st_dev, saved.stat().st_ino) == frame.identity[:2])
    record("finished", status=0)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--installed", action="store_true")
    p.add_argument("--outer-mount", type=int, required=True)
    args = p.parse_args()
    path = args.root.resolve()
    check(os.uname().nodename == "gallery-lab" and os.getuid() == 1000
          and sp.check_output(["systemd-detect-virt"], text=True).strip() == "qemu"
          and Path("/etc/gallery-pacman.conf").is_file() and path.parent == Path.home()/"runs"
          and Path.cwd().is_relative_to(Path.home()/"dev")
          and os.stat("/proc/self/ns/mnt").st_ino != args.outer_mount
          and os.path.ismount("/tmp") and os.path.ismount("/mnt"), "dedicated private service required")
    exercise(path, args.installed)
