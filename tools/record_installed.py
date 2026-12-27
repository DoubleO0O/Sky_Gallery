"""Re-read installed files captured from the dedicated Arch guest without extracting them."""
import argparse
from hashlib import sha256
import io
from pathlib import Path
import json
import re
import sys
import tarfile
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from acceptance import render
from payloads import NAMES, compare_files, directories, record, regular_bytes, require, safe_name, verify
from record_modules import decode, original_packages


def check_listing(files, checks, ownership):
    require(set(ownership) == files.keys() and len(files) == len(checks) > 0, "missing ownership or pacman report")
    for key, line in zip(sorted(files), checks, strict=True):
        paths = files[key]
        expected = {"/"+p for p in paths} | {"/"+d+"/" for d in directories(paths)}
        require(len(ownership[key]) == len(expected) and set(ownership[key]) == expected
                and line == f"{key}: {len(expected)} total files, 0 altered files", "ownership/integrity "+key)


def readback(path, groups, approved=None):
    lookup = {name: key for key, files in groups.items() for name in files}
    require(lookup and len(lookup) == sum(map(len, groups.values())) and all(map(safe_name, lookup)),
            "wrong path or multiple owners")
    raw = regular_bytes(path, 32*1024**2)
    require(approved is None or sha256(raw).hexdigest() == approved, "unexpected capture")
    result = {key: {} for key in groups}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:", ignore_zeros=True) as archive:
        for item in archive:
            name = item.name
            key = lookup.get(name)
            require(key and name not in result[key] and item.type in (tarfile.REGTYPE, tarfile.AREGTYPE)
                    and not item.sparse and not item.pax_headers and not item.linkname
                    and item.size == groups[key][name]["size"], "unexpected captured member")
            payload = archive.extractfile(item).read()
            result[key][name] = record(payload, item.mode, item.uid, item.gid)
    compare_files(groups, result)
    return result


def review(root, number, tag, proof, approved):
    require(re.fullmatch("[a-z0-9-]+", tag), "group name required")
    build, original, _ = original_packages(root, number, proof, approved)
    ref, version = build["candidate"], build["version"]
    base = verify(build, original)
    name = "installed-real-"+tag
    folder = root/"evidence"/name
    names = {"verified.json", "owners.json", "before.json", "capture.tar", "after.json"}
    require(folder.is_dir() and not folder.is_symlink() and {p.name for p in folder.iterdir()} == names
            and all(not p.is_symlink() and p.is_file() and p.stat().st_size <= 32*1024**2 for p in folder.iterdir()),
            "unexpected installed-file evidence")
    raw = {name: regular_bytes(folder/name, 1024**2) for name in names-{"capture.tar"}}
    start, end = decode(raw["before.json"]), decode(raw["after.json"])
    checks = {name: sha256(data).hexdigest() for name, data in raw.items() if name != "after.json"}
    checks["capture.tar"] = end["files"]["capture.tar"]
    require(start["packages"] == [p+" "+version for p in NAMES] and start["uid"] == 1000
            and str(uuid.UUID(start["boot"])) == start["boot"]
            and all(re.fullmatch("[0-9a-f]{64}", start[k]) for k in ("inventory", "pacman_log"))
            and re.fullmatch("[0-9a-f]{64}", checks["capture.tar"])
            and end == dict(system=start, proof=approved, status=0, files=checks),
            "transaction, changed input or incomplete readback")
    observed = decode(raw["verified.json"])
    require(observed == base | {"mode": "installed", "pacman": observed["pacman"]}, "package payloads differ")
    check_listing(base["files"], observed["pacman"], decode(raw["owners.json"]))
    readback(folder/"capture.tar", base["files"], checks["capture.tar"])
    count = base["file_count"]
    rows = {"DEL-03": [ref, f"13 个原包与 {count} 个实装文件一致，另从来宾复读字节、长度、权限与属主 · "
                       +name+"/after.json", "通过", "包归属、完整性、私有目录、起止安装清单和事务日志均已核对"]}
    render(rows)
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("build")
    p.add_argument("tag")
    p.add_argument("proof", type=Path)
    p.add_argument("approved", help="independently verified SHA-256 of BUILD.json")
    args = p.parse_args()
    print(json.dumps(review(args.root.resolve(), args.build, args.tag, args.proof, args.approved),
                     ensure_ascii=False, indent=2))
