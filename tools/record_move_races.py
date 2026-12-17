"""Reconstruct rename and trash races from the separate writers and retained files."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import tarfile
from urllib.parse import quote_from_bytes, unquote_to_bytes

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, verified_build
from record_save_races import regular


def check_files(folder, stamp, modules):
    require(folder.is_dir() and not folder.is_symlink(), "invalid receipt directory")
    report = read(regular(folder/"events.json"))
    require(report["build"] == stamp and report["modules"] == modules
            and set(modules) == {"storage.py", "trash.py"}
            and all(re.fullmatch("[a-f0-9]{64}", d) for d in modules.values()), "candidate or library mismatch")
    labels = ("first.png", "second.png", "third.png")
    inputs = {}
    for i, name in enumerate(labels):
        size = (135+7*i, 83+3*i)
        expected = Image.new("RGB", size, (50, 50+60*i, 150))
        expected.paste((236, 75, 63), (9+i, 3, 30+i, 44))
        path = regular(folder/name)
        with Image.open(path) as im:
            require(im.format == "PNG" and im.size == size and im.mode == "RGB"
                    and im.tobytes() == expected.tobytes(), "wrong original pixels")
        inputs[name] = digest(path)
    original, other, third = inputs.values()
    require(report["inputs"] == list(inputs.values()), "input hashes")

    src, moved, dst = "photo.png", "moved.png", "batch-001.png"
    cases = {
        "rename-swap": ("WRITE-CHANGED", "before", {src: other, moved: original}),
        "rename-blocked": ("WRITE-MOVE-CONFLICT", "before occupied", {src: third, dst: other, moved: original}),
        "rename-read": ("WRITE-MOVE-CONFLICT", "read", {dst: other, moved: original}),
        "rename-sync": ("WRITE-CHANGED", "sync", {src: other}),
        "rename-folder": ("WRITE-CHANGED", "folder", {src: other, dst: third}),
        "trash-swap": ("WRITE-CHANGED", "before", {src: other, moved: original}),
        "trash-blocked": ("WRITE-TRASH-CONFLICT", "before occupied", {src: third, moved: original}),
    }
    expected_paths = inputs | {"detached/photo.png": original, "profile/Trash/files/photo.png": other}
    pids = [report["controller"]]
    require(len(report["cases"]) == len(cases), "incomplete move evidence")
    for (name, (code, stages, files)), step in zip(cases.items(), report["cases"], strict=True):
        require(step["case"] == name and step["code"] == code and files == step["files"],
                "incorrect move result "+name)
        writers = step["writers"]
        require([w["phase"] for w in writers] == stages.split(), "missing writer")
        for w in writers:
            late = w["phase"] == "occupied"
            require(w["initial"] == (None if late else original) and w["after"] == (third if late else other),
                    "writer content")
            pids.append(w["pid"])
        expected_paths.update({name+"/"+file: sha for file, sha in files.items()})
    require(len(pids) == len(set(pids)) == 10 and all(type(p) is int and p > 0 for p in pids),
            "independent writer processes required")

    receipt = "profile/Trash/info/photo.png.trashinfo"
    actual = {}
    for path in folder.rglob("*"):
        require(not path.is_symlink(), "unexpected symlink")
        if not path.is_dir():
            relative = path.relative_to(folder).as_posix()
            if relative not in (receipt, "events.json"):
                actual[relative] = digest(regular(path))
    require(actual == expected_paths, "unexpected retained, missing or changed files")
    header, path, date = regular(folder/receipt).read_text().splitlines()
    original = unquote_to_bytes(path.removeprefix("Path="))
    parts = original.split(b"/")
    require(header == "[Trash Info]" and path.startswith("Path=/")
            and path == "Path="+quote_from_bytes(original) and len(parts) >= 4
            and parts[-3:] == [folder.name.encode(), b"trash-blocked", b"photo.png"]
            and (stamp is None or parts[-4] == b"runs") and b"\0" not in original
            and not set(parts[1:]).intersection((b".", b"..", b"")) and date.startswith("DeletionDate="),
            "invalid recovery path")
    datetime.strptime(date, "DeletionDate=%Y-%m-%dT%H:%M:%S")


def review(root, number, group):
    require(re.fullmatch("[0-9a-z-]+", group), "invalid group")
    ref, commit, version, _, packages, _ = verified_build(root, number)
    project = "sky-gallery-"+version.rsplit("-", 1)[0]
    with tarfile.open(packages/(project+".tar.gz"), "r:gz") as package:
        require(package.extractfile(project+"/SOURCE_COMMIT").read().decode().strip() == commit, "source mismatched")
        modules = {n: sha256(package.extractfile(project+"/gallery/"+n).read()).hexdigest()
                   for n in ("storage.py", "trash.py")}
    name = "move-real-"+group
    check_files(root/"evidence"/name, dict(source=commit, version=version), modules)
    facts = {
        "SAFE-30": "改名前换入的文件回到原名，冲突时保留占位者和两份图片，均拒绝成功",
        "SAFE-31": "替换输出名、同步时写入、交换父目录均被检出，重新逐项核对字节及位置",
        "SAFE-32": "回收时换入的图像被退回，后来者占位时保留图像和完整回收记录，提示冲突",
    }
    rows = {key: [ref, fact+" · "+name+"/events.json", "通过",
                  "九次独立进程操作，均为生成样图，另核对普通回收站与不可用路径"]
            for key, fact in facts.items()}
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("number")
    parser.add_argument("group")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.number, args.group), ensure_ascii=False, indent=2))
