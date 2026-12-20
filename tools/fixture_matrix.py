"""Build and check every requested suffix on an isolated Arch seat.

Synthetic inputs have independent analytical reference colours. Camera images
must be the hash-verified CC0 set obtained with tools/raw_samples.py.
"""
import argparse
import gzip
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if __name__ == "__main__" and "--installed" in sys.argv[1:]:
    sys.path.insert(0, "/usr/lib/sky-gallery")
from gallery.engine import binary, decode, DecodeError
from gallery.formats import identify
from tools.acceptance import LEVELS
from tools.probes import SIZE, RGB, payload, sample
from tools.raw_samples import matches_source

COLORS = (RGB, (219, 58, 79), (83, 175, 124))
DELAYS = (100, 200, 300)
RAW = ("cr2", "cr3", "nef", "arw", "raf", "dng")
RAW_SIZES = {
    "arw": (2784, 1872), "cr2": (3474, 2314), "cr3": (3407, 2271),
    "dng": (2088, 1552), "nef": (2482, 1648), "raf": (4952, 3288),
}
# Observed active areas in this one pinned sample set. The independent camera
# preview or dcraw comparison below must also succeed.
THUMBS = {"arw": (1616, 1080), "cr2": (3456, 2304), "cr3": (3408, 2272),
          "dng": (128, 96), "nef": (2464, 1632), "raf": (1920, 1280)}


def run(*args, capture=False, cwd=None):
    result = subprocess.run(args, stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                            stderr=subprocess.PIPE, cwd=cwd, timeout=90)
    if result.returncode:
        raise ValueError(Path(args[0]).name + " exited " + str(result.returncode))
    return result.stdout


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def psd(large):
    w, h = SIZE
    return (struct.pack(">4sH6sHIIHH", b"8BPS", 2 if large else 1, b"", 3, h, w, 8, 3) +
            bytes(16 if large else 12) + b"\0\0" + b"".join(bytes([c])*w*h for c in RGB))


def xcf():
    """Original uncompressed single RGB layer using XCF version 1."""
    def u(*values):
        return struct.pack(">" + "I"*len(values), *values)

    w, h = SIZE
    output = bytearray(b"gimp xcf v001\0" + u(w, h, 0, 17, 1) + b"\0" + u(0, 0))
    output += u(len(output)+12, 0, 0)
    output += u(w, h, 0, 4) + b"Sky\0" + u(6, 4, 255, 8, 4, 1, 0, 0)
    output += u(len(output)+8, 0)
    output += u(w, h, 3, len(output)+20, 0)
    pixels = len(output)+20
    output += u(w, h, pixels, pixels + 64*64*3, 0)
    output += bytes(RGB)*w*h
    return output


def rar(entries):
    """Small RAR 4 stored records for testing the reader. No compression code."""
    def record(kind, flags, body):
        header = struct.pack("<BHH", kind, flags, len(body)+7) + body
        return struct.pack("<H", zlib.crc32(header) & 0xffff) + header

    data = bytearray(b"Rar!\x1a\x07\x00")
    data += record(0x73, 0, bytes(6))
    for name, blob in entries:
        name_bytes = name.encode("ascii")
        header = struct.pack("<IIBIIBBHI", len(blob), len(blob), 3, zlib.crc32(blob),
                             0x58210000, 20, 0x30, len(name_bytes), 0o100644)
        data += record(0x74, 0x8000, header + name_bytes)
        data += blob
    return bytes(data + record(0x7b, 0, b""))


def multipage_pdf(colors):
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{3+2*i} 0 R" for i in range(len(colors)))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(colors)} >>".encode())
    for i, color in enumerate(colors):
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 96 64] /Resources << >> /Contents {4+2*i} 0 R >>".encode())
        ops = (" ".join(f"{c/255:.7f}" for c in color) + " rg 0 0 96 64 re f\n").encode()
        objects.append(b"<< /Length %d >>\nstream\n" % len(ops) + ops + b"endstream")
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(b"%d 0 obj\n" % i + obj + b"\nendobj\n")
    position = len(data)
    data.extend(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects)+1))
    for offset in offsets:
        data.extend(b"%010d 00000 n \n" % offset)
    data.extend(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" %
                (len(objects)+1, position))
    return data


def mapping(value):
    # arctan operator on linear light followed by the sRGB transfer function.
    x = math.atan(math.pi*value)/math.pi
    return round(255*(12.92*x if x < .0031308 else 1.055*x**(1/2.4)-.055))


def create(folder, name, suffix, raw):
    path = folder / ("valid." + suffix)
    values = dict(origin="tools/fixture_matrix.py", rights="original test data",
                  dimensions=SIZE, count=1, colors=[RGB], tolerance=2,
                  orientation=1, alpha=False, alpha_range=[255, 255], frames=1, pages=1)
    anim = name in ("GIF动画", "APNG", "动态WebP", "动态AVIF")
    multiple = name.startswith("多页")
    archive = suffix in ("zip", "rar", "7z", "cbz", "cbr")
    if anim or multiple or archive:
        values.update(count=3, colors=COLORS, frames=3 if anim else 1, pages=3 if multiple else 1)
    if anim:
        values.update(delays=DELAYS, loop=2, plays=3 if suffix in ("avif", "gif") else 2)
    if suffix in RAW:
        data = json.loads((raw/"raw-sources.json").read_text())[suffix]
        source = raw/("reference."+suffix)
        if (digest(source) != data["sha256"] or data["rights"] != "CC0-1.0"
                or not matches_source(suffix, data["source"], data["sha256"])):
            raise ValueError("camera sample mismatch")
        shutil.copyfile(source, path)
        values.update(origin=data["source"], rights=data["rights"], dimensions=RAW_SIZES[suffix],
                      colors=None, preview=THUMBS[suffix], tolerance="luma correlation >=0.80; normalized MAE <=0.16")
    elif suffix in ("psd", "psb"):
        path.write_bytes(psd(suffix == "psb"))
    elif suffix == "xcf":
        path.write_bytes(xcf())
    elif suffix == "kra":
        with zipfile.ZipFile(path, "w") as z:
            for key, data in [("mimetype", b"application/x-krita"),
                              ("maindoc.xml", b'<DOC><IMAGE name="Sky" width="96" height="64"/></DOC>'),
                              ("mergedimage.png", sample())]:
                z.writestr(zipfile.ZipInfo(key), data)
    elif suffix in ("svg", "svgz"):
        svg = payload("design")
        path.write_bytes(gzip.compress(svg, mtime=0) if suffix == "svgz" else svg)
    elif suffix == "eps":
        path.write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 96 64\n"
                         b"0.160784 0.52549 0.82745 setrgbcolor\n0 0 96 64 rectfill\nshowpage\n%%EOF\n")
    elif suffix == "hdr":
        path.write_bytes(payload("hdr"))
        values["colors"] = [[mapping(c/256) for c in RGB]]
    elif suffix == "exr":
        run("magick", "-size", "96x64", "xc:rgb(41,134,211)", "-set", "colorspace", "RGB", str(path))
        values["colors"] = [[mapping(c/255) for c in RGB]]
    elif archive:
        entries = [(f"page{n}.png", sample(color=color)) for n, color in enumerate(COLORS)]
        if suffix in ("rar", "cbr"):
            path.write_bytes(rar(entries))
        elif suffix == "7z":
            for entry, content in entries:
                (folder / entry).write_bytes(content)
            run("7z", "a", "-t7z", "-mtm=off", "-mta=off", "-mtc=off", str(path),
                *(n for n, _ in entries), cwd=folder)
        else:
            with zipfile.ZipFile(path, "w") as z:
                for entry, content in entries:
                    z.writestr(zipfile.ZipInfo("画廊/"+entry), content)
    elif suffix == "pdf":
        path.write_bytes(multipage_pdf(COLORS if multiple else COLORS[:1]))
    elif suffix == "qoi":
        path.write_bytes(payload("extra"))
    elif suffix in ("heif", "heic", "jxl", "avif"):
        for i, color in enumerate(COLORS):
            (folder/f"{i}.png").write_bytes(sample(color=color))
        if suffix in ("heif", "heic"):
            run("heif-enc", "-L", "-e", "x265", "0.png", "-o", "coded.heic", cwd=folder)
            shutil.copyfile(folder/"coded.heic", path)
            values["tolerance"] = 4
        if suffix == "jxl":
            run("cjxl", "0.png", str(path), "-d", "0", "-e", "3", cwd=folder)
        if suffix == "avif":
            args = ["avifenc", "-s", "9", "-j", "1", "-l"]
            if anim:
                args += ["--timescale", "1000", "--repetition-count", "2"]
                for i, ms in enumerate(DELAYS):
                    args += ["--duration", str(ms), f"{i}.png"]
            else:
                args += ["0.png"]
            run(*args, str(path), cwd=folder)
    elif suffix == "ico":
        values["dimensions"] = (32, 32)
        Image.new("RGBA", (32,32), (*RGB,255)).save(path, sizes=[(32,32)])
        values["alpha"] = True
    else:
        fmt = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "apng": "PNG", "bmp": "BMP",
               "gif": "GIF", "webp": "WEBP", "tif": "TIFF", "tiff": "TIFF",
               "dds": "DDS", "pcx": "PCX", "tga": "TGA", "jp2": "JPEG2000"}[suffix]
        frames = [Image.new("RGB", SIZE, fill) for fill in COLORS]
        params = {}
        if anim or multiple:
            params.update(save_all=True, append_images=frames[1:])
        if anim:
            params.update(duration=list(DELAYS), loop=2)
        if fmt == "WEBP":
            params["lossless"] = True
        if fmt == "JPEG":
            params["quality"] = 98
        if name == "PNG":
            frames[0] = frames[0].convert("RGBA")
            frames[0].putpixel((0, 0), (*RGB, 0))
            values["alpha"] = True
            values["corner_alpha"] = 0
            values["alpha_range"] = [0, 255]
        frames[0].save(path, format=fmt, **params)
    # ImageMagick png32 and Ghostscript pngalpha always produce a rendered
    # alpha channel. Its presence does not mean that the input is translucent.
    values["rendered_alpha"] = values["alpha"] or suffix in ("psd", "psb", "xcf", "eps", "exr", "hdr")
    bad = folder/("damaged."+suffix)
    bad.write_bytes(path.read_bytes()[:6] + b"\0\xffBROKEN")
    values.update(name=name, suffix=suffix, good=digest(path), bad=digest(bad))
    return values


def generate(dest, raw):
    manifest = {}
    for tier, (_, entries) in enumerate(LEVELS, 1):
        for n, item in enumerate(entries.split(), 1):
            name, suffixes = item.split(":")
            for i, suffix in enumerate(suffixes.split(","), 1):
                key = f"F{tier}-{n:02}-{i}"
                folder = dest/key
                folder.mkdir(parents=True, exist_ok=True)
                try:
                    manifest[key] = create(folder, name, suffix, raw)
                except Exception as e:
                    print(key, name, "GENERATION FAILED", type(e).__name__, str(e)[:120], flush=True)
                    manifest[key] = {"name": name, "suffix": suffix, "blocked": type(e).__name__}
    (dest/"manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest


def reference_raw(path, frame, preview):
    """Compare scene structure against a separately extracted camera rendition."""
    import numpy as np
    info = run("dcraw", "-i", "-v", str(path), capture=True).decode(errors="replace")
    if "Output size" not in info:
        raise AssertionError("no independent size")
    camera = None
    for tag in ("JpgFromRaw", "PreviewImage", "ThumbnailImage"):
        data = run("/usr/bin/vendor_perl/exiftool", "-b", "-"+tag, str(path), capture=True)
        if data.startswith(b"\xff\xd8"):
            im = Image.open(BytesIO(data))
            if camera is None or im.width > camera.width:
                camera = im.convert("RGB")
    if camera is None:
        data = run("dcraw", "-e", "-c", str(path), capture=True)
        camera = Image.open(BytesIO(data)).convert("RGB")
    def reduced(im):
        return np.asarray(im.convert("L").resize((64, 48), Image.Resampling.LANCZOS), dtype="float64")/255
    def compare(im):
        a = reduced(camera)
        b = reduced(Image.frombytes("RGBA", (im.width, im.height), im.rgba))
        if a.std() < .02 or b.std() < .02:
            raise AssertionError("insufficient contrast")
        correlation = float(np.corrcoef(a.ravel(), b.ravel())[0, 1])
        mae = float(np.abs((a-a.mean()) - (b-b.mean())).mean())
        if correlation < .80 or mae > .16:
            raise AssertionError(f"corr={correlation:.4f},mae={mae:.4f}")
        return [round(correlation, 5),round(mae, 5)]
    return dict(camera=camera.size, rgb=compare(frame), preview=compare(preview))


def store_bytes(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def verify(path, row, observations=None):
    kind = identify(path).key
    measured = []
    for index in range(row["count"]):
        frame = decode(path, kind=kind, part=index)
        info = frame.info
        rgb = frame.pixel(frame.width//2, frame.height//2)
        data = dict(dimensions=[frame.width, frame.height], rgb=rgb, route=info["route"],
                    count=info["parts"], delay=info["delay"], loop=info["loop"], alpha=info["alpha"],
                    rgba_sha256=hashlib.sha256(frame.rgba).hexdigest())
        data.update(orientation=info["orientation"], transparent=info["transparent"],
                    alpha_range=list(Image.frombytes("RGBA", (frame.width, frame.height), frame.rgba)
                                     .getchannel("A").getextrema()), part=info["part"], media=info["media"])
        if "item" in info:
            data["item"] = info["item"]
        if info["part"] != index or data["alpha_range"] != row["alpha_range"]:
            raise AssertionError("page identity or transparent pixels")
        if data["alpha"] != row["rendered_alpha"] or data["transparent"] != (row["alpha_range"][0] < 255):
            raise AssertionError("alpha channel or flattening warning")
        if list(row["dimensions"]) != data["dimensions"] or row["count"] != info["parts"]:
            raise AssertionError(f"geometry {data['dimensions']} {info['parts']}")
        if row["colors"]:
            for x,y in ((.25,.25),(.5,.5),(.75,.75)):
                point = frame.pixel(int(frame.width*x), int(frame.height*y))
                if max(abs(a-b) for a,b in zip(point, row["colors"][index])) > row["tolerance"]:
                    raise AssertionError(f"color {point} expected {row['colors'][index]}")
            if "corner_alpha" in row and frame.pixel(0, 0)[3] != row["corner_alpha"]:
                raise AssertionError("lost alpha")
            if rgb[3] != 255:
                raise AssertionError("unexpected transparency")
        else:
            preview = decode(path, kind=kind, raw_preview=True)
            if [preview.width, preview.height] != list(row["preview"]):
                raise AssertionError("raw thumbnail size")
            if preview.info["route"] != "RAW 内嵌预览" or info["route"] != "LibRaw 实际显影":
                raise AssertionError("different camera decoder")
            data["reference"] = reference_raw(path, frame, preview)
            if observations is not None:
                store_bytes(observations/"preview.rgba", preview.rgba)
                data["preview_sha256"] = hashlib.sha256(preview.rgba).hexdigest()
        if "delays" in row:
            data["plays"] = info.get("plays")
            if "plays" in row and data["plays"] != row["plays"]:
                raise AssertionError(f"play count {data['plays']} at {index}")
            if info["loop"] != row["loop"] or info["delay"] != row["delays"][index]:
                raise AssertionError(f"timing {info['loop']} {info['delay']} at {index}")
        if info.get("orientation") != row["orientation"]:
            raise AssertionError("orientation")
        if observations is not None:
            store_bytes(observations/f"{index}.rgba", frame.rgba)
        measured.append(data)
    return measured


def check(dest, manifest, keys, output=None, pixels=None):
    output = output or dest/("selected-results.json" if keys else "results.json")
    results = {}
    for key, row in manifest.items():
        if keys and not any(key.startswith(k) or row["suffix"] == k for k in keys):
            continue
        result = {"format": row["name"], "suffix": row["suffix"]}
        path = dest/key/("valid."+row["suffix"])
        bad = dest/key/("damaged."+row["suffix"])
        observations = None
        if pixels is not None:
            observations = pixels/key
            observations.mkdir(mode=0o700)
        try:
            if row.get("blocked"):
                raise ValueError("missing fixture")
            result.update(good=digest(path), bad=digest(bad))
            if result["good"] != row["good"] or result["bad"] != row["bad"]:
                raise AssertionError("fixture identity")
            if observations is not None:
                for original in (path, bad):
                    store_bytes(observations/original.name, original.read_bytes())
            result["valid"] = verify(path, row, observations)
            if digest(path) != row["good"]:
                raise AssertionError("modified input")
        except Exception as err:
            result["error"] = type(err).__name__ + " " + str(err)[:120]
        if bad.exists() and not row.get("blocked"):
            try:
                decode(bad, kind=identify(bad).key)
                result["corrupt"] = "accepted"
            except DecodeError as err:
                result["corrupt"] = str(err)
                recovery = decode(dest/"F1-02-1/valid.png", kind="png")
                if observations is not None:
                    store_bytes(observations/"recovery.rgba", recovery.rgba)
                result["recovery_rgba"] = recovery.pixel(48, 32)
                result["recover"] = result["recovery_rgba"] == (*RGB, 255) and digest(bad) == row["bad"]
        results[key] = result
        print(key, row["name"], result.get("error", "valid"), result.get("corrupt", "-"),
              result.get("recover", "-"), flush=True)
        output.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    failures = [k for k,r in results.items() if "error" in r or not r.get("recover") or r.get("corrupt") in
                {"accepted", "SG-TIME", "SG-WIRE", "SG-SANDBOX", "SG-MODULE"}]
    print("total",len(results),"failed",len(failures),flush=True)
    return int(bool(failures) or not results)


def installation(manifest):
    if binary() != "/usr/bin/sky-gallery":
        raise ValueError("installed worker required")
    return dict(source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(),
                version=run("pacman", "-Q", "sky-gallery", capture=True).decode().split()[1],
                worker=binary(), binary=digest(Path(binary())), manifest=digest(manifest))


def complete_matrix(rows):
    expected = {}
    for tier, (_, entries) in enumerate(LEVELS, 1):
        for n, entry in enumerate(entries.split(), 1):
            name, suffixes = entry.split(":")
            for index, ext in enumerate(suffixes.split(","), 1):
                expected[f"F{tier}-{n:02}-{index}"] = (name, ext)
    if {k: (row["name"], row["suffix"]) for k, row in rows.items()} != expected:
        raise ValueError("unexpected matrix keys or suffixes")


def checked_matrix(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("matrix changed before testing")
    rows = json.loads(raw)
    complete_matrix(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--generate-only", action="store_true")
    parser.add_argument("--installed", action="store_true", help="Require the installed application and worker")
    args = parser.parse_args()
    root = args.directory.resolve()
    if args.raw:
        if root.exists():
            sys.exit("Use a fresh fixture directory")
        rows = generate(root, args.raw.resolve())
    elif not args.installed:
        rows = json.loads((root/"manifest.json").read_text())
    if not args.generate_only:
        if args.installed:
            if binary() != "/usr/bin/sky-gallery" or args.only or not args.output:
                sys.exit("Use installed packages and a separate output for the entire matrix")
            stamp = installation(root/"manifest.json")
            rows = checked_matrix(root/"manifest.json", stamp["manifest"])
            receipt = args.output.with_suffix(".installed.json")
            pixels = args.output.parent/"pixels"
            if receipt.exists() or args.output.exists() or receipt.is_symlink() or args.output.is_symlink():
                sys.exit("Use new output paths")
            pixels.mkdir(mode=0o700)
            status = check(root, rows, None, args.output, pixels)
            if installation(root/"manifest.json") != stamp:
                sys.exit("Installed build or matrix changed")
            store_bytes(receipt, json.dumps(dict(stamp, results=digest(args.output), status=status)).encode("utf-8"))
            sys.exit(status)
        sys.exit(check(root, rows, args.only, args.output))
