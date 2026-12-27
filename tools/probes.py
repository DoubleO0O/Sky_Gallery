"""Generate tiny original images shipped with optional packages for post-install tests."""
from io import BytesIO
from pathlib import Path
import json
import struct
import sys
import zipfile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gallery.formats import MODULES

SIZE = 96, 64
RGB = (41, 134, 211)


def sample(kind="PNG", color=RGB, **keywords):
    output = BytesIO()
    Image.new("RGB", SIZE, color).save(output, format=kind, **keywords)
    return output.getvalue()


def pdf():
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 96 64] /Resources << >> /Contents 4 0 R >>",
    ]
    data = b"0.16 0.525 0.827 rg 0 0 96 64 re f\n"
    objects.append(b"<< /Length %d >>\nstream\n" % len(data) + data + b"endstream")
    result = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(result))
        result.extend(b"%d 0 obj\n" % index + obj + b"\nendobj\n")
    xref = len(result)
    result.extend(b"xref\n0 5\n0000000000 65535 f \n")
    for offset in offsets:
        result.extend(b"%010d 00000 n \n" % offset)
    result.extend(b"trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref)
    return result


def dng():
    """Little-endian TIFF, a single uncompressed RGGB colour filter array."""
    w, h = SIZE
    matrix = [3222, -1520, -474, -960, 1877, 42, 56, -204, 1057]
    values = {
        254: (4, [0]), 256: (4, [w]), 257: (4, [h]), 258: (3, [16]),
        259: (3, [1]), 262: (3, [32803]), 271: (2, b"Sky Lab\0"),
        272: (2, b"Sky Gallery CFA\0"), 273: (4, [0]), 274: (3, [1]),
        277: (3, [1]), 278: (4, [h]), 279: (4, [w*h*2]), 284: (3, [1]),
        33421: (3, [2, 2]), 33422: (1, [0, 1, 1, 2]),
        50706: (1, [1, 4, 0, 0]), 50707: (1, [1, 1, 0, 0]), 50708: (2, b"Sky Gallery CFA\0"),
        50710: (1, [0, 1, 2]), 50711: (3, [1]), 50714: (3, [0]), 50717: (4, [65535]),
        50721: (10, [(i, 1000) for i in matrix]), 50728: (5, [(1, 1)]*3), 50778: (3, [21]),
    }
    base = 8 + 2 + 12*len(values) + 4
    extra = bytearray()
    header = bytearray(b"II*\0\x08\0\0\0" + struct.pack("<H", len(values)))
    for tag, (kind, data) in sorted(values.items()):
        header.extend(struct.pack("<HHI", tag, kind, len(data)))
        if kind in (1, 2):
            raw = bytes(data)
        elif kind in (5, 10):
            raw = b"".join(struct.pack("<ii", *x) for x in data)
        else:
            raw = b"".join(struct.pack("<H" if kind == 3 else "<I", x) for x in data)
        if tag == 273:
            pixel_offset = len(header)
        if len(raw) > 4:
            header.extend(struct.pack("<I", base + len(extra)))
            extra.extend(raw)
            if len(extra) % 2:
                extra.append(0)
        else:
            header.extend(raw.ljust(4, b"\0"))
    header.extend(b"\0"*4)
    header.extend(extra)
    struct.pack_into("<I", header, pixel_offset, len(header))
    pixels = [5100, 16800, 16800, 35000]
    for y in range(h):
        for x in range(w):
            header.extend(struct.pack("<H", pixels[2*(y%2)+x%2]))
    return bytes(header)


def video():
    """One second of original motion JPEG in an AVI container."""
    def chunk(tag, payload):
        return tag + struct.pack("<I", len(payload)) + payload + b"\0"*(len(payload)%2)

    frames = [sample("JPEG", (41+n*2, 134, 211)) for n in range(10)]
    w, h = SIZE
    avih = struct.pack("<14I", 100000, 50000, 0, 16, 10, 0, 1, 4096, w, h, 0, 0, 0, 0)
    strh = struct.pack("<4s4sIHH8I4h", b"vids", b"MJPG", 0, 0, 0, 0, 1, 10, 0, 10, 4096, 0, 0, 0, 0, w, h)
    strf = struct.pack("<IiiHH4sIiiII", 40, w, h, 1, 24, b"MJPG", w*h*3, 0, 0, 0, 0)
    hdr = chunk(b"LIST", b"hdrl" + chunk(b"avih", avih) + chunk(b"LIST", b"strl"+chunk(b"strh", strh)+chunk(b"strf", strf)))
    movi = bytearray(b"movi")
    index = bytearray()
    for frame in frames:
        index.extend(struct.pack("<4sIII", b"00dc", 16, len(movi), len(frame)))
        movi.extend(chunk(b"00dc", frame))
    return chunk(b"RIFF", b"AVI " + hdr + chunk(b"LIST", movi) + chunk(b"idx1", index))


def payload(key):
    if key == "raster" or key in ("editor", "library"):
        return sample()
    if key == "metadata":
        exif = Image.Exif()
        exif[271] = "Sky Lab"
        return sample("JPEG", exif=exif)
    if key == "modern":
        return sample(save_all=True, append_images=[Image.new("RGB", SIZE, (255, 16, 0))],
                      duration=[100, 250], loop=2)
    if key == "raw":
        return dng()
    if key == "design":
        return b'<svg xmlns="http://www.w3.org/2000/svg" width="96" height="64"><rect width="96" height="64" fill="#2986d3"/></svg>'
    if key == "hdr":
        return b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 64 +X 96\n" + bytes((41, 134, 211, 128))*96*64
    if key == "extra":
        # Independent QOI encoder for one flat fill, even on older Pillow builds.
        return (b"qoif" + struct.pack(">II", *SIZE) + bytes((3, 0, 254, *RGB)) +
                bytes((253,))*99 + bytes((196,)) + bytes(7) + b"\x01")
    if key == "pages":
        return pdf()
    if key == "archives":
        data = BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr(zipfile.ZipInfo("天空/01.png"), sample())
        return data.getvalue()
    if key == "video":
        return video()
    raise ValueError(key)


def build(root, version):
    root.mkdir(exist_ok=True, parents=True)
    for key, module in MODULES.items():
        data = {"abi": 1, "version": version, "module": key}
        (root / (key + ".json")).write_text(json.dumps(data))
        (root / (key + "." + module.probe)).write_bytes(payload(key))


if __name__ == "__main__":
    build(Path(sys.argv[1]), sys.argv[2])
