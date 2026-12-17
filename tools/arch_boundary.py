"""Test decoder namespaces and timeout in a single non-root transient guest service."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import select
import socket
import subprocess as sp
import sys
import threading
import time


WORKER = Path("/usr/lib/sky-gallery/gallery/worker.py")
SOURCE = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT")
PROBE = Path(__file__).with_name("decoder_probe.py")
SYS = "/usr/bin/sky-gallery"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity():
    result = sp.check_output(["pacman", "-Q", "sky-gallery"], text=True, timeout=8)
    return dict(source=SOURCE.read_text().strip(), version=result.split()[1])


def children(root):
    found = []
    try:
        for thread in (Path("/proc")/str(root)/"task").iterdir():
            for child in (thread/"children").read_text().split():
                found.append(int(child))
                found.extend(children(child))
    except OSError:
        pass
    return found


def participant(folder, mount):
    sys.path.insert(0, "/usr/lib/sky-gallery")
    from gallery.engine import decode, DecodeError, binary
    require(mount != os.stat("/proc/self/ns/mnt").st_ino and sha(PROBE) == sha(WORKER)
            and binary() == SYS, "the probe must be private to this service")
    outer = {k: os.stat("/proc/self/ns/"+v).st_ino for k, v in
             (("network", "net"), ("mount", "mnt"), ("pid", "pid"))}
    # Demonstrate that the parent actually has write and network access.
    target = folder/"decoder-must-not-create"
    (folder/"control").write_bytes(b"ok")
    with socket.socket() as listener:
        listener.settimeout(2)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        with socket.create_connection(listener.getsockname(), timeout=2):
            conn, _ = listener.accept()
            conn.close()
        query = json.dumps(dict(kind="boundary-test", target=str(target), port=listener.getsockname()[1]))
        result = json.loads(sp.check_output([SYS, "--worker", query], timeout=10, stdin=sp.DEVNULL))
        require(result["network_denied"] and result["write_denied"] and not target.exists()
                and not select.select([listener], [], [], 0)[0] and result["private_scratch"]
                and all(outer[k] != result[k] for k in outer)
                and result["limits"] == [1610612736, 40, 96, 134217728, 0], "decoder boundary")
    # Monitor only descendants of this single-purpose participant. pidfds
    # prevent PID reuse from being mistaken for a surviving decoder.
    tracked = {}
    stopped = threading.Event()

    def monitor():
        while not stopped.wait(.08):
            for pid in children(os.getpid()):
                if pid not in tracked:
                    try:
                        name = (Path("/proc")/str(pid)/"comm").read_text().strip()
                        tracked[pid] = (os.pidfd_open(pid), name)
                    except OSError:
                        pass

    observer = threading.Thread(target=monitor)
    observer.start()
    code = None
    start = time.monotonic()
    try:
        decode(folder/"control", kind="stall-test")
    except DecodeError as error:
        code = str(error)
    finally:
        stopped.set()
        observer.join()
    seconds = round(time.monotonic()-start, 3)
    descriptors = [fd for fd, _ in tracked.values()]
    try:
        for fd in descriptors:
            require(select.select([fd], [], [], 4)[0], "descendant still alive")
        names = sorted(name for _, name in tracked.values())
        require(code == "SG-TIME" and 21.9 <= seconds < 32 and "sleep" in names
                and any(s.startswith("python") for s in names) and "bwrap" in names
                and not children(os.getpid()), "watchdog did not stop the decoder tree")
        result.update(outer=outer, process_names=names, exited=len(names), remaining=0, code=code,
                      elapsed=seconds, build=identity(), uid=os.getuid(), parent_controls=True)
        (folder/"boundary.json").write_text(json.dumps(result, indent=2))
    finally:
        for fd in descriptors:
            os.close(fd)


def controller(folder):
    sys.path.insert(0, "/usr/lib/sky-gallery")
    from gallery.engine import decode, binary
    from PIL import Image
    require(os.getenv("GALLERY_TEST_GUEST") == "dedicated" and binary() == SYS and not folder.exists()
            and not folder.is_symlink() and PROBE.is_file() and sha(PROBE) != sha(WORKER), "test preflight")
    installed = sha(WORKER)
    stamp = identity()
    folder.mkdir(mode=0o700)
    ref = folder/"reference.png"
    Image.new("RGB", (96, 64), (41, 134, 211)).save(ref)
    before = sha(ref)
    require(decode(ref, kind="png").pixel(48, 32) == (41, 134, 211, 255), "control pixel")
    outer = os.stat("/proc/self/ns/mnt").st_ino
    sp.run(["sudo", "-n", "systemd-run", "--quiet", "--wait", "--pipe", "--collect", "--uid=gallery",
            "--property=NoNewPrivileges=yes", "--property=RuntimeMaxSec=75", "--property=PrivateMounts=yes",
            "--property=BindReadOnlyPaths="+str(PROBE)+":"+str(WORKER),
            "/usr/bin/python3", "-IB", str(Path(__file__).resolve()), folder.name, "--private", str(outer)],
           check=True, timeout=90)
    require(sha(WORKER) == installed and identity() == stamp and before == sha(ref)
            and not (folder/"decoder-must-not-create").exists(), "installation or input changed")
    recovered = decode(ref, kind="png")
    require(recovered.pixel(48, 32) == (41, 134, 211, 255), "decoder did not recover")
    sp.run(["pacman", "-Qkk", "sky-gallery"], check=True, timeout=10)
    result = dict(build=stamp, installed=installed, probe=sha(PROBE), recovery=before,
                  rgba=recovered.pixel(48, 32), boundary=sha(folder/"boundary.json"))
    (folder/"recovered.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("group")
    parser.add_argument("--private", type=int)
    args = parser.parse_args()
    require(os.uname().nodename == "gallery-lab" and os.getuid() == 1000
            and Path("/etc/gallery-pacman.conf").is_file() and not Path("/var/lib/pacman/db.lck").exists()
            and sp.check_output(["systemd-detect-virt"], text=True).strip() == "qemu"
            and re.fullmatch("boundary-[a-z0-9-]+", args.group)
            and Path(__file__).resolve().parents[2] == Path.home()/"dev", "dedicated Arch guest only")
    destination = Path.home()/"runs"/args.group
    if args.private:
        participant(destination, args.private)
    else:
        controller(destination)
