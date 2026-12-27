"""Collect installed catalogue operations on the dedicated Btrfs Arch guest.

Run GALLERY_TEST_GUEST=dedicated /usr/bin/python3 -IB migration_check.py TAG STEP
as the normal test user. Use the *same collector* for every step in ORDER.
Seed under the installed legacy version; install the complete target on the
same boot. Before nested, provision a private empty child subvolume called
volume under ~/runs/migration-profile-TAG/nested/photos. Restart normally
after nested. Copy only ~/runs/migration-real-TAG into private evidence.
No package operations, privilege changes or removal of prior runs here.
"""
import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import time

from PIL import Image

ORDER = ("seed", "partial-same", "finish-same", "partial-reboot", "nested", "finish-reboot", "finish-unproven")
GROUPS = ("same", "reboot", "unproven")
FILES = ("01-keep.png", "02-replace.png", "03-keep.jpg", "04-rename.jpg")
MOVED = "04-renamed.jpg"
NESTED = ("root.png", "same-device/same.png", "volume/child.png")
LEGACY = "e4bca66c6e1a6e159303ad2c7eb56bf4ff9ae727"
TAG = r"[a-z0-9][a-z0-9-]{0,63}"
ALL = {"png", "jpeg"}
CORE = ("sky-gallery", "sky-gallery-raster")
LIB = Path("/usr/lib/sky-gallery")


def check(ok, why):
    if not ok:
        raise ValueError(why)


def digest(data):
    return sha256(data).hexdigest()


def canonical(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()


def command(*args):
    return subprocess.check_output(args, env={"LC_ALL": "C", "PATH": "/usr/bin"},
                                   stdin=subprocess.DEVNULL, text=True, timeout=20).splitlines()


def private(folder):
    st = folder.lstat()
    check(folder.resolve() == folder and stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid()
          and stat.S_IMODE(st.st_mode) == 0o700, "private fixture directory required")


def read(path, *, installed=False):
    check(path.resolve() == path, "redirected file")
    with open(path, "rb", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
        st = os.fstat(stream.fileno())
        check(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == (0 if installed else os.getuid())
              and not st.st_mode & (0o022 if installed else 0o077)
              and 0 < st.st_size <= (16*1024**2 if installed else 512*1024), "unsafe input")
        data = stream.read(st.st_size+1)
        check(len(data) == st.st_size and os.fstat(stream.fileno()).st_ctime_ns == st.st_ctime_ns,
              "file changed during observation")
        return data


def save(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def installed(seed):
    check(not Path("/var/lib/pacman/db.lck").exists(), "active package transaction")
    rows = command("/usr/bin/pacman", "-Q")
    packages = dict(line.split(" ", 1) for line in rows if line.startswith(("sky-gallery ", "sky-gallery-")))
    version = packages["sky-gallery"]
    source = read(Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT"), installed=True).decode().strip()
    check(set(CORE) <= packages.keys() and set(packages.values()) == {version}, "inconsistent packages")
    if seed:
        check((version, source) == ("0.1.0-32", LEGACY), "wrong legacy build")
    else:
        check(len(packages) == 13 and re.fullmatch(r"\d+\.\d+\.\d+-[1-9]\d*", version)
              and int(version.rsplit("-", 1)[1]) >= 34, "complete target installation required")
    # Include every shipped Python module, the worker, raster manifest and
    # raster probe. The reviewer derives these pins from the audited archives.
    payload = {}
    for name in CORE:
        members = command("/usr/bin/pacman", "-Qql", name)
        hashes = {p[1:]: digest(read(Path(p), installed=True)) for p in members
                  if p.startswith("/usr/") and not p.endswith("/")}
        check(hashes and all(p.startswith("/usr/") for p in members), "unexpected package member")
        payload[name] = digest(canonical(hashes))
    return dict(packages=packages, source=source, payload=payload)


def guard():
    global Catalog, CatalogError, atomic, birth, directory, version
    home = Path.home()
    check(os.getuid() == os.geteuid() == 1000 and os.getenv("GALLERY_TEST_GUEST") == "dedicated"
          and sys.flags.isolated and sys.dont_write_bytecode and Path("/etc/arch-release").is_file()
          and command("/usr/bin/systemd-detect-virt") == ["qemu"]
          and home.parent == Path("/home") and re.fullmatch("[A-Za-z0-9_-]+", home.name)
          and (home/"runs").resolve() == home/"runs", "dedicated Arch guest and isolated interpreter required")
    marker = read(Path("/etc/gallery-clean-identity"), installed=True)
    check(marker.strip() and len(marker) <= 128, "missing machine marker")
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    check(re.fullmatch("[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot), "invalid boot")
    os.environ["SKY_GALLERY_ENGINE"] = "/usr/bin/sky-gallery"
    sys.path.insert(0, str(LIB))
    from gallery import atomic, engine
    from gallery.catalog import Catalog
    from gallery.catalog_scan import CatalogError, birth, directory, version
    check(engine.binary() == "/usr/bin/sky-gallery" and all(
        Path(m.__file__).resolve().parent == LIB/"gallery" for n, m in sys.modules.items()
        if n == "gallery" or n.startswith("gallery.")), "uninstalled application code")
    return dict(boot=boot, guest=digest(marker), uid=os.getuid())


def folder_info(path):
    private(path)
    with directory(path) as fd:
        fs, sub = bytearray(1024), bytearray(504)
        fcntl.ioctl(fd, 0x8400941F, fs)
        fcntl.ioctl(fd, 0x81F8943C, sub)
        st = os.fstat(fd)
        return dict(fsid=fs[16:32].hex(), tree=int.from_bytes(sub[:8], "little"), uuid=sub[296:312].hex(),
                    ino=st.st_ino, dev=st.st_dev, birth=birth(fd))


def picture(path, number):
    color = (36+22*number,)*3
    with path.open("xb") as stream:
        Image.new("RGB", (64+number, 49), color).save(
            stream, format="JPEG" if path.suffix == ".jpg" else "PNG", quality=100, subsampling=0)


def file_info(path):
    with open(path, "rb", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW | os.O_NONBLOCK)) as stream:
        stamp = version(os.fstat(stream.fileno()))
        data = read(path)
        check(stamp == version(path.lstat()) == version(os.fstat(stream.fileno())), "changed sample")
        return dict(version=stamp, birth=birth(stream.fileno()), sha256=digest(data))


def report(db, path, formats=ALL, *, recursive=False):
    try:
        result = db.scan(path, formats, recursive=recursive)
    except CatalogError as exc:
        return dict(error=str(exc))
    return dict(folder=result.folder, indexed=result.indexed, reused=result.reused, errors=result.errors)


def snapshot(out, name, db, action):
    check(not any(p.name.startswith(db.path.name+"-") for p in db.path.parent.iterdir()), "SQLite sidecar")
    data = read(db.path)
    visible = [[p.id, p.favorite, p.rating, p.revision] for p in db.query()]
    check(read(db.path) == data, "catalogue changed during query")
    save(out/(name+".sqlite3"), data)
    return dict(name=name, action=action, database=digest(data), visible=visible)


def originals(folder, names):
    private(folder)
    check({p.name for p in folder.iterdir()} == set(names), "unexpected sample set")
    return {n: file_info(folder/n) for n in names}


def seed(profile, out):
    result = {}
    for group in GROUPS:
        folder = profile/group
        photos = folder/"photos"
        photos.mkdir(mode=0o700, parents=True)
        for i, name in enumerate(FILES):
            picture(photos/name, i)
            if group == "same":
                save(out/name, read(photos/name))
        db = Catalog(folder/"library.sqlite3")
        action = report(db, photos)
        for i, entry in enumerate(db.query()):
            check(entry.path == photos/FILES[i], "seed order")
            db.mark(entry.id, favorite=True, rating=i+1)
            tag = db.collection("tag", "Group"+str(i), "#397acc")
            db.assign(entry.id, "tag", tag, True)
        result[group] = dict(root=folder_info(photos), files=originals(photos, FILES),
                             initial=snapshot(out, group, db, action))
    (profile/"nested/photos/same-device").mkdir(parents=True, mode=0o700)
    return result


def transition(profile, out, step):
    phase, group = step.split("-")
    folder = profile/group
    private(folder)
    photos = folder/"photos"
    previous = "seed" if phase == "partial" or group == "unproven" else "partial-"+group
    source = out.parent/previous
    private(source)
    prior = source/((group if previous == "seed" else "partial")+".sqlite3")
    db = Catalog(folder/"library.sqlite3")
    data = read(db.path)
    check(data == read(prior), "wrong catalogue before scan")
    before = originals(photos, FILES)
    initial = json.loads(read(out.parent/"seed"/"receipt.json"))["result"][group]
    check(all(before[n]["sha256"] == initial["files"][n]["sha256"] for n in FILES), "wrong fixture")
    probe, = db.probe()
    result = dict(root=folder_info(photos), files=before, previous=digest(data),
                  probe=snapshot(out, "probe", db, dict(state=probe["state"])))
    action = report(db, photos, {"png"} if phase == "partial" else ALL)
    result["scan"] = snapshot(out, phase, db, action)
    check(originals(photos, FILES) == before, "scan changed originals")
    if phase == "partial" or group == "unproven":
        return result
    retained = folder/"retained.png"
    save(retained, read(photos/FILES[1]))
    with directory(photos) as parent, directory(folder) as other:
        atomic.rename(parent, FILES[3], MOVED)
        atomic.rename(parent, FILES[1], retained.name, exchange=True, target_dir=other)
    names = (*FILES[:3], MOVED)
    final = originals(photos, names)
    result.update(changed=final, retained=file_info(retained),
                  rescan=snapshot(out, "rescan", db, report(db, photos)))
    check(originals(photos, names) == final, "second scan changed originals")
    return result


def nested(profile, out):
    folder = profile/"nested"
    private(folder)
    photos = folder/"photos"
    dirs = {n: folder_info(photos/n) for n in (".", "same-device", "volume")}
    check(set(photos.iterdir()) == {photos/"same-device", photos/"volume"}
          and all(not any((photos/d).iterdir()) for d in ("same-device", "volume"))
          and dirs["."]["dev"] == dirs["same-device"]["dev"] != dirs["volume"]["dev"]
          and dirs["."]["fsid"] == dirs["volume"]["fsid"], "empty, independent child subvolume required")
    for i, name in enumerate(NESTED, 4):
        picture(photos/name, i)
        save(out/Path(name).name, read(photos/name))
    result = dict(dirs=dirs, files={n: file_info(photos/n) for n in NESTED})
    for order, steps in (("forward", (".", "same-device", "volume")), ("reverse", ("volume", ".", "same-device"))):
        db = Catalog(folder/(order+".sqlite3"))
        check(not db.path.exists() and not db.path.is_symlink(), "nested catalogue already exists")
        result[order] = [snapshot(out, order+str(i), db, report(db, photos/path, recursive=path == "."))
                         for i, path in enumerate(steps)]
    check(result["files"] == {n: file_info(photos/n) for n in NESTED}, "nested scan changed originals")
    return result


def collect(tag, step):
    os.umask(0o077)
    check(re.fullmatch(TAG, tag) and step in ORDER, "invalid run or step")
    machine = guard()
    package = installed(step == "seed")
    base = Path.home()/"runs"
    root, profile = base/("migration-real-"+tag), base/("migration-profile-"+tag)
    index = ORDER.index(step)
    if not index:
        root.mkdir(mode=0o700)
        profile.mkdir(mode=0o700)
    private(root)
    private(profile)
    check({p.name for p in root.iterdir()} == set(ORDER[:index]), "wrong step or reused run")
    token, previous = secrets.token_hex(16), ""
    for name in ORDER[:index]:
        private(root/name)
        raw = read(root/name/"receipt.json")
        row = json.loads(raw)
        if name == "seed":
            token, first = row["token"], row["boot"]
        check(row["tag"] == tag and row["step"] == name and row["previous"] == previous and row["token"] == token
              and row["guest"] == machine["guest"] and (name == "seed" or row["installed"] == package)
              and (row["boot"] == first if name in ORDER[:5] else row["boot"] == machine["boot"]),
              "mixed runs, installations or boots")
        previous = digest(raw)
    check(not index or (machine["boot"] == first) == (index < 5), "wrong boot for step")
    out = root/step
    out.mkdir(mode=0o700)
    start = time.monotonic_ns()
    if step == "seed":
        result = seed(profile, out)
    elif step == "nested":
        result = nested(profile, out)
    else:
        result = transition(profile, out, step)
    check(installed(step == "seed") == package and guard() == machine, "guest or installation changed")
    row = dict(tag=tag, token=token, step=step, previous=previous, installed=package, start=start,
               end=time.monotonic_ns(), result=result, **machine)
    raw = canonical(row)
    save(out/"receipt.json", raw)
    print(step, digest(raw))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("step", choices=ORDER)
    args = parser.parse_args()
    collect(args.tag, args.step)
