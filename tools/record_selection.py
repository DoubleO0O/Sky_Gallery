"""Recheck mixed-selection pixels, the rename boundary and the installed GTK code."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

from PIL import Image

from acceptance import render
from payloads import LIB, approved_bytes, decompress, package_files, regular_bytes
from record_filenames import exact
from record_modules import decode, require, verified_archives
from record_ui import session

MODULES = ("app", "atomic", "canvas", "edit_ui", "engine", "filenames", "formats", "gtk",
           "instance", "library_ui", "loader", "metrics", "model", "modules", "storage", "worker")
BEFORE = ["20 山谷 #2.PNG", "10 云海 %.png", "30 未选.png", "旅行短片.AVI", "说明.txt"]
AFTER = ["已选-001.PNG", "已选-002.png", *BEFORE[2:]]
COLORS = ((34, 142, 168), (208, 103, 54), (93, 177, 81))
VIEWS = (
    ("first", BEFORE[:2], 0, ""), ("next", BEFORE[:2], 1, "Right"), ("back", BEFORE[:2], 0, "Left"),
    ("renamed", AFTER[:2], 0, ""), ("reopened", AFTER[1::-1], 0, ""),
    ("forward", AFTER[1::-1], 1, "Right"), ("return", AFTER[1::-1], 0, "Left"),
    ("one", AFTER[1:2], 0, ""),
)
DIALOGS = ("preview", "confirmation", "result")
PHOTO = {name: i for names in (BEFORE, AFTER) for i, name in enumerate(names[:2])}
SHOTS = {label: PHOTO[files[index]] for label, files, index, _ in VIEWS}
SHOTS.update(dict.fromkeys(DIALOGS, 0))
ORDER = ("setup", *(label+suffix for label, *_ in VIEWS[:3] for suffix in ("", "-image")),
         "preview", "plan", "confirmation", "consent", "result", "results",
         *(label+suffix for label, *_ in VIEWS[3:-1] for suffix in ("", "-image")),
         "single", "one", "one-image", "boundary-Left", "boundary-Right", "intact", "finished")


def reference(index):
    image = Image.new("RGB", (800, 520), COLORS[index])
    image.paste((29, 43, 62), (30, 17, 152, 49))
    image.paste((253, 220, 136), (724, 447, 770, 492))
    return image


def screen(raw, label, size):
    with Image.open(BytesIO(raw)) as image:
        require(image.format == "PNG" and image.size == size and image.n_frames == 1, "wrong screen size")
        rgb = image.convert("RGB")
    require(rgb.getcolors(32) is None, "empty desktop")
    data = rgb.tobytes()
    color = COLORS[SHOTS[label]]
    if label in DIALOGS:
        require(data.count(bytes(color)*32) >= 250, "missing selected image behind batch dialog")
        return
    # Both corner marks and every intervening pixel must be present at 100%.
    stride = size[0]*3
    position = data.find(bytes(color)*800)
    require(position >= 0 and position % 3 == 0 and position % stride + 2400 <= stride, "missing photo")
    y, x = divmod(position//3, size[0])
    require(y+520 <= size[1] and rgb.crop((x, y, x+800, y+520)).tobytes() == reference(SHOTS[label]).tobytes(),
            "stale or incomplete screen pixels")


def check_clip(raw):
    # Inspect the original MJPEG stream without invoking any desktop player.
    require(raw.startswith(b"RIFF") and raw[8:12] == b"AVI " and int.from_bytes(raw[4:8], "little")+8 == len(raw)
            and b"vidsMJPG" in raw and b"movi" in raw, "not an AVI input")
    cursor = raw.index(b"movi")+4
    for i in range(10):
        require(raw[cursor:cursor+4] == b"00dc", "missing frame")
        length = int.from_bytes(raw[cursor+4:cursor+8], "little")
        require(0 < length <= 8192, "invalid frame size")
        with Image.open(BytesIO(raw[cursor+8:cursor+8+length])) as frame:
            require(frame.format == "JPEG" and frame.size == (96, 64)
                    and all(abs(c-v) <= 4 for c, v in zip(frame.convert("RGB").getpixel((48, 32)),
                                                        (41+2*i, 134, 211))), "wrong video frame")
        cursor += 8+length+(length % 2)
    require(raw[cursor:cursor+4] == b"idx1" and len(raw)-cursor == 168, "incomplete frame index")


def samples(folder, before, after):
    for stage, names in (("before", BEFORE), ("after", AFTER)):
        path = folder/stage
        require(path.is_dir() and path.resolve() == path and {p.name for p in path.iterdir()} == set(names),
                "unexpected files in "+stage)
    require(type(before) is list and type(after) is list and len(before) == len(after) == 5, "snapshot count")
    pixels, identities = [], set()
    for n, (a, b) in enumerate(zip(BEFORE, AFTER, strict=True)):
        original = regular_bytes(folder/"before"/a, 2*1024**2)
        require(regular_bytes(folder/"after"/b, 2*1024**2) == original, "source bytes changed")
        if n < 3:
            with Image.open(BytesIO(original)) as photo:
                require(photo.format == "PNG" and photo.size == (800, 520) and photo.n_frames == 1
                        and photo.mode == "RGB" and photo.tobytes() == reference(n).tobytes(), "wrong photo")
                pixels.append(sha256(photo.convert("RGBA").tobytes()).hexdigest())
        elif n == 3:
            check_clip(original)
        else:
            require(original == "这份文档没有参与图片重命名。\n".encode(), "incorrect document")
        for name, row in ((a, before[n]), (b, after[n])):
            require(type(row) is dict, "invalid snapshot row")
            stamp = row.get("stamp")
            require(type(stamp) is list and len(stamp) == 5 and all(type(v) is int and v > 0 for v in stamp)
                    and stamp[2] == len(original), "wrong file identity")
            exact(row, dict(name=name, stamp=stamp, sha256=sha256(original).hexdigest()), "snapshot "+name)
        old, new = before[n]["stamp"], after[n]["stamp"]
        require(old[:4] == new[:4] and new[4] >= old[4] and (n < 2 or old == new), "unexpected replacement")
        identities.add(tuple(old[:2]))
    require(len(identities) == 5, "aliased inputs")
    return pixels


def check_counters(raw):
    trace = [decode(line) for line in raw.splitlines()]
    previous, sequence = 0, []
    for row in trace:
        require(type(row) is dict and type(row.get("event")) is str, "malformed counter")
        ns = row.pop("ns", None)
        require(type(ns) is int and ns > previous, "unordered counters")
        previous = ns
        event = row["event"]
        require(event in {"startup", "widgets", "request", "loaded", "paint", "sample", "prefetch"},
                "unexpected directory scan or event")
        if event in ("request", "loaded", "paint"):
            sequence.append(row)
        elif event in ("startup", "widgets"):
            exact(row, dict(event=event), "unexpected lifecycle data")
        else:
            require(all(type(v) in (int, bool) for k, v in row.items() if k != "event"),
                    "non-numeric counter data")
    lifecycle = [r["event"] for r in trace if r["event"] in ("startup", "widgets")]
    require(lifecycle == ["startup", "widgets"] and trace[0]["event"] == "startup"
            and [r["event"] for r in sequence] == ["request", "loaded", "paint"]*len(VIEWS),
            "incomplete or reordered viewer trace")
    for n, (_, files, index, _) in enumerate(VIEWS):
        request, loaded, paint = sequence[3*n:3*n+3]
        state = dict(number=n+1, index=index, count=len(files))
        exact(request, dict(event="request", **state), "wrong request")
        require(type(loaded.get("hit")) is bool and type(paint.get("cache")) is int
                and 0 <= paint["cache"] <= 192 << 20, "invalid cache counters")
        exact(loaded, dict(event="loaded", number=n+1, hit=loaded["hit"], valid=True), "load failed")
        exact(paint, dict(event="paint", **state, part=0, cache=paint["cache"], hit=loaded["hit"],
                          preview=False, width=800, height=520, edited=False), "wrong frame was painted")


def check_log(raw, events):
    text = raw.decode("utf-8")
    require(not any(error in text for error in ("Traceback", "AssertionError", "CRITICAL", "ERROR")),
            "errors in GTK log")
    actual = [decode(line) for line in text.splitlines() if line.lstrip().startswith("{")]
    exact(actual, events, "run log disagrees with saved events")


def event_rows(events):
    require(type(events) is list and len(events) == len(ORDER)
            and all(type(item) is dict and item.get("event") == name
                    for item, name in zip(events, ORDER, strict=True)), "missing, duplicated or reordered event")
    rows = dict(zip(ORDER, events, strict=True))
    require("before" in rows["setup"] and "after" in rows["intact"], "missing file snapshots")
    return rows


def records(rows, build, pixels):
    before, after = rows["setup"]["before"], rows["intact"]["after"]

    def match(name, **values):
        exact(rows[name], dict(event=name, **values), "incorrect "+name)

    match("setup", argv=[BEFORE[i] for i in (3, 0, 4, 0, 1, 3, 1)], before=before, build=build,
          notice="已跳过 5 个重复项或非图片")
    match("single", inputs=[AFTER[i] for i in (3, 1, 4, 1)], notice="已跳过 3 个重复项或非图片")
    for n, (name, files, index, key) in enumerate(VIEWS, 1):
        row = (before if n <= 3 else after)[SHOTS[name]]
        match(name+"-image", key=key, files=files, index=index, request=n,
              title=files[index]+" — Sky Gallery", position=f"{index+1} / {len(files)}",
              source=row["sha256"], stamp=row["stamp"], pixels=pixels[SHOTS[name]])
    preview = [a+"  →  "+b for a, b in zip(BEFORE[:2], AFTER[:2], strict=True)]
    match("plan", action="Ctrl+B", mode="批量重命名", inputs=BEFORE[:2], rows=preview,
          summary="2 项，共 0 项将跳过。不会覆盖任何已有文件。", expected=[r["stamp"] for r in before[:2]])
    match("consent", title="按预览改名？", button="确认重命名", before=[r["sha256"] for r in before])
    match("results", rows=["成功    "+p for p in preview], summary="成功 2    失败 0    跳过 0    取消 0",
          outcomes=[[BEFORE[i], AFTER[i], "成功", "", ",".join(map(str, after[i]["stamp"]))] for i in (0, 1)])
    for key, notice in (("Left", "已经是第一张"), ("Right", "已经是最后一张")):
        match("boundary-"+key, notice=notice, files=AFTER[1:2], index=0, request=len(VIEWS))
    match("intact", after=after, pixels=pixels, build=build)
    match("finished", status=0)
    pins = {}
    for name in SHOTS:
        pins[name] = rows[name].get("screenshot")
        require(type(pins[name]) is str and re.fullmatch("[0-9a-f]{64}", pins[name]), "invalid screenshot hash")
        match(name, screenshot=pins[name])
    dialogs = {pins[k] for k in DIALOGS}
    require(len(dialogs) == 3 and dialogs.isdisjoint(pins[k] for k in pins if k not in DIALOGS),
            "repeated batch screenshot")
    return pins


def check_selection(folder, stamp, build, log=None):
    require(folder.is_dir() and folder.resolve() == folder, "invalid evidence path")
    marker = folder/"installed.json"
    if stamp is None:
        require(not marker.exists() and not marker.is_symlink(), "expected a development run")
    else:
        require(log is not None, "missing archived session log")
        exact(decode(regular_bytes(marker, 1024)), stamp, "wrong installed candidate")
    require({p.name for p in folder.glob("*.png")} == {k+".png" for k in SHOTS}, "unexpected captures")
    events = decode(regular_bytes(folder/"events.json", 128*1024))
    rows = event_rows(events)
    if log is not None:
        check_log(regular_bytes(log, 512*1024), events)
    check_counters(regular_bytes(folder/"counters.jsonl", 128*1024))
    pixels = samples(folder, rows["setup"]["before"], rows["intact"]["after"])
    for label, pin in records(rows, build, pixels).items():
        screen(approved_bytes(folder/(label+".png"), pin), label, (1920, 1080) if stamp else (1440, 900))


def review(root, number, tag):
    require(re.fullmatch("[a-z0-9][a-z0-9-]{0,79}", tag), "invalid run identifier")
    (ref, source, version, _, packages, suffix), audited = verified_archives(root, number)
    build = dict(modules={}, versions=[], files={})
    for package in ("sky-gallery", "sky-gallery-raster", "sky-gallery-editor"):
        name = package+suffix
        with decompress(approved_bytes(packages/name, audited[name])) as stream:
            files = package_files(stream)
        build["versions"].append(package+" "+version)
        if package == "sky-gallery":
            build["modules"] = {m: files[LIB+"gallery/"+m+".py"]["sha256"] for m in MODULES}
            keys = ["usr/bin/sky-gallery"]
        else:
            keys = [LIB+"modules/"+package.split("-")[-1]+suffix_ for suffix_ in (".json", ".png")]
        for key in keys:
            build["files"][Path(key).name] = [package, files[key]["sha256"]]
    folder = root/"evidence"/("selection-real-"+tag)
    session(folder)
    check_selection(folder/"journey", dict(source=source, version=version), build, folder/"test.log")
    location = " · "+folder.name+"/journey/events.json"
    rows = {
        "U1-14": [ref, "混合多选保留两张图片的给定顺序，双向翻图及重开正确，筛至一张后两端均不越界"+location,
                  "通过", "八次完整屏幕像素与独立加载记录逐一核对，没有额外扫描"],
        "SAFE-49": [ref, "Ctrl+B 预览并确认两张改名，复开像素和摘要不变，未选图、视频与文档的名称和内容保留"+location,
                    "通过", "核对改名前后五份文件、预览、确认和逐项结果"],
    }
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("build", nargs="?")
    parser.add_argument("group", nargs="?")
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--log", type=Path)
    args = parser.parse_args()
    if args.development:
        if args.build or args.group:
            parser.error("development requires only the journey directory and optional --log")
        code = Path(__file__).resolve().parents[1]/"gallery"
        hashes = {name: sha256(regular_bytes(code/(name+".py"))).hexdigest() for name in MODULES}
        check_selection(args.root.resolve(), None, dict(modules=hashes), args.log)
        print("Development GTK evidence checked. No installed results recorded.")
    else:
        if not args.build or not args.group or args.log:
            parser.error("installed review requires the lab root, build number and run identifier")
        print(json.dumps(review(args.root.resolve(), args.build, args.group), ensure_ascii=False, indent=2))
