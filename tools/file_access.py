"""Exercise installed overwrite permissions with independent POSIX ACL tools."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

from PIL import Image


def require(valid, message):
    if not valid:
        raise RuntimeError(message)


def command(*args):
    return subprocess.check_output(args, text=True, timeout=15, env={**os.environ, "LC_ALL": "C"}).strip()


def snapshot(path):
    data = path.stat()
    return dict(access=command("getfacl", "-cEnp", path).splitlines(),
                mode=stat.S_IMODE(data.st_mode), uid=data.st_uid, gid=data.st_gid,
                device=data.st_dev, inode=data.st_ino, sha256=sha256(path.read_bytes()).hexdigest())


def run(folder, installed):
    library = Path("/usr/lib/sky-gallery") if installed else Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(library))
    from gallery import storage
    from gallery.engine import binary, decode
    from gallery.edits import Edit, apply_edits

    require(os.getuid() not in (0, 65534) and (binary() == "/usr/bin/sky-gallery") == installed
            and Path(storage.__file__).resolve() == library/"gallery/storage.py", "unexpected application")
    stamp = None
    if installed:
        require(os.getenv("GALLERY_TEST_GUEST") == "dedicated" and os.uname().nodename == "gallery-lab"
                and os.getuid() == 1000 and folder.parent == Path.home()/"runs"
                and command("systemd-detect-virt") == "qemu", "dedicated guest required")
        stamp = dict(source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(),
                     version=command("pacman", "-Q", "sky-gallery").split()[1])
    folder.mkdir(mode=0o700)
    require(stat.S_IMODE(folder.stat().st_mode) == 0o700, "private test area required")
    picture = Image.new("RGB", (114, 76), (16, 105, 194))
    picture.paste((245, 164, 22), (4, 8, 33, 50))
    sample = folder/"original.png"
    picture.save(sample)
    report = dict(build=stamp, storage=sha256(Path(storage.__file__).read_bytes()).hexdigest(),
                  getfacl=command("getfacl", "--version"), setfacl=command("setfacl", "--version"),
                  private=stat.S_IMODE(folder.stat().st_mode), cases=[])
    for case in ("plain", "inherit", "deny", "both", "special"):
        area = folder/case
        area.mkdir(mode=0o700)
        path = area/"image.png"
        path.write_bytes(sample.read_bytes())
        path.chmod(0o2640 if case == "special" else 0o640)
        if case in ("deny", "both"):
            command("setfacl", "-m", "u:65534:---,g::r--,o::r--", path)
        if case in ("inherit", "both"):
            command("setfacl", "-m", "d:u::rwx,d:u:65534:r--,d:g::---,d:m::r--,d:o::---", area)
        defaults = command("getfacl", "-dcEnp", area).splitlines()
        before = snapshot(path)
        draft = apply_edits(decode(path), [Edit("rotate", (90,))])
        try:
            storage.export(path, path, draft, replace_source=True)
        except storage.SaveError as error:
            result = error.code
        else:
            result = "success"
        after = snapshot(path)
        row = dict(case=case, defaults=defaults, before=before, after=after, result=result)
        report["cases"].append(row)
        (folder/"events.json").write_text(json.dumps(report, indent=2))
        require(list(area.iterdir()) == [path] and all(before[k] == after[k]
                for k in ("access", "uid", "gid", "mode", "device")), "changed access or unexpected file")
        if case == "special":
            require(result == "WRITE-ACCESS" and before == after, "unsafe permission not refused")
        else:
            require(result == "success" and before["inode"] != after["inode"]
                    and decode(path).rgba == draft.rgba, "overwrite or restored pixels")
        print(case, result, "access intact", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    run(args.folder.resolve(), args.installed)
