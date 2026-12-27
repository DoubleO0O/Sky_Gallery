"""Reconcile the installed organizer journey with the original pictures and committed catalogue."""
import argparse
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3

from PIL import Image

from acceptance import render
from journey_receipts import candidate, receipts
from journey_steps import exact
from payloads import approved_bytes, regular_bytes
from record_modules import decode, require
from record_scope import MODULES, SOURCES


SHOTS = ("01-readonly", "02-aborted", "03-conflict", "04-restored")
ORDER = ("setup", "created", "readonly", SHOTS[0], "aborted", SHOTS[1], "concurrent", "conflict",
         SHOTS[2], "retried", "restored", SHOTS[3], "finished")
TABLES = ("roots", "pictures", "collections", "memberships")
LIMIT = 512*1024


def samples(folder):
    source = folder/"桌面试图"
    require(source.resolve() == source and {p.name for p in source.iterdir()} ==
            {*SOURCES, "03 损坏.png", "样本.json"}, "wrong original files")
    require(regular_bytes(source/"03 损坏.png", 64) == b"\x89PNG\r\n\x1a\nBad header", "damaged control")
    inputs, manifest = [], []
    for name, expected in SOURCES.items():
        raw = regular_bytes(source/name, 256*1024)
        with Image.open(BytesIO(raw), formats=("PNG",)) as image:
            require(image.mode == "RGB" and image.size == (960, 640) and image.n_frames == 1
                    and sha256(image.tobytes()).hexdigest() == expected, "wrong original pixels")
            center = [*image.getpixel((480, 320)), 255]
        pin = sha256(raw).hexdigest()
        inputs.append((name, pin, len(raw)))
        manifest.append(dict(name=name, width=960, height=640, rgba=center, sha256=pin))
    exact(decode(regular_bytes(source/"样本.json", 4096)), manifest, "sample manifest differs")
    return inputs


def records(rows, modules, inputs):
    def match(step, **values):
        exact(rows[step], dict(event=step, **values), "wrong organizer step "+step)

    match("setup", installed=True, modules=modules)
    match("created", revision=2, selected=True, favorite=True)
    match("readonly", revision=2, selected=True, checked=True, code="LIB-DATABASE")
    match("aborted", revision=2, tags=0, name="青蓝", code="LIB-DATABASE")
    match("concurrent", revision=3, windows=2, rating=4, selected=True)
    match("conflict", revision=3, rating=4, selected=True, checked=True, name="青蓝", code="LIB-CONFLICT")
    match("retried", revision=4, selected=False, checked=False, name="青蓝")
    match("restored", revision=6, selected=True, tag=True, name="", originals=[pin for _, pin, _ in inputs])


def screens(folder, rows):
    # Re-encoding a stale capture must not count as a new display state.
    seen = set()
    for key in SHOTS:
        raw = approved_bytes(folder/(key+".png"), rows[key]["screenshot"], 4*1024**2)
        with Image.open(BytesIO(raw), formats=("PNG",)) as picture:
            require(picture.size == (1920, 1080) and picture.n_frames == 1, "unexpected screen")
            rgb = picture.convert("RGB")
        pixels = sha256(rgb.tobytes()).digest()
        require(rgb.getcolors(32) is None and pixels not in seen, "empty or repeated organizer screen")
        seen.add(pixels)


def contents(db, run, inputs):
    schema = db.execute("SELECT type, name, tbl_name FROM sqlite_schema LIMIT 13").fetchall()
    expected = {("table", name, name) for name in TABLES}
    expected.update(("index", f"sqlite_autoindex_{name}_1", name) for name in TABLES)
    expected.update(("index", name, "pictures") for name in ("live_entry", "by_hash", "by_object", "by_date"))
    require(len(schema) == len(expected) and set(schema) == expected, "unexpected catalogue schema or trigger")
    require(db.execute("PRAGMA user_version").fetchone() == (1,)
            and db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",)
            and db.execute("PRAGMA foreign_key_check").fetchone() is None, "invalid catalogue")
    roots = db.execute("SELECT id, path, state, recursive, videos, generation FROM roots LIMIT 2").fetchall()
    require(len(roots) == 1 and roots[0][2:] == ("ready", 0, 0, 1) and isinstance(roots[0][1], str),
            "unexpected catalogue root")
    path = PurePosixPath(roots[0][1])
    require(path.is_absolute() and str(path) == roots[0][1] and ".." not in path.parts and path.parts[-4:] ==
            ("runs", run, "journey", "桌面试图"), "wrong selected directory")
    # Do not join or filter these tables: an unmatched, offline or extra row
    # is a failure even if it would be hidden from the regular browser.
    photos = db.execute("""SELECT id,folder,rel,folded,digest,size,present,kind,width,height,favorite,rating,revision
                           FROM pictures ORDER BY rel LIMIT 3""").fetchall()
    require(len(photos) == len(inputs) == 2 and all(type(row[0]) is str and re.fullmatch("[0-9a-f]{32}", row[0])
                                                   for row in photos) and photos[0][0] != photos[1][0],
            "wrong picture identities")
    for i, (name, pin, size) in enumerate(inputs):
        marks = (1, 4, 6) if i == 0 else (0, 0, 0)
        require(photos[i][1:] == (roots[0][0], name, name.casefold(), pin, size, 1, "png", 960, 640, *marks),
                "wrong picture, rating or revision")
    groups = db.execute("SELECT id,kind,name,folded,color FROM collections ORDER BY kind LIMIT 3").fetchall()
    require([row[1:] for row in groups] == [("album", "远足", "远足", ""), ("tag", "青蓝", "青蓝", "#397acc")],
            "wrong or partially created collections")
    memberships = db.execute("SELECT collection,picture FROM memberships ORDER BY collection LIMIT 3").fetchall()
    require(memberships == sorted((group[0], photos[0][0]) for group in groups), "wrong collection membership")


def catalogue(raw, run, inputs):
    require(100 <= len(raw) <= LIMIT and raw.startswith(b"SQLite format 3\0"), "invalid catalogue snapshot")
    page_size = int.from_bytes(raw[16:18], "big")
    require((65536 if page_size == 1 else page_size)*int.from_bytes(raw[28:32], "big") == len(raw),
            "truncated or appended catalogue data")
    # Inspect one bounded byte snapshot in memory. Never open a path, recover
    # a journal or run schema-defined functions from the submitted catalogue.
    try:
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(raw)
            db.executescript("PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; PRAGMA temp_store=MEMORY;")
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, LIMIT)
            db.set_progress_handler(lambda: 1, 100000)
            contents(db, run, inputs)
    except sqlite3.Error as error:
        raise ValueError("invalid organizer snapshot") from error


def check_organizer(folder, stamp, modules):
    rows = receipts(folder, stamp, ORDER, SHOTS, ())
    inputs = samples(folder)
    records(rows, modules, inputs)
    screens(folder, rows)
    data = folder/"XDG_DATA_HOME"/"sky-gallery"
    require(data.resolve() == data and {p.name for p in data.iterdir()} == {"library.sqlite3"},
            "unexpected catalogue file or sidecar")
    catalogue(regular_bytes(data/"library.sqlite3", LIMIT), folder.parent.name, inputs)


def review(root, build, run):
    require(re.fullmatch("[a-z0-9][a-z0-9-]{0,79}", run), "invalid run identifier")
    ref, stamp, modules = candidate(root, build, MODULES)
    group = "organizer-real-"+run
    check_organizer(root/"evidence"/group/"journey", stamp, modules)
    location = " · "+group+"/journey/events.json"
    result = {
        "U6-16": [ref, "只读时勾选复原，关联写入失败时未留下新标签，重试后相册和标签均关联首图"+location,
                  "通过", "核对两份原件、图库记录和两次写入失败后的版本号"],
        "U6-17": [ref, "另一窗口改为四星后，旧操作被拒绝并刷新，核对后重试才取消勾选"+location,
                  "通过", "冲突保留输入，最终首图仍为四星和收藏，次图无标记"],
    }
    render(result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root.resolve(), args.build, args.run), ensure_ascii=False, indent=2))
