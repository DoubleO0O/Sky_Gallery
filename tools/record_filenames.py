"""Replay Linux filename, display, catalogue and export evidence from one GTK run."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

from PIL import Image

from acceptance import render
from payloads import LIB, approved_bytes, decompress, package_files, regular_bytes
from record_modules import decode, require, verified_archives
from record_ui import session

MODULES = ("app", "catalog", "catalog_scan", "edit_ui", "engine", "filenames", "inspector",
           "instance", "library_ui", "loader", "resume", "resume_ui", "storage", "thumbnails")
NAMES = [name.hex() for name in ("01 起点.png".encode(), b"02-\\xff.png", b"02-\xff.png", "02-�.png".encode(),
                                 "03-\n\t山谷.png".encode(), "04-\u202e.png".encode())]
LABELS = ["01 起点.png", r"02-\\xff.png", r"02-\xff.png", "02-�.png", r"03-\n\t山谷.png", r"04-\u202e.png"]
COLORS = ((202, 66, 98), (82, 117, 208), (65, 174, 112), (232, 168, 60), (145, 97, 185), (42, 166, 185))
MOVES = (0, 1, 2, 3, 4, 5, 4, 3, 2, 1, 0, 1, 2)
EXTRA = ("panels", "labels", "trash", "cancelled", "consent", "marked", "catalogue", "restored",
         "resumed", "resumed-image", "export", "reopened", "copy", "intact", "finished")
ORDER = ("setup", *(f"move-{n:02}"+suffix for n in range(len(MOVES)) for suffix in ("", "-image")), *EXTRA)
SHOTS = {f"move-{n:02}": i for n, i in enumerate(MOVES)}
SHOTS.update(dict.fromkeys(("panels", "trash", "consent", "marked", "resumed", "export", "reopened"), 2))


def exact(actual, expected, label):
    # In JSON true, 1 and 1.0 are distinct even though they compare equal in Python.
    require(json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(expected, sort_keys=True), label)


def samples(folder):
    originals, pixels = [], []
    for index, color in enumerate((*COLORS, COLORS[2])):
        raw = regular_bytes(folder/f"sample-{index}.png", 2*1024**2)
        reference = Image.new("RGBA", (800, 520), color+(255,))
        reference.paste((25, 35, 48, 255), (20, 20, 104, 60))
        if index == 6:
            reference = reference.transpose(Image.Transpose.ROTATE_270)
        with Image.open(BytesIO(raw)) as image:
            require(image.format == "PNG" and image.size == reference.size and image.n_frames == 1
                    and image.convert("RGBA").tobytes() == reference.tobytes(), "wrong input or rotated copy")
        originals.append(sha256(raw).hexdigest())
        pixels.append(sha256(reference.tobytes()).hexdigest())
    return originals, pixels


def records(events, modules, hashes, pixels):
    require([item["event"] for item in events] == list(ORDER), "incomplete or reordered exercise")
    seen = {item["event"]: item for item in events}
    require(set(modules) == set(MODULES) and all(re.fullmatch("[a-f0-9]{64}", h) for h in modules.values()),
            "incomplete application identity")

    def match(event, **values):
        exact(seen[event], {"event": event, **values}, "incorrect "+event)

    match("setup", names=NAMES, originals=hashes[:6], modules=modules)
    for n, index in enumerate((*MOVES, 2)):
        if n == len(MOVES):
            key, shot = "restore", "resumed"
        else:
            key = "" if n == 0 else "Right" if index > MOVES[n-1] else "Left"
            shot = f"move-{n:02}"
        match(shot+"-image", key=key, index=index, filename=NAMES[index], label=LABELS[index],
              title=LABELS[index]+" — Sky Gallery", source=hashes[index], pixels=pixels[index])
    match("labels", thumbnails=LABELS, selected=[2], info=LABELS[2])
    match("cancelled", prompt=f"将移除“{LABELS[2]}”。回收站不可用时会停止，不会永久删除。", originals=hashes[:6])
    ids = seen["catalogue"]["before"]
    require(isinstance(ids, list) and len(ids) == len(set(ids)) == 6 and
            all(re.fullmatch("[0-9a-f]{32}", key) for key in ids), "catalogue identities")
    match("catalogue", before=ids, after=ids, favorite=NAMES[2:3], searches=NAMES)
    match("restored", order=NAMES, index=2, old_index=3)
    match("copy", name="图片 - 编辑.png", source=hashes[2], output=hashes[6], pixels=pixels[6])
    match("intact", names=NAMES, originals=hashes[:6])
    match("finished", status=0)
    screens = {}
    for name in SHOTS:
        pin = seen[name]["screenshot"]
        require(re.fullmatch("[a-f0-9]{64}", pin), "missing screenshot hash")
        match(name, screenshot=pin)
        screens[name] = pin
    # A restored photo can look identical to its earlier visit. A panel or dialog cannot.
    full = {pin for key, pin in screens.items() if key.startswith("move-") or key == "resumed"}
    special = [screens[k] for k in ("panels", "trash", "consent", "marked", "export", "reopened")]
    require(len(set(special)) == len(special) and full.isdisjoint(special), "reused panel or dialog")
    return screens


def screen(raw, name, size):
    with Image.open(BytesIO(raw)) as image:
        require(image.format == "PNG" and image.size == size and image.n_frames == 1, "unexpected screenshot")
        rgb = image.convert("RGB")
    color = COLORS[SHOTS[name]]
    require(rgb.getcolors(32) is None, "blank screen")
    data = rgb.tobytes()
    if name.startswith("move-") or name == "resumed":
        # The unscaled fixture has an 84 x 40 upper-left alignment mark.
        # Compare every row of the visible 800 x 520 rectangle, including that mark.
        stride = size[0]*3
        row = bytes(color)*800
        start = data.find(row)
        require(start >= 0 and start % 3 == 0 and start % stride+len(row) <= stride
                and rgb.getpixel((size[0]//2, size[1]//2)) == color, "wrong visible photograph")
        marked = row[:60]+bytes((25, 35, 48))*84+row[312:]
        require(all(data.startswith(marked if 20 <= y < 60 else row, start+y*stride) for y in range(520)),
                "incomplete or misplaced photograph")
    else:
        # Sway may tile a dialog beside the image. The photograph still has to be visible.
        require(data.count(bytes(color)*40) >= 800, "image missing behind dialog")
        if name == "panels":
            require(all(data.count(bytes(tone)*20) > 12 for tone in COLORS), "missing thumbnail colours")
        if name == "reopened":
            require(rgb.getpixel((size[0]//2, size[1]//2)) == color, "reopened wrong copy")


def check_filenames(folder, stamp, modules):
    require(folder.resolve() == folder and folder.is_dir(), "unexpected evidence path")
    marker = folder/"installed.json"
    if stamp is None:
        require(not marker.exists() and not marker.is_symlink(), "expected development run")
    else:
        exact(decode(regular_bytes(marker, 1024)), stamp, "wrong installation")
    expected = {f"sample-{n}.png" for n in range(7)} | {name+".png" for name in SHOTS}
    require({p.name for p in folder.glob("*.png")} == expected, "unexpected images")
    events = decode(regular_bytes(folder/"events.json", 128*1024))
    pins = records(events, modules, *samples(folder))
    for name, pin in pins.items():
        screen(approved_bytes(folder/(name+".png"), pin), name, (1920, 1080) if stamp else (1440, 900))


def review(root, number, tag):
    require(re.fullmatch("[a-z0-9-]+", tag), "run identifier")
    (ref, source, version, _, packages, suffix), audited = verified_archives(root, number)
    core = "sky-gallery"+suffix
    with decompress(approved_bytes(packages/core, audited[core])) as archive:
        files = package_files(archive)
    modules = {name: files[LIB+"gallery/"+name+".py"]["sha256"] for name in MODULES}
    folder = root/"evidence"/("filenames-real-"+tag)
    session(folder)
    check_filenames(folder/"journey", dict(source=source, version=version), modules)
    location = " · "+folder.name+"/journey/events.json"
    rows = {
        "U1-13": [ref, "六种文件名双向遍历和恢复后共核对十四幅完整像素、标题及路径字节"+location,
                  "通过", "另核对缩略图和属性，不把转义文字当成路径"],
        "U6-15": [ref, "授权入库和重新扫描后，六个标识保持，逐名搜索命中，只有目标图被收藏"+location,
                  "通过", "真实 SQLite 临时图库"],
        "SAFE-48": [ref, "取消删除后恢复原列表并旋转另存，副本复开逐像素正确，六份原件未变化"+location,
                    "通过", "原始字节、字面反斜杠和替代符指向三个不同原件"],
    }
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("group")
    args = parser.parse_args()
    print(json.dumps(review(args.root.resolve(), args.build, args.group), ensure_ascii=False, indent=2))
