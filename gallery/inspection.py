"""Present only known properties, without writing any image data to disk."""
import math
import unicodedata

FIELDS = {
    "Make": "厂商", "Model": "相机型号", "LensModel": "镜头", "DateTimeOriginal": "拍摄时间",
    "DateTime": "修改时间", "FocalLength": "焦距", "ISO": "ISO", "ExposureTime": "快门",
    "FNumber": "光圈", "Artist": "作者", "Copyright": "版权", "Software": "软件",
    "Keywords": "关键词", "Caption-Abstract": "说明", "By-line": "署名", "Title": "标题",
    "Creator": "创作者", "Description": "描述", "Rating": "评级",
}
ORIENTATIONS = ("", "正向", "水平翻转", "旋转 180°", "垂直翻转", "转置", "顺时针 90°", "横向转置", "逆时针 90°")


def safe_text(value):
    text = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Cs") else c for c in str(value)[:320])
    return " ".join(text.split())


def location(meta):
    """Do not infer hemispheres from unsigned EXIF coordinates."""
    result = []
    for key, title, refs, limit in (("GPSLatitude", "纬度", "NS", 90), ("GPSLongitude", "经度", "EW", 180)):
        try:
            if "Composite:"+key in meta:
                n = float(meta["Composite:"+key])
            elif meta.get(key+"Ref") in tuple(refs):
                n = abs(float(meta[key])) * (1 if meta[key+"Ref"] == refs[0] else -1)
            else:
                continue
            if math.isfinite(n) and abs(n) <= limit:
                result.append((title, f"{n:.7f}".rstrip("0").rstrip(".")))
        except (TypeError, ValueError, KeyError, OverflowError):
            continue
    return tuple(result)


def histogram(frame):
    from PIL import Image
    # The decoder has already verified both the dimensions and buffer length.
    raw = Image.frombuffer("RGBA", (frame.width, frame.height), frame.rgba, "raw", "RGBA", 0, 1)
    return raw.histogram()[:768]


def formatted(name, raw):
    value = safe_text(raw)
    if name == "FocalLength":
        return value + " mm"
    if name == "FNumber":
        return "ƒ/" + value
    if name == "ExposureTime":
        try:
            seconds = float(value)
            if .0000001 <= seconds < 1 and abs(1/seconds-round(1/seconds)) < .001:
                return f"1/{round(1/seconds)} s"
        except (ValueError, OverflowError):
            pass
        return value + " s"
    return value


def field_groups(frame):
    info = frame.info
    meta = info.get("meta", {})
    source = info["source"]
    details = [("格式", safe_text(info["format"])), ("原始尺寸", f"{source[0]} × {source[1]}"),
               ("文件大小", f"{frame.identity[2]:,} 字节")]
    if (frame.width, frame.height) != tuple(source):
        label = "大图概览" if info.get("tiled") else "快速预览" if info.get("preview") else "显示尺寸"
        details.append((label, f"{frame.width} × {frame.height}"))
    if "sensor" in info:
        w, h = info["sensor"]
        details.append(("传感器", f"{w} × {h}"))
    orientation = meta.get("Orientation") or (info.get("orientation") if info.get("has_orientation") else None)
    if orientation and str(orientation) in {str(i) for i in range(1, 9)}:
        details.append(("方向", f"{ORIENTATIONS[int(orientation)]} ({orientation})"))
    details.append(("解码方式", safe_text(info["route"])))
    if info.get("parts", 1) > 1:
        details.append(("序号", f'{info["part"]+1} / {info["parts"]}'))
    if info.get("item"):
        details.append(("条目", safe_text(info["item"])))
    yield "图像", details
    color = [("画面透明通道", "有" if info["alpha"] else "无")]
    if info.get("source_bits", 0) > 8:
        color.append(("采样精度", f'{info["source_bits"]} 位原样本，按 8 位显示'))
    if "transparent" in info and not info.get("preview"):
        color.append(("透明像素", "有" if info["transparent"] else "无"))
    if desc := info.get("icc"):
        color.append(("ICC", safe_text(desc)))
    if state := info.get("color"):
        color.append(("色彩处理", safe_text(state)))
    if hdr := info.get("hdr"):
        color.append(("动态范围", safe_text(hdr)))
    yield "色彩", color
    for title, prefix in (("EXIF", ""), ("IPTC", "IPTC:"), ("XMP", "XMP:")):
        rows = [(label, formatted(k, meta[prefix+k])) for k, label in FIELDS.items()
                if prefix+k in meta and safe_text(meta[prefix+k])]
        if rows:
            yield title, rows
    if gps := location(meta):
        yield "GPS", gps
