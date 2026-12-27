"""Diagnose a 30-photo file-manager handoff without sorting the received list."""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys

from PIL import Image

from peer_fixture import input_fixture
from peer_replay import matches, photos, read_navigation
from record_modules import approved_bytes, decode, regular_bytes, require

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gallery.exchange import ListError, parse_list, prepare


LIMIT = 128 * 1024
URI = "text/uri-list"
COPIED = "x-special/gnome-copied-files"


def create(root):
    """Only create a new, private set. File modification time is a negative control."""
    require(root.absolute() == root.resolve(), "linked directory")
    root.mkdir(mode=0o700)
    paths, rows = input_fixture(root/"inputs")
    for i, path in enumerate(paths):
        stamp = 1735689600 + 60*i
        os.utime(path, (stamp, stamp), follow_symlinks=False)
    with (root/"fixtures.json").open("x", encoding="utf-8") as stream:
        json.dump(rows, stream, indent=2)
    return paths, rows


def expected(root):
    inputs = root/"inputs"
    require(inputs.resolve() == inputs.absolute() and {p.name for p in inputs.iterdir()} == {"东 堤", "西 院"},
            "expected two fixture directories")
    for folder in inputs.iterdir():
        require(not folder.is_symlink() and folder.is_dir() and sum(1 for _ in folder.iterdir()) == 15,
                "expected fifteen photos per directory")
    rows = decode(regular_bytes(root/"fixtures.json", LIMIT))
    order = photos(root, rows, True)
    return rows, [i+1 for i in order]


def photo_number(rows, pixel):
    found = [i+1 for i, row in enumerate(rows) if matches(pixel, row["rgb"])]
    require(len(found) == 1, "unknown or ambiguous pixels")
    return found[0]


def final_pixel(folder, pin):
    """Read the Gallery slot immediately before the cross-slot round trip."""
    data = approved_bytes(folder/"04-final.png", pin, 16*1024**2)
    with Image.open(BytesIO(data)) as screen:
        require(screen.format == "PNG" and screen.size == (1920, 1080), "unexpected grid capture")
        return list(screen.crop((1440, 270, 1441, 271)).convert("RGB").getpixel((0, 0)))


def screen_order(rows, turns, start, end):
    """Identify each displayed original by sampled RGB, never by the declared order."""
    observed = {}
    for turn in turns:
        if not start < turn["start"] < turn["end"] < end:
            continue
        index = turn["index"]
        number = photo_number(rows, turn["pixel"])
        require(type(index) is int and 0 <= index < 20, "unknown position")
        require(observed.setdefault(index, number) == number, "inconsistent position or pixels")
    require(set(observed.values()) == set(range(1, 21)), "missing or unrelated photo")
    return [observed[i] for i in range(20)]


def round_trip(rows, order, anchor_pixel, turns, start, end):
    """Identify both ends of the walk. The eighth photo matches in both orders."""
    pair = [t for t in turns if start < t["start"] < t["end"] < end]
    require([(t["key"], t["index"]) for t in pair] == [("Right", 7), ("Left", 6)]
            and pair[0]["end"] < pair[1]["start"], "expected one forward and one backward step")
    observed = [photo_number(rows, pixel) for pixel in (anchor_pixel, pair[0]["pixel"], pair[1]["pixel"])]
    require(observed == [order[6], order[7], order[6]], "picture differs from the full traversal")
    return observed


def result(received, wanted, modified=None):
    if received == wanted:
        label = "capture-descending"
    elif received == list(range(1, 21)):
        label = "filename"
    elif received == modified:
        label = "modified-descending"
    else:
        label = "other"
    return dict(order=label, received=received, expected=wanted,
                matching_positions=[i for i, (a, b) in enumerate(zip(received, wanted, strict=True), 1) if a == b],
                first_difference=next((i for i, (a, b) in enumerate(zip(received, wanted, strict=True), 1)
                                       if a != b), None))


def check(root, data, mime):
    require(len(data) <= LIMIT and mime in (URI, COPIED), "input size or type")
    if mime == COPIED:
        require(data.startswith((b"copy\n", b"copy\r\n")), "use Copy")
    paths = parse_list(data, copied=mime == COPIED, local_bytes=True)
    # Compare lexical paths before any stat or read of a received item. A
    # duplicate, a filtered-out file or a different root invalidates the list.
    selected = {root/"inputs"/("东 堤" if i % 2 == 0 else "西 院")/f"picked-{i:02}#.jpg": i
                for i in range(1, 21)}
    require(len(paths) == 20 and set(paths) == selected.keys(), "unexpected selection")
    _, wanted = expected(root)
    anchor = next(p for p, n in selected.items() if n == wanted[6])
    imported = prepare(paths, anchor)
    require(imported.files == paths and not imported.skipped and imported.files[imported.index] == anchor,
            "viewer changed selection")
    times = {p: p.stat().st_mtime_ns for p in paths}
    modified = ([selected[p] for p in sorted(paths, key=times.get, reverse=True)]
                if len(set(times.values())) == 20 else None)
    return result([selected[p] for p in imported.files], wanted, modified)


def replay(root, build, run):
    from record_desktop import review
    require(re.fullmatch(r"[1-9][0-9]*", build) and int(build) >= 26, "navigation records required")
    review(root, build, run, "trip")
    folder = root/"evidence"/f"trip-real-{run}"/"journey"
    rows, wanted = expected(folder)
    events = decode(regular_bytes(folder/"events.json", LIMIT))
    times = {e["event"]: e["ns"] for e in events}
    turns = read_navigation(folder)["turns"]
    first = screen_order(rows, turns, times["cross-slot"], times["harbor-order"])
    second = screen_order(rows, turns, times["harbor-order"], times["gallery-capture-order"])
    screenshot, = [e["screenshot"] for e in events if e["event"] == "04-final"]
    last = next((t for t in reversed(turns)
                 if times["harbor-order"] < t["start"] < t["end"] < times["gallery-capture-order"]), None)
    require(last and last["index"] == 6, "missing date-order anchor")
    imported = result(first, wanted)
    sorted_view = result(second, wanted)
    imported["round_trip"] = round_trip(rows, first, final_pixel(folder, screenshot), turns,
                                       times["04-final"], times["cross-slot"])
    sorted_view["round_trip"] = round_trip(rows, second, last["pixel"], turns,
                                          times["gallery-capture-order"], times["05-sorted"])
    return dict(source="installed-screen-samples", imported=imported, after_gallery_sort=sorted_view)


def main(argv=None, stdin=None):
    parser = argparse.ArgumentParser(description="仅诊断样图列表顺序，不修改验收表。")
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("create", help="在新目录生成 30 张样图").add_argument("root", type=Path)
    copied = modes.add_parser("check", help="从标准输入读取复制的样图 URI 列表")
    copied.add_argument("root", type=Path)
    copied.add_argument("--mime", choices=(URI, COPIED), default=URI)
    recorded = modes.add_parser("replay", help="按实装记录核对重排前后的画面")
    recorded.add_argument("root", type=Path)
    recorded.add_argument("build")
    recorded.add_argument("run")
    args = parser.parse_args(argv)
    root = args.root.absolute()
    try:
        if args.mode == "create":
            create(root)
            print(json.dumps(dict(generated=30, selected=20, expected=expected(root)[1])))
            return 0
        if args.mode == "replay":
            report = replay(root, args.build, args.run)
            received = report["imported"]
        else:
            stream = sys.stdin.buffer if stdin is None else stdin
            report = received = check(root, stream.read(LIMIT+1), args.mime)
    except (OSError, ValueError, KeyError, TypeError, ListError, IndexError, RuntimeError):
        print("无法核对。请检查专用目录、原件和输入类型，使用复制并选择全部 20 张目标图。", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0 if received["order"] == "capture-descending" else 3


if __name__ == "__main__":
    raise SystemExit(main())
