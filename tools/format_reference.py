"""Host-side checks for the pinned camera shots and the generated flat-colour chart."""
import hashlib
from io import BytesIO
import statistics

from PIL import Image

from raw_samples import ORIGINALS, matches_source
from record_modules import approved_bytes, require


# Only used on the six hash-verified originals. These are the byte offsets of
# each camera's own JPEG, or the first TIFF IFD for the uncompressed DNG.
CAMERAS = {
    "cr2": ((3474, 2314), (3456, 2304), 9728),
    "cr3": ((3407, 2271), (3408, 2272), 492032),
    "nef": ((2482, 1648), (2464, 1632), 178496),
    "arw": ((2784, 1872), (1616, 1080), 144034),
    "raf": ((4952, 3288), (1920, 1280), 148),
    "dng": ((2088, 1552), (128, 96), 0),
}
COLORS = [[41, 134, 211], [219, 58, 79], [83, 175, 124]]
MAPPED = {"hdr": [107, 155, 166], "exr": [108, 155, 166]}
DESIGN = {"psd": "文档合成图", "psb": "文档合成图", "xcf": "XCF 图层合成", "kra": "KRA 合成预览"}
SPECIAL = {
    **DESIGN, "svg": "librsvg", "svgz": "librsvg", "pdf": "Poppler · 72 dpi", "eps": "Ghostscript · EPS",
    "heic": "libheif", "heif": "libheif", "jxl": "libjxl", "hdr": "SDR 映射 · arctan", "exr": "SDR 映射 · arctan",
    **dict.fromkeys(("zip", "rar", "7z", "cbz", "cbr"), "归档只读条目"),
    **dict.fromkeys(CAMERAS, "LibRaw 实际显影"),
}
ALIASES = {"apng": "PNG", "jpg": "JPEG", "tif": "TIFF", "jp2": "JPEG2000"}


def integers(values):
    return all(type(v) is int for v in values)


def reference(row, name, ext, count):
    dims = row["dimensions"]
    require(integers(dims) and row["alpha"] is (name in ("PNG", "ICO"))
            and row["rendered_alpha"] is (name in ("PNG", "ICO") or ext in ("psd", "psb", "xcf", "eps", "hdr", "exr"))
            and row.get("corner_alpha") == (0 if name == "PNG" else None), "unexpected input channels")
    if ext in CAMERAS:
        active, preview, _ = CAMERAS[ext]
        require(row["rights"] == "CC0-1.0" and matches_source(ext, row["origin"], row["good"])
                and dims == list(active) and row["preview"] == list(preview) and row["colors"] is None
                and row["tolerance"] == "luma correlation >=0.80; normalized MAE <=0.16", "camera reference")
    else:
        expected = [MAPPED[ext]] if ext in MAPPED else COLORS[:count]
        require(row["rights"] == "original test data" and row["origin"] == "tools/fixture_matrix.py"
                and dims == ([32, 32] if ext == "ico" else [96, 64])
                and row["colors"] == expected and row["tolerance"] == (4 if ext in ("heic", "heif") else 2),
                "unexpected chart, geometry or tolerance")


def chart(frame, row, index):
    """Reconstruct the whole uniform frame, including PNG's one transparent pixel."""
    rgb = frame["rgb"]
    require(len(rgb) == 4 and integers(rgb) and rgb[3] == 255 and all(0 <= c <= 255 for c in rgb)
            and all(abs(a-b) <= row["tolerance"] for a, b in zip(rgb[:3], row["colors"][index], strict=True)),
            "unexpected chart colour")
    w, h = row["dimensions"]
    pixels = bytes(rgb)*(w*h)
    if row["name"] == "PNG":
        pixels = pixels[:3]+b"\0"+pixels[4:]
    require(hashlib.sha256(pixels).hexdigest() == frame["rgba_sha256"], "unexpected chart pixels")
    return pixels


def luma(image):
    small = image.convert("L").resize((64, 48), Image.Resampling.LANCZOS)
    return [v/255 for v in small.tobytes()]


def compare(scene, values):
    require(min(statistics.pstdev(scene), statistics.pstdev(values)) >= .02, "insufficient camera contrast")
    bias = statistics.fmean(scene) - statistics.fmean(values)
    mae = statistics.fmean(abs(a-b-bias) for a, b in zip(scene, values, strict=True))
    corr = statistics.correlation(scene, values)
    require(corr >= .80 and mae <= .16, "wrong camera picture")
    return [round(corr, 5), round(mae, 5)]


def camera(folder, ext, source, frame):
    require(hashlib.sha256(source).hexdigest() == ORIGINALS[ext][1], "different camera source")
    active, thumb, offset = CAMERAS[ext]
    with Image.open(BytesIO(source[offset:]), formats=("JPEG" if offset else "TIFF",)) as image:
        require(image.size == thumb, "camera preview dimensions")
        scene = luma(image)
    for field, path, size, digest in (
        ("rgb", "0.rgba", active, frame["rgba_sha256"]),
        ("preview", "preview.rgba", thumb, frame["preview_sha256"]),
    ):
        w, h = size
        data = approved_bytes(folder/path, digest, w*h*4)
        require(len(data) == w*h*4, "camera frame length")
        with Image.frombytes("RGBA", size, data) as image:
            require(image.getextrema()[3] == (255, 255) and (field != "rgb"
                    or list(image.getpixel((w//2, h//2))) == frame["rgb"]), "camera pixel or alpha")
            scores = compare(scene, luma(image))
            require(scores == frame["reference"][field], "camera measurement disagrees with original")
        del data


def capture(folder, row, frames):
    ext = row["suffix"]
    source = approved_bytes(folder/("valid."+ext), row["good"], 32*1024**2)
    broken = approved_bytes(folder/("damaged."+ext), row["bad"], 32)
    require(broken == source[:6]+b"\0\xffBROKEN", "incorrect damaged counterpart")
    if ext in CAMERAS:
        camera(folder, ext, source, frames[0])
    else:
        for i, frame in enumerate(frames):
            pixels = chart(frame, row, i)
            require(approved_bytes(folder/f"{i}.rgba", frame["rgba_sha256"], len(pixels)) == pixels,
                    "different rendered chart")
    # The next file after each failure is the same PNG chart.
    png = bytes(COLORS[0]+[0])+bytes(COLORS[0]+[255])*(96*64-1)
    require(approved_bytes(folder/"recovery.rgba", hashlib.sha256(png).hexdigest(), len(png)) == png,
            "incomplete recovery image")
