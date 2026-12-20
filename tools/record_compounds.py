"""Reopen the originals, embedded data and PNG copies from two installed GTK journeys."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import struct
import subprocess
from xml.etree import ElementTree

from PIL import Image

from acceptance import render
from journey_receipts import candidate, receipts
from payloads import approved_bytes, regular_bytes
from record_filenames import exact
from record_modules import require
from tiff_fixtures import bigtiff, tiff


MODULES = ("app", "edit_ui", "engine", "storage", "worker")
TIFFS = {"plain": "单张.tiff", "subifd-ii": "小端子图.tif", "subifd-mm": "大端子图.tiff",
         "layers": "隐藏图层.tif", "ifd8": "宽指针子图.tiff"}
JPEG_SHOTS = ("01-plain", "02-locked", "03-copy")
TIFF_SHOTS = (*(f"save-{case}" for case in TIFFS), "reopened-copy")
JPEG_ORDER = ("setup", *JPEG_SHOTS[:2], "preserved", JPEG_SHOTS[2], "finished")
TIFF_ORDER = ("setup", *(prefix+case for case in TIFFS for prefix in ("save-", "preserved-")),
              "reopened-copy", "finished")
METADATA = "不会复制 EXIF、IPTC、XMP 或文字说明等元数据。"
JPEG_WARNING = "此 JPEG 可能含有视频或其他附加内容，不能覆盖原图。另存副本只保留当前画面。\n"+METADATA
TIFF_WARNING = "此 TIFF 可能含有子图或图层，不能覆盖原图。另存副本只保留当前画面。\n"+METADATA


def checksum(raw):
    return sha256(raw).hexdigest()


def screen(raw, label, reference=None):
    with Image.open(BytesIO(raw), formats=("PNG",)) as shot:
        require(shot.size == (1920, 1080) and shot.n_frames == 1, "unexpected desktop capture")
        rgb = shot.convert("RGB")
    require(rgb.getcolors(32) is None, "empty screen")
    # The isolated Sway session has a blue active dialog border and the default
    # GTK red destructive button. The two controls must differ on the same seat.
    area = rgb.crop((725, 320, 1195, 740))
    colors = area.getcolors(area.width*area.height)
    red = sum(n for n, (r, g, b) in colors if r > 140 and g < 70 and b < 75)
    border = sum(n for n, color in colors if color == (40, 85, 119))
    plain = label in ("01-plain", "save-plain")
    reopened = label in ("03-copy", "reopened-copy")
    require((red > 1500 if plain else red < 20) and (border < 100 if reopened else border > 5000),
            "missing dialog or wrong overwrite button")
    if reference is not None:
        # Compare full-width unobscured rows. A save sheet masks the middle of
        # the landscape, and a transient toast can cover the bottom after save.
        image = reference.convert("RGB")
        rows = image.height if label == "reopened-copy" else 800 if reopened else 90
        prefix = image.crop((0, 0, image.width, 1)).tobytes()
        start = rgb.tobytes().find(prefix)
        y, x = divmod(start//3, rgb.width)
        require(start >= 0 and start % 3 == 0 and x+image.width <= rgb.width and y+rows <= rgb.height
                and rgb.crop((x, y, x+image.width, y+rows)).tobytes() ==
                image.crop((0, 0, image.width, rows)).tobytes(), "wrong photograph on screen")
    return checksum(rgb.tobytes())


def screens(folder, rows, references):
    rendered = set()
    for name, image in references.items():
        raw = approved_bytes(folder/(name+".png"), rows[name]["screenshot"], 4*1024**2)
        pixels = screen(raw, name, image)
        require(pixels not in rendered, "reused screen pixels")
        rendered.add(pixels)


def check_copy(raw, rotated):
    # The exporter writes only IHDR, IDAT and IEND. Pillow normally ignores
    # everything after the first IEND, including a second file or stale movie.
    pos = 33
    while raw[pos+4:pos+8] == b"IDAT":
        pos += 12+int.from_bytes(raw[pos:pos+4], "big")
    require(raw[pos:] == b"\0\0\0\0IEND\xaeB\x60\x82", "unexpected PNG payload")
    with Image.open(BytesIO(raw), formats=("PNG",)) as output:
        require(output.size == rotated.size and output.n_frames == 1 and raw[24] == 8
                and not output.info and output.convert("RGBA").tobytes() == rotated.tobytes(), "wrong static copy")
    return dict(output=checksum(raw), pixels=checksum(rotated.tobytes()))


def frames(video):
    # Permit only this small, self-contained MPEG-4 sample. Never pass an
    # evidence path to a demuxer or allow file/network protocol references.
    require(0 < len(video) <= 65536, "video size")
    pos = 0
    for kind in (b"ftyp", b"moov", b"free", b"mdat"):
        size = int.from_bytes(video[pos:pos+4], "big")
        require(8 <= size <= len(video)-pos and video[pos+4:pos+8] == kind, "unexpected MP4 box")
        if kind == b"moov":
            meta = video[pos+8:pos+size]
            codec, table = meta.find(b"mp4v"), meta.find(b"stsz")
            require(meta.count(b"trak") == 1 and codec >= 0 and table >= 0
                    and meta[codec+28:codec+32] == struct.pack(">HH", 96, 64)
                    and meta[table+12:table+16] == struct.pack(">I", 5), "wrong MP4 track")
        pos += size
    require(pos == len(video), "trailing video data")
    # Match the guest's scalar RGB conversion instead of host-specific SIMD
    # rounding. Allow one excess frame so truncating a sixth cannot pass.
    stride = 96*64*3
    args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-max_alloc", "16777216", "-cpucount", "1",
            "-cpuflags", "0", "-filter_threads", "1", "-threads", "1", "-protocol_whitelist", "pipe",
            "-f", "mov", "-codec:v", "mpeg4", "-max_pixels", "65536", "-i", "pipe:0", "-map", "0:v:0",
            "-an", "-sn", "-dn", "-fps_mode", "passthrough", "-frames:v", "6", "-threads", "1",
            "-pix_fmt", "rgb24", "-f", "rawvideo", "-fs", str(stride*6), "pipe:1"]
    result = subprocess.run(args, input=video, timeout=12, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            env={k: os.environ[k] for k in ("PATH", "LD_LIBRARY_PATH") if k in os.environ})
    data = result.stdout
    require(result.returncode == 0 and len(data) == 5*stride
            and len({data[i:i+stride] for i in range(0, len(data), stride)}) == 5, "missing or repeated MP4 frame")
    return checksum(data)


def motion_photo(plain, video, photo):
    require(plain[:2] == b"\xff\xd8" and plain[-2:] == b"\xff\xd9" and photo[:4] == b"\xff\xd8\xff\xe1",
            "wrong JPEG header")
    end = 4+int.from_bytes(photo[4:6], "big")
    name, _, xmp = photo[6:end].partition(b"\0")
    require(6 < end < 1024 and name == b"http://ns.adobe.com/xap/1.0/" and b"<!" not in xmp
            and photo[end:] == plain[2:]+video, "wrong metadata, JPEG body or appended video")
    try:
        tree = ElementTree.fromstring(xmp)
    except ElementTree.ParseError:
        raise ValueError("invalid motion photo XMP") from None
    rdf = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
    camera = "{http://ns.google.com/photos/1.0/camera/}"
    require(tree.tag == "{adobe:ns:meta/}xmpmeta" and len(tree) == len(tree[0]) == 1
            and tree[0].tag == rdf+"RDF" and tree[0][0].tag == rdf+"Description"
            and tree[0][0].attrib == {camera+"MicroVideo": "1", camera+"MicroVideoVersion": "1",
                                      camera+"MicroVideoOffset": str(len(video))}, "wrong motion photo offset")
    return frames(photo[-len(video):])


def check_jpeg(folder, rows):
    plain = regular_bytes(folder/"单张.jpg", 256*1024)
    video = regular_bytes(folder/"附件.mp4", 65536)
    photo = regular_bytes(folder/"动态照片.jpg", 384*1024)
    landscape = regular_bytes(folder/"桌面试图"/"01 云海 #1.png", 1024**2)
    with Image.open(BytesIO(landscape), formats=("PNG",)) as original:
        require(original.size == (960, 640) and original.mode == "RGB" and checksum(original.tobytes()) ==
                "5b9a89274c0b646ba9910d744507524072588e8da8cc9b14b715b1de5d035957", "wrong landscape")
        encoded = BytesIO()
        original.save(encoded, "JPEG", progressive=True, quality=92)
        require(encoded.getvalue() == plain, "wrong progressive JPEG")
    decoded = motion_photo(plain, video, photo)
    with Image.open(BytesIO(photo), formats=("JPEG",)) as image:
        require(image.size == (960, 640) and image.info.get("progressive"), "wrong JPEG photograph")
        visible = image.convert("RGBA")
    rotated = visible.transpose(Image.Transpose.ROTATE_270)
    output = check_copy(regular_bytes(folder/"静态副本.png", 4*1024**2), rotated)
    exact(rows["setup"], dict(event="setup", original=checksum(photo), video=checksum(video),
                              frames=decoded, plain=checksum(plain)), "wrong JPEG setup")
    exact(rows["preserved"], dict(event="preserved", original=checksum(photo), frames=decoded,
                                  note=JPEG_WARNING, blocked="WRITE-COMPOUND", **output), "wrong JPEG protection")
    screens(folder, rows, dict(zip(JPEG_SHOTS, (visible, rotated, rotated), strict=True)))


def tiff_detail(raw, case):
    # Reconstruct each deterministic fixture, then read the primary strip and
    # embedded strip/layer bytes directly at their actual on-disk offsets.
    expected = {"plain": tiff(), "subifd-ii": tiff(330, order="<"), "subifd-mm": tiff(330),
                "layers": tiff(37724), "ifd8": bigtiff(True)}
    require(raw == expected[case], "altered or substituted TIFF source")
    wide = case == "ifd8"
    order = "little" if raw[:2] == b"II" else "big"
    width, start, step = (8, 8, 20) if wide else (4, 2, 12)

    def value(directory, index, key):
        pos = directory+start+index*step
        require(int.from_bytes(raw[pos:pos+2], order) == key, "wrong directory field")
        length = 2 if int.from_bytes(raw[pos+2:pos+4], order) == 3 else width
        return int.from_bytes(raw[pos+step-width:pos+step-width+length], order)

    directory = int.from_bytes(raw[width:2*width], order)
    pixels = value(directory, 5, 273)
    require((value(directory, 0, 256), value(directory, 1, 257)) == (8, 6)
            and raw[pixels:pixels+48] == bytes(range(48)), "wrong primary pixels")
    if case == "plain":
        return None
    if case == "layers":
        block = raw[value(directory, 9, 37724):]
        require(block.startswith(b"Adobe Photoshop Document Data Block\0" + b"8BIMLayr")
                and struct.unpack_from(">Ih4iHhI", block, 44) == (64, 1, 0, 0, 2, 4, 1, 0, 10)
                and block[74:82] == b"8BIMnorm" and block[84] & 2
                and block[-10:-8] == b"\0\0", "wrong Photoshop layer")
        data = block[-8:]
    else:
        child = value(directory, 9, 330)
        require((value(child, 0, 256), value(child, 1, 257)) == (4, 2), "wrong child size")
        pos = value(child, 5, 273)
        data = raw[pos:pos+8]
    require(data == bytes((212, 188, 147, 120, 98, 76, 64, 59)), "wrong embedded samples")
    return checksum(data)


def tiff_record(case, raw, output):
    attachment = tiff_detail(raw, case)
    allowed = case == "plain"
    return dict(event="preserved-"+case, source=TIFFS[case], before=checksum(raw), after=checksum(raw),
                child_before=attachment, child_after=attachment, overwrite=allowed,
                blocked=None if allowed else "WRITE-TIFF-COMPOUND",
                notes=METADATA if allowed else TIFF_WARNING, **output)


def check_tiffs(folder, rows):
    rotated = Image.frombytes("L", (8, 6), bytes(range(48))).transpose(Image.Transpose.ROTATE_270).convert("RGBA")
    for case, name in TIFFS.items():
        raw = regular_bytes(folder/name, 1024)
        output = check_copy(regular_bytes(folder/(Path(name).stem+"-静态副本.png"), 4096), rotated)
        exact(rows["preserved-"+case], tiff_record(case, raw, output), "wrong TIFF protection "+case)
    screens(folder, rows, {**dict.fromkeys(TIFF_SHOTS), "reopened-copy": rotated})


def review(root, build, run):
    require(re.fullmatch("[a-z0-9][a-z0-9-]{0,79}", run), "invalid run identifier")
    ref, stamp, modules = candidate(root, build, MODULES)
    jpeg = root/"evidence"/("compound-real-"+run)/"journey"
    tif = root/"evidence"/("tiff-real-"+run)/"journey"
    a = receipts(jpeg, stamp, JPEG_ORDER, JPEG_SHOTS, {"单张.jpg", "附件.mp4", "动态照片.jpg", "静态副本.png"})
    b = receipts(tif, stamp, TIFF_ORDER, TIFF_SHOTS,
                 {*TIFFS.values(), *(Path(name).stem+"-静态副本.png" for name in TIFFS.values())})
    exact(b["setup"], dict(event="setup", installed=True, modules=modules), "different TIFF program")
    check_jpeg(jpeg, a)
    check_tiffs(tif, b)
    rows = {
        "SAFE-51": [ref, "动态 JPEG 拒绝覆盖，旋转副本逐像素复查，原件附带的五帧视频完整 · "
                    +jpeg.parent.name+"/journey/events.json", "通过", "核对渐进单图对照、动态照片偏移及 MP4 解码摘要"],
        "SAFE-52": [ref, "大小端子图、隐藏图层和 BigTIFF 子图均拒绝覆盖，五张静态副本逐像素复查 · "
                    +tif.parent.name+"/journey/events.json", "通过", "普通 TIFF 取消覆盖，原件与附属样本逐一核对"],
    }
    render(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("build")
    parser.add_argument("run")
    args = parser.parse_args()
    print(json.dumps(review(args.root.resolve(), args.build, args.run), ensure_ascii=False, indent=2))
