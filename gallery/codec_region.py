"""Large JPEG/PNG/TIFFs, loaded explicitly from stdin inside the decoder."""
from PIL import Image

from codec_document import FormatError
from regions import MAX_SOURCE, OVERVIEW_EDGE, raw_box, validate_region


TRANSFORMS = (None, None, Image.Transpose.FLIP_LEFT_RIGHT, Image.Transpose.ROTATE_180,
              Image.Transpose.FLIP_TOP_BOTTOM, Image.Transpose.TRANSPOSE, Image.Transpose.ROTATE_270,
              Image.Transpose.TRANSVERSE, Image.Transpose.ROTATE_90)


def read(stream, picture, request, header, *, full=False):
    kind = header["format"]
    if (kind not in ("JPEG", "PNG", "TIFF") or header["media"] == "animation"
            or picture.width*picture.height > MAX_SOURCE or max(picture.size) > 65535):
        raise FormatError("SG-LIMIT")
    try:
        import pyvips as vips
    except (ImportError, OSError):
        raise FormatError("SG-VIPS") from None
    vips.cache_set_max(0)
    orientation = header["orientation"]
    if not 1 <= orientation <= 8:
        orientation = 1
    source = tuple(header["source"])
    display = source[::-1] if orientation >= 5 else source
    region = request.get("region")
    if region is not None:
        try:
            if request["edge"] or request.get("quick"):
                raise ValueError
            result_size = validate_region(display, region)
        except (ValueError, TypeError):
            raise FormatError("SG-LIMIT") from None
        header["region"] = region
    header.update(route="libvips · " + kind, delay=0)
    if full:
        if region is not None or source[0]*source[1] > 40_000_000 or header.get("source_bits") != 16:
            raise FormatError("SG-LIMIT")
    else:
        header.update(preview=True, tiled=True, display_size=display)
    stream.seek(0)
    options = {"access": "sequential", "fail_on": "error"}
    edge = min(request["edge"] or OVERVIEW_EDGE, OVERVIEW_EDGE)
    shrink = 1
    try:
        src = vips.Source.new_from_descriptor(stream.fileno())
        if kind == "JPEG":
            if region is None:
                shrink = next(s for s in (8, 4, 2, 1) if max(source) >= s*edge or s == 1)
            image = vips.Image.jpegload_source(src, shrink=shrink, **options)
        elif kind == "PNG":
            image = vips.Image.pngload_source(src, **options)
        else:
            image = vips.Image.tiffload_source(src, page=request["part"], n=1, **options)
        if ((image.width, image.height) != tuple((n+shrink-1)//shrink for n in source)
                or image.bands not in (1, 2, 3, 4) or image.format not in ("uchar", "ushort")):
            raise FormatError("SG-LIMIT")
        if full:
            width, height = source
        elif region is not None:
            image = image.crop(*raw_box(source, orientation, region[:4]))
            width, height = result_size[::-1] if orientation >= 5 else result_size
        else:
            scale = min(1., edge/max(image.width, image.height))
            width, height = max(1, round(image.width*scale)), max(1, round(image.height*scale))
        if (width, height) != (image.width, image.height):
            image = image.resize(width/image.width, vscale=height/image.height, kernel="linear")
        if image.format == "ushort":
            # Use the high byte after expanding any tRNS key at its original
            # precision. Two adjacent samples may have the same display value.
            image = image.cast("uchar", shift=True)
        if (image.width, image.height) != (width, height):
            raise FormatError("SG-DECODE")
        mode = ("", "L", "LA", "RGB", "RGBA")[image.bands]
        if image.interpretation == "cmyk":
            if image.bands != 4:
                raise FormatError("SG-DECODE")
            mode = "CMYK"
        elif image.interpretation not in ("b-w", "grey16", "srgb", "rgb", "rgb16"):
            raise FormatError("SG-DECODE")
        # Rotate only the bounded block. A whole-image autorotation would
        # force backward seeks on a sequential JPEG or PNG input.
        result = Image.frombytes(mode, (width, height), bytes(image.write_to_memory()))
    except vips.Error:
        raise FormatError("SG-DECODE") from None
    if (transform := TRANSFORMS[orientation]) is not None:
        result = result.transpose(transform)
    if "icc_profile" in picture.info:
        result.info["icc_profile"] = picture.info["icc_profile"]
    return result
