"""Only run inside the isolated worker. No paths or environment from the caller."""
import json
import os
import sys
import warnings

if os.path.isdir("/devlibs"):
    sys.path.insert(0, "/devlibs/lib/python3/dist-packages")
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 160_000_000
warnings.simplefilter("error", Image.DecompressionBombWarning)


def reply(values):
    sys.stdout.buffer.write(json.dumps(values, separators=(",", ":")).encode("ascii") + b"\n")


def read_image(request):
    stream = os.fdopen(os.dup(0), "rb")
    with stream, Image.open(stream, formats=("JPEG", "PNG", "BMP", "GIF", "WEBP", "ICO", "TIFF",
                                            "TGA", "DDS", "PCX", "QOI", "JPEG2000", "AVIF", "PSD")) as im:
        count = getattr(im, "n_frames", 1)
        page = request["part"]
        edge = request["edge"]
        if not 0 < count <= 1024:
            return reply({"error": "SG-LIMIT"})
        if not 0 <= page < count:
            return reply({"error": "SG-PART"})
        im.seek(page)
        orientation = im.getexif().get(274, 1)
        header = dict(format=im.format, source=list(im.size), orientation=orientation,
                      parts=count, part=page, delay=im.info.get("duration", 0),
                      loop=im.info.get("loop"), alpha="A" in im.getbands() or "transparency" in im.info)
        if edge:
            im.draft("RGB", (edge, edge))
        if im.width * im.height > 40_000_000:
            return reply({"error": "SG-LIMIT"})
        if edge:
            im.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        result = ImageOps.exif_transpose(im).convert("RGBA")
        header.update(width=result.width, height=result.height)
        data = result.tobytes()
        reply(header)
        sys.stdout.buffer.write(data)


if __name__ == "__main__":
    try:
        read_image(json.loads(sys.argv[1]))
    except (Image.DecompressionBombError, Image.DecompressionBombWarning, MemoryError):
        reply({"error": "SG-LIMIT"})
    except Exception:
        reply({"error": "SG-DECODE"})
