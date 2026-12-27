"""Exercise the installed transaction code in a disposable, signed Arch test VM.

This is a destructive *lab test* for one optional test package. It must never
operate on a user's daily system. Polkit is assessed separately by auth_journey.
"""
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import argparse
import hashlib
import http.server
import json
import os
import re
import subprocess as sp
import sys
import tarfile
import threading
import time

SCRIPT = Path(__file__).resolve()
LAB = Path.home() / "gallery-repos/current"
LIB = Path("/usr/lib/sky-gallery")
LOCK = Path("/var/lib/pacman/db.lck")
DB = Path("/var/lib/pacman/sync/gallery-lab.db")
HELPER = ["/usr/bin/sudo", "-n", str(LIB/"package-helper")]
PACKAGE = "sky-gallery-extra"
ERRORS = {
    1: "M-OFFLINE", 2: "M-TIMEOUT", 3: "M-SERVER", 4: "M-SPACE", 5: "M-CACHE",
    7: "M-LOCK", 8: "M-DEPEND", 9: "M-CONFLICT", 10: "M-TRUNCATED", 11: "M-HASH",
    12: "M-SIGN", 13: "M-CANCEL", 14: "M-DISCONNECT", 15: "M-RESTART", 16: "M-RESTART",
    17: "M-RESTART", 18: "M-LOADER", 19: "M-UNKNOWN",
}
CRASH = {15: "安装中", 16: "下载中", 17: "验证中"}
ISOLATED = {1, 4, 5, 8, 9, 12, 18}


def require(value, reason):
    if not value:
        raise RuntimeError(reason)


def read(*args):
    return sp.check_output(args, text=True, timeout=30).strip()


def guard():
    require(os.getuid() == 1000 and os.uname().nodename == "gallery-lab"
            and os.getenv("GALLERY_TEST_GUEST") == "dedicated"
            and read("systemd-detect-virt") == "qemu"
            and SCRIPT.is_relative_to(Path.home()/"dev")
            and Path("/etc/gallery-pacman.conf").is_file()
            and LAB.resolve().parent == Path.home()/"gallery-repos"
            and "SigLevel = Required TrustedOnly" in Path("/etc/pacman.conf").read_text()
            and (LAB/"gallery-lab.db").is_file() and (LIB/"package-helper").is_file(),
            "only the disposable test repository is supported")


def package_info():
    source = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip()
    require(re.fullmatch("[a-f0-9]{40}", source), "missing source identity")
    core = read("pacman", "-Q", "sky-gallery").split()[1]
    file = LAB/(PACKAGE+"-"+core+"-x86_64.pkg.tar.zst")
    data = file.read_bytes()
    require(4096 < len(data) < 2**20, "unexpected package size")
    digest = hashlib.sha256(data).hexdigest()
    sp.run(["gpgv", "--keyring", "/etc/pacman.d/gnupg/pubring.gpg", str(file)+".sig", file],
           check=True, timeout=15, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    return source, core, file.name, data, digest


def installed():
    result = sp.run(["pacman", "-Q", PACKAGE], capture_output=True, text=True, timeout=15)
    return result.stdout.split()[1] if result.returncode == 0 else ""


def inventory():
    from gallery.modules import Registry
    registry = Registry({"formats": ["png", "qoi"]})
    require(registry.inventory.managed, "wrong gallery installation")
    return registry


def clean_integrity(lines, packages):
    """Match the complete C-locale pacman output, including package identity."""
    pending = set(packages)
    if not pending or len(pending) != len(packages):
        return False
    for line in lines:
        match = re.fullmatch(r"([^:]+): (?:1 total file|(?:[2-9]|[1-9][0-9]+) total files), 0 altered files", line)
        if not match or match[1] not in pending:
            return False
        pending.remove(match[1])
    return not pending


def verify_integrity(packages):
    packages = tuple(packages)
    require(packages and len(set(packages)) == len(packages), "empty or duplicate package selection")
    result = sp.run(["/usr/bin/pacman", "-Qkk", "--", *packages], text=True, capture_output=True,
                    env={"LC_ALL": "C", "PATH": "/usr/bin"}, timeout=30)
    require(not result.returncode and not result.stderr and clean_integrity(result.stdout.splitlines(), packages),
            "pacman integrity check failed")


def verify(also_target=True):
    registry = inventory()
    keys = ["raster", "extra"] if also_target else ["raster"]
    for key in keys:
        registry.verify(key)
    verify_integrity([*("sky-gallery-"+k for k in keys), "python-pillow", "openjpeg2"])
    return keys


def count():
    # Hook output can use other encodings. Only complete ALPM transaction
    # records count, even if another component prints a matching message.
    install = re.compile(rb"\[[^\]\r\n]+\] \[ALPM\] (?:re)?installed sky-gallery-extra \([^)\r\n]+\)\r?\n?")
    with Path("/var/log/pacman.log").open("rb") as stream:
        return sum(install.fullmatch(row) is not None for row in stream)


def wait_until(condition, seconds, message):
    end = time.monotonic()+seconds
    while not condition():
        require(time.monotonic() < end, message)
        time.sleep(.05)


@contextmanager
def mirror(body, mode, evidence):
    """Serve only the signed package on loopback. Simulate transport errors."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path != "/fixture":
                self.send_error(404)
                return
            token = '"original"' if mode != 21 or not evidence else '"new"'
            offset = 0
            request = self.headers.get("Range", "")
            tag = self.headers.get("If-Range", "")
            if request and tag == token:
                matched = re.fullmatch(r"bytes=([0-9]+)-", request)
                require(matched, "bad range")
                offset = int(matched[1])
            evidence.append(dict(range=request, validator=tag, offset=offset))
            if mode == 2:
                threading.Event().wait(20)
                return
            if mode == 3:
                self.send_error(503)
                return
            data = body[offset:]
            if mode in (10, 14):
                data = data[:-53]
            if mode == 11:
                data = bytes([data[0] ^ 1]) + data[1:]
            self.send_response(206 if offset else 200)
            if offset:
                self.send_header("Content-Range", f"bytes {offset}-{len(body)-1}/{len(body)}")
            self.send_header("Content-Length", str(len(body) if mode == 14 else len(data)))
            self.send_header("ETag", token)
            self.end_headers()
            try:
                if mode in (13, 16, 20, 21):
                    for index in range(0, len(data), 1024):
                        self.wfile.write(data[index:index+1024])
                        self.wfile.flush()
                        time.sleep(.14)
                else:
                    self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .04}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/fixture"
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def pacman_lock():
    """Hold a real confirmation open, then answer no. Never unlink db.lck."""
    require(not LOCK.exists(), "another package transaction is active")
    with sp.Popen(["sudo", "-n", "pacman", "-R", "--", PACKAGE], stdin=sp.PIPE,
                  stdout=sp.PIPE, stderr=sp.PIPE) as process:
        try:
            wait_until(lambda: LOCK.exists() and process.poll() is None, 10, "no live lock")
            yield
        finally:
            process.communicate(input=b"n\n", timeout=15)
    require(not LOCK.exists() and installed(), "pacman did not release the lock safely")


def signed_index(folder, case):
    """Change only a private copy of the test index. Sign and verify that copy."""
    directory = Path("/dev/shm/sky-gallery-temporary-signing")
    require(directory.is_dir() and directory.stat().st_uid == os.getuid()
            and read("findmnt", "-no", "FSTYPE", "/dev/shm") == "tmpfs", "test signer unavailable")
    output = folder/"gallery-lab.db"
    require(not output.exists(), "refusing to overwrite another index")
    with tarfile.open(LAB/"gallery-lab.db", "r:*") as old, tarfile.open(output, "w:gz") as archive:
        sibling = next(m for m in old.getmembers() if m.name.startswith("sky-gallery-raster-")
                       and m.name.endswith("/desc"))
        sig = old.extractfile(sibling).read().split(b"%PGPSIG%\n", 1)[1].split(b"\n", 1)[0]
        touched = 0
        for item in old.getmembers():
            if item.isdir():
                archive.addfile(item)
                continue
            require(item.isfile() and item.size < 100000 and item.name.endswith("/desc"), "invalid lab index")
            data = old.extractfile(item).read()
            if item.name.startswith(PACKAGE+"-"):
                before = data
                if case == 8:
                    data = data.replace(b"%DEPENDS%\n", b"%DEPENDS%\nsky-gallery-lab-missing\n")
                elif case == 9:
                    data = re.sub(rb"\nsky-gallery=[^\n]+", b"\nsky-gallery=99.99.99-99", data)
                elif case == 12:
                    data = re.sub(rb"%PGPSIG%\n[^\n]+", b"%PGPSIG%\n"+sig, data)
                require(data != before, "index input not modified")
                touched += 1
            item.size = len(data)
            archive.addfile(item, BytesIO(data))
        require(touched == 1, "unexpected number of altered rows")
    sp.run(["gpg", "--batch", "--homedir", directory, "--detach-sign", output],
           timeout=30, check=True, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    sp.run(["gpgv", "--keyring", "/etc/pacman.d/gnupg/pubring.gpg", str(output)+".sig", output],
           timeout=30, check=True, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    return output


def isolated(kind):
    initial = int(read("sudo", "-n", "stat", "-Lc", "%i", "/proc/1/ns/"+kind))
    return (os.stat("/proc/self/ns/"+kind).st_ino != initial
            and (kind != "mnt" or read("findmnt", "-n", "-o", "PROPAGATION", "/") == "private"))


def bind(source, target):
    require(isolated("mnt"), "private mount namespace required")
    sp.run(["sudo", "-n", "mount", "--bind", source, target], check=True, timeout=10)


def prepare(case, folder):
    if case not in ISOLATED:
        return
    require(isolated("mnt"), "missing private mount namespace")
    if case == 1:
        require(isolated("net"), "missing private network namespace")
    if case in (4, 5):
        path = Path("/var/cache") if case == 4 else folder/"cache"
        path.mkdir(exist_ok=True)
        sp.run(["sudo", "-n", "mount", "-t", "tmpfs", "-o",
                "size=4k,uid=1000,gid=1000,mode=0700,nodev,nosuid", "tmpfs", path],
               check=True, timeout=10)
        size = os.statvfs(path)
        require(size.f_frsize*size.f_bavail == 4096, "invalid private volume")
    if case in (8, 9, 12):
        index = signed_index(folder, case)
        bind(index, DB)
        bind(str(index)+".sig", str(DB)+".sig")


def make_plan(url):
    from gallery.transactions import cache_dir, resolve
    plan = resolve("extra", "install")
    require(len(plan.packages) == 1 and plan.packages[0].name == PACKAGE,
            "expected an already satisfied dependency set")
    package, = plan.packages
    require(package.sha256 == INFO[4] and package.filename == INFO[2] and package.version == INFO[1],
            "test index does not match build")
    if not url:
        return plan
    updated = replace(plan, packages=(replace(package, url=url),), reusable=frozenset())
    require(updated.fingerprint == plan.fingerprint and updated.download == len(INFO[3]),
            "transport must not alter signed plan contents")
    return updated.with_cache(cache_dir())


def evidence(failure, stage, events, http, progress):
    public = json.loads(failure.public("extra", stage))
    require(public["module"] == "extra" and public["stage"] == stage and public["next"]
            and not any(value in str(public) for value in (str(Path.home()), "://", "127.0.0.1", "/tmp/")),
            "unsafe diagnostic")
    return dict(diagnostic=public, stages=events, requests=http, progress=progress)


def attempt(case, folder, *, desktop=False):
    from gallery.transactions import Control, Failure, classify
    control = Control()
    events, http, progress = [], [], []
    registry = inventory()
    pause_once = False

    def report(stage, received, speed):
        nonlocal pause_once
        if not events or events[-1] != stage:
            events.append(stage)
        if stage == "下载中":
            progress.append([received, round(speed), len(INFO[3])-received])
        if case in CRASH and stage == CRASH[case] and (case != 16 or received > 0):
            with (folder/"interrupted.json").open("x") as output:
                json.dump(evidence(Failure("M-RESTART"), stage, events, http, progress), output,
                          ensure_ascii=False)
                output.flush()
                os.fsync(output.fileno())
            os._exit(73)
        if case in (13, 20, 21) and not pause_once and stage == "下载中" and 0 < received < len(INFO[3]):
            control.paused.set()
            pause_once = True
        if stage == "已暂停":
            if case == 13:
                control.stop()
            else:
                control.paused.clear()
        if stage == "安装中":
            control.stop()
            require(control.committed and not control.cancelled.is_set(), "commit was cancellable")
        if case == 18 and stage == "验证中":
            broken = folder/"unreadable.qoi"
            broken.write_bytes(b"not an image")
            bind(broken, LIB/"modules/extra.qoi")

    try:
        if case == 7:
            with pacman_lock():
                make_plan(None)
                raise AssertionError("lock ignored")
        with mirror(INFO[3], case, http) as url:
            if case == 1:
                url = "https://192.0.2.1/fixture"
            if case in (4, 8, 9, 12):
                url = None
            plan = make_plan(url)
            helper = ["/usr/bin/false"] if case == 19 else HELPER
            registry.perform(plan, control, report, helper)
    except Exception as exc:
        failure = exc if isinstance(exc, Failure) else classify(exc)
        if failure.code == "M-UNKNOWN" and case != 19:
            raise
        stage = events[-1] if events else "检查"
        receipt = evidence(failure, stage, events, http, progress)
        if desktop:
            # Hand the live failure to the installed settings dialog before
            # leaving the private mount or network namespace. No log replay.
            sys.path.insert(1, str(SCRIPT.parent))
            from fault_journey import present
            receipt["desktop"] = present(folder, failure, stage, INFO, receipt["diagnostic"])
        return receipt
    require(case in (0, 20, 21), f"unexpected transaction success in {case}")
    require("校验中" in events and "安装中" in events and events[-1] == "验证中",
            "missing signed verification or install stage")
    if plan.download:
        require(http and "下载中" in events and progress[-1][0] == len(INFO[3]), "missing HTTP transfer")
    else:
        require(plan.reusable == frozenset((INFO[4],)) and not http and not progress
                and "下载中" not in events, "unexpected transfer on a verified cache hit")
    if case in (20, 21):
        require("已暂停" in events and len(http) == 2 and http[1]["range"].startswith("bytes=")
                and http[1]["validator"] == '"original"', "range not requested")
        require((http[1]["offset"] > 0) == (case == 20), "wrong validator handling")
        require(any(0 < n < len(INFO[3]) and speed > 0 and left > 0 for n, speed, left in progress),
                "missing live transfer speed or remaining bytes")
    return dict(stages=events, requests=http, progress=progress, download=plan.download,
                reusable=sorted(plan.reusable))


def isolated_child(case, folder, *, desktop=False):
    argv = ["/usr/bin/python3", "-IB", SCRIPT, folder, "--child", str(case)]
    seat = []
    if desktop and case in ERRORS and case not in CRASH:
        argv.append("--desktop")
        # Do not pass the user's full environment through the namespace. These
        # values are restored only after dropping to the disposable test UID.
        seat = [name+"="+os.environ[name] for name in (
            "GALLERY_RUN", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "WAYLAND_DISPLAY",
            "SWAYSOCK", "GDK_BACKEND", "GSK_RENDERER", "GTK_A11Y", "WLR_BACKENDS", "WLR_RENDERER")]
    if case in ISOLATED:
        argv = ["sudo", "-n", "unshare", "--mount", "--propagation", "private",
                *(["--net"] if case == 1 else []), "--", "setpriv", "--reuid=1000", "--regid=1000",
                "--init-groups", "env", "HOME="+str(Path.home()), "LANG=C.UTF-8", "LC_ALL=C",
                "GALLERY_TEST_GUEST=dedicated", *seat, *argv]
    run = sp.run(argv, timeout=120, text=True, start_new_session=True)
    require(run.returncode == (73 if case in CRASH else 0), f"child exit {run.returncode} in {case}")
    if case in CRASH:
        return json.loads((folder/"interrupted.json").read_text())
    return json.loads((folder/"attempt.json").read_text())


def set_paths(folder):
    for name in ("cache", "state", "config", "data"):
        os.environ["XDG_"+name.upper()+"_HOME"] = str(folder/name)
    for name in list(os.environ):
        if name.lower().endswith("_proxy"):
            os.environ.pop(name)
    os.environ["LC_ALL"] = "C"
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"


def run_case(case, directory, *, desktop=False):
    from gallery.transactions import resolve, Control
    name = f"M4-{case:02}" if case < 20 else f"M3-{case-17:02}"
    folder = directory/name
    folder.mkdir(mode=0o700)
    set_paths(folder)
    require(not LOCK.exists(), "pacman already busy")
    require(installed() == INFO[1], "extra must already be installed")
    old = verify()
    if case in CRASH:
        inv = inventory()
        inv.perform(resolve("extra", "remove"), Control(), lambda *_: None, HELPER)
        require(not installed() and verify(False), "clean crash baseline required")
    start = count()
    db_digest = hashlib.sha256(DB.read_bytes()).hexdigest()
    result = isolated_child(case, folder, desktop=desktop)
    if desktop and case in ERRORS and case not in CRASH:
        require(result["desktop"]["copied"] == result["diagnostic"], "clipboard does not match failure")
    if case in (15, 17):
        wait_until(lambda: count() == start+1 and not LOCK.exists() and installed() == INFO[1],
                   60, "system commit not observed")
    require(hashlib.sha256(DB.read_bytes()).hexdigest() == db_digest, "host index changed")
    if case in ERRORS:
        error = result["diagnostic"]
        require(error["code"] == ERRORS[case], f"case {name} actual {error['code']} expected {ERRORS[case]}")
        if case == 3:
            require(error["details"]["http"] == 503, "HTTP status")
        if case in (4, 5):
            details = error["details"]
            require(details["required"]-details["free"] == details["short"] > 0,
                    "space diagnostic")
        if case == 13:
            require("已暂停" in result["stages"] and installed(), "cancelled state")
        if case in (8, 9):
            dependency = "sky-gallery-lab-missing" if case == 8 else "sky-gallery=99.99.99-99"
            require(error["details"].get("dependency") == dependency, "missing dependency detail")
        if case == 18:
            require("安装中" in result["stages"] and "验证中" in result["stages"], "no installed failure")
        if case not in (*CRASH, 18):
            require(installed() == INFO[1] and count() == start, "old package was replaced")
    previous = verify(also_target=case != 16)
    recovery = inventory().reconcile()
    if case == 19:
        require(recovery and recovery.status == "unconfirmed", "unexpected success on an unknown exit")
    if case in CRASH or case == 18:
        require(recovery and recovery.status == ("retry" if case == 16 else "verified"),
                "wrong post-crash state")
    retry = {}
    if case not in (15, 17, 18, 20, 21):
        retry = attempt(0, folder)
        require("diagnostic" not in retry, "manual retry failed")
    require(installed() == INFO[1] and count() == start+1, "wrong version or duplicate commit")
    require(not inventory().journal_path.exists(), "stale transaction record")
    final = verify()
    record = dict(case=name, commit=INFO[0], version=INFO[1], package_sha256=INFO[4],
                  old=old, after_fault=previous, recovery=recovery.status if recovery else None,
                  action=result, manual_retry=retry, final=final, installs=count()-start,
                  package_database_preserved=True)
    (folder/"result.json").write_text(json.dumps(record, ensure_ascii=False, indent=2))
    print(json.dumps({"case": name, "code": result.get("diagnostic", {}).get("code"),
                      "recovery": record["recovery"], "signed_installs": 1, "actual_images": final}),
          flush=True)


if __name__ == "__main__":
    guard()
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--child", type=int, choices=[*ERRORS, 20, 21])
    parser.add_argument("--desktop", action="store_true", help="Require the private Wayland test seat")
    parser.add_argument("--cases", nargs="+", type=int, choices=[*ERRORS, 20, 21])
    options = parser.parse_args()
    path = options.directory.resolve()
    require(path.is_relative_to(Path.home()/"runs") and not options.directory.is_symlink(), "output boundary")
    sys.path.insert(0, str(LIB))
    INFO = package_info()
    if options.desktop:
        sys.path.insert(1, str(SCRIPT.parent))
        from bench_support import private_seat
        seat_root = private_seat()
        require(path.is_relative_to(seat_root.resolve()), "faults outside the current seat")
    if options.child:
        require(path.is_dir() and path.stat().st_uid == 1000 and path.stat().st_mode & 0o077 == 0,
                "child output boundary")
        set_paths(path)
        prepare(options.child, path)
        answer = attempt(options.child, path, desktop=options.desktop)
        with (path/"attempt.json").open("x") as output:
            json.dump(answer, output, ensure_ascii=False)
    else:
        path.mkdir(mode=0o700)
        for number in options.cases or [*ERRORS, 20, 21]:
            run_case(number, path, desktop=options.desktop)
