"""Verify guest touchpad, 4K output and rejected rollback observations."""
import argparse
import json
import math
from pathlib import Path
import re

from PIL import Image, ImageChops

from acceptance import render
from record_modules import read, require, verified_build
from record_open import ordered
from record_ui import events_for, session
from record_view import geometry, inputs


def pinch(folder, stamp):
    journey, ui = ordered(folder, stamp,
        "touchpad start expand expand-end expand-view contract contract-end contract-view fit restored "
        "disconnected preserved finished", "expand-view contract-view restored")
    inputs(journey, ui)
    require(ui["touchpad"] == dict(event="touchpad", type="touchpad", name="Sky Gallery Lab Touchpad",
            vendor=0xfeed, product=0x5201, driver="libinput", slots=2) and ui["disconnected"]["devices"] == 0,
            "input source")
    start, fit = ui["start"], ui["fit"]
    require(start["view"] == fit["view"] == [0, 0, 0] and start["geo"] == fit["geo"] and
            geometry(start) == geometry(fit) and start["geo"][2] == 1, "return to fit")
    last = 1
    for name, sign in (("expand", 1), ("contract", -1)):
        row, end = ui[name], ui[name+"-end"]
        values = row["scales"]
        require(values[0] == last and values[-1] == end["view"][0] and 8 <= len(values) <= 33
                and 1.5 < row["seconds"] < 3
                and all(0 < sign*math.log(b/a) < .22 for a, b in zip(values, values[1:]))
                and sign*math.log(values[-1]/last) > .25 and end["under"] == start["under"], "gesture "+name)
        x, y, last = geometry(end)
        with Image.open(journey/(name+"-view.png")) as image:
            require(image.getpixel((x+round(480*last), y+round(320*last)))[:3] == (255, 226, 159),
                    "gesture pixels")
    return [ui[key+"-end"]["zoom_text"] for key in ("expand", "contract")]


def hidpi(folder, stamp):
    session(folder)
    journey = folder/"journey"
    require(not (journey/"process.json").exists(), "development run")
    events, ui = events_for(journey, stamp, ["restored"])
    require([e["event"] for e in events] == (
        "scaled original comparison pixel-0 pixel-1 pixel-2 pixel-3 inspection click-next second click-previous "
        "restored preserved finished").split(), "hidpi sequence")
    paths = inputs(journey, ui)
    out, row = read(journey/"hidpi.json"), ui["scaled"]
    require(out["active"] and out["name"].startswith("HEADLESS-") and out["scale"] == row["scale"] == 2
            and (out["current_mode"]["width"], out["current_mode"]["height"]) == (3840, 2160)
            and (out["rect"]["width"], out["rect"]["height"]) == (1920, 1080)
            and row["zoom"] == "100%", "display mode")
    x, y, w, h = row["rect"]
    a, b = row["origin"]
    require((a, b) == (x+round((w-960)/2), y+round((h-640)/2)) and ui["comparison"] ==
            dict(event="comparison", size=[1920, 1280], difference=None), "image bounds")
    with Image.open(journey/"original.png") as screen, Image.open(paths[0]) as picture:
        expected = picture.resize((1920, 1280), Image.Resampling.NEAREST)
        area = screen.crop((2*a, 2*b, 2*a+1920, 2*b+1280)).convert("RGB")
        require(screen.size == (3840, 2160) and ImageChops.difference(area, expected).getbbox() is None,
                "visible image mismatch")
        icons = row["icons"]
        require(set(icons) == set("open previous next out in fit rotate full edit info favorite trash".split()),
                "toolbar controls")
        right = 0
        for left, top, width, height in sorted(icons.values()):
            require(right <= left and top >= 0 and left+width <= 1920 and top+height <= y
                    and min(width, height) >= 32, "toolbar geometry")
            right = left+width
            icon = screen.crop((2*left, 2*top, 2*right, 2*(top+height))).convert("L")
            low, high = icon.getextrema()
            require(high-low >= 45 and sum(icon.histogram()[low+40:]) >= 65, "empty icon")
        for i, point in enumerate(((39, 67), (401, 320), (480, 320), (744, 612))):
            e = ui["pixel-"+str(i)]
            rgba = [*picture.getpixel(point), 255]
            require(e["target"] == e["xy"] == list(point) and e["rgba"] == rgba
                    and e["label"] == f"{point[0]}, {point[1]}    #"+bytes(rgba).hex().upper(), "pixel inspection")
    for name, color, factor in (("inspection", (255, 226, 159), 2), ("second", (232, 249, 221), 2),
                                ("restored", (255, 226, 159), 1)):
        with Image.open(journey/(name+".png")) as image:
            require(image.size == (1920*factor, 1080*factor)
                    and image.getpixel((960*factor, 540*factor))[:3] == color, "screen "+name)


def rollback(folder, stamp, package):
    session(folder)
    journey = folder/"journey"
    events, ui = events_for(journey, stamp,
        "detected review-remove-denied 01-refuse residual review-remove-retry absent review-install repaired".split(),
        repeated=("authorization-visible", "removal-scope"))
    require([e["event"] for e in events] == (
        "baseline broken detected removal-scope review-remove-denied authorization-visible 01-refuse declined "
        "residual removal-scope review-remove-retry authorization-visible rolled-back absent review-install "
        "authorization-visible repaired preserved finished").split(), "rollback sequence")
    inputs(journey, ui)
    base, broken, end = ui["baseline"], ui["broken"], ui["preserved"]
    require(base["source"] == stamp["source"] and base["version"] == end["version"] == stamp["version"]
            and base["package"] == package and not base["installed"] and base["sibling"] and not broken["previous"]
            and broken["code"] == "M-LOADER" and broken["installs"] == 1
            and re.fullmatch("[a-f0-9]{64}", broken["journal"])
            and broken["stages"][-4:] == ["等待授权", "校验中", "安装中", "验证中"], "failed first install")
    require([e for e in events if e["event"] == "authorization-visible"] == [
            dict(event="authorization-visible", approve=value, stage="等待授权") for value in (False, True, True)]
            and [e for e in events if e["event"] == "removal-scope"] == [
            dict(event="removal-scope", other_users=True, retained=["python-pillow", "openjpeg2"], action=action)
            for action in ("remove-denied", "remove-retry")], "review or authorization")
    denial = ui["declined"]
    copied = denial["copied"]
    require(copied["code"] == "M-AUTH" and copied["module"] == "extra" and copied["stage"] == "等待授权"
            and copied["details"] == {"recovery": "rollback-blocked"} and copied["next"] in denial["message"]
            and all(word in copied["next"] for word in ("回退未完成", "仍已安装", "验图失败", "修复", "重试"))
            and denial["journal_preserved"] and denial["state"] == "故障" and denial["retry"]
            and denial["version"] == stamp["version"], "rollback diagnostic")
    require(ui["rolled-back"] == dict(event="rolled-back", installed=False, raster=True, preferences=True, installs=1)
            and end["images"] == ["raster", "extra"] and end["installs"] == 2 and not end["journal"]
            and re.fullmatch("[a-f0-9]{64}", end["sample"]) and end["sample"] == base["sample"], "retry")


def review(root, build, gestures, display, recovery):
    require(all(re.fullmatch("[a-z0-9-]+", value) for value in (gestures, display, recovery)), "run")
    ref, source, version, extra, *_ = verified_build(root, build)
    stamp = dict(source=source, version=version)
    pad, screen, failed = "pinch-real-"+gestures, "hidpi-real-"+display, "rollback-real-"+recovery
    up, down = pinch(root/"evidence"/pad, stamp)
    hidpi(root/"evidence"/screen, stamp)
    rollback(root/"evidence"/failed, stamp, extra)
    rows = {}
    for key, result, folder, note in (
        ("U3-09", f"双指从原大连续放大到 {up}、缩小至 {down}，锚点一致，按 0 恢复适应", pad,
         "来宾内核虚拟双触点设备，经 libinput、Wayland、GTK，未测物理触摸板"),
        ("U5-09", "3840 × 2160 双倍缩放，12 个图标、四个原图坐标和颜色、完整图像与切图复位正确", screen,
         "Wayland 软件渲染，逐点比较 1920 × 1280 可见图像"),
        ("M3-09", "首次安装验图失败，回退时取消授权，保留故障记录并说明残留，手动重试移除和重装通过", failed,
         "仅在私有挂载中令探测失败，两次另行确认授权，未自动卸载依赖"),
    ):
        rows[key] = [ref, result+" · "+folder+"/journey/events.json", "通过", note]
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    for name in ("build", "gestures", "display", "recovery"):
        parser.add_argument(name)
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.gestures, args.display, args.recovery),
                     ensure_ascii=False, indent=2))
