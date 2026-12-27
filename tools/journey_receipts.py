"""Bind installed desktop evidence to the audited core package and the original event stream."""
from hashlib import sha256

from payloads import DOC, LIB, approved_bytes, decompress, package_files, regular_bytes
from journey_steps import check_log, exact, ordered
from record_modules import decode, require, verified_archives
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
