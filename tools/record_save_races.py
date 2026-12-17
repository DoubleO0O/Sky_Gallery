"""Verify both writers' files, conflict receipts and standalone GTK draft recovery."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tarfile

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, screenshots, verified_build
from record_ui import events_for, session

CASES = ("held", "displaced", "published", "copy")
DRAFTS = ("replacement", "removed")
PENDING = {
    "hidden-edit": ["close", "earlier-consent", "trash", "batch", "overwrite", "tab-marker"],
    "late-read": ["close", "late-read"],
}


def regular(path):
    require(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= 16_777_216,
            "missing or unexpected file")
    return path


def pixels(path, rotate=False):
    with Image.open(regular(path)) as image:
        require(image.format == "PNG" and image.width*image.height <= 1_000_000, "invalid fixture")
        rgba = image.convert("RGBA")
        if rotate:
            rgba = rgba.transpose(Image.Transpose.ROTATE_270)
        return rgba.size, rgba.tobytes()


def case_files(folder, case):
    require(not folder.is_symlink() and folder.is_dir(), "missing case folder")
    files = {p.name: digest(regular(p)) for p in folder.iterdir()}
    hidden = [name for name in files if re.fullmatch(r"\.sky-gallery-[0-9a-f]{32}\.part", name)]
    require(len(hidden) == int(case in ("displaced", "published")), "unexpected recovery files")
    return files, hidden[0] if hidden else None


def check_writers(folder, stamp, storage_sha):
    evidence = read(regular(folder/"events.json"))
    require(evidence["build"] == stamp and evidence["storage"] == storage_sha
            and re.fullmatch(r"[a-f0-9]{64}", storage_sha), "application identity")
    originals = [regular(folder/n) for n in ("first.png", "second.png")]
    old, foreign = map(digest, originals)
    require(old != foreign and evidence["originals"] == [old, foreign], "original checksums")
    first = Image.new("RGB", (317, 197), (26, 90, 153))
    first.paste((225, 193, 42), (8, 9, 22, 81))
    second = Image.new("RGB", (187, 131), (77, 154, 63))
    for path, ref in zip(originals, (first, second), strict=True):
        require(pixels(path) == (ref.size, ref.convert("RGBA").tobytes()), "unexpected input image")
    expected = folder/"displaced/current.png"
    require(pixels(expected) == pixels(originals[0], rotate=True), "edited image does not match")
    edited = digest(expected)
    changed = expected.read_bytes()
    changed = bytes([changed[0] ^ 1]) + changed[1:]
    modified = hashlib.sha256(changed).hexdigest()
    require(len(evidence["cases"]) == len(CASES), "incomplete record")
    pids = [evidence["controller"]]
    for case, event in zip(CASES, evidence["cases"], strict=True):
        require(event["case"] == case and event["error"] == (
            "WRITE-CHANGED" if case == "held" else "WRITE-CONFLICT")
            and event["barrier"] == ("output-moved" if case == "copy" else "original-read"),
            "unexpected stage or save result")
        reply = event["writer"]
        pids.append(reply["pid"])
        require(reply["case"] == case and reply["distinct"] is True and reply["before"] == edited
                and reply["bytes_before"] == len(changed) and type(reply["mtime_unchanged"]) is bool,
                "wrong writer or preceding state")
        files, hidden = case_files(folder/case, case)
        if case == "copy":
            require(reply["mtime_unchanged"] is True and reply["after"] == modified
                    and reply["bytes_after"] == len(changed), "copy size, bytes or timestamp")
            wanted = {"current.png": old, "copy.png": modified}
        else:
            require(reply["after"] == foreign and reply["bytes_after"] == originals[1].stat().st_size,
                    "other edit not found")
            if case == "held":
                wanted = {"current.png": foreign}
            elif case == "displaced":
                wanted = {"current.png": edited, "moved.png": old, hidden: foreign}
            else:
                wanted = {"current.png": foreign, hidden: old}
        require(event["files"] == files == wanted, "unexpected file loss, change or extra output")
    require(len(set(pids)) == len(pids) and all(type(pid) is int and pid > 0 for pid in pids),
            "missing separate writers")


def check_drafts(folder, stamp):
    names = [case+"-"+stage for case in DRAFTS for stage in ("notice", "recovered")]
    names += [case+"-preview" for case in PENDING]
    if stamp is None:
        require(not (folder/"installed.json").exists(), "development mode requires an uninstalled run")
        events = read(regular(folder/"events.json"))
        screenshots(folder, events)
    else:
        events, _ = events_for(folder, stamp, names)
    require([e["event"] for e in events] == [
        "replacement-notice", "replacement", "replacement-recovered",
        "removed-notice", "removed", "removed-recovered",
        "hidden-edit-preview", "hidden-edit", "late-read-preview", "late-read", "finished"]
        and events[-1] == dict(event="finished", status=0), "missing standalone recovery checks")
    for name in names:
        require(any(e["event"] == name and e["screenshot"] for e in events), "missing recovery capture")
    files = folder/"桌面试图"
    require(not files.is_symlink(), "linked sample directory")
    original, other = [regular(files/n) for n in ("01 云海 #1.png", "02 山谷 (青).png")]
    refs = read(regular(files/"样本.json"))
    hashes = [digest(original), digest(other)]
    require(hashes == [row["sha256"] for row in refs] and hashes[0] != hashes[1]
            and digest(regular(files/"replacement.png")) == hashes[1] and not (files/"removed.png").exists()
            and not (files/"removed.png").is_symlink() and not list(files.glob(".sky-gallery-*")),
            "original or replacement changed")
    rotated = pixels(original, rotate=True)
    require(rotated[0] == (640, 960), "original size")
    for case, event in zip(DRAFTS, (events[1], events[4]), strict=True):
        saved = regular(files/(case+"-saved.png"))
        require(event == dict(event=case, original=hashes[0], other=hashes[1], recovered=digest(saved),
                              size=[640, 960], protected=True, explicit=True)
                and pixels(saved) == rotated, "recovered draft or confirmation mismatch")
    for case, event in zip(PENDING, (events[7], events[9]), strict=True):
        saved = regular(files/(case+"-saved.png"))
        require(event == dict(event=case, original=hashes[0], other=hashes[1], recovered=digest(saved),
                              size=[640, 960], controls=PENDING[case])
                and pixels(saved) == rotated, "lost hidden edit, stale read or missing guard")


def review(root, build, tag):
    require(re.fullmatch(r"[a-z0-9-]+", tag), "test group")
    ref, source, version, _, packages, _ = verified_build(root, build)
    stamp = dict(source=source, version=version)
    project = "sky-gallery-"+version.rsplit("-", 1)[0]
    with tarfile.open(packages/(project+".tar.gz"), "r:gz") as archive:
        require(archive.extractfile(project+"/SOURCE_COMMIT").read().decode().strip() == source,
                "wrong candidate archive")
        storage_sha = hashlib.sha256(archive.extractfile(project+"/gallery/storage.py").read()).hexdigest()
    writer, gui = "writer-real-"+tag, "draft-real-"+tag
    check_writers(root/"evidence"/writer, stamp, storage_sha)
    desktop = root/"evidence"/gui
    session(desktop)
    check_drafts(desktop/"journey", stamp)
    facts = (
        "独立进程通过已开句柄写回，检出变化并交换回外部修改后的文件",
        "暂存名称被其他进程替换，原件、外部写入和旋转副本三份内容完整",
        "目标在复核期间被改写，冲突提示对应外部新图和完好的隐藏原件",
        "副本发布后同长度改写并恢复修改时间，拒绝报告成功，两份内容均已核对",
    )
    note = "独立进程实写，校验及交换时设同步点。另测单图被替换和移走后草稿恢复 · "+gui+"/journey/events.json"
    rows = {f"SAFE-{n}": [ref, fact+" · "+writer+"/events.json", "通过", note]
            for n, fact in enumerate(facts, 26)}
    record = " · "+gui+"/journey/events.json"
    rows["SAFE-33"] = [ref, "后台首次编辑保留未保存标记，拒绝退出、旧确认、回收、批处理和覆盖"+record,
                       "通过", "两份原图摘要一致，另存后按顺时针旋转独立核对全部像素"]
    rows["SAFE-34"] = [ref, "切回标签，渲染完成后放行旧读取，预览和另存画面均为 640 × 960"+record,
                       "通过", "用同步点控制真实解码返回时机，独立复开核对旋转像素和原件摘要"]
    render(rows)
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("build")
    p.add_argument("tag")
    args = p.parse_args()
    print(json.dumps(review(args.root, args.build, args.tag), ensure_ascii=False, indent=2))
