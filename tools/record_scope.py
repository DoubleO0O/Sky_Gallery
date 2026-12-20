"""Verify both consent routes against actual installed files and the final private catalogue."""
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
from payloads import regular_bytes
from record_filenames import exact
from record_modules import require


MODULES = ("app", "catalog", "catalog_db", "catalog_scan", "library_ui")
SHOTS = ("01-before", "02-refused", "03-approved")
ORDER = ("setup", SHOTS[0], "replaced", SHOTS[1], "selected-again", SHOTS[2], "finished")
SOURCES = {
    "01 云海 #1.png": "5b9a89274c0b646ba9910d744507524072588e8da8cc9b14b715b1de5d035957",
    "02 山谷 (青).png": "87f9f6877c725420a538cdfdbc0b0ea5d5c5e4d22661ff10db6cbf3bb6d2cc18",
}


def samples(folder):
    approved = folder/"桌面试图"
    other = folder/"未选择的目录"
    require({p.name for p in approved.iterdir()} == {*SOURCES, "03 损坏.png", "样本.json"}
            and {p.name for p in other.iterdir()} == {"不可索引.png"}, "unexpected sample set")
    require(regular_bytes(approved/"03 损坏.png", 64) == b"\x89PNG\r\n\x1a\nBad header", "damaged control")
    inputs = []
    for name, pixels in SOURCES.items():
        raw = regular_bytes(approved/name, 256*1024)
        with Image.open(BytesIO(raw), formats=("PNG",)) as src:
            require(src.mode == "RGB" and src.size == (960, 640) and src.n_frames == 1
                    and sha256(src.tobytes()).hexdigest() == pixels, "unexpected original")
        inputs.append((name, sha256(raw).hexdigest(), len(raw)))
    decoy = regular_bytes(other/"不可索引.png", 8192)
    with Image.open(BytesIO(decoy), formats=("PNG",)) as src:
        require(src.mode == "RGB" and src.size == (140, 75) and src.n_frames == 1
                and src.tobytes() == bytes((240, 11, 14))*140*75, "unexpected replacement")
    return inputs, sha256(decoy).hexdigest()


def catalogue(raw, run, inputs, favorite):
    # Never give SQLite a path to the original file, its sidecars or any user data.
    require(raw.startswith(b"SQLite format 3\0") and len(raw) <= 512*1024, "invalid catalogue snapshot")
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(raw)
        db.executescript("PRAGMA query_only=ON; PRAGMA trusted_schema=OFF; PRAGMA temp_store=MEMORY;")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 512*1024)
        db.set_progress_handler(lambda: 1, 100000)
        require(db.execute("PRAGMA user_version").fetchone() == (1,)
                and db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",), "invalid catalogue")
        schema = db.execute("SELECT type, name FROM sqlite_schema WHERE type!='index' LIMIT 5").fetchall()
        require(set(schema) == {("table", t) for t in ("roots", "pictures", "collections", "memberships")},
                "unexpected catalogue schema")
        roots = db.execute("SELECT id, path, state, recursive, videos, generation FROM roots LIMIT 2").fetchall()
        require(len(roots) == 1 and roots[0][2:] == ("ready", 0, 0, 1), "wrong selected roots")
        path = PurePosixPath(roots[0][1])
        require(path.is_absolute() and ".." not in path.parts and path.parts[-4:] ==
                ("runs", run, "journey", "桌面试图"), "wrong selected directory")
        # No WHERE present filter. An offline or unselected row is still a privacy failure.
        photos = db.execute("SELECT folder, rel, digest, size, present, kind, width, height, favorite, rating "
                            "FROM pictures ORDER BY rel LIMIT 3").fetchall()
        require(photos == [(roots[0][0], name, pin, size, 1, "png", 960, 640, int(favorite and i == 0), 0)
                           for i, (name, pin, size) in enumerate(inputs)], "wrong catalogue contents or marks")
        require(not db.execute("SELECT 1 FROM collections LIMIT 1").fetchone()
                and not db.execute("SELECT 1 FROM memberships LIMIT 1").fetchone(), "unexpected collections")


def records(rows, modules, favorite, inputs, decoy):
    exact(rows["setup"], dict(event="setup", installed=True, modules=modules), "different library code")
    exact(rows["replaced"], dict(event="replaced", roots=0, indexed=0, favorite=favorite, decoy=False,
                                 errors=["LIB-SELECTION"], created=False), "unapproved directory or partial index")
    exact(rows["selected-again"], dict(event="selected-again", roots=1, indexed=2, favorites=int(favorite),
                                       originals=[pin for _, pin, _ in inputs], unselected=decoy),
          "wrong re-selection or changed samples")


def review(root, build, run):
    require(re.fullmatch("[a-z0-9][a-z0-9-]{0,79}", run), "invalid run identifier")
    ref, stamp, modules = candidate(root, build, MODULES)
    locations = []
    for route in ("manual", "favorite"):
        favorite = route == "favorite"
        name = f"scope-{route}-real-{run}"
        folder = root/"evidence"/name/"journey"
        rows = receipts(folder, stamp, ORDER, SHOTS, ())
        inputs, decoy = samples(folder)
        records(rows, modules, favorite, inputs, decoy)
        data = folder/"XDG_DATA_HOME"/"sky-gallery"
        require({p.name for p in data.iterdir()} == {"library.sqlite3"}, "incomplete database snapshot")
        catalogue(regular_bytes(data/"library.sqlite3", 512*1024), name, inputs, favorite)
        locations.append(name+"/journey/events.json")
    result = {"SAFE-50": [ref, "手动添加及首次收藏均拒绝同名替换，重选前未建库 · "+"、".join(locations),
                          "通过", "逐库核对唯一目录和两张原图，未选图无记录，仅收藏入口标记首图"]}
    render(result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root.resolve(), args.build, args.run), ensure_ascii=False, indent=2))
