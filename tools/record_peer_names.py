"""Replay installed Harbor selections against file bytes, GTK loads and Mirror pixels."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import re

from PIL import Image

from acceptance import render
from payloads import LIB, approved_bytes, decompress, package_files, regular_bytes
from peer_replay import RENDER, check_frame, integers, matches, ordered, paints, photos
from record_filenames import exact
from record_modules import require, verified_archives
from record_peers import clients


# Keep the oracle separate from the application and the input driver. These
# are the expected r14 rows in sort order, including the two literal % names.
SPECIAL = (
    (11, b"%0A", "%0A"), (9, b"%FF", "%FF"),
    (3, b"\\n", r"\\n"), (15, b"\\u{200B}", r"\\u{200B}"), (7, b"\\xFF", r"\\xFF"),
    (1, b"\n", r"\n"), (13, b"\xe2\x80\x8b", r"\u{200B}"), (5, b"\xff", r"\xFF"),
)
ORDER = [0, 11, 9, 3, 15, 7, 1, 13, 5, 2, 4, 6, 8, 10, 12, 14, 16, 17, 18, 19]
STEPS = [*range(1, 20), *range(18, 7, -1)]
KEYS = [f"key-{n:02}" for n in range(1, 31)]
SCRIPT = ("setup prepared mirror copy filtered paste anchored consent ready "
          + " ".join(KEYS)+" outside detached finished")
MODULES = ("app", "desktop", "exchange", "harbor_observer", "session_bus", "filenames")


def identity(index):
    for item, raw, label in SPECIAL:
        if index == item:
            return (b"picked-02-"+raw+b".jpg").hex(), ["picked-02-"+label+".jpg", "东 堤"]
    name = ("picked" if index < 20 else "unused")+f"-{index+1:02}#.jpg"
    return name.encode().hex(), [name, "东 堤" if index % 2 else "西 院"]


def inventory(ui, rows, modules):
    require(len(rows) == 30 and ui["setup"]["photos"] == 30 and ui["setup"]["matches"] == 20,
            "selection size")
    expected = [[identity(i)[0], row["sha256"]] for i, row in enumerate(rows)]
    for step in ("prepared", "finished"):
        exact(ui[step]["originals"], expected, "incorrect source bytes or digest")
        exact(ui[step]["modules"], modules, "wrong installed Python code")
    require(ui["mirror"]["wl_seat"] is True and ui["mirror"]["xdg"] is True, "missing Wayland seat")


def screen(raw, color):
    with Image.open(BytesIO(raw)) as image:
        require(image.format == "PNG" and image.size == (1920, 1080) and image.n_frames == 1,
                "not a full Mirror screen")
        require(image.crop((0, 0, 960, 540)).convert("RGB").getcolors(32) is None, "empty Harbor slot")
        if color is not None:
            pixels = image.crop((1434, 264, 1446, 276)).convert("RGB")
            require(all(matches(value, color) for _, value in pixels.getcolors(144)), "wrong Gallery image")


def displays(folder, ui, rows):
    protocols = regular_bytes(folder/"protocols.txt", 1024*1024).decode()
    mirror = regular_bytes(folder/"mirror.log", 4*1024**2).decode()
    require(all("interface: '"+name+"'" in protocols for name in
                ("wl_seat", "wl_data_device_manager", "xdg_wm_base", "wl_output"))
            and "keyboard" in protocols and ui["mirror"]["foreign"] is ("xdg_foreign" in protocols),
            "Wayland protocol evidence")
    markers = ["[Output] resized to 1920x1080", "layout set to Grid",
               "Assigned window 1 to workspace 0, slot 0", "Assigned window 2 to workspace 0, slot 1"]
    require(all(m in mirror for m in markers) and "panicked" not in mirror
            and mirror.index(markers[2]) < mirror.index(markers[3]), "missing Mirror window placement")
    opening = rows[0]["rgb"]
    final = rows[ORDER[STEPS[-1]]]["rgb"]
    shots = {"filtered": [15, 17, 23], "anchored": opening, "consent": None, "ready": opening,
             "outside": final, "detached": final}
    shots.update({name: rows[ORDER[pos]]["rgb"] for name, pos in zip(KEYS, STEPS, strict=True)})
    require({p.name for p in folder.glob("*.png")} == {name+".png" for name in shots}, "screenshot set")
    require(ui["consent"]["screenshot"] != ui["anchored"]["screenshot"], "no consent dialog")
    for name, color in shots.items():
        screen(approved_bytes(folder/(name+".png"), ui[name]["screenshot"], 16*1024**2), color)


def focused(row, index, color):
    label = identity(index)[1]
    require(row["before"] == label == row["after"] and matches(row["pixel"], color),
            "wrong focused Harbor row, directory or pixel")


def opening(ui, trace, rows):
    copy = ui["copy"]
    require(copy["first"] == identity(0)[1] and integers(copy, "start")
            and ui["mirror"]["ns"] < copy["start"] < copy["ns"], "Harbor copy order")
    require(matches(ui["paste"]["pixel"], rows[0]["rgb"]), "opening picture")
    focused(ui["ready"], 0, rows[0]["rgb"])
    events = [e for e in trace if e["event"] in RENDER]
    require([r["event"] for r in events] == ["request", "loaded", "paint"]*2, "initial frames")
    first, loaded, paint, pasted = events[:4]
    scan = [r for r in trace if r["event"] in ("scan_begin", "scan_end")]
    require([r["event"] for r in scan] == ["scan_begin", "scan_end"]
            and integers(scan[0], "number") and scan[0]["number"] == 1
            and integers(scan[1], "index", "count") and (scan[1]["index"], scan[1]["count"]) == (0, 15)
            and first["ns"] < scan[0]["ns"] < scan[1]["ns"] < ui["paste"]["ns"],
            "initial directory scan")
    require(integers(first, "number", "index", "count") and (first["index"], first["count"]) == (0, 1)
            and integers(loaded, "number") and loaded["number"] == first["number"] == 1
            and loaded["valid"] is True, "initial load")
    check_frame(paint, loaded, 0, 15 if paint["ns"] > scan[1]["ns"] else 1)
    transfer = [r for r in trace if r["event"] == "selection"]
    require(len(transfer) == 1 and integers(transfer[0], "index", "count")
            and (transfer[0]["index"], transfer[0]["count"]) == (0, 20)
            and paint["ns"] < ui["paste"]["ns"] < pasted["ns"] < transfer[0]["ns"]
            < events[-1]["ns"] < ui["anchored"]["ns"], "clipboard selection and request")
    paints(events[3:], [0])


def steps(ui, trace, rows):
    """Each input requires its own focused row, receipt, completed request and screen."""
    require(trace and ordered(trace) and ui["filtered"]["ns"] < trace[0]["ns"]
            and trace[-1]["ns"] < ui["finished"]["ns"], "viewer clock")
    require(all(r["event"] in RENDER | {"python", "imports", "startup", "widgets", "sample", "prefetch",
                "scan_begin", "scan_end", "selection", "follow", "peer"} for r in trace), "unexpected action")
    require([r["number"] for r in trace if r["event"] == "request"] == list(range(1, 33)), "request sequence")
    follow = [r for r in trace if r["event"] == "follow"]
    require(len(follow) == 2 and follow[0]["active"] is True and follow[1]["active"] is False
            and ui["consent"]["ns"] < follow[0]["ns"] < ui["ready"]["ns"]
            and ui["outside"]["ns"] < follow[1]["ns"] < ui["detached"]["ns"], "consent or detachment")
    start = ui["ready"]["ns"]
    opening(ui, [r for r in trace if r["ns"] < start], rows)
    require(not any(r["event"] in ("selection", "scan_begin", "scan_end") and r["ns"] >= start for r in trace),
            "list replaced")
    # Home may reselect the already focused first row after Ctrl+A.
    peers = [r for r in trace if r["event"] == "peer"]
    serial = 0
    if len(peers) == 31:
        home = peers.pop(0)
        require(integers(home, "serial", "index") and home["index"] == 0
                and home["serial"] > 0 and follow[0]["ns"] < home["ns"] < start, "unrelated home receipt")
        serial = home["serial"]
    require(len(peers) == len(STEPS), "missing or extra selection receipt")
    frames = paints([r for r in trace if r["ns"] >= start], STEPS)
    for n, (name, position, peer, frame) in enumerate(zip(KEYS, STEPS, peers, frames, strict=True), 1):
        key = ui[name]
        original = ORDER[position]
        focused(key, original, rows[original]["rgb"])
        require(integers(key, "start", "position", "observed", "received", "serial", "number", "ns")
                and integers(peer, "index", "serial", "ns")
                and key["key"] == ("Down" if n <= 19 else "Up")
                and key["position"] == peer["index"] == frame["index"] == position
                and serial < key["serial"] == peer["serial"]
                and key["received"] == peer["ns"] and key["number"] == frame["number"] == n+2
                and start < key["start"] < key["received"] < frame["requested"] < frame["ns"] < key["ns"]
                and key["start"] < key["observed"] < key["ns"], "uncorrelated Harbor input or late image")
        start, serial = key["ns"], key["serial"]
    outside = ui["outside"]
    focused(outside, 21, rows[ORDER[STEPS[-1]]]["rgb"])
    require(integers(outside, "start", "observed", "ns") and start < outside["start"] < outside["observed"]
            and outside["ns"]-outside["observed"] >= 850_000_000
            and outside["notice"] == "所选图片不在本次列表中，保留当前图片", "outside list not rejected")


def review(root, number, tag):
    require(re.fullmatch("[a-z0-9][a-z0-9-]{0,79}", tag), "run identifier")
    (ref, source, version, _, packages, suffix), audited = verified_archives(root, number)
    core = "sky-gallery"+suffix
    with decompress(approved_bytes(packages/core, audited[core])) as archive:
        files = package_files(archive)
    modules = {key: files[LIB+"gallery/"+key+".py"]["sha256"] for key in MODULES}
    folder = root/"evidence"/("peer-names-real-"+tag)
    require(folder.resolve() == folder and (folder/"journey").resolve() == folder/"journey",
            "unexpected evidence path")
    p, events, ui, trace, rows = clients(root, folder, dict(source=source, version=version), SCRIPT)
    require(ordered(events), "desktop clock")
    photos(p, rows, True)
    inventory(ui, rows, modules)
    steps(ui, trace, rows)
    displays(p, ui, rows)
    result = {"I3-11": [ref, "Harbor 的 20 项选择含换行、原始 FF、字面转义、百分号和零宽字符。"
                        "30 次方向键逐次核对焦点、回执和画面，列表外选择没有换图 · "+folder.name+"/journey/events.json",
                        "通过", "真实三方实装，30 份合成原件摘要不变"]}
    render(result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("number")
    parser.add_argument("tag")
    args = parser.parse_args()
    print(json.dumps(review(args.root.resolve(), args.number, args.tag), ensure_ascii=False, indent=2))
