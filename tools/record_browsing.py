"""Verify consent, competing writers and restored images using one installed build."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import tarfile

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, screenshots, verified_build
from record_save_races import regular
from record_ui import session

MODULES = ("atomic", "resume", "resume_ui", "user_files")
ACTIONS = ("save", "forget", "resume")
NAMES = ("01 云海 #1.png", "02 山谷 (青).png")
SUNS = ((255, 226, 159), (232, 249, 221))
RIDGES = ((63, 81, 111), (50, 87, 94))
PICTURES = ("01-consent", "02-offline", "03-changed", "04-restored")
SEQUENCE = ("setup", "declined", "01-consent", "saved", "changed-during-confirmation",
            "competing-save", "competing-forget", "competing-resume", "02-offline", "03-changed",
            "blocked", "restored", "04-restored", "forgotten", "finished")


def positive(value):
    return type(value) is int and value > 0


def check_change(folder, row, action, saved, zoom):
    item = regular(folder/("kept-"+action+".json"))
    require(row["kept"] is True and row["unchanged"] is True and positive(row["writer"])
            and positive(row["inode"]) and row["inode"] == row["current"]
            and row["before"] == row["after"] == digest(item) and row["zoom"] == zoom
            and row["message"] == "浏览记录已变化，请重新确认", "stale confirmation was used")
    data = read(item)
    require(set(data) == {"schema", "windows"} and data["schema"] == 1 and len(data["windows"]) == 1,
            "wrong browsing record")
    window = data["windows"][0]
    require(set(window) == {"active", "tabs"} and window["active"] == 1 and len(window["tabs"]) == 2,
            "wrong window or tab")
    first, second = window["tabs"]
    require(first["zoom"] == 2 and second["zoom"] == zoom and first["index"] == second["index"] == 0
            and [Path(f[0]).name for f in first["files"]] == list(NAMES)
            and second["files"] == first["files"][::-1], "wrong positions or selection")
    second["zoom"] = 1.5
    original = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    require(sha256(original).hexdigest() == saved, "change differs from the original session")


def check_window(image, expected, *, center=False):
    counts = {rgb: n for n, rgb in image.getcolors(image.width*image.height)}
    for index, (ridge, sun) in enumerate(zip(RIDGES, SUNS, strict=True)):
        if index == expected:
            # A consent dialog can obscure the sun, but not both mountain ridges.
            require(counts.get(ridge, 0) > 10000, "expected image missing")
            if center:
                require(image.getpixel((image.width//2, image.height//2)) == sun, "incorrect window center")
        else:
            require(ridge not in counts and sun not in counts, "wrong image or exposed offline photo")


def check_screen(image, step, *, tiled):
    require(step in PICTURES and image.size == ((1920, 1080) if tiled else (1440, 900)), "display")
    rgb = image.convert("RGB")
    restored = 0 if step == "04-restored" else None
    if tiled and step != "01-consent":
        # The dedicated Sway seat splits the display equally, with no gaps or borders.
        # The already-open window must still display its original, authorized picture.
        check_window(rgb.crop((0, 0, 960, 1080)), 1, center=True)
        check_window(rgb.crop((960, 0, 1920, 1080)), restored, center=True)
    else:
        check_window(rgb, 1 if step == "01-consent" else restored)


def check_browsing(folder, stamp, modules):
    require(folder.is_dir() and not folder.is_symlink(), "missing session")
    if stamp is not None:
        require(read(regular(folder/"installed.json")) == stamp, "wrong installed build")
    else:
        require(not (folder/"installed.json").exists(), "expected a development run")
    events = read(regular(folder/"events.json"))
    require(tuple(e["event"] for e in events) == SEQUENCE and events[-1]["status"] == 0, "unfinished journey")
    seen = {e["event"]: e for e in events}
    setup = seen["setup"]
    require(setup["modules"] == modules and set(modules) == set(MODULES)
            and all(re.fullmatch("[0-9a-f]{64}", v) for v in modules.values())
            and positive(setup["uid"]) and (stamp is None or setup["uid"] == 1000)
            and positive(setup["pid"]), "wrong application")
    saved = seen["saved"]
    require(seen["declined"]["existed"] is False and saved["mode"] == 0o600 and saved["tabs"] == 2
            and saved["saved"] == seen["changed-during-confirmation"]["retained"], "wrong consent")
    writers = {setup["pid"]}
    for i, name in enumerate(ACTIONS):
        entry = seen["competing-"+name]
        check_change(folder, entry, name, saved["saved"], 2.25+i*.25)
        writers.add(entry["writer"])
    require(len(writers) == 4, "missing independent writer")
    require(seen["blocked"] == dict(event="blocked", offline=True, replaced=True, auto=False, displayed=False)
            and seen["restored"] == dict(event="restored", current=1, positions=[2, 1.5], tabs=2, preserved=2),
            "incorrect offline or restoration behavior")
    images = folder/"桌面试图"
    inputs = [regular(images/name) for name in NAMES]
    require(not images.is_symlink() and seen["forgotten"]["record"] is False
            and seen["forgotten"]["originals"] == list(map(digest, inputs)), "missing originals or deletion")
    for item, rgb in zip(inputs, SUNS, strict=True):
        with Image.open(item) as picture:
            require(picture.format == "PNG" and picture.size == (960, 640)
                    and picture.convert("RGB").getpixel((480, 320)) == rgb, "unexpected original")
    screenshots(folder, events)
    require(len({seen[name]["screenshot"] for name in PICTURES}) == 4, "duplicate screenshots")
    for name in PICTURES:
        with Image.open(regular(folder/(name+".png"))) as image:
            require(image.format == "PNG", "invalid screenshot")
            check_screen(image, name, tiled=stamp is not None)


def review(root, number, tag):
    require(re.fullmatch("[a-z0-9-]+", tag), "run identifier")
    ref, source, version, _, packages, _ = verified_build(root, number)
    project = "sky-gallery-"+version.rsplit("-", 1)[0]
    with tarfile.open(packages/(project+".tar.gz"), "r:gz") as package:
        require(package.extractfile(project+"/SOURCE_COMMIT").read().decode().strip() == source, "source mismatch")
        modules = {m: sha256(package.extractfile(project+"/gallery/"+m+".py").read()).hexdigest() for m in MODULES}
    base = "resume-real-"+tag
    folder = root/"evidence"/base
    session(folder)
    check_browsing(folder/"journey", dict(source=source, version=version), modules)
    location = " · "+base+"/journey/events.json"
    rows = {
        "SAFE-45": [ref, "另两个进程在保存和清除确认时更新记录，原操作均停止，换入文件身份及内容相符"+location,
                    "通过", "取消保存不创建记录。主动清除后两张原图摘要保持不变"],
        "SAFE-46": [ref, "继续浏览时换入记录，未开新窗口并要求重新确认。离线和同名替换项均未显示"+location,
                    "通过", "重新确认后恢复两页内容及各自倍率，原窗口保留"],
    }
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("group")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.group), ensure_ascii=False, indent=2))
