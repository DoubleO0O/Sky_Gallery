"""Validate the actual rejection, successful recovery and isolated worker receipts."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import re
import struct
import zipfile

from PIL import Image

from acceptance import render
from record_modules import digest, read, require, verified_build
from record_ui import events_for, session


CASES = {
    "split.zip.001": (23, "SG-VOLUME", "分卷"),
    "parent.zip": (13, "SG-ARCHIVE-PATH", "不安全路径"),
    "quota.zip": (14, "SG-LIMIT", "安全解码限额"),
    "pixels.png": (15, "SG-LIMIT", "安全解码限额"),
    "frames.gif": (16, "SG-LIMIT", "安全解码限额"),
    "nested.zip": (17, "SG-NESTED", "嵌套归档"),
    "external.svg": (19, "SG-EXTERNAL", "外部资源"),
    "private.zip": (22, "SG-ENCRYPTED", "加密"),
    "legacy.zip": (24, "SG-ENCODING", "编码"),
    "marked.zip": (25, "", ""),
}
RGBA = [41, 134, 211, 255]


def check_png(path):
    with Image.open(path) as image:
        require(image.format == "PNG" and image.size == (96, 64)
                and list(image.convert("RGBA").getpixel((48, 32))) == RGBA, "PNG control")


def verify_inputs(folder, hashes):
    require(not any(p.is_symlink() or not p.is_file() for p in folder.iterdir())
            and not (folder.parent/"unused.png").exists(), "unexpected outputs")
    actual = {p.name: digest(p) for p in folder.iterdir()}
    require(hashes == actual and set(actual) == set(CASES) | {"reference.png", "split.zip.002", "split.zip.003"},
            "sample set changed")
    check_png(folder/"reference.png")
    reference = (folder/"reference.png").read_bytes()
    split = [p.read_bytes() for p in sorted(folder.glob("split.zip.*"))]
    require(len(split) == 3 and len(split[0]) == len(split[1]) == 128 and 0 < len(split[2]) <= 128,
            "volume size")
    with zipfile.ZipFile(BytesIO(b"".join(split))) as z:
        require(z.getinfo("reference.png").file_size == len(reference) and z.read("reference.png") == reference,
                "volume contents")
    with zipfile.ZipFile(folder/"parent.zip") as z:
        require(z.namelist() == ["images/../unused.png"], "parent path")
    with zipfile.ZipFile(folder/"nested.zip") as z:
        require("other.zip" in z.namelist() and z.getinfo("other.zip").file_size < 4096
                and zipfile.is_zipfile(BytesIO(z.read("other.zip"))), "archive nesting")
    with zipfile.ZipFile(folder/"quota.zip") as z:
        require(z.getinfo("padding.dat").file_size == 97*1024*1024, "entry size")
    with zipfile.ZipFile(folder/"private.zip") as z:
        require(z.getinfo("reference.png").flag_bits & 1, "missing encryption")
    with zipfile.ZipFile(folder/"marked.zip") as z:
        require(z.namelist() == ["ignore-me", "safe.png"] and z.getinfo("ignore-me").external_attr >> 16 & 0o111
                and z.getinfo("safe.png").file_size == len(reference) and z.read("safe.png") == reference,
                "executable marker")
    require("测试.png".encode("gb18030") in (folder/"legacy.zip").read_bytes(), "legacy member name")
    require('href="reference.png"' in (folder/"external.svg").read_text(), "external resource")
    data = (folder/"pixels.png").read_bytes()
    require(data[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", data[16:24]) == (16001, 10000),
            "pixel limit")
    with Image.open(folder/"frames.gif") as image:
        require(image.format == "GIF" and image.size == (4, 4) and image.n_frames == 1025, "frame limit")


def limits(folder, stamp):
    session(folder)
    names = ["case-"+key.replace(".", "-") for key in CASES]
    events, ui = events_for(folder/"journey", stamp, names)
    order = [v for pair in zip(names, CASES) for v in pair]
    require([e["event"] for e in events] == ["created", *order, "intact", "finished"]
            and ui["intact"]["failures"] == [], "missing case or wrong outcome")
    hashes = ui["created"]["inputs"]
    require(ui["intact"]["inputs"] == hashes, "originals were modified")
    verify_inputs(folder/"journey"/"limits", hashes)
    for key, (_, code, word) in CASES.items():
        event = ui[key]
        require(event["ok"] is True and event["source"] == hashes[key] and event["recovered"] == RGBA
                and event["recovery"] == hashes["reference.png"], "recovery "+key)
        if code:
            require(event["error"].endswith(" ·  "+code) and word in event["error"] and event["item"] is None,
                    "missing code "+key)
        else:
            require(event["error"] == "" and event["item"] == "safe.png", "marked file selected")


def boundary(folder, stamp):
    result = read(folder/"boundary.json")
    recovery = read(folder/"recovered.json")
    require(result["build"] == recovery["build"] == stamp and recovery["boundary"] == digest(folder/"boundary.json")
            and recovery["recovery"] == digest(folder/"reference.png") and recovery["rgba"] == RGBA
            and re.fullmatch("[0-9a-f]{64}", recovery["installed"]) and recovery["installed"] != recovery["probe"]
            and recovery["probe"] == digest(Path(__file__).with_name("decoder_probe.py")), "probe or worker build")
    check_png(folder/"reference.png")
    require((folder/"control").read_bytes() == b"ok" and not (folder/"decoder-must-not-create").exists()
            and result["uid"] == 1000 and result["scratch"] == "/tmp" and all(result[k] is True for k in
            ("parent_controls", "private_scratch", "network_denied", "write_denied")), "parent controls")
    require(result["limits"] == [1610612736, 40, 96, 134217728, 0] and all(
        result[k] != result["outer"][k] and min(result[k], result["outer"][k]) > 0 for k in ("pid", "network", "mount")),
        "missing namespace or resource limit")
    names = result["process_names"]
    require("bwrap" in names and "sleep" in names and any(p.startswith("python") for p in names)
            and result["exited"] == len(names) and result["remaining"] == 0 and result["code"] == "SG-TIME"
            and 21.9 <= result["elapsed"] < 32, "live descendant or missing deadline")
    return result["elapsed"], result["exited"]


def review(root, build, run):
    require(re.fullmatch("[a-z0-9-]+", run), "group")
    ref, source, version, *_ = verified_build(root, build)
    stamp = dict(source=source, version=version)
    ui, probe = "limits-real-"+run, "boundary-real-"+run
    limits(root/"evidence"/ui, stamp)
    duration, count = boundary(root/"evidence"/probe, stamp)
    checks = {13: "含父级路径的 ZIP 被拒绝，未生成外部文件",
              14: "单项解压后 97 MiB，超过 96 MiB 上限，拒绝读取",
              15: "16001×10000 单色 PNG 被像素上限拒绝",
              16: "1025 帧 GIF 被拒绝", 17: "图片与嵌套 ZIP 并存时拒绝整个归档",
              18: f"实装看门计时 {duration:.3f} 秒，{count} 个进程全部退出，正常解码恢复",
              19: "SVG 引用了同目录测试 PNG，显示拒绝外部资源",
              20: "父进程可连回环，独立网络命名空间的解码进程连接失败，监听端未接到请求",
              21: "父进程可写，解码进程不能写入该目录，私有临时卷可用",
              22: "实际加密 ZIP 明确提示加密限制",
              23: "三卷重组后与原 PNG 一致，打开首段提示需要完整归档",
              24: "非 UTF-8 条目显示名称编码限制",
              25: "含可执行权限的惰性文本条目被忽略，只读到一张正确 PNG，目录无新文件"}
    rows = {}
    for case, description in checks.items():
        injected = case in (18, 20, 21)
        path = probe+"/boundary.json" if injected else ui+"/journey/events.json"
        note = "仅临时服务内替换工作负载，核对实装隔离和进程回收" if injected else "每次复开对照 PNG，原件摘要不变"
        rows[f"SAFE-{case:02}"] = [ref, description+" · "+path, "通过", note]
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root, args.build, args.run), ensure_ascii=False, indent=2))
