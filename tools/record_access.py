"""Reconcile independent ACL tool output, file identities and every decoded pixel."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import tarfile

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, verified_build
from record_save_races import pixels, regular

CASES = ("plain", "inherit", "deny", "both", "special")
ORDINARY = ["user::rw-", "group::r--", "other::---"]
RESTRICTED = ["user::rw-", "user:65534:---", "group::r--", "mask::r--", "other::r--"]
DEFAULT = ["user::rwx", "user:65534:r--", "group::---", "mask::r--", "other::---"]


def check_access(folder, stamp, storage):
    require(not folder.is_symlink() and folder.is_dir() and {file.name for file in folder.iterdir()}
            == {"events.json", "original.png", *CASES}, "unexpected test area")
    receipt = read(regular(folder/"events.json"))
    require(receipt["build"] == stamp and receipt["storage"] == storage and receipt["private"] == 0o700
            and re.fullmatch("[0-9a-f]{64}", storage), "build or isolation mismatch")
    for tool in ("getfacl", "setfacl"):
        require(re.fullmatch(tool+r" [0-9]+(?:\.[0-9]+)+", receipt[tool]), "missing ACL utility")
    source = regular(folder/"original.png")
    expected = Image.new("RGBA", (114, 76), (16, 105, 194, 255))
    expected.paste((245, 164, 22, 255), (4, 8, 33, 50))
    require(pixels(source) == (expected.size, expected.tobytes()), "wrong synthetic original")
    original = digest(source)
    require([row["case"] for row in receipt["cases"]] == list(CASES), "missing ACL case")
    for row in receipt["cases"]:
        case, before, after = row["case"], row["before"], row["after"]
        directory = folder/case
        result = directory/"image.png"
        require(not directory.is_symlink() and directory.is_dir() and list(directory.iterdir()) == [result],
                "missing or residual file")
        require(row["defaults"] == (DEFAULT if case in ("inherit", "both") else []),
                "missing or altered ACL inheritance")
        denied = case in ("deny", "both")
        refused = case == "special"
        mode = 0o2640 if refused else 0o644 if denied else 0o640
        require(before["access"] == after["access"] == (RESTRICTED if denied else ORDINARY)
                and before["mode"] == after["mode"] == mode, "changed Linux access rights")
        for key in ("uid", "gid", "device"):
            require(type(before[key]) is int and before[key] == after[key] and before[key] >= 0, "owner or device")
        require(before["uid"] not in (0, 65534) and (stamp is None or before["uid"] == 1000)
                and all(type(snapshot["inode"]) is int and snapshot["inode"] > 0 for snapshot in (before, after)),
                "wrong account or file identity")
        require(before["sha256"] == original and after["sha256"] == digest(regular(result)), "wrong image hash")
        if refused:
            require(row["result"] == "WRITE-ACCESS" and before == after and result.read_bytes() == source.read_bytes(),
                    "special permissions were not safely refused")
        else:
            require(row["result"] == "success" and before["inode"] != after["inode"]
                    and pixels(result) == pixels(source, rotate=True), "missing overwrite or wrong pixels")


def review(root, number, group):
    require(re.fullmatch("[0-9a-z-]+", group), "invalid group")
    ref, commit, version, _, packages, _ = verified_build(root, number)
    project = "sky-gallery-"+version.rsplit("-", 1)[0]
    with tarfile.open(packages/(project+".tar.gz"), "r:gz") as package:
        require(package.extractfile(project+"/SOURCE_COMMIT").read().decode().strip() == commit, "source mismatch")
        storage = sha256(package.extractfile(project+"/gallery/storage.py").read()).hexdigest()
    name = "access-real-"+group
    check_access(root/"evidence"/name, dict(source=commit, version=version), storage)
    rows = {
        "SAFE-35": [ref, "新文件未继承原图没有的读取授权，普通文件和默认 ACL 目录均核对身份及像素 · "
                    +name+"/events.json", "通过", "独立 getfacl 复读，所有者、所属组、权限位及访问表保持一致"],
        "SAFE-36": [ref, "目录默认授权与原图明确拒绝冲突时保留拒绝，特殊权限停止覆盖且原图完整 · "
                    +name+"/events.json", "通过", "另核对无默认 ACL 时的拒绝规则。只覆盖 Linux 本地 POSIX ACL"],
    }
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("number")
    parser.add_argument("group")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.number, args.group), ensure_ascii=False, indent=2))
