"""Recheck installed format measurements, independent references and recovery."""
import argparse
import json
from pathlib import Path
import re

from acceptance import LEVELS, render
from format_reference import ALIASES, CAMERAS, DESIGN, SPECIAL, capture, chart, integers, reference
from record_modules import approved_bytes, decode, read, require, verified_archives

REJECTIONS = {"SG-DECODE", "SG-MISMATCH", "SG-EXTERNAL", "SG-LIMIT", "SG-PREVIEW"}
# SHA-256 of the four generated projects with no displayable layer or preview.
EMPTY = {
    "psd": "ec224f7422236a31d820bf30497c14bede278d7890cde6ccd6510b8ace7297dc",
    "psb": "b8f7f94d4961d8009e1e016864262a96f3fbff22966088b2945a53fad35c3daf",
    "xcf": "3cc347b9d0c97ce95c002f5ef866893e8cd309c15eb0fde7ba890a423c621fcd",
    "kra": "26fa26e481c5556e88193712dbe6270d74ba3ff8b0c9b3f3af882119dd8e0a96",
}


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
    frames = result["valid"]
    animation = name in ("GIF动画", "APNG", "动态WebP", "动态AVIF")
    media = ("archive" if key.startswith("F5-") else "animation" if animation
             else "pages" if name.startswith("多页") or name == "PDF" else "still")
    count = 3 if animation or name.startswith("多页") or media == "archive" else 1
    reference(row, name, ext, count)
    require(integers([row["count"], row["frames"], row["pages"], row["orientation"]])
            and len(frames) == row["count"] == count and row["frames"] == (count if animation else 1)
            and row["pages"] == (count if media == "pages" else 1), key+" part count")
    expected_range = [0, 255] if name == "PNG" else [255, 255]
    route = SPECIAL.get(ext, "Pillow · "+ALIASES.get(ext, ext.upper()))
    require(row["alpha_range"] == expected_range and row["orientation"] == 1, key+" fixture")
    for i, frame in enumerate(frames):
        require(integers([frame["part"], frame["count"], frame["orientation"], *frame["dimensions"]])
                and frame["part"] == i and frame["media"] == media and frame["count"] == count
                and frame["dimensions"] == row["dimensions"] and frame["orientation"] == row["orientation"]
                and frame["alpha"] is row["rendered_alpha"] and frame["alpha_range"] == expected_range
                and frame["transparent"] is (name == "PNG") and valid_hash(frame["rgba_sha256"])
                and frame["route"] == route, key+" geometry, channels, decoder or order")
        if animation:
            require(frame["delay"] == row["delays"][i] == [100, 200, 300][i]
                    and frame["plays"] == row["plays"] == (3 if ext in ("avif", "gif") else 2)
                    and frame["loop"] == row["loop"] == 2, key+" timing")
        if ext in CAMERAS:
            ref = frame["reference"]
            require(ref["camera"] == row["preview"], key+" RAW sources")
            for which in ("rgb", "preview"):
                corr, mae = ref[which]
                require(type(corr) is float and type(mae) is float and .8 <= corr <= 1 and 0 <= mae <= .16,
                        key+" camera reference")
        else:
            chart(frame, row, i)
        if media == "archive":
            prefix = "画廊/" if ext in ("zip", "cbz") else ""
            require(frame["item"] == prefix+f"page{i}.png", key+" entry")
        elif ext == "kra":
            require(frame["item"] == "mergedimage.png", key+" composite")
    w, h = row["dimensions"]
    detail = f"{w}×{h}，{frames[0]['route']}，像素、方向与透明度符合清单"
    if animation:
        detail += f"，100/200/300 ms，播放 {row['plays']} 次"
    if media == "pages" and count > 1:
        detail += "，首中末页顺序正确"
    if ext in CAMERAS:
        detail += f"，实解与内嵌预览相关系数 {ref['rgb'][0]:.3f}、{ref['preview'][0]:.3f}"
    if media == "archive":
        archive = edges["archives"][key]
        require(archive == {"frames": [0, 1, 2, 1, 0], "sha256": row["good"], "mutations": 0,
                            "past_end": "SG-PART"}, key+" read-only browsing")
        detail += "，三项往返，目录无写入"
    if ext in DESIGN:
        no_image = edges["missing"][ext]
        codes = ("SG-PREVIEW",) if ext == "kra" else ("SG-PREVIEW", "SG-DECODE")
        require(no_image["sha256"] == EMPTY[ext] and no_image["recovery"] is True
                and no_image["code"] in codes, key+" preview")
        detail += "，缺少可渲染内容时 "+no_image["code"]+"，下一张可读"
    require(result["corrupt"] in REJECTIONS and result["recover"] is True
            and result["recovery_rgba"] == [41, 134, 211, 255], key+" rejection or recovery")
    return detail, result["corrupt"]+"，随后 PNG 中心 RGBA 41/134/211/255，输入摘要不变"


def review(root, build, run):
    require(re.fullmatch("[a-z0-9-]+", run), "run")
    (ref, commit, version, _, packages, suffix), hashes = verified_archives(root, build)
    stem = "matrix-real-"+run
    folder = root/"evidence"/stem
    receipt = read(folder/"results.installed.json")
    edge_id = "edges-real-"+run
    edge_dir = root/"evidence"/edge_id
    edges = read(edge_dir/"edges.json")
    data = decode(approved_bytes(folder/"results.json", receipt["results"], 256*1024))
    manifest = decode(approved_bytes(folder/"manifest.json", receipt["manifest"], 128*1024))
    require(type(receipt["status"]) is int and receipt["status"] == 0, "incomplete results")
    for evidence in (receipt, edges):
        require((evidence["source"], evidence["version"], evidence["worker"], evidence["manifest"])
                == (commit, version, "/usr/bin/sky-gallery", receipt["manifest"]), "different build or inputs")
    require(set(data) == set(manifest) == {key for key, _, _ in variants()}, "matrix coverage")
    require(set(edges["missing"]) == set(EMPTY) and set(edges["archives"]) == {k for k in data if k.startswith("F5-")},
            "missing or extra edge tests")
    current = int(build) >= 26
    if current:
        from record_peers import binary_digest
        name = "sky-gallery"+suffix
        expected = binary_digest(packages/name, "sky-gallery", hashes[name])
        for evidence in (receipt, edges):
            require(evidence["binary"] == expected, "different installed worker")
        for ext, sha in EMPTY.items():
            approved_bytes(edge_dir/("no-composite."+ext), sha, 4096)
    rows = {}
    for key, name, ext in variants():
        ok, bad = inspect(key, name, ext, manifest[key], data[key], edges)
        if current:
            capture(folder/"pixels"/key, manifest[key], data[key]["valid"])
            if key.startswith("F5-"):
                approved_bytes(edge_dir/ext/("图册 01."+ext), manifest[key]["good"], 1024**2)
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
