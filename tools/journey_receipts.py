"""Bind installed desktop evidence to the audited core package and the original event stream."""
from hashlib import sha256
import re

from payloads import DOC, LIB, approved_bytes, decompress, package_files, regular_bytes
from record_filenames import exact
from record_modules import decode, require, verified_archives
from record_selection import check_log
from record_ui import events_for, session


def candidate(root, build, names):
    # Retain the original package audit to pin the re-opened core archive.
    (ref, source, version, _, packages, suffix), audited = verified_archives(root, build)
    core = "sky-gallery"+suffix
    with decompress(approved_bytes(packages/core, audited[core])) as archive:
        files = package_files(archive)
    require(files[DOC+"SOURCE_COMMIT"]["sha256"] == sha256((source+"\n").encode()).hexdigest(), "wrong package source")
    modules = {name: files[LIB+"gallery/"+name+".py"]["sha256"] for name in names}
    stamp = dict(source=source, version=version)
    return ref, stamp, modules


def ordered(events, order, captures):
    require(type(events) is list and len(events) == len(order)
            and all(type(e) is dict and e.get("event") == name for e, name in zip(events, order, strict=True)),
            "missing, repeated or reordered step")
    rows = dict(zip(order, events, strict=True))
    exact(rows["finished"], dict(event="finished", status=0), "incomplete window close")
    pins = set()
    for name in captures:
        pin = rows[name].get("screenshot")
        require(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin) and pin not in pins, "missing or reused screen")
        exact(rows[name], dict(event=name, screenshot=pin), "unexpected screenshot data")
        pins.add(pin)
    return rows


def receipts(folder, stamp, order, shots, expected):
    require(folder.is_dir() and folder.resolve() == folder, "unexpected evidence directory")
    require((folder/"installed.json").is_file(), "missing installed candidate")
    exact(decode(regular_bytes(folder/"installed.json", 1024)), stamp, "different installed candidate")
    root = folder.parent
    for name in ("versions.txt", "outputs.json"):
        regular_bytes(root/name, 65536)
    log = regular_bytes(root/"test.log", 512*1024)
    session(root)
    events = decode(regular_bytes(folder/"events.json", 128*1024))
    rows = ordered(events, order, shots)
    check_log(log, events)
    wanted = {"events.json", "installed.json", *expected, *(s+".png" for s in shots)}
    require({p.name for p in folder.iterdir() if not p.is_dir() or p.is_symlink()} == wanted,
            "extra, redirected or missing files")
    for name in shots:
        regular_bytes(folder/(name+".png"), 4*1024**2)
    observed, _ = events_for(folder, stamp, shots)
    exact(observed, events, "changed events")
    return rows
