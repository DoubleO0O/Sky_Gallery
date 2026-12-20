"""Reconcile two installed Gallery runs without opening a guest path or a live catalogue."""
import argparse
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3

from PIL import Image, ImageStat

from acceptance import render
from journey_receipts import candidate, receipts
from journey_steps import exact
from payloads import approved_bytes, regular_bytes
from record_modules import decode, require
from record_organizer import LIMIT, samples
from record_scope import SOURCES
from volume_journey import MODULES, ORDER, SHOTS


KEYS = {
    "saved": ("f space space Home Down Down Down Down Return space space shift+b t r f s 3 3 Return "
              "space ctrl+l Right 1 ctrl+shift+s space").split(),
    "rescanned": "ctrl+shift+r space Left ctrl+l space space space space".split(),
    "rejected": "Right space ctrl+l ctrl+n ctrl+shift+r space Left".split(),
}
STEPS = {"save": ("saved",), "restore": ("rescanned", "rejected")}
VISIBLE = {"01-first": 0, "04-second": 1, "03-second": 1, "04-first": 0, "06-unaffected": 1}
REPEATED = ("03-second", "06-unaffected")
# Canonical JSON of (type, name, tbl_name, sql) in name order for schema 1.
# Never execute submitted DDL. Check this before querying any application table.
SCHEMA_PIN = "45eaf1fb08a873efc2ec77a74439b1416926a8d55754bd26ab55a3459cad6c2f"


def fields(row, keys):
    require(type(row) is dict and set(row) == set(keys.split()), "unexpected receipt fields")


def matches(value, pattern):
    return type(value) is str and re.fullmatch(pattern, value) is not None


def object_key(volume, ino, birth):
    require(type(ino) is int and 0 < ino < 2**64 and matches(birth, r"[1-9][0-9]{0,18}\.[0-9]{9}"),
            "invalid inode or creation time")
    return sha256(f"{volume}:{ino}:{birth}".encode("ascii")).hexdigest()


def identity(volume, row, size):
    fields(row, "birth version")
    version = row["version"]
    require(matches(version, r"[1-9][0-9]{0,19}(?:,[1-9][0-9]{0,19}){4}"), "invalid file version")
    device, ino, length, mtime, ctime = map(int, version.split(","))
    require(length == size and device < 2**64 and max(mtime, ctime) < 2**63, "invalid sample version")
    return device, ino, object_key(volume, ino, row["birth"])


def setup(row, phase, modules, inputs):
    fields(row, "event phase boot modules volume root files originals")
    require(row["event"] == "setup" and row["phase"] == phase and row["modules"] == modules
            and row["originals"] == [pin for _, pin, _ in inputs], "wrong installed modules or samples")
    require(matches(row["boot"], "[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
            and int(row["boot"].replace("-", ""), 16), "invalid boot")
    fs, root = row["volume"], row["root"]
    fields(fs, "fsid tree uuid")
    fields(root, "ino birth")
    require(type(fs["tree"]) is int and 0 < fs["tree"] < 2**64
            and all(matches(fs[k], "[0-9a-f]{32}") and int(fs[k], 16) for k in ("fsid", "uuid")),
            "invalid Btrfs identity")
    raw = bytes.fromhex(fs["fsid"]) + fs["tree"].to_bytes(8, "little") + bytes.fromhex(fs["uuid"])
    volume = "btrfs-"+sha256(raw).hexdigest()
    token = object_key(volume, root["ino"], root["birth"])
    require(type(row["files"]) is list and len(row["files"]) == 2, "incorrect file count")
    items = [identity(volume, f, source[2]) for f, source in zip(row["files"], inputs, strict=True)]
    require(items[0][0] == items[1][0] and len({root["ino"], items[0][1], items[1][1]}) == 3,
            "not two distinct files on this volume")
    return volume, token, items


def pair(saved, restored, modules, inputs):
    before, now = saved["setup"], restored["setup"]
    volume, token, items = setup(before, "save", modules, inputs)
    other, new_token, after = setup(now, "restore", modules, inputs)
    require(before["boot"] != now["boot"], "same boot")
    require((volume, token) == (other, new_token) and before["volume"] == now["volume"]
            and before["root"] == now["root"], "different Btrfs tree or folder")
    for i in range(2):
        require(items[i][1:] == after[i][1:] and before["files"][i]["version"].split(",")[1:] ==
                now["files"][i]["version"].split(",")[1:], "original changed across boots")
    change = restored["replaced"]
    fields(change, "event before after digest")
    require(change["event"] == "replaced" and change["before"] == now["files"][0]
            and change["digest"] == inputs[0][1], "unexpected replacement source")
    replacement = identity(volume, change["after"], inputs[0][2])
    require(replacement[0] == after[0][0] and replacement[1] not in
            {now["root"]["ino"], after[0][1], after[1][1]}, "not a new inode on this volume")
    return token, [items[0][2], items[1][2], replacement[2]]


def visual(folder, source):
    name, pin, size = source
    with Image.open(BytesIO(approved_bytes(folder/"桌面试图"/name, pin, size)), formats=("PNG",)) as image:
        image.thumbnail((128, 128), Image.Resampling.LANCZOS)
        gray = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        bits = "".join(str(int(gray.getpixel((x, y)) > gray.getpixel((x+1, y)))) for y in range(8) for x in range(8))
        means = bytes(round(c) for c in ImageStat.Stat(image.convert("RGBA")).mean)
    return f"{int(bits, 2):016x}"+means.hex()


def screens(folder, phase, rows):
    pixels = tuple(SOURCES.values())
    seen = {}
    if phase == "restore":
        first, later = (rows[n] for n in REPEATED)
        for row in (first, later):
            fields(row, "event screenshot ns window")
            require(all(type(row[k]) is int and 0 < row[k] < 2**63 for k in ("ns", "window")),
                    "missing capture time or window")
        require(first["ns"] < later["ns"] and first["window"] != later["window"],
                "not distinct ordered restore windows")
    for name in SHOTS[phase]:
        data = approved_bytes(folder/(name+".png"), rows[name]["screenshot"], 4*1024**2)
        with Image.open(BytesIO(data), formats=("PNG",)) as image:
            require(image.size == (1920, 1080) and image.n_frames == 1, "unexpected display")
            rgb = image.convert("RGB")
        raw = rgb.tobytes()
        pin = sha256(raw).digest()
        # The same image really is restored twice. Even the complete screens
        # may be identical. No other pair of states can reuse a capture.
        require((pin not in seen or (seen[pin], name) == REPEATED) and rgb.getcolors(32) is None,
                "empty or repeated screen")
        seen[pin] = name
        if name in VISIBLE:
            # The private seat uses the normal 51 px header and 23 px status bar.
            view = rgb.crop((480, 234, 1440, 874))
            require(sha256(view.tobytes()).hexdigest() == pixels[VISIBLE[name]], "wrong visible picture")
        elif name in ("01-empty", "02-continue", "07-refused"):
            # A consent dialog could hide the centre but not the two long,
            # solid foreground bands in these specific reference landscapes.
            require(all(bytes(color)*64 not in raw for color in ((27, 45, 75), (14, 51, 58))),
                    "picture visible without consent or after replacement")


def tables(raw):
    require(100 <= len(raw) <= LIMIT and raw.startswith(b"SQLite format 3\x00")
            and raw[18:20] == b"\x01\x01", "invalid or uncheckpointed catalogue")
    size = int.from_bytes(raw[16:18], "big")
    require((65536 if size == 1 else size)*int.from_bytes(raw[28:32], "big") == len(raw),
            "truncated or appended catalogue")
    try:
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(raw)
            db.executescript("PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; PRAGMA temp_store=MEMORY;")
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, LIMIT)
            db.set_progress_handler(lambda: 1, 100000)
            schema = db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY name LIMIT 13").fetchall()
            require(sha256(json.dumps(schema, separators=(",", ":")).encode()).hexdigest() == SCHEMA_PIN
                    and db.execute("PRAGMA user_version").fetchone() == (1,), "wrong schema or trigger")
            require(db.execute("PRAGMA integrity_check(1)").fetchone() == ("ok",)
                    and db.execute("PRAGMA foreign_key_check").fetchone() is None, "damaged catalogue")
            # Return all rows, including unassociated collections and offline versions.
            return (db.execute("SELECT * FROM roots LIMIT 2").fetchall(),
                    db.execute("SELECT * FROM pictures ORDER BY id LIMIT 4").fetchall(),
                    db.execute("SELECT * FROM collections LIMIT 2").fetchall(),
                    db.execute("SELECT * FROM memberships LIMIT 2").fetchall())
    except sqlite3.Error as error:
        raise ValueError("invalid SQLite snapshot") from error


def snapshot(folder, step, row):
    fields(row, "event database session ids index blocked keys")
    ids = row["ids"]
    require(type(ids) is list and len(ids) == 2 and all(matches(i, "[a-f0-9]{32}") for i in ids)
            and ids[0] != ids[1], "invalid live IDs")
    exact(row, dict(event=step, database=row["database"], session=row["session"], ids=ids,
                    index=int(step == "saved"), blocked="SG-CHANGED" if step == "rejected" else "",
                    keys=KEYS[step]), "wrong keys, position or recovery outcome")
    return (tables(approved_bytes(folder/(step+".sqlite3"), row["database"], LIMIT)),
            approved_bytes(folder/(step+".json"), row["session"], 8192))


def reconcile(run, saved, restored, inputs, visuals, token, signatures, snapshots):
    ids = saved["saved"]["ids"]
    current = restored["rejected"]["ids"]
    require(restored["rescanned"]["ids"] == ids and current[1] == ids[1] and current[0] not in ids,
            "changed original or inherited picture ID")
    roots = snapshots["saved"][0][0]
    require(len(roots) == 1 and type(roots[0][1]) is str, "missing private root")
    folder = PurePosixPath(roots[0][1])
    require(folder.anchor == "/" and str(folder) == roots[0][1] and ".." not in folder.parts
            and len(folder.parts) == 6 and folder.parts[1] == "home"
            and matches(folder.parts[2], "[a-zA-Z0-9_-]+")
            and folder.parts[-3:] == ("runs", "volume-profile-"+run, "桌面试图"), "wrong private root")
    files = [[str(folder/src[0]), original["version"], key] for src, original, key in
             zip(inputs, saved["setup"]["files"], signatures[:2], strict=True)]
    session = snapshots["saved"][1]
    data = decode(session)
    try:
        tab = data["windows"][0]["tabs"][0]
        transform = {k: tab[k] for k in ("zoom", "dx", "dy")}
    except (KeyError, TypeError, IndexError) as error:
        raise ValueError("missing saved view") from error
    require(all(type(n) in (int, float) for n in transform.values())
            and transform == dict(zoom=1, dx=0, dy=0), "wrong saved zoom or position")
    tab = dict(files=files, index=1, part=0, lock=False, **transform)
    exact(data, dict(schema=1, windows=[dict(tabs=[tab], active=0)]), "wrong saved session")
    for generation, step in enumerate(("saved", "rescanned", "rejected"), 1):
        (roots, pictures, collections, memberships), raw = snapshots[step]
        require(raw == session, "session overwritten between runs")
        exact(roots, [(1, str(folder), token, "ready", 0, 0, generation)], "wrong root, key or scan generation")
        exact(collections, [(1, "tag", "Btrfs33", "btrfs33", "#397acc")], "wrong tag")
        exact(memberships, [(1, ids[0])], "wrong tag membership")
        versions = (saved if step == "saved" else restored)["setup"]["files"]
        replaced = step == "rejected"
        expected = []
        for i, ident in enumerate([*ids, current[0]] if replaced else ids):
            n = i % 2
            name, pin, size = inputs[n]
            version = (versions[i] if i < 2 else restored["replaced"]["after"])["version"]
            marks = (1, 4, 3) if i == 0 else (0, 0, 0)
            expected.append((ident, 1, int(i != 0 or not replaced), name, name.casefold(), signatures[i],
                             version, pin, visuals[n], "", "png", size, 960, 640, *marks))
        exact(pictures, sorted(expected), "incorrect photo identity, offline record or marks")


def check_volume(root, run, stamp, modules):
    require(matches(run, "[a-z0-9][a-z0-9-]{0,63}"), "invalid volume run")
    runs, snapshots, folders = {}, {}, {}
    for phase, steps in STEPS.items():
        folder = folders[phase] = root/("volume-"+phase+"-real-"+run)/"journey"
        extra = {s+ext for s in steps for ext in (".sqlite3", ".json")}
        # receipts enforces unique plain screenshots. The second picture
        # carries additional focus/time fields and gets its own check above.
        shots = [name for name in SHOTS[phase] if name not in REPEATED]
        if phase == "restore":
            for name in REPEATED:
                extra.add(name+".png")
                regular_bytes(folder/(name+".png"), 4*1024**2)
        rows = runs[phase] = receipts(folder, stamp, ORDER[phase], shots, extra)
        require({p.name for p in folder.iterdir() if p.is_dir()} == {"桌面试图"}, "unexpected profile or sidecar")
        for step in steps:
            snapshots[step] = snapshot(folder, step, rows[step])
    inputs = samples(folders["save"])
    require(samples(folders["restore"]) == inputs, "different originals")
    visuals = [visual(folders["save"], src) for src in inputs]
    token, signatures = pair(runs["save"], runs["restore"], modules, inputs)
    reconcile(run, runs["save"], runs["restore"], inputs, visuals, token, signatures, snapshots)
    for phase, folder in folders.items():
        screens(folder, phase, runs[phase])


def review(root, build, run):
    require(matches(run, "[a-z0-9][a-z0-9-]{0,63}"), "invalid volume run")
    ref, stamp, modules = candidate(root, build, MODULES)
    check_volume(root/"evidence", run, stamp, modules)
    where = " · "+"、".join("volume-"+p+"-real-"+run+"/journey/events.json" for p in STEPS)
    results = {
        "U2-09": [ref, "重启后空窗等待确认，继续浏览恢复第二张原大位置，返回首图，两幅画面逐像素一致"+where,
                  "通过", "同一 Btrfs 子卷与私有资料，保存的双图列表和身份记录全程未改写"],
        "U6-18": [ref, "两个启动标识不同，重新扫描后两图身份不变，首图仍有收藏、四星和蓝色标签"+where,
                  "通过", "核对子卷、目录和文件创建时间，第二张没有标记"],
        "U6-19": [ref, "相同字节换入新文件后，原标记留在离线记录，新图无标记，旧会话提示 SG-CHANGED"+where,
                  "通过", "核对三次扫描、文件编号、图片内容及拒绝显示的画面，旧原件另存"],
    }
    render(results)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root.resolve(), args.build, args.run), ensure_ascii=False, indent=2))
