"""Exercise installed XDG records on a private seat with synthetic data only."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess as sp
import sys
import tempfile
import time
from unittest.mock import patch

from PIL import Image


MODULES = ("atomic", "catalog", "catalog_db", "module_watch", "modules", "recovery", "settings", "transactions",
           "user_files")
COLORS = ((25, 103, 187), (211, 118, 43))


def check(value, message):
    if not value:
        raise RuntimeError(message)


def capture(*args):
    return sp.check_output(args, text=True, timeout=8).strip()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def identity(path):
    data = path.lstat()
    record = dict(dev=data.st_dev, inode=data.st_ino, links=data.st_nlink, mode=data.st_mode)
    if stat.S_ISREG(data.st_mode):
        record["hash"] = digest(path)
    return record


def external(path, content):
    path.write_bytes(content)
    path.chmod(0o600)
    return identity(path)


def refused(action, error=None):
    from gallery.catalog import CatalogError
    from gallery.transactions import Failure
    try:
        action()
    except (CatalogError, Failure) as exc:
        check(str(exc) == error, "unexpected rejection")
    except OSError:
        check(error is None, "missing error code")
    else:
        raise RuntimeError("unsafe operation accepted")


def journal_cases(work, out):
    from gallery import recovery, user_files
    record = recovery.Record("raster", "remove", "检查", "1", "")
    cases = []
    for case in ("progress", "finish", "lock"):
        folder = work/case
        journal = recovery.Journal(folder/"transaction.json")
        with journal.exclusive():
            journal.write(record)
            original = identity(journal.path)
            source = work/("outside-"+case)
            before = external(source, ("preserve-"+case).encode())
            chosen = folder/".operation.lock" if case == "lock" else journal.path
            writers = []

            def swap():
                # A second interpreter replaces a name at an exact barrier.
                result = capture(sys.executable, "-IB", "-c",
                                 "import os,sys; os.replace(sys.argv[1], sys.argv[2]); print(os.getpid())",
                                 source, chosen)
                writers.append(int(result))

            if case == "lock":
                swap()

                def second():
                    with recovery.Journal(journal.path).exclusive():
                        raise RuntimeError("second writer admitted")

                refused(second, "M-LOCK")
                refused(lambda: journal.progress("卸载中"))
                refused(journal.finish)
                check(identity(journal.path) == original, "unlocked journal changed")
            else:
                lookup = user_files.entry

                def barrier(fd, name):
                    receipt = lookup(fd, name)
                    if not writers and (name.startswith(".new-") if case == "progress" else name == journal.path.name):
                        swap()
                    return receipt

                with patch.object(user_files, "entry", barrier):
                    refused(journal.finish if case == "finish" else lambda: journal.progress("卸载中"))
            after = identity(chosen)
            check(len(writers) == 1 and writers[0] != os.getpid() and before == after, "record displacement")
            (out/(case+".bin")).write_bytes(chosen.read_bytes())
            check({p.name for p in folder.iterdir()} == {"transaction.json", ".operation.lock"}, "unexpected file")
            cases.append(dict(case=case, writer=writers[0], before=before, after=after,
                              blocked=["second", "progress", "finish"] if case == "lock" else [case]))
    return cases


def database_cases(work, out):
    from gallery.catalog import Catalog
    other = work/"other-data"
    other.mkdir(mode=0o700)
    linked = work/"linked-data"
    linked.symlink_to(other, target_is_directory=True)
    with patch.dict(os.environ, {"XDG_DATA_HOME": str(linked)}):
        refused(lambda: Catalog().scan(out/"images", {"png"}), "LIB-PRIVATE")
    check(not list(other.iterdir()), "created database elsewhere")
    path = work/"database"/"library.sqlite3"
    db = Catalog(path)
    check(db.scan(out/"images", {"png"}).indexed == 2, "two pictures required")
    item = db.query()[0]
    db.mark(item.id, rating=4, favorite=True)
    original = identity(path)
    cases = []
    for suffix in ("-journal", "-wal", "-shm"):
        for kind in ("hardlink", "symlink"):
            label = kind+suffix
            target = work/("other-"+label)
            external(target, ("private-"+label).encode())
            auxiliary = path.with_name(path.name+suffix)
            if kind == "hardlink":
                auxiliary.hardlink_to(target)
            else:
                auxiliary.symlink_to(target)
            before, entry = identity(target), identity(auxiliary)
            refused(lambda: db.mark(item.id, rating=1, favorite=False), "LIB-PRIVATE")
            after = identity(target)
            check(before == after and identity(auxiliary) == entry and auxiliary.samefile(target)
                  and identity(path) == original, "database or auxiliary file changed")
            (out/(label+".bin")).write_bytes(target.read_bytes())
            cases.append(dict(case=label, before=before, after=after, entry=entry, result="LIB-PRIVATE"))
            auxiliary.unlink()
    restored = Catalog(path).query()
    check(len(restored) == 2 and restored[0].id == item.id and restored[0].rating == 4 and restored[0].favorite,
          "lost catalogue marks")
    check(identity(path) == original, "database changed")
    (out/"preserved.sqlite3").write_bytes(path.read_bytes())
    return dict(root="LIB-PRIVATE", outside=len(list(other.iterdir())), database=original,
                selected=item.id, cases=cases)


def fallback(work):
    from gallery import catalog, recovery, resume, settings, transactions
    base = work/"personal"
    base.mkdir(mode=0o700)
    results = []
    for value in ("", "relative"):
        env = {"XDG_"+k+"_HOME": value for k in ("CONFIG", "STATE", "CACHE", "DATA")}
        with patch.dict(os.environ, {**env, "HOME": str(base)}):
            paths = [settings.config_path(), recovery.Journal().path, resume.path(),
                     catalog.data_path(), transactions.cache_dir()]
            results.append([p.relative_to(base).as_posix() for p in paths])
    return results


def interrupted_database(work, out):
    """Interrupt real SQLite writers with a dirty cache, never the installed viewer."""
    from gallery.catalog import Catalog
    db = Catalog(work/"database/library.sqlite3")
    writer = """
import sqlite3, sys, os
connection = sqlite3.connect(sys.argv[1])
mode = sys.argv[2]
if connection.execute('PRAGMA journal_mode='+mode).fetchone()[0].upper() != mode:
    raise RuntimeError('journal mode')
connection.execute('PRAGMA synchronous=FULL')
connection.execute('PRAGMA cache_size=3')
if mode == 'WAL':
    connection.execute('UPDATE pictures SET rating=5 WHERE favorite=1')
    connection.commit()
connection.execute('BEGIN IMMEDIATE')
connection.execute('UPDATE pictures SET favorite=0, rating=1')
connection.execute('CREATE TABLE unfinished(block BLOB)')
connection.executemany('INSERT INTO unfinished VALUES(zeroblob(16384))', [()]*24)
os._exit(77)
"""
    selected = db.query()[0].id
    results = []
    for mode, suffix, rating in (("DELETE", "-journal", 4), ("WAL", "-wal", 5)):
        proc = sp.run([sys.executable, "-IB", "-c", writer, db.path, mode], timeout=12)
        sidecar = db.path.with_name(db.path.name+suffix)
        log = identity(sidecar)
        size = sidecar.stat().st_size
        check(size > 512 and proc.returncode == 77, "writer did not leave an interrupted transaction")
        (out/(mode+".bin")).write_bytes(sidecar.read_bytes())
        item = db.query()[0]
        check(item.id == selected and item.favorite and item.rating == rating, "wrong committed marks")
        with db.connect() as opened:
            integrity = opened.execute("PRAGMA integrity_check").fetchone()[0]
            pending = opened.execute("SELECT count(*) FROM sqlite_master WHERE name='unfinished'").fetchone()[0]
        check(integrity == "ok" and pending == 0, "partial database commit")
        copy = out/(mode+".sqlite3")
        copy.write_bytes(db.path.read_bytes())
        results.append(dict(mode=mode, log=log, size=size, exit=proc.returncode, integrity=integrity, copy=digest(copy),
                            pending=pending, rating=item.rating, favorite=item.favorite, selected=selected))
    return results


def desktop_frame(pid, title, installed):
    if installed:
        def walk(node):
            yield node
            for child in node.get("nodes", [])+node.get("floating_nodes", []):
                yield from walk(child)

        tree = json.loads(capture("swaymsg", "-r", "-t", "get_tree"))
        clients = [node for node in walk(tree) if node.get("pid")]
        if (len(clients) != 1 or clients[0]["pid"] != pid or not clients[0].get("focused")
                or clients[0].get("name") != title):
            return None
        from io import BytesIO
        raw = sp.check_output(["grim", "-t", "ppm", "-"], timeout=5)
        with Image.open(BytesIO(raw)) as image:
            return image.convert("RGB")

    from PIL import ImageGrab
    found = sp.run(["xdotool", "search", "--onlyvisible", "--name", "Sky Gallery"], capture_output=True,
                   timeout=3, text=True).stdout.splitlines()
    if len(found) != 1 or capture("xdotool", "getwindowname", found[0]) != title:
        return None
    wid, = found
    check(int(capture("xdotool", "getwindowpid", wid)) == pid, "unexpected window")
    capture("xdotool", "windowfocus", wid)
    dims = dict(x.split("=", 1) for x in capture("xdotool", "getwindowgeometry", "--shell", wid).splitlines())
    x, y, w, h = (int(dims[k]) for k in ("X", "Y", "WIDTH", "HEIGHT"))
    return ImageGrab.grab(xdisplay=os.environ["DISPLAY"]).crop((x, y, x+w, y+h)).convert("RGB")


def keypress(installed, key):
    if installed:
        keys = ["-M", "ctrl", "-k", "w", "-m", "ctrl"] if key == "ctrl+w" else ["-k", key]
        capture("wtype", "-s", "180", *keys, "-s", "120")
    else:
        capture("xdotool", "key", key)


def launch(viewer, installed, out, areas, mode, files):
    from gallery import recovery, settings
    env = {"XDG_"+kind+"_HOME": str(areas/kind) for kind in ("CONFIG", "STATE", "CACHE", "DATA")}
    for folder in env.values():
        Path(folder).mkdir(mode=0o700, parents=True)
    base = areas/"protected"
    base.mkdir(mode=0o700)
    tracks = []
    for kind, file in (("CONFIG", "settings.json"), ("STATE", "transaction.json")):
        root = Path(env["XDG_"+kind+"_HOME"])/"sky-gallery"
        if mode == "links":
            root.symlink_to(base, target_is_directory=True)
            external(base/file, b'{"mode":"tab","preserve":"synthetic"}')
            tracks.append(base/file)
        else:
            root.mkdir(mode=0o700)
            os.mkfifo(root/file, 0o600)
            tracks.append(root/file)
    before = list(map(identity, tracks))
    shots = []
    with (out/(mode+".log")).open("xb") as log:
        with sp.Popen([viewer, "--", *files], env={**os.environ, **env}, cwd=areas,
                      stdout=log, stderr=sp.STDOUT) as app:
            try:
                for number, (path, color) in enumerate(zip(files, COLORS, strict=True)):
                    if number:
                        keypress(installed, "Right")
                    end = time.monotonic()+20
                    while time.monotonic() < end:
                        check(app.poll() is None, "unexpected early exit")
                        screen = desktop_frame(app.pid, path.name+" — Sky Gallery", installed)
                        if screen:
                            x, y = screen.width//2, screen.height//2
                            if screen.crop((x-50, y-50, x+50, y+50)).getcolors() == [(10000, color)]:
                                break
                        time.sleep(.08)
                    else:
                        raise TimeoutError(mode+" viewer")
                    shot = out/(mode+"-"+str(number)+".png")
                    screen.save(shot)
                    shots.append(digest(shot))
                keypress(installed, "ctrl+w")
                check(app.wait(timeout=9) == 0, "viewer did not exit")
            finally:
                if app.poll() is None:
                    app.terminate()
                    try:
                        app.wait(timeout=5)
                    except sp.TimeoutExpired:
                        app.kill()

    # Attempt explicit saves too. A silent fallback on read is insufficient.
    with patch.dict(os.environ, env):
        check(settings.read() == {}, "followed an external preference")
        refused(lambda: settings.write({"mode": "window"}))
        refused(recovery.Journal().present, "M-STATE-ENTRY")
    after = list(map(identity, tracks))
    check(before == after and set(base.iterdir()) == (set(tracks) if mode == "links" else set()),
          "changed external files")
    if mode == "links":
        for path in tracks:
            (out/("kept-"+path.name)).write_bytes(path.read_bytes())
    return dict(case=mode, before=before, after=after, screenshots=shots, pid=app.pid, exit=app.returncode)


def run(out, installed):
    if installed:
        from bench_support import private_seat
        root = private_seat()
        check(out == root/"journey" and os.getuid() == 1000 and capture("systemd-detect-virt") == "qemu",
              "dedicated guest required")
        code = Path("/usr/lib/sky-gallery")
        build = dict(source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(),
                     version=capture("pacman", "-Q", "sky-gallery").split()[1])
    else:
        check(os.getenv("DISPLAY") and os.getenv("DISPLAY") == os.getenv("GALLERY_ISOLATED_DISPLAY")
              and not os.getenv("WAYLAND_DISPLAY") and os.getuid() != 0, "private X11 seat required")
        code = Path(__file__).resolve().parents[1]
        build = None
    sys.path.insert(0, str(code))
    from gallery import engine
    check((engine.binary() == "/usr/bin/sky-gallery") == installed
          and Path(engine.__file__).resolve() == code/"gallery/engine.py", "wrong Gallery")
    out.mkdir(mode=0o700)
    check(out.stat().st_mode & 0o777 == 0o700, "private evidence required")
    (out/"images").mkdir(mode=0o700)
    files = [out/"images"/name for name in ("01 冬日.png", "02 山谷.png")]
    for path, color in zip(files, COLORS, strict=True):
        Image.new("RGB", (720, 480), color).save(path)
    hashes = {name: digest(code/"gallery"/(name+".py")) for name in MODULES}
    result = dict(build=build, modules=hashes, pid=os.getpid(), uid=os.getuid(),
                  inputs=[digest(path) for path in files], windows=[])
    with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"], prefix="private-records-") as folder:
        root = Path(folder)
        result["fallback"] = fallback(root)
        result["journal"] = journal_cases(root, out)
        result["catalog"] = database_cases(root, out)
        result["recovery"] = interrupted_database(root, out)
        for mode in ("fifo", "links"):
            window = launch(engine.binary(), installed, out, root/mode, mode, files)
            result["windows"].append(window)
            check(result["inputs"] == [digest(path) for path in files], "input changed")
            print(mode, "two visible images, clean exit, records intact", flush=True)
    (out/"events.json").write_text(json.dumps(result, indent=2, sort_keys=True))
    print("verified", len(result["journal"]), "record conflicts and", len(result["catalog"]["cases"]),
          "linked auxiliary files", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    run(args.out.resolve(), args.installed)
