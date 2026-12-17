"""Cross-check installed inspector, external package operations and catalog identity."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, verified_build
from record_open import capture, ordered
from record_view import inputs


def properties(folder, stamp):
    journey, ui = ordered(folder, stamp,
        "setup properties-0 image-0 properties-1 image-1 properties-2 image-2 properties-3 image-3 "
        "invalid image-4 properties-5 image-5 private finished", "image-0 image-1 image-2 image-3 image-4 image-5")
    base = journey/"不公开的试片"
    files = [base/name for name in ("取景.jpg", "底色.png", "取景副本.png", "底色副本.jpg", "损坏.png", "再看.jpg")]
    hashes = [digest(p) for p in files]
    require(set(base.iterdir()) == set(files) and all(not p.is_symlink() for p in files)
            and hashes[0] == hashes[2] == hashes[5] and hashes[1] == hashes[3] and len(set(hashes)) == 3
            and ui["setup"] == dict(event="setup", installed=True, uid=1000, inputs=hashes), "private fixtures")
    for i, path in enumerate(files):
        if i == 4:
            require(path.read_bytes() == b"\x89PNG\r\n\x1a\nBrokenToken-SG7"
                    and ui["invalid"]["code"] == "SG-DECODE", "bad file")
            continue
        row = ui["properties-"+str(i)]
        size = path.stat().st_size
        photo = i in (0, 2, 5)
        with Image.open(path) as image:
            require(image.format == row["detected"] == ("JPEG" if photo else "PNG")
                    and image.size == ((640, 380) if photo else (608, 440))
                    and bool(image.getexif().get_ifd(34853)) == photo, "actual format or GPS")
            center = image.convert("RGB").getpixel((image.width//2, image.height//2))
        capture(journey, "image-"+str(i), center, 700)
        require(row["bytes"] == size and row["displayed"] == f"{size:,} 字节" and row["digest"] == hashes[i]
                and row["tagged"] is row["gps"] is photo, "actual size or metadata")
    require(all(mark in files[0].read_bytes() for mark in
                (b"Unit-Sample-SG7", b"ContentStamp-SG7", b"PrivateSwatch-SG7")), "missing metadata controls")
    log = journey/"viewer.log"
    state = folder/"config"/"sky-gallery"/"settings.json"
    require(log.stat().st_size == 0 and not state.is_symlink() and read(state) == dict(
        formats=["jpeg", "png"], features=["metadata"], information=True, side_width=360), "unexpected output")
    require(ui["private"] == dict(event="private", hashes=hashes, bytes=0, output=digest(log),
                                  markers=16, state_files=1), "default privacy")
    return [files[i].stat().st_size for i in (0, 1)]


def external(folder, stamp):
    journey, ui = ordered(folder, stamp, "refused ready remove absent removed install restored checked finished",
                          "removed restored")
    ready, refused, checked = ui["ready"], ui["refused"], ui["checked"]
    version = stamp["version"]
    package = "sky-gallery-extra "+version
    helper = Path(__file__).resolve().parents[1]/"packaging/arch/package-helper"
    require(ready["manager"] == "1364cf692b2596c7c2d898c8fda32c07de7e7e6dec89e79212a1ba907655cc28"
            and ready["version"] == "yay v13.1.0 - libalpm v16.0.1" and ready["package"] == package, "manager")
    require(re.fullmatch("[0-9a-f]{64}", ready["packages"]) and ready["packages"] == checked["packages"]
            == refused["before"] == refused["after"] and refused["helper"] == digest(helper)
            and refused["results"] == [[1, "M-INPUT"]]*10, "helper or inventory")
    for name, state, action in (("remove", "", "removing"), ("install", package, "installing")):
        log = journey/(name+".log")
        lines = log.read_text().splitlines()
        require(ui[name] == dict(event=name, status=0, observed=state, log=digest(log))
                and "Packages (1) sky-gallery-extra-"+version in lines and action+" sky-gallery-extra..." in lines,
                "transaction "+name)
    require(ui["absent"] == dict(event="absent", selected=True, state="未安装", raster="启用")
            and checked["state"] == checked["raster"] == "启用" and checked["selected"] is True
            and checked["images"] == ["raster", "extra"] and checked["verified"] == version, "external changes")
    inputs(journey, {"preserved": {"hashes": checked["originals"]}})


def catalog(path, stamp):
    receipt = read(path)
    require(receipt["build"] == stamp and receipt["case"] == "mount-disconnect" and receipt["private_mount"]
            and receipt["separate_devices"] == 2 and receipt["original_unchanged"], "independent devices")
    buf = io.BytesIO()
    Image.new("RGB", (512, 256), (48, 99, 152)).save(buf, "BMP")
    original = buf.getvalue()
    variant = original[:-1]+bytes([original[-1] ^ 255])
    digests = [hashlib.sha256(data).hexdigest() for data in (original, original, variant)]
    require(receipt["catalog"] == dict(bytes=len(original), difference=len(original)-1, digests=digests,
            equal_index=3, exact=2, before_rating=5, preserved_marks=True, active_rating=0, new_identity=True,
            unchanged=3, roots=2), "duplicate, replacement or metadata")


def review(root, build, run):
    require(re.fullmatch("[a-z0-9-]+", run), "run")
    ref, source, version, *_ = verified_build(root, build)
    stamp = dict(source=source, version=version)
    props, manager, mount = (prefix+"-real-"+run for prefix in ("properties", "external", "mount-guard"))
    photo, solid = properties(root/"evidence"/props, stamp)
    external(root/"evidence"/manager, stamp)
    catalog(root/"logs"/(mount+".log"), stamp)
    rows = {}
    for name, note, results in (
        (props+"/journey/events.json", "独立进程读取中文属性控件，原件摘要保持", {
            "U7-02": "JPEG 与 PNG 互换后缀仍显示真实格式，损坏图报错后再次打开正常",
            "U7-03": f"JPEG {photo:,} 字节，PNG {solid:,} 字节，五次属性显示与实物一致",
            "U7-12": "默认日志为空，配置仅含预设选项，16 项合成内容、定位和路径标记未泄漏",
        }),
        (manager+"/journey/events.json", "独立 Arch 来宾，yay 13.1.0，仅使用签名测试仓", {
            "M1-03": "实装助手十次拒绝无效 ID、动作或参数，均返回 M-INPUT，助手和包清单未变",
            "M1-07": "外部移除再装回 extra，面板从未安装恢复启用，保留格式选择，两个模块验图通过",
        }),
        ("logs/"+mount+".log", "只在临时索引制造摘要相同的候选，三份原件摘要不变", {
            "U6-10": "两个独立文件系统，三张等长 BMP 仅前两张内容相同，排除末字节不同的第三张",
            "U6-14": "同路径换图后分配新身份，原相册、标签、收藏及五星仅留在旧记录",
        }),
    ):
        for key, result in results.items():
            rows[key] = [ref, result+" · "+name, "通过", note]
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.run), ensure_ascii=False, indent=2))
