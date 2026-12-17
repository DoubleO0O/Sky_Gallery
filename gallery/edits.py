"""Non-destructive operations on bounded, already-decoded RGBA buffers.

Never open a user image here. Only the sandbox handles encoded input.
"""
from dataclasses import dataclass, replace
import math
from pathlib import Path
import subprocess

from .engine import MAX_PIXELS


@dataclass(frozen=True)
class Edit:
    name: str
    args: tuple


def _integer(n, low, high):
    if type(n) is not int or not low <= n <= high:
        raise ValueError("数值超出可用范围")
    return n


def _region(image, values):
    x, y, w, h = values
    _integer(x, 0, image.width-1)
    _integer(y, 0, image.height-1)
    _integer(w, 1, image.width-x)
    _integer(h, 1, image.height-y)
    return x, y, x+w, y+h


def _font(size):
    from PIL import ImageFont
    try:
        name = subprocess.check_output(["/usr/bin/fc-match", "-f", "%{file}", "sans:lang=zh-cn"],
                                       timeout=3, stderr=subprocess.DEVNULL).decode()
        if Path(name).is_file():
            return ImageFont.truetype(name, size)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return ImageFont.load_default(size=size)


def _mark(image, kind, args):
    from PIL import ImageDraw
    draw = ImageDraw.Draw(image)
    color = args[-1]
    if len(color) != 4 or any(type(c) is not int or not 0 <= c <= 255 for c in color):
        raise ValueError("标注颜色不正确")

    def point(x, y):
        return _integer(x, 0, image.width-1), _integer(y, 0, image.height-1)

    if kind == "text":
        x, y, message, size, _ = args
        if not message.strip() or len(message) > 512:
            raise ValueError("请输入 1 到 512 字的文字")
        draw.multiline_text(point(x, y), message, font=_font(_integer(size, 6, 512)), fill=color)
    elif kind == "brush":
        path, width, _ = args
        if not 1 <= len(path) <= 8192:
            raise ValueError("笔触长度超出范围")
        points = [point(x, y) for x, y in path]
        width = _integer(width, 1, 1024)
        draw.line(points, fill=color, width=width, joint="curve")
        radius = width/2
        for x, y in (points[0], points[-1]):
            draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=color)
    else:
        x, y, u, v, width, _ = args
        _integer(width, 1, 1024)
        draw.line([point(x, y), point(u, v)], fill=color, width=width)
        angle = math.atan2(v-y, u-x)
        length = min(max(9, width*4), math.hypot(u-x, v-y)*.55)
        ends = [(u-length*math.cos(angle+a), v-length*math.sin(angle+a)) for a in (-.5, .5)]
        draw.polygon([(u, v), *ends], fill=color)
    return image


def _apply(im, operation):
    from PIL import Image, ImageEnhance
    kind, args = operation.name, operation.args
    if kind == "rotate" and len(args) == 1 and args[0] in (90, 180, 270, -90):
        return im.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
                             270: Image.Transpose.ROTATE_90}[args[0] % 360])
    if kind == "flip" and args in (("horizontal",), ("vertical",)):
        return im.transpose(Image.Transpose.FLIP_LEFT_RIGHT if args[0] == "horizontal"
                            else Image.Transpose.FLIP_TOP_BOTTOM)
    if kind == "crop":
        return im.crop(_region(im, args))
    if kind == "resize":
        w, h = args
        if _integer(w, 1, 65535)*_integer(h, 1, 65535) > MAX_PIXELS:
            raise ValueError("目标图像超过安全像素上限")
        return im.resize((w, h), Image.Resampling.LANCZOS)
    if kind in ("text", "brush", "arrow"):
        return _mark(im, kind, args)
    if kind == "mosaic":
        bounds = _region(im, args[:4])
        step = _integer(args[4], 2, 2048)
        region = im.crop(bounds)
        small = region.resize((max(1, region.width//step), max(1, region.height//step)),
                              Image.Resampling.BOX)
        im.paste(small.resize(region.size, Image.Resampling.NEAREST), bounds)
        return im
    if kind == "adjust" and len(args) == 3:
        for cls, factor in zip((ImageEnhance.Brightness, ImageEnhance.Contrast,
                                ImageEnhance.Color), args):
            if not math.isfinite(factor) or not 0 <= factor <= 3:
                raise ValueError("调色系数应在 0 到 3 之间")
            if factor != 1:
                im = cls(im).enhance(factor)
        return im
    raise ValueError("无法应用这项编辑")


def apply_edits(frame, edits, cancel=None):
    if frame.info.get("preview"):
        raise ValueError("快速预览不能用于编辑，请等待原图")
    if not edits:
        return frame
    from PIL import Image
    im = Image.frombytes("RGBA", (frame.width, frame.height), frame.rgba)
    for edit in edits:
        if cancel is not None and cancel.is_set():
            raise InterruptedError
        im = _apply(im, edit)
    transparent = im.getchannel("A").getextrema()[0] != 255
    info = dict(frame.info, edited=True, rendered=list(im.size),
                alpha=bool(frame.info.get("alpha") or transparent), transparent=transparent)
    if "histogram" in info:
        info["histogram"] = im.convert("RGB").histogram()
    return replace(frame, width=im.width, height=im.height, rgba=im.tobytes(), info=info)


def loss_notes(frame, fmt):
    info = frame.info
    loss = []
    if info.get("source_bits", 8) > 8:
        loss.append(f'原图为 {info["source_bits"]} 位，仅另存当前 8 位画面，不能覆盖原图。')
    if fmt in ("jpg", "jpeg") and info.get("transparent", info.get("alpha")):
        loss.append("JPEG 不支持透明度，透明区域将铺为白色。")
    if info.get("parts", 1) > 1:
        label = "动画帧" if info.get("media") == "animation" else "页面或条目"
        loss.append("只保留当前" + label + "，其他内容不会导出。")
    if info.get("icc"):
        loss.append("导出当前显示的颜色，原 ICC 配置不会写入。")
    if info.get("raw_preview"):
        loss.append("仅导出相机内嵌预览，分辨率和色彩可能与原片显影不同。")
    # Extended metadata may be disabled or unknown to the reader. Describe
    # what the encoder omits without claiming the input contains any field.
    loss.append("不会复制 EXIF、IPTC、XMP 或文字说明等元数据。")
    if fmt in ("jpg", "jpeg", "webp"):
        loss.append("有损压缩可能减少细节。")
    return loss
