"""Reconcile the nested desktop test with the original input, decoder and display records."""
from datetime import date, timedelta
from io import BytesIO
import re

from PIL import Image

from record_modules import approved_bytes, read, require


STEPS = ("setup mirror 01-filtered 02-anchored selection 03-follow thirty-directions 04-final "
         "cross-slot harbor-order gallery-capture-order 05-sorted reveal reveal 06-reused finished").split()
FOCUS = [*range(1, 19), *range(17, 5, -1)]
ORIGINAL = list(range(20))
RENDER = {"request", "loaded", "paint"}


def integers(row, *names):
    return all(type(row[name]) is int for name in names)


def ordered(rows):
    stamps = [r["ns"] for r in rows]
    return all(type(t) is int and t > 0 for t in stamps) and all(x < y for x, y in zip(stamps, stamps[1:]))


def matches(pixel, target):
    return (len(pixel) == len(target) == 3 and all(type(v) is int and 0 <= v <= 255 for v in pixel)
            and all(abs(a-b) <= 3 for a, b in zip(pixel, target)))


def photos(folder, rows, originals):
    require(len(rows) == 30 and len({r["sha256"] for r in rows}) == 30, "independent photographs")
    for i, row in enumerate(rows):
        expected = (35+53*i % 185, 30+107*i % 200, 40+71*i % 179)
        stamp = (date(2026, 1, 1) + timedelta(days=7*i % 31)).strftime("%Y:%m:%d 00:00:00")
        require(integers(row, "index", "directory") and row["index"] == i
                and row["directory"] == i % 2 and row["date"] == stamp
                and re.fullmatch("[a-f0-9]{64}", row["sha256"]) and matches(row["rgb"], expected),
                "invalid date, identity or colour")
        if originals:
            name = ("picked" if i < 20 else "unused")+f"-{i+1:02}#.jpg"
            path = folder/"inputs"/("东 堤" if i % 2 else "西 院")/name
            data = approved_bytes(path, row["sha256"], 1024*1024)
            with Image.open(BytesIO(data)) as image:
                require(image.format == "JPEG" and image.size == (720, 480)
                        and image.getexif().get_ifd(34665).get(36867) == stamp
                        and list(image.getpixel((360, 240))) == row["rgb"], "original picture or EXIF changed")
    return sorted(ORIGINAL, key=lambda i: rows[i]["date"], reverse=True)


def display(folder, ui, rows, capture):
    protocols = (folder/"protocols.txt").read_text()
    mirror = (folder/"mirror.log").read_text()
    require(all("interface: '"+api+"'" in protocols for api in
                ("wl_seat", "wl_data_device_manager", "xdg_wm_base", "wl_output"))
            and "keyboard" in protocols and ui["mirror"]["foreign"] is ("xdg_foreign" in protocols),
            "incomplete Wayland protocol evidence")
    markers = ["[Output] resized to 1920x1080", "layout set to Grid",
               "Assigned window 1 to workspace 0, slot 0", "Assigned window 2 to workspace 0, slot 1"]
    require(all(m in mirror for m in markers) and "panicked" not in mirror
            and mirror.index(markers[2]) < mirror.index(markers[3]), "unconfirmed Mirror grid")
    for label, expected in (("01-filtered", (15, 17, 23)), ("02-anchored", rows[6]["rgb"]),
                            ("03-follow", rows[6]["rgb"]), ("04-final", rows[6]["rgb"]),
                            ("05-sorted", rows[capture[6]]["rgb"]), ("06-reused", rows[capture[6]]["rgb"])):
        data = approved_bytes(folder/(label+".png"), ui[label]["screenshot"], 16*1024**2)
        with Image.open(BytesIO(data)) as screen:
            require(screen.format == "PNG" and screen.size == (1920, 1080), "nested display extent")
            region = screen.crop((1434, 264, 1446, 276)).convert("RGB")
            require(all(matches(pixel, expected) for _, pixel in region.getcolors(144)), "wrong photograph "+label)


def validate_focus(receipts, peers, begin, end, focus=None):
    require(len(receipts) == len(peers) == len(FOCUS) and (focus is None or len(focus) == len(FOCUS)),
            "expected 30 distinct inputs and acknowledgements")
    last, serial = begin, 0
    for i, (receipt, peer, target) in enumerate(zip(receipts, peers, FOCUS, strict=True)):
        require(len(receipt) == 5 and all(type(t) is int for t in receipt), "receipt type")
        position, index, start, number, stop = receipt
        require(integers(peer, "index", "serial", "ns") and (position, index) == (i, target)
                and serial < number and last < start < stop < end
                and (peer["index"], peer["serial"], peer["ns"]) == (index, number, stop), "input order")
        last, serial = stop, number
        if focus is not None:
            row = focus[i]
            require(integers(row, "start", "selected", "observed")
                    and row["key"] == ("Down" if i < 18 else "Up") and row["start"] == start
                    and row["selected"] == target
                    and start < row["observed"] < end, "missing focused Harbor row")
            last = max(last, row["observed"])


def check_frame(row, loaded, index, count):
    require(integers(row, "number", "index", "count", "part", "width", "height")
            and row["number"] == loaded["number"] and (row["index"], row["count"]) == (index, count)
            and type(loaded["hit"]) is bool and row["hit"] is loaded["hit"]
            and row["part"] == 0 and row["preview"] is False and row["edited"] is False
            and (row["width"], row["height"]) == (720, 480), "late or unrelated picture")


def paints(trace, targets, *, fast=False):
    """A superseded rapid request may have no frame. A late frame may never win."""
    requests = [e for e in trace if e["event"] == "request"]
    require(ordered(trace) and [r["index"] for r in requests] == targets
            and all(integers(r, "index", "count", "number") and r["count"] == 20 for r in requests)
            and all(a["number"] < b["number"] for a, b in zip(requests, requests[1:])), "wrong list traversal")
    frames = []
    active = loaded = None
    for row in trace:
        if row["event"] == "request":
            active, loaded = row, None
        elif row["event"] == "loaded":
            require(active and integers(row, "number") and row["number"] == active["number"] and row["valid"] is True
                    and loaded is None, "late or invalid load")
            loaded = row
        elif row["event"] == "paint":
            require(active and loaded, "paint without a successful load")
            check_frame(row, loaded, active["index"], 20)
            frames.append(dict(row, requested=active["ns"]))
            active = loaded = None
    require(requests and frames and frames[-1]["number"] == requests[-1]["number"]
            and (fast or len(frames) == len(requests)), "incomplete traversal")
    return frames


def check_anchor(trace, selection):
    """The single file can paint before or after its containing directory is enumerated."""
    rows = [r for r in trace if r["event"] in RENDER]
    require([r["event"] for r in rows] == ["request", "loaded", "paint"] * 2, "initial and selected frames")
    first, loaded, frame, second = rows[:4]
    scan = [r for r in trace if r["event"] in {"scan_begin", "scan_end"}]
    require([r["event"] for r in scan] == ["scan_begin", "scan_end"] and scan[0]["number"] == 1
            and first["ns"] < scan[0]["ns"] < scan[1]["ns"] < second["ns"]
            and (scan[1]["index"], scan[1]["count"]) == (3, 15), "initial directory scan")
    require(integers(first, "number", "index", "count") and (first["number"], first["index"], first["count"]) == (1, 0, 1)
            and integers(loaded, "number") and loaded["number"] == 1 and loaded["valid"] is True,
            "initial request or load")
    check_frame(frame, loaded, *((0, 1) if frame["ns"] < scan[1]["ns"] else (3, 15)))
    require(second["ns"] < selection["ns"] < rows[-1]["ns"], "selection outside the anchor request")
    paints(rows[3:], [6])
    return frame["ns"], second["ns"]


def traversal(start):
    return [*range(start-1, -1, -1), *range(1, 20), *range(18, 5, -1)]


def check_turns(turns, start, order, frames, rows, begin, end):
    # The two extra keypresses at the ends must leave the original image visible.
    keys = [("Right", 7), ("Left", 6)] if start is None else (
        [("Left", n) for n in range(start-1, -1, -1)] + [("Left", None)]
        + [("Right", n) for n in range(1, 20)] + [("Right", None)]
        + [("Left", n) for n in range(18, 5, -1)])
    require(len(turns) == len(keys), "missing navigation key or boundary")
    shown = iter(frames)
    for row, (key, position) in zip(turns, keys, strict=True):
        index = (0 if key == "Left" else 19) if position is None else position
        require(row["key"] == key and integers(row, "start", "end", "index", "original")
                and begin < row["start"] < row["end"] < end and row["index"] == index
                and row["original"] == order[index] and matches(row["pixel"], rows[order[index]]["rgb"]),
                "key, range or displayed image")
        if position is None:
            require(row["number"] is None and row["end"]-row["start"] >= 200_000_000, "untested boundary")
        else:
            frame = next(shown, None)
            require(frame and integers(row, "number") and row["number"] == frame["number"]
                    and index == frame["index"] and row["start"] < frame["requested"] < frame["ns"] < row["end"],
                    "navigation key does not match paint")
        begin = row["end"]
    require(next(shown, None) is None, "unexpected picture")


def read_navigation(folder):
    data = read(folder/"navigation.json")
    require(isinstance(data, dict) and isinstance(data.get("focus"), list)
            and isinstance(data.get("turns"), list) and isinstance(data.get("opened"), dict),
            "missing navigation observations")
    return data


def replay(folder, events, version):
    require([e["event"] for e in events] == STEPS and ordered(events), "unexpected desktop sequence")
    ui = {e["event"]: e for e in events}
    current = int(version.rsplit("-", 1)[1]) >= 26
    rows = read(folder/"fixtures.json")
    capture = photos(folder, rows, current)
    display(folder, ui, rows, capture)
    trace = read(folder/"viewer.json")
    require(trace and ordered(trace) and ui["01-filtered"]["ns"] < trace[0]["ns"]
            and trace[-1]["ns"] < ui["finished"]["ns"], "viewer clock")
    navigation = read_navigation(folder) if current else None

    def kind(name):
        return [t for t in trace if t["event"] == name]

    def during(left, right):
        return [t for t in trace if ui[left]["ns"] < t["ns"] < ui[right]["ns"]]

    require([t["number"] for t in kind("request")] == list(range(1, len(kind("request"))+1)), "request numbers")
    require(len(kind("selection")) == len(kind("ordered")) == len(kind("scan_begin")) == len(kind("scan_end")) == 1
            and len(kind("follow")) == 2,
            "selection, consent or sorting evidence")
    selection, order = kind("selection")[0], kind("ordered")[0]
    anchor = capture.index(6)
    require(selection in during("01-filtered", "02-anchored") and (selection["index"], selection["count"]) == (6, 20)
            and order in during("harbor-order", "gallery-capture-order")
            and (order["index"], order["count"], order["unknown"]) == (anchor, 20, 0), "list identity")
    initial = during("01-filtered", "02-anchored")
    first, second = check_anchor(initial, selection)
    if current:
        opened = navigation["opened"]
        require(integers(opened, "observed") and first < opened["observed"] < second
                and matches(opened["pixel"], rows[6]["rgb"]), "wrong opening picture")
    active, inactive = kind("follow")
    require(active["active"] is True and active in during("selection", "03-follow")
            and inactive["active"] is False and inactive in during("04-final", "cross-slot"), "wrong follow scope")
    receipts = read(folder/"receipts.json")
    validate_focus(receipts, kind("peer"), ui["03-follow"]["ns"], ui["thirty-directions"]["ns"],
                   navigation["focus"] if current else None)
    burst = during("03-follow", "thirty-directions")
    frames = paints(burst, FOCUS, fast=True)
    for i, request in enumerate(r for r in burst if r["event"] == "request"):
        limit = receipts[i+1][2] if i+1 < len(receipts) else frames[-1]["ns"]
        require(receipts[i][4] < request["ns"] < limit, "uncorrelated viewer request")
    require(ui["thirty-directions"]["ns"]-frames[-1]["ns"] >= 850_000_000, "no late-frame observation")
    segments = [("04-final", "cross-slot", None, ORIGINAL), ("cross-slot", "harbor-order", 6, ORIGINAL),
                ("harbor-order", "gallery-capture-order", anchor, capture),
                ("gallery-capture-order", "05-sorted", None, capture)]
    inspected = initial + burst
    offset = 0
    for left, right, start, indices in segments:
        expected = [7, 6] if start is None else traversal(start)
        part = during(left, right)
        inspected.extend(part)
        frames = paints(part, expected)
        if left == "04-final":
            require(inactive["ns"] < frames[0]["requested"], "cross-slot navigation before detaching")
        if left == "harbor-order":
            require(order["ns"] < frames[0]["requested"], "navigation before sorting")
        if current:
            count = len(frames) + (0 if start is None else 2)
            check_turns(navigation["turns"][offset:offset+count], start, indices, frames, rows,
                        ui[left]["ns"], ui[right]["ns"])
            offset += count
    require(not current or len(navigation["turns"]) == offset, "extra navigation input")
    require([t for t in trace if t["event"] in RENDER] == [t for t in inspected if t["event"] in RENDER],
            "unexpected render between actions or after final navigation")
    reveals = kind("reveal")
    require(len(reveals) == 2 and all(r["accepted"] is True for r in reveals)
            and ui["05-sorted"]["ns"] < reveals[0]["ns"] < events[12]["ns"]
            < reveals[1]["ns"] < events[13]["ns"], "reverse location replies")
    return capture
