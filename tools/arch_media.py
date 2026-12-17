"""Detach and reattach test volumes inside a private mount namespace of the test guest."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile


def require(ok):
    if not ok:
        raise RuntimeError("Wrong guest, namespace, source tree or test result")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--controller", action="store_true")
    parser.add_argument("--installed", action="store_true")
    parser.add_argument("--participant", type=Path)
    args = parser.parse_args()
    require(os.uname().nodename == "gallery-lab" and Path("/etc/gallery-pacman.conf").is_file()
            and sp.check_output(["systemd-detect-virt"], text=True).strip() == "qemu")
    script = Path(__file__).resolve()
    require(Path.cwd() == script.parents[1] and (Path.cwd()/"target/debug/sky-gallery").is_file())
    option = ["--installed"] if args.installed else []
    if args.participant:
        require(os.getuid() == 1000 and args.participant.parent == Path("/run")
                and args.participant.name.startswith("gallery-offline-"))
        sys.path.insert(0, "/usr/lib/sky-gallery" if args.installed else str(Path.cwd()))
        exercise(args.participant, args.installed)
    elif args.controller:
        require(os.getuid() == 0 and os.stat("/proc/self/ns/mnt").st_ino != os.stat("/proc/1/ns/mnt").st_ino)
        controller(script, option)
    else:
        require(os.getuid() == 1000 and os.environ.get("GALLERY_TEST_GUEST") == "dedicated"
                and Path.cwd().is_relative_to(Path.home()/"dev"))
        sp.run(["sudo", "-n", "unshare", "--mount", "--propagation", "private", "--",
                "/usr/bin/python3", "-IB", script, "--controller", *option], check=True)


def controller(script, option):
    base = Path(tempfile.mkdtemp(dir="/run", prefix="gallery-offline-"))
    sp.run(["mount", "-t", "tmpfs", "-o", "size=4M,mode=0755,nodev,nosuid", "tmpfs", base], check=True)
    a, b, mount, data = (base/name for name in ("first", "second", "media", "data"))
    try:
        for folder in (a, b, mount, data):
            folder.mkdir()
        os.chown(data, 1000, 1000)
        for folder in (a, b):
            sp.run(["mount", "-t", "tmpfs", "-o", "size=4M,uid=1000,gid=1000,mode=0700,nodev,nosuid",
                    "tmpfs", folder], check=True)
        require(len({os.stat(x).st_dev for x in (base, a, b)}) == 3)
        sp.run(["mount", "--bind", a, mount], check=True)
        with sp.Popen(["/usr/bin/python3", "-IB", script, "--participant", base, *option],
                      user=1000, group=1000, extra_groups=[], stdout=sp.PIPE, stdin=sp.PIPE, text=True,
                      env={"HOME": str(data), "LANG": "C.UTF-8", "PATH": "/usr/bin"}) as task:
            try:
                for action in ("detach", "replace", "reconnect"):
                    require(task.stdout.readline().strip() == action)
                    if action in ("detach", "reconnect"):
                        sp.run(["umount", "-l", mount], check=True)
                    if action in ("replace", "reconnect"):
                        sp.run(["mount", "--bind", b if action == "replace" else a, mount], check=True)
                    task.stdin.write("done\n")
                    task.stdin.flush()
                result = task.stdout.readline()
                require(task.wait(timeout=90) == 0)
                print(json.dumps(json.loads(result)))
            finally:
                if task.poll() is None:
                    task.terminate()
    finally:
        sp.run(["umount", "-l", base], check=True)
        base.rmdir()


def exercise(base, installed):
    from PIL import Image
    from gallery.catalog import Catalog, CatalogError
    from gallery.engine import binary, decode
    from gallery.storage import Destination, batch_plan, export, process_batch, SaveError
    require((binary() == "/usr/bin/sky-gallery") == installed)

    def signal(action):
        print(action, flush=True)
        require(input() == "done")

    catalog = Catalog(base/"data"/"photos.sqlite3")
    root = base/"media"/"Album"
    source = root/"云海.png"
    for device in ("first", "second"):
        album = base/device/"Album"
        album.mkdir()
        Image.new("RGB", (500, 340), (16, 125, 217)).save(album/source.name)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    catalog.scan(root, {"png"})
    item, = catalog.query()
    catalog.mark(item.id, favorite=True, rating=4)
    frame = decode(source, kind="png")
    local = base/"data"/"local.png"
    local.write_bytes(source.read_bytes())
    local_frame = decode(local, kind="png")
    selected = Destination(root)
    plan = batch_plan([local], root, "reviewed-", extension="png", destination=selected)
    require(not plan[0].conflict)

    def reject_redirect():
        try:
            export(local, root/"wrong.png", local_frame, destination=selected)
        except SaveError as failure:
            require(failure.code == "WRITE-CHANGED")
        else:
            raise AssertionError("new directory accepted for a previously selected export")
        row, = process_batch(plan, "export")
        require(row.status == "失败" and row.code == "WRITE-CHANGED")
        require(not (root/"wrong.png").exists() and not plan[0].target.exists()
                and not list(root.glob(".sky-gallery-*")))

    try:
        export(source, root/"export.png", frame, before_commit=lambda: signal("detach"))
    except SaveError as failure:
        require(failure.code in ("WRITE-OFFLINE", "WRITE-CHANGED"))
        code = failure.code
    else:
        raise AssertionError("detached directory incorrectly reported as saved")
    require(catalog.probe()[0]["state"] == "offline" and not catalog.query())
    old, = catalog.query(include_offline=True)
    require(old.favorite and old.rating == 4 and not old.available)
    signal("replace")
    reject_redirect()
    require(hashlib.sha256(source.read_bytes()).hexdigest() == digest)
    try:
        catalog.scan(root, {"png"})
    except CatalogError as error:
        require(str(error) == "LIB-VOLUME")
    else:
        raise AssertionError("same-path disk was accepted")
    require(not catalog.query() and catalog.probe()[0]["state"] == "changed")
    signal("reconnect")
    # The original inode is now reachable through a different mount ID.
    # Reading is safe after the rescan. Writing requires a fresh choice.
    reject_redirect()
    require(catalog.probe()[0]["state"] == "recheck")
    catalog.scan(root, {"png"})
    back, = catalog.query()
    require(back.id == item.id and back.favorite and back.rating == 4 and back.available)
    require(hashlib.sha256(source.read_bytes()).hexdigest() == digest)
    require(not (root/"export.png").exists() and not list(root.glob(".sky-gallery-*")))
    export(local, root/"approved.png", local_frame, destination=Destination(root))
    require(decode(root/"approved.png", kind="png").rgba == local_frame.rgba
            and hashlib.sha256(local.read_bytes()).hexdigest() == digest)
    stamp = {}
    if installed:
        stamp["source"] = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip()
        stamp["version"] = sp.check_output(["pacman", "-Q", "sky-gallery"], text=True).split()[1]
    print(json.dumps(dict(case="mount-disconnect", separate_devices=2, source_sha256=digest, build=stamp,
                          replacement_rejected=["single", "batch"], remount_rejected=["single", "batch"],
                          newly_selected=True,
                          private_mount=True, export=code, offline=True, rejected_replacement=True,
                          marks_restored=True, original_unchanged=True)), flush=True)


if __name__ == "__main__":
    main()
