"""Recheck installed format measurements, independent references and recovery."""
import argparse
import json
from pathlib import Path
import re

from acceptance import LEVELS, render
from record_modules import digest, read, require, verified_build

DESIGN = {"psd": "文档合成图", "psb": "文档合成图", "xcf": "XCF 图层合成", "kra": "KRA 合成预览"}
RAW = {"cr2", "cr3", "nef", "arw", "raf", "dng"}
REJECTIONS = {"SG-DECODE", "SG-MISMATCH", "SG-EXTERNAL", "SG-LIMIT", "SG-PREVIEW"}
COLORS = [[41, 134, 211], [219, 58, 79], [83, 175, 124]]


def variants():
    for tier, (_, entries) in enumerate(LEVELS, 1):
        for n, item in enumerate(entries.split(), 1):
            name, extensions = item.split(":")
            for slot, ext in enumerate(extensions.split(","), 1):
                yield f"F{tier}-{n:02}-{slot}", name, ext


def valid_hash(value):
    return bool(re.fullmatch("[a-f0-9]{64}", value))


def inspect(key, name, ext, row, result, edges):
    require((row["name"], row["suffix"]) == (name, ext) == (result["format"], result["suffix"]), key+" format")
    require("error" not in result and all(valid_hash(row[f]) and row[f] == result[f] for f in ("good", "bad"))
            and row["good"] != row["bad"], key+" input")
    if ext in RAW:
        require(row["rights"] == "CC0-1.0" and row["origin"].startswith("https://raw.pixls.us/getfile.php/"),
                key+" source")
    else:
        require(row["rights"] == "original test data" and row["origin"] == "tools/fixture_matrix.py", key+" rights")
    frames = result["valid"]
    animation = name in ("GIF动画", "APNG", "动态WebP", "动态AVIF")
    media = ("archive" if key.startswith("F5-") else "animation" if animation
             else "pages" if name.startswith("多页") or name == "PDF" else "still")
    count = 3 if animation or name.startswith("多页") or media == "archive" else 1
    require(len(frames) == row["count"] == count and row["frames"] == (count if animation else 1)
            and row["pages"] == (count if media == "pages" else 1), key+" part count")
    expected_range = [0, 255] if name == "PNG" else [255, 255]
    require(row["alpha_range"] == expected_range and row["orientation"] == 1, key+" fixture")
    for i, frame in enumerate(frames):
        require(frame["part"] == i and frame["media"] == media and frame["count"] == count
                and frame["dimensions"] == row["dimensions"] and frame["orientation"] == row["orientation"]
                and frame["alpha"] is row["rendered_alpha"] and frame["alpha_range"] == expected_range
                and frame["transparent"] is (name == "PNG") and valid_hash(frame["rgba_sha256"])
                and frame["route"], key+" geometry, channels or order")
        if animation:
            require(frame["delay"] == row["delays"][i] == [100, 200, 300][i]
                    and frame["plays"] == row["plays"] == (3 if ext in ("avif", "gif") else 2)
                    and frame["loop"] == row["loop"] == 2, key+" timing")
        if ext in RAW:
            ref = frame["reference"]
            require(frame["route"] == "LibRaw 实际显影" and row["preview"] and ref["camera"], key+" RAW sources")
            for which in ("rgb", "preview"):
                corr, mae = ref[which]
                require(.8 <= corr <= 1 and 0 <= mae <= .16, key+" camera reference")
        else:
            require(frame["rgb"][3] == 255 and 0 <= row["tolerance"] <= 5
                    and len(row["colors"][i]) == 3 and all(
                        abs(a-b) <= row["tolerance"] for a, b in zip(frame["rgb"][:3], row["colors"][i])),
                    key+" pixel comparison")
            if count == 3:
                require(row["colors"][i] == COLORS[i], key+" expected colour order")
        if media == "archive":
            require(Path(frame["item"]).name == f"page{i}.png" and frame["route"] == "归档只读条目",
                    key+" entry")
    w, h = row["dimensions"]
    detail = f"{w}×{h}，{frames[0]['route']}，像素、方向与透明度符合清单"
    if animation:
        detail += f"，100/200/300 ms，播放 {row['plays']} 次"
    if media == "pages" and count > 1:
        detail += "，首中末页顺序正确"
    if ext in RAW:
        detail += f"，实解与内嵌预览相关系数 {ref['rgb'][0]:.3f}、{ref['preview'][0]:.3f}"
    if media == "archive":
        archive = edges["archives"][key]
        require(archive == {"frames": [0, 1, 2, 1, 0], "sha256": row["good"], "mutations": 0,
                            "past_end": "SG-PART"}, key+" read-only browsing")
        detail += "，三项往返，目录无写入"
    if ext in DESIGN:
        no_image = edges["missing"][ext]
        require(frames[0]["route"] == DESIGN[ext] and valid_hash(no_image["sha256"])
                and no_image["recovery"] and no_image["code"] in ("SG-PREVIEW", "SG-DECODE"), key+" preview")
        detail += "，缺少可渲染内容时 "+no_image["code"]+"，下一张可读"
    require(result["corrupt"] in REJECTIONS and result["recover"] is True
            and result["recovery_rgba"] == [41, 134, 211, 255], key+" rejection or recovery")
    return detail, result["corrupt"]+"，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变"


def review(root, build, run):
    require(re.fullmatch("[a-z0-9-]+", run), "run")
    ref, commit, version, *_ = verified_build(root, build)
    stem = "matrix-real-"+run
    folder = root/"evidence"/stem
    data = read(folder/"results.json")
    manifest = read(folder/"manifest.json")
    receipt = read(folder/"results.installed.json")
    edge_id = "edges-real-"+run
    edges = read(root/"evidence"/edge_id/"edges.json")
    require(receipt["status"] == 0 and receipt["results"] == digest(folder/"results.json"),
            "incomplete results")
    for evidence in (receipt, edges):
        require((evidence["source"], evidence["version"], evidence["worker"], evidence["manifest"])
                == (commit, version, "/usr/bin/sky-gallery", digest(folder/"manifest.json")), "different build or inputs")
    require(set(data) == set(manifest) == {key for key, _, _ in variants()}, "matrix coverage")
    rows = {}
    for key, name, ext in variants():
        ok, bad = inspect(key, name, ext, manifest[key], data[key], edges)
        for suffix, detail in (("-V", ok), ("-X", bad)):
            links = stem+"/results.json#"+key
            if suffix == "-V" and (ext in DESIGN or key.startswith("F5-")):
                links += "、"+edge_id+"/edges.json"
            rows[key+suffix] = [ref, detail+" · "+links, "通过", "开发实装，最终候选重跑"]
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("private_root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.private_root, args.build, args.run), ensure_ascii=False, indent=2, sort_keys=True))
