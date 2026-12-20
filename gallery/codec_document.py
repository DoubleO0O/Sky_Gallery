"""Explicit, fixed-command conversions. Only the private namespace sees scratch files."""
import gzip
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

from PIL import Image

from codec_archive import ArchiveError, member
from codec_raw import RawError, raw_image

RAW = frozenset("cr2 cr3 arw nef raf dng".split())
ARCHIVE = frozenset("zip cbz rar cbr 7z".split())
DESIGN = frozenset("psd psb xcf kra".split())
VIDEO = frozenset("mp4 mkv webm avi m4v mov mpg mpeg".split())
VECTORS = frozenset("svg svgz eps".split())
HDR = frozenset(("hdr", "exr"))
SPECIAL = RAW | ARCHIVE | DESIGN | VIDEO | VECTORS | HDR | {"heic", "heif", "jxl", "pdf"}


class FormatError(Exception):
    pass


def command(tool, *args, output=False):
    try:
        result = subprocess.run([tool, *args], stdin=None,
                                stdout=subprocess.PIPE if output else subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=16)
    except subprocess.TimeoutExpired:
        raise FormatError("SG-TIME") from None
    except FileNotFoundError:
        raise FormatError("SG-MODULE") from None
    if result.returncode:
        raise FormatError("SG-DECODE")
    if output:
        if len(result.stdout) > 512*1024:
            raise FormatError("SG-LIMIT")
        return result.stdout


def private_file(stream, suffix, *, limit=128*1024*1024):
    # Some native libraries seek, reopen or infer their input by suffix.
    # Materialise only in the worker's bounded, private tmpfs.
    path = Path("/tmp/source." + suffix)
    if path.exists():
        return str(path)
    stream.seek(0)
    with path.open("xb") as target:
        while block := stream.read(1 << 19):
            if target.tell() + len(block) > limit:
                raise FormatError("SG-LIMIT")
            target.write(block)
    return str(path)


def svg_file(stream, kind):
    stream.seek(0)
    source = gzip.GzipFile(fileobj=stream) if kind == "svgz" else stream
    limit = 12 * 1024 * 1024
    data = source.read(limit + 1)
    if len(data) > limit:
        raise FormatError("SG-LIMIT")
    if b"\x00" in data or re.search(br"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet|@import|@font-face", data, re.I):
        raise FormatError("SG-EXTERNAL")
    svg = ET.fromstring(data)
    if svg.tag.split("}")[-1] != "svg":
        raise FormatError("SG-DECODE")
    for node in svg.iter():
        local = node.tag.split("}")[-1].lower()
        if local in ("script", "foreignobject", "image", "feimage", "iframe"):
            raise FormatError("SG-EXTERNAL")
        for key, value in node.attrib.items():
            if key.split("}")[-1].lower() in ("href", "src", "base") and not value.strip().startswith("#"):
                raise FormatError("SG-EXTERNAL")
        for value in (*node.attrib.values(), node.text or ""):
            if ("\\" in value and ("url" in value.lower() or local == "style")) or re.search(
                    r"""url\(\s*['"]?\s*(?![#'"\s])""", value, re.I):
                raise FormatError("SG-EXTERNAL")
    path = Path("/tmp/drawing.svg")
    path.write_bytes(data)
    return str(path)


def _read_raster(source, header):
    with Image.open(source, formats=("PNG", "JPEG", "BMP", "GIF", "WEBP", "TIFF", "PCX",
                                     "QOI", "TGA", "DDS", "ICO", "JPEG2000", "AVIF")) as image:
        if image.width * image.height > 40_000_000:
            raise FormatError("SG-LIMIT")
        if image.format == "PNG" and image.mode == "I":
            # Older Pillow exposes 16-bit grayscale PNG as signed mode I.
            header["source_bits"] = 16
        return image.copy()


def convert(stream, kind, req, header):
    out = "/tmp/result.png"
    part, edge = req["part"], req["edge"]
    header.update(format=kind.upper(), parts=1, part=part, orientation=1,
                  loop=None, delay=0, alpha=False, media="still")
    if kind in RAW:
        preview = req.get("raw_preview", False)
        image, sensor = raw_image(preview)
        header.update(route="RAW 内嵌预览" if preview else "LibRaw 实际显影",
                      sensor=sensor, raw_preview=bool(preview))
        return image
    if kind in ARCHIVE or kind == "kra":
        content, path, count = member(stream, part, kra=kind == "kra", kind=kind)
        header.update(route="KRA 合成预览" if kind == "kra" else "归档只读条目",
                      item=path, parts=count, media="archive" if kind != "kra" else "still")
        return _read_raster(content, header)
    if kind in ("heic", "heif"):
        src = private_file(stream, kind)
        command("heif-dec", src, out)
        header["route"] = "libheif"
    elif kind == "jxl":
        command("djxl", private_file(stream, "jxl"), out, "--num_threads=1")
        header["route"] = "libjxl"
    elif kind in ("svg", "svgz"):
        src = svg_file(stream, kind)
        command("rsvg-convert", "-o", out, src)
        header["route"] = "librsvg"
    elif kind == "eps":
        src = private_file(stream, kind, limit=32*1024*1024)
        data = Path(src).read_bytes()
        if not data.startswith(b"%!PS-Adobe-") or b"EPSF-" not in data[:256]:
            raise FormatError("SG-MISMATCH")
        if re.search(br"(?i)(?:^|[\s/(])(file|run|deletefile|renamefile|filenameforall|startjob)\b|%pipe%", data):
            raise FormatError("SG-EXTERNAL")
        command("gs", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dEPSCrop", "-dFirstPage=1",
                "-dLastPage=1", "-sDEVICE=pngalpha", "-r72", "-sOutputFile="+out, src)
        header["route"] = "Ghostscript · EPS"
    elif kind in ("psd", "psb", "xcf", "exr", "hdr"):
        src = private_file(stream, kind)
        with open(src, "rb") as f:
            prefix = f.read(24)
        magic = {"psd": (b"8BPS\x00\x01",), "psb": (b"8BPS\x00\x02",),
                 "xcf": (b"gimp xcf ",), "exr": (b"\x76\x2f\x31\x01",),
                 "hdr": (b"#?RADIANCE", b"#?RGBE")}
        if not prefix.startswith(magic[kind]):
            raise FormatError("SG-MISMATCH")
        args = ["-limit", "width", "60000", "-limit", "height", "60000",
                "-limit", "memory", "400MiB", "-limit", "map", "64MiB", "-limit", "disk", "0"]
        source = kind + ":" + src
        if kind in ("psd", "psb"):
            source += "[0]"
        args.append(source)
        if kind == "xcf":
            args.extend(["-background", "none", "-flatten"])
        if kind in HDR:
            header.update(route="SDR 映射 · arctan", hdr="SDR 映射")
            # The EXR delegate returns linear samples tagged sRGB on Arch.
            # Relabel them before tone mapping, without a second inverse transfer.
            args.extend(["-set", "colorspace", "RGB", "-channel", "RGB", "-function", "arctan", "1,0,1,0",
                         "+channel", "-colorspace", "sRGB"])
        else:
            header.update(route="XCF 图层合成" if kind == "xcf" else "文档合成图")
        command("magick", *args, "png32:"+out)
    elif kind == "pdf":
        src = private_file(stream, "pdf")
        data = command("pdfinfo", src, output=True).decode("utf-8", "replace")
        found = re.search(r"^Pages:\s+(\d+)", data, re.M)
        if not found:
            raise FormatError("SG-DECODE")
        pages = int(found[1])
        if pages > 1024:
            raise FormatError("SG-LIMIT")
        if not 0 <= part < pages:
            raise FormatError("SG-PART")
        if re.search(r"^Encrypted:\s+yes", data, re.M):
            raise FormatError("SG-ENCRYPTED")
        header.update(route="Poppler · 72 dpi", parts=pages, media="pages")
        page = str(part+1)
        command("pdftoppm", "-png", "-singlefile", "-r", "72", "-f", page, "-l", page, src, "/tmp/result")
    elif kind in VIDEO:
        src = private_file(stream, kind)
        command("ffmpegthumbnailer", "-i", src, "-o", out, "-s", str(edge or 96), "-t", "0%", "-c", "png")
        header["route"] = "视频缩略图"
    else:
        raise FormatError("SG-MODULE")
    return _read_raster(out, header)


def exiftool(stream):
    # No generic dump: avoid leaking filesystem paths or arbitrary nested blobs.
    names = ("Make", "Model", "LensModel", "ExposureTime", "FNumber", "ISO", "FocalLength",
             "DateTimeOriginal", "Orientation", "Artist", "Copyright", "GPSLatitude",
             "GPSLongitude", "GPSLatitudeRef", "GPSLongitudeRef",
             "IPTC:Keywords", "IPTC:Caption-Abstract", "IPTC:By-line",
             "XMP:Title", "XMP:Creator", "XMP:Description", "XMP:Rating", "ICC_Profile:ProfileDescription")
    stream.seek(0)
    command_path = "/usr/bin/vendor_perl/exiftool"
    if not Path(command_path).exists():
        command_path = "exiftool"
    result = command(command_path, "-j", "-G0", "-s", "-n", *["-" + field for field in names],
                     "/proc/self/fd/0", output=True)
    parsed = json.loads(result)[0]
    fields = {}
    for key, value in parsed.items():
        if value is None or value == "":
            continue
        if key.split(":")[-1] not in {k.split(":")[-1] for k in names}:
            continue
        label = key.removeprefix("EXIF:")
        fields[label] = str(value)[:320]
    return fields
