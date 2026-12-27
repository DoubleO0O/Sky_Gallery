"""Single-use codec endpoint. Operates exclusively inside the isolated filesystem."""
from io import BytesIO
import json
import os
import re
import sys
import warnings

if os.path.isdir("/devlibs"):
    sys.path.insert(0, "/devlibs/lib/python3/dist-packages")
sys.path.insert(0, "/app")
from PIL import Image, ImageOps
from codec_document import SPECIAL, ArchiveError, RawError, FormatError, convert, exiftool
from codec_sequence import avif_repeats, total_plays
from raster import BROWSE, FAMILIES, SHARED, signature, variant

Image.MAX_IMAGE_PIXELS = 160_000_000
warnings.simplefilter("error", Image.DecompressionBombWarning)

PICTURES = {"jpeg": "JPEG", "png": "PNG", "apng": "PNG", "bmp": "BMP", "gif": "GIF",
            "webp": "WEBP", "webp-motion": "WEBP", "ico": "ICO", "tiff": "TIFF",
            "tiff-pages": "TIFF", "tga": "TGA", "dds": "DDS", "pcx": "PCX", "qoi": "QOI",
            "jp2": "JPEG2000", "avif": "AVIF", "avif-motion": "AVIF"}
PROPERTIES = {271: "Make", 272: "Model", 305: "Software", 306: "DateTime", 315: "Artist",
              33432: "Copyright", 33434: "ExposureTime", 33437: "FNumber", 34855: "ISO",
              36867: "DateTimeOriginal", 37386: "FocalLength", 42036: "LensModel"}


def reply(values):
    data = json.dumps(values, separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(data) >= 65536:
        raise FormatError("SG-LIMIT")
    sys.stdout.buffer.write(data + b"\n")


def metadata(im):
    fields = {}
    exif = im.getexif()
    for section in (exif, exif.get_ifd(34665) if 34665 in exif else {}):
        for tag, name in PROPERTIES.items():
            if tag in section and section[tag] is not None:
                fields[name] = str(section[tag])[:200]
    return fields


def managed(im, header, convert_color):
    profile = im.info.get("icc_profile")
    alpha = ("A" in im.getbands() and im.mode != "LAB") or "transparency" in im.info
    header["alpha"] = alpha
    if profile:
        header["icc"] = "嵌入配置"
        if len(profile) > 4*1024*1024:
            raise FormatError("SG-LIMIT")
        from PIL import ImageCms
        try:
            source = ImageCms.ImageCmsProfile(BytesIO(profile))
            header["icc"] = ImageCms.getProfileDescription(source).strip()[:180] or "嵌入配置"
            if convert_color:
                original_alpha = im.convert("RGBA").getchannel("A") if alpha else None
                color_input = im if im.mode in ("L", "RGB", "CMYK", "LAB") else (
                    im.getchannel("L") if im.mode == "LA" else im.convert("RGB"))
                rgb = ImageCms.profileToProfile(color_input, source,
                                               ImageCms.createProfile("sRGB"), outputMode="RGB")
                if original_alpha is not None:
                    rgb.putalpha(original_alpha)
                im = rgb
                header["color"] = "ICC → sRGB"
            else:
                header["color"] = "未转换"
        except (OSError, ValueError, ImageCms.PyCMSError):
            header["color"] = "配置不可用，按默认颜色显示"
    else:
        header["color"] = "无嵌入配置"
    return im


# In entropy-coded data FF00 quotes a literal FF and D0..D7 are restart markers.
SCAN_END = re.compile(br"\xff[^\x00\xff\xd0-\xd7]")


def single_jpeg(fd):
    """Find the primary EOI, skipping length-delimited thumbnails and progressive scans."""
    block = 128*1024
    if os.pread(fd, 2, 0) != b"\xff\xd8":
        return False
    pos, scans = 2, 0
    for _ in range(4096):
        marker = os.pread(fd, 4, pos)
        if len(marker) < 2 or marker[0] != 255:
            return False
        code = marker[1]
        if code == 255:  # fill before a marker
            pos += 1
            continue
        if code == 0xd9:
            # Motion Photos, gain maps and other attachments can end in any bytes,
            # even another EOI. Only permit empty padding after the primary image.
            pos += 2
            while tail := os.pread(fd, block, pos):
                if tail.strip(b"\x00\xff"):
                    return False
                pos += len(tail)
            return scans > 0
        length = int.from_bytes(marker[2:], "big")
        if len(marker) != 4 or code < 0xc0 or 0xd0 <= code <= 0xd8 or length < 2:
            return False
        pos += 2+length
        if code == 0xda:
            scans += 1
            if scans > 256:
                return False
            while True:
                data = os.pread(fd, block, pos)
                if len(data) < 2:
                    return False
                end = SCAN_END.search(data)
                if end:
                    pos += end.start()
                    break
                pos += len(data)-1  # marker may straddle reads
    return False


def single_tiff(fd):
    """Check the primary directory without loading layer data or following child IFDs."""
    head = os.pread(fd, 16, 0)
    order = {b"II": "little", b"MM": "big"}.get(head[:2])
    if len(head) != 16 or not order:
        return False
    magic = int.from_bytes(head[2:4], order)
    if magic == 42:
        count_size, entry_size, pointer_size = 2, 12, 4
    elif magic == 43 and int.from_bytes(head[4:6], order) == 8 and head[6:8] == b"\0\0":
        count_size, entry_size, pointer_size = 8, 20, 8
    else:
        return False
    offset = int.from_bytes(head[pointer_size:2*pointer_size], order)
    size = os.fstat(fd).st_size
    if not 2*pointer_size <= offset <= size-count_size:
        return False
    raw = os.pread(fd, count_size, offset)
    count = int.from_bytes(raw, order)
    if len(raw) != count_size or not 1 <= count <= 4096:
        return False
    length = count*entry_size+pointer_size
    entries = os.pread(fd, length, offset+count_size)
    if len(entries) != length or any(entries[-pointer_size:]):
        return False
    # Pillow counts next-IFD pages only, and may silently skip field types
    # such as IFD8. Read tag IDs directly for SubIFDs and ImageSourceData.
    return all(int.from_bytes(entries[i:i+2], order) not in (330, 37724)
               for i in range(0, count*entry_size, entry_size))


def standard(stream, request, header):
    kind = request.get("kind", "")
    allowed = (PICTURES[kind],) if kind else tuple(dict.fromkeys(PICTURES.values()))
    # Only explicit browsing requests can correct a common bitmap suffix.
    # Probe images and write verification always require the declared codec.
    accepted = request.get("accepted")
    changed = False
    if accepted is not None and kind in BROWSE:
        hint = signature(stream.peek(16)[:16])
        if hint and hint not in allowed:
            if not any(key in accepted for key in FAMILIES[hint]):
                raise FormatError("SG-MISMATCH")
            allowed = (hint,)
            changed = True
    im = Image.open(stream, formats=allowed)
    pages = getattr(im, "n_frames", 1)
    if pages > 1024 or pages < 1:
        raise FormatError("SG-LIMIT")
    if changed and variant(im.format, pages) not in accepted:
        raise FormatError("SG-MISMATCH")
    if accepted is not None and im.format in SHARED:
        actual = SHARED[im.format][int(pages > 1)]
        if actual not in accepted:
            # Return only the catalogue key. A disabled sibling must not leave
            # a decoded frame or a sequence of neighbour frames in either cache.
            raise FormatError("SG-DISABLED-"+actual.upper())
    if not 0 <= request["part"] < pages:
        raise FormatError("SG-PART")
    global_loop = im.info.get("loop")
    header["first_animation_frame"] = int(bool(im.info.get("default_image", False)))
    if im.format == "AVIF" and pages > 1:
        global_loop = avif_repeats(stream)
    im.seek(request["part"])
    header["has_orientation"] = 274 in im.getexif()
    exif_orientation = im.getexif().get(274, 1)
    # Pillow may expose the oriented TIFF size even before load(). Region
    # readers and the source properties both need the original IFD geometry.
    source = [im.tag_v2[256], im.tag_v2[257]] if im.format == "TIFF" else list(im.size)
    if im.format == "PNG":
        # Pillow can already have mapped 16-bit RGB to RGB8. Read the IHDR
        # precision from the same validated descriptor without moving it.
        header["source_bits"] = os.pread(stream.fileno(), 1, 24)[0]
    elif im.format == "TIFF":
        bits = im.tag_v2.get(258, (1,))
        header["source_bits"] = max(bits) if isinstance(bits, tuple) else int(bits)
        samples = im.tag_v2.get(339, (1,))
        if header["source_bits"] > 8 and (header["source_bits"] != 16 or
                any(v != 1 for v in (samples if isinstance(samples, tuple) else (samples,)))):
            raise FormatError("SG-DEPTH")
    header.update(format=im.format, source=source, orientation=int(exif_orientation),
                  parts=pages, part=request["part"], loop=global_loop,
                  plays=total_plays(im.format, global_loop), route="Pillow · " + im.format,
                  media=("pages" if im.format == "TIFF" else "animation") if pages > 1 else "still",
                  meta=metadata(im), embedded_metadata=bool(im.info.get("exif") or im.info.get("xmp")))
    if im.width * im.height > 40_000_000 or "region" in request:
        import codec_region
        return codec_region.read(stream, im, request, header)
    if header.get("source_bits") == 16 and header["media"] != "animation":
        import codec_region
        return codec_region.read(stream, im, request, header, full=True)
    if im.format == "JPEG" and (request["edge"] or request.get("quick")):
        # Let libjpeg downsample during IDCT rather than expanding a full
        # sensor image and resizing it on the UI thread afterwards.
        long_edge = request["edge"] or 1000
        ratio = max(im.size)/long_edge
        if ratio >= 2:
            target = tuple(max(1, int(n/ratio)) for n in im.size)
            im.draft("RGB", target)
        if not request["edge"] and list(im.size) != header["source"]:
            header["preview"] = True
            header["display_size"] = (header["source"][::-1] if exif_orientation in (5,6,7,8)
                                      else header["source"])
    if im.width * im.height > 40_000_000:
        raise FormatError("SG-LIMIT")
    im.load()
    if im.format == "JPEG" and not request["edge"] and not header.get("preview"):
        try:
            header["jpeg_single"] = single_jpeg(stream.fileno())
        except OSError:
            header["jpeg_single"] = False
    if im.format == "TIFF" and pages == 1 and not request["edge"]:
        try:
            header["tiff_single"] = single_tiff(stream.fileno())
        except OSError:
            header["tiff_single"] = False
    header["delay"] = int(im.info.get("duration", 0) or 0)
    if exif_orientation not in (0, 1):
        im = ImageOps.exif_transpose(im)
    return im


def rendered(im, header):
    result = im if im.mode == "RGBA" else im.convert("RGBA")
    # Some renderers always produce an RGBA intermediate. A channel alone
    # does not imply that exporting this particular frame will flatten pixels.
    header["transparent"] = bool(header["alpha"] and result.getchannel("A").getextrema()[0] < 255)
    return result


def gray_display(im, header):
    """Pillow clamps integer gray values to 255 on direct RGBA conversion."""
    from PIL import ImageChops
    header["source_bits"] = 16
    native = im.convert("I").convert("I;16").tobytes()
    high = Image.frombytes("L", im.size, native[1::2])
    high.info.update(im.info)
    key = high.info.pop("transparency", None)
    if key is not None:
        if type(key) is not int or not 0 <= key <= 65535:
            raise FormatError("SG-DECODE")
        low = Image.frombytes("L", im.size, native[::2])
        # Compare both bytes. A match in only the displayed byte is opaque.
        alpha = ImageChops.lighter(high.point([0 if n == key >> 8 else 255 for n in range(256)]),
                                   low.point([0 if n == key & 255 else 255 for n in range(256)]))
        high.putalpha(alpha)
    return high


def upcoming(image, header, request):
    """Keep a small run of frames in one decoder, never a whole unbounded movie."""
    pixels = image.width * image.height
    if (not request.get("preload") or header.get("media") != "animation" or header.get("source_bits") == 16 or
            request["edge"] or header["orientation"] not in (0, 1) or request.get("histogram")):
        return []
    count = min(120, header["parts"] - request["part"], (12 * 1024 * 1024) // pixels)
    extras, timing = [], []
    for step in range(1, count):
        image.seek(request["part"]+step)
        image.load()
        if image.size != (header["width"], header["height"]):
            break
        details = {}
        result = managed(image, details, request.get("color", True))
        extras.append(rendered(result, details).tobytes())
        timing.append([int(image.info.get("duration", 0) or 0), details["alpha"], details["transparent"]])
    header["following"] = timing
    return extras


def read_image(request):
    kind = request.get("kind", "")
    if not 0 <= request["part"] < 1024 or not 0 <= request["edge"] <= 65535:
        raise FormatError("SG-PART")
    header = {"meta": {}}
    with os.fdopen(os.dup(0), "rb") as stream:
        if kind in SPECIAL:
            im = convert(stream, kind, request, header)
            if request["part"] >= header["parts"]:
                raise FormatError("SG-PART")
            header["source"] = list(im.size)
        elif not kind or kind in PICTURES:
            im = standard(stream, request, header)
        else:
            raise FormatError("SG-MODULE")
        if im.width * im.height > 40_000_000:
            raise FormatError("SG-LIMIT")
        if request.get("metadata") and (not header.get("preview") or
                                        (header.get("tiled") and "region" not in header)):
            try:
                header["meta"].update(exiftool(stream))
                header["extended"] = True
            except (ValueError, FormatError, OSError, IndexError):
                header["extended"] = False
        # Direct 16-bit PNG/TIFF uses libvips above. A read-only archive,
        # another converter or JPEG 2000 can also return integer gray samples.
        if im.mode.startswith("I;16") or (im.mode == "I" and header.get("source_bits") == 16):
            im = gray_display(im, header)
        elif im.mode in ("I", "F"):
            raise FormatError("SG-DEPTH")
        if edge := request["edge"]:
            im.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        sequence = im
        im = managed(im, header, request.get("color", True))
        result = rendered(im, header)
        if request.get("histogram"):
            header["histogram"] = result.convert("RGB").histogram()
        header.update(width=result.width, height=result.height)
        data = result.tobytes()
        extras = upcoming(sequence, header, request)
        reply(header)
        sys.stdout.buffer.write(data)
        for rgba in extras:
            sys.stdout.buffer.write(rgba)


if __name__ == "__main__":
    try:
        read_image(json.loads(sys.argv[1]))
    except (Image.DecompressionBombError, Image.DecompressionBombWarning, MemoryError):
        reply({"error": "SG-LIMIT"})
    except (FormatError, ArchiveError, RawError) as err:
        reply({"error": str(err)})
    except Exception:
        reply({"error": "SG-DECODE"})
