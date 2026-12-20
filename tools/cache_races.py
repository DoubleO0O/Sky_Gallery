"""Race a real local HTTP transfer and a non-privileged pipe with independent writers."""
import argparse
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import http.server
import json
import os
from pathlib import Path
import stat
import subprocess as sp
import sys
import tempfile
import threading
from unittest.mock import patch


CASES = ("directory", "incoming-part", "incoming-tag", "output", "verified-part", "verified-tag",
         "exchange", "lock", "prompt", "pipe")
MODULES = ("atomic", "download_cache", "transactions", "user_files")
RECEIVER = """
import hashlib, json, os, pathlib, sys
hello = sys.stdin.buffer.readline(128)
if hello != ('SG2 '+sys.argv[2]+'\\n').encode():
    raise SystemExit(5)
print('SG-VERIFY', flush=True)
data = sys.stdin.buffer.read()
pathlib.Path(sys.argv[1]).write_text(json.dumps(dict(pid=os.getpid(), size=len(data),
                                                    sha256=hashlib.sha256(data).hexdigest())))
"""
WRITER = """
import os, sys
action, source, target = sys.argv[1:]
if action == 'directory':
    os.rename(target, target+'-moved')
    os.symlink(source, target, target_is_directory=True)
else:
    os.replace(source, target)
print(os.getpid())
"""


def check(value, message):
    if not value:
        raise RuntimeError(message)


def run(*args):
    return sp.check_output(args, text=True, timeout=12).strip()


def file_info(path):
    info = path.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "unexpected file")
    return dict(inode=info.st_ino, device=info.st_dev, size=info.st_size,
                sha256=sha256(path.read_bytes()).hexdigest())


@contextmanager
def server(payload, before_reply):
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            hits.append(self.path)
            before_reply()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("ETag", '"v1"')
            self.end_headers()
            try:
                self.wfile.write(payload)
            except (ConnectionResetError, BrokenPipeError):
                pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as listener:
        worker = threading.Thread(target=listener.serve_forever, args=(.02,), daemon=True)
        worker.start()
        try:
            yield "http://127.0.0.1:"+str(listener.server_port)+"/package", hits
        finally:
            listener.shutdown()
            worker.join()


def compete(root, out, label, package, payload):
    from gallery import atomic, transactions as tx
    folder = tx.cache_dir()
    incoming = root/"other"
    key = package.sha256
    suffix = ".part" if label.endswith("-part") else ".etag" if label.endswith("-tag") else ""
    target = folder/(".lock" if label == "lock" else key+suffix)
    if label == "directory":
        incoming.mkdir(mode=0o700)
        source = incoming/key
        target = folder
    else:
        source = incoming
    expected = payload if label == "verified-part" else ("unrelated-"+label).encode()
    source.write_bytes(expected)
    before = file_info(source)
    if label in ("lock", "prompt", "pipe"):
        (folder/key).write_bytes(payload)
    if label.startswith("incoming-") or label == "exchange":
        target.write_bytes(b"stale cache")
    writes = []
    stages = []
    control = tx.Control()

    def change():
        check(not writes, "duplicate writer")
        pid = run(sys.executable, "-IB", "-c", WRITER, label, incoming, target)
        writes.append(int(pid))

    def before_reply():
        if label in CASES[:3]:
            change()

    def report(stage, *_):
        if not stages or stages[-1] != stage:
            stages.append(stage)
        if label in CASES[3:6] and stage == "校验中" and not control.committed:
            change()
        if label in ("lock", "prompt") and stage == "等待授权":
            change()
        if label == "pipe" and stage == "校验中" and control.committed:
            change()

    original = atomic.rename

    def move(fd, previous, new, **kwargs):
        if label == "exchange" and previous == key+".part" and new == key and not writes:
            change()
        original(fd, previous, new, **kwargs)

    endpoint = root/"receipt.json"
    with server(payload, before_reply) as (url, hits), patch.object(atomic, "rename", move):
        plan = tx.Plan("extra", "install", (replace(package, url=url),)).with_cache(folder)
        helper = [sys.executable, "-IB", "-c", RECEIVER, endpoint, plan.fingerprint]
        try:
            tx.transact(plan, control, report, helper)
        except tx.Failure as error:
            code = error.code
        else:
            raise RuntimeError("cache conflict reported success")
    if label == "directory":
        check(folder.is_symlink() and list(incoming.iterdir()) == [source], "outside directory changed")
        kept = source
    else:
        kept = target
    after = file_info(kept)
    receiver = json.loads(endpoint.read_text()) if endpoint.exists() else None
    check(code == "M-CACHE-ENTRY" and before == after and len(writes) == 1 and kept.read_bytes() == expected,
          label+" unrelated content changed")
    check((label == "pipe" and receiver and receiver["size"] == 0)
          or (label != "pipe" and receiver is None), "unexpected bytes or receiver")
    check(hits == ([] if label in ("lock", "prompt", "pipe") else ["/package"]), "request count")
    (out/(label+".bin")).write_bytes(kept.read_bytes())
    return dict(case=label, stages=stages, requests=hits, code=code, writer=writes[0],
                before=before, after=after, receiver=receiver)


def exercise(out, installed):
    if installed:
        check(os.getenv("GALLERY_TEST_GUEST") == "dedicated" and os.uname().nodename == "gallery-lab"
              and os.getuid() == 1000 and out.parent == Path.home()/"runs" and run("systemd-detect-virt") == "qemu",
              "dedicated guest required")
        code = Path("/usr/lib/sky-gallery")
        version = run("pacman", "-Q", "sky-gallery").split()[1]
        check(run("pacman", "-Q", "sky-gallery-extra") == "sky-gallery-extra "+version, "extra package version")
        stamp = dict(source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(), version=version)
        build = Path.home()/"builds"/("build-"+version.rsplit("-", 1)[1])
        name = "sky-gallery-extra-"+version+"-x86_64.pkg.tar.zst"
        package = build/name
        check(not package.is_symlink() and package.is_file() and 0 < package.stat().st_size <= 2**20, "package")
        payload = package.read_bytes()
    else:
        code = Path(__file__).resolve().parents[1]
        stamp, version, name = None, "1", "test"
        payload = bytes(range(256))*24
    sys.path.insert(0, str(code))
    from gallery import transactions as tx
    check(os.getuid() != 0 and Path(tx.__file__).resolve() == code/"gallery/transactions.py", "identity")
    out.mkdir(mode=0o700)
    check(stat.S_IMODE(out.stat().st_mode) == 0o700, "private output required")
    key = sha256(payload).hexdigest()
    package = tx.Package("sky-gallery-extra", version, name, "", key, "", len(payload), 0)
    result = dict(build=stamp, pid=os.getpid(), uid=os.getuid(), package=key, cases=[],
                  modules={m: sha256((code/"gallery"/(m+".py")).read_bytes()).hexdigest() for m in MODULES})
    for label in CASES:
        with tempfile.TemporaryDirectory(prefix="gallery-http-") as temp, patch.dict(os.environ, {"XDG_CACHE_HOME": temp}):
            row = compete(Path(temp), out, label, package, payload)
            result["cases"].append(row)
            print(label, row["code"], row["stages"], flush=True)
    with tempfile.TemporaryDirectory(prefix="gallery-retry-") as directory, server(payload, lambda: None) as (url, hits):
        output = tx.retrieve(replace(package, url=url), Path(directory), tx.Control(), lambda *_: None)
        check(hits == ["/package"] and list(Path(directory).iterdir()) == [output]
              and output.read_bytes() == payload, "normal transfer")
        result["control"] = dict(hits=hits, sha256=sha256(output.read_bytes()).hexdigest(), size=output.stat().st_size)
    (out/"events.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    exercise(args.out.resolve(), args.installed)
