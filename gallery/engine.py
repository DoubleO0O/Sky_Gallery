"""Bounded protocol for the external decoder."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import stat
import subprocess
import threading
import time

from .raster import DISABLED


class DecodeError(Exception):
    """Public error codes contain no filename, tool output or location data."""


MAX_INPUT = 512 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_PARTS = 1024


@dataclass(frozen=True)
class Frame:
    width: int
    height: int
    rgba: bytes
    info: dict
    identity: tuple

    def pixel(self, x, y):
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise IndexError
        offset = (y * self.width + x) * 4
        return tuple(self.rgba[offset:offset+4])


def identity(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def binary():
    root = Path(__file__).resolve().parent.parent
    if root == Path("/usr/lib/sky-gallery"):
        return "/usr/bin/sky-gallery"
    return os.environ.get("SKY_GALLERY_ENGINE", str(
        Path(os.environ.get("CARGO_TARGET_DIR", root / "target")) / "debug/sky-gallery"))


def checked_input(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
        stream = os.fdopen(fd, "rb")
        st = os.fstat(fd)
    except OSError:
        raise DecodeError("SG-IO") from None
    if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= MAX_INPUT:
        stream.close()
        raise DecodeError("SG-INPUT")
    return stream, identity(st)


def decode(path, *, part=0, edge=0, cancel=None, following=None, **options):
    request = json.dumps(dict(part=part, edge=edge, preload=following is not None, **options),
                         separators=(",", ":"))
    stream, before = checked_input(path)
    with stream:
        try:
            child = subprocess.Popen([binary(), "--worker", request], stdin=stream,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
        except OSError:
            raise DecodeError("SG-SANDBOX") from None
        with child:
            stopped = threading.Event()
            reason = []

            def watch():
                budget = 50 if options.get("kind") in {"cr2", "cr3", "nef", "arw", "raf", "dng"} else 22
                deadline = time.monotonic() + budget
                while not stopped.wait(0.05):
                    if cancel is not None and cancel.is_set():
                        reason.append("SG-CANCEL")
                    elif time.monotonic() >= deadline:
                        reason.append("SG-TIME")
                    if reason:
                        child.kill()
                        return

            timer = threading.Thread(target=watch, daemon=True)
            timer.start()
            try:
                assert child.stdout is not None
                head = child.stdout.readline(65537)
                if not head.endswith(b"\n") or len(head) > 65536:
                    raise DecodeError("SG-SANDBOX")
                info = json.loads(head)
                if not isinstance(info, dict):
                    raise DecodeError("SG-WIRE")
                if "error" in info:
                    code = info["error"]
                    raise DecodeError(code if code in ERRORS else "SG-DECODE")
                width, height = int(info["width"]), int(info["height"])
                if min(width, height) < 1 or width * height > MAX_PIXELS:
                    raise DecodeError("SG-LIMIT")
                if not 1 <= int(info["parts"]) <= MAX_PARTS:
                    raise DecodeError("SG-LIMIT")
                if "source_bits" in info and (type(info["source_bits"]) is not int
                                               or not 1 <= info["source_bits"] <= 16):
                    raise DecodeError("SG-WIRE")
                if "region" in options or "region" in info or info.get("tiled"):
                    from .regions import OVERVIEW_EDGE, validate_region
                    if not info.get("preview") or not info.get("tiled"):
                        raise DecodeError("SG-WIRE")
                    display = info["display_size"]
                    validate_region(display, (0, 0, 1, 1, 1))
                    if "region" in options:
                        if (tuple(info["region"]) != tuple(options["region"])
                                or validate_region(display, info["region"]) != (width, height)):
                            raise DecodeError("SG-WIRE")
                    elif "region" in info or max(width, height) > OVERVIEW_EDGE:
                        raise DecodeError("SG-WIRE")
                expected = width * height * 4
                timing = info.pop("following", [])
                if not isinstance(timing, list) or (timing and (
                        following is None or len(timing) >= 120 or part + len(timing) >= info["parts"]
                        or (len(timing)+1)*expected > 48*1024*1024 or info["media"] != "animation")):
                    raise DecodeError("SG-WIRE")
                data = child.stdout.read(expected)
                if len(data) != expected:
                    raise DecodeError("SG-WIRE")
                extra = []
                for index, (delay, alpha, transparent) in enumerate(timing, part+1):
                    if (type(delay) is not int or type(alpha) is not bool or delay < 0
                            or type(transparent) is not bool or transparent and not alpha):
                        raise DecodeError("SG-WIRE")
                    pixels = child.stdout.read(expected)
                    if len(pixels) != expected:
                        raise DecodeError("SG-WIRE")
                    more = dict(info, part=index, delay=delay, alpha=alpha, transparent=transparent)
                    extra.append(Frame(width, height, pixels, more, before))
                if child.stdout.read(1) or child.wait() != 0:
                    raise DecodeError("SG-WIRE")
                if identity(os.fstat(stream.fileno())) != before or identity(os.stat(path)) != before:
                    raise DecodeError("SG-CHANGED")
                if following is not None:
                    following.extend(extra)
                return Frame(width, height, data, info, before)
            except (ValueError, KeyError, TypeError, RecursionError, OSError):
                raise DecodeError("SG-WIRE") from None
            finally:
                stopped.set()
                if child.poll() is None:
                    child.kill()
                child.wait()
                timer.join()
                if reason:
                    raise DecodeError(reason[0])


ERRORS = {
    **dict.fromkeys(DISABLED, "已停用此图片格式，请在“格式与组件”中启用"),
    "SG-IO": "文件不可读或设备已离线",
    "SG-OFFLINE": "设备离线或文件不可访问，请连接后重新选择图片或继续上次浏览",
    "SG-INPUT": "只接受非空普通文件，最大 512 MiB",
    "SG-SANDBOX": "解码隔离环境不可用，请检查 bubblewrap 和用户命名空间",
    "SG-WIRE": "解码结果不完整，请检查组件",
    "SG-CANCEL": "本次加载已取消",
    "SG-TIME": "处理时间过长，已安全停止",
    "SG-DECODE": "图片损坏或编码暂不支持",
    "SG-LIMIT": "超出安全解码限额",
    "SG-VIPS": "大图或高位深图像需要 libvips，请检查常规图像或多页文档组件",
    "SG-DEPTH": "暂不支持此图像的采样精度，请保留原件并使用支持该精度的工具查看",
    "SG-CHANGED": "文件已变化，请重新加载",
    "SG-PART": "帧或页超出范围",
    "SG-MODULE": "需要先安装并启用对应格式组件",
    "SG-ARCHIVE-PATH": "归档包含不安全路径、链接或重名条目",
    "SG-NESTED": "不打开嵌套归档，请用受信任的工具单独处理",
    "SG-ENCRYPTED": "不支持加密的归档或文档",
    "SG-VOLUME": "分卷文件无法直览，请选择已合并的完整归档",
    "SG-ENCODING": "无法安全识别归档文件名编码",
    "SG-PREVIEW": "文件没有可用的内嵌预览或合成图",
    "SG-EXTERNAL": "已拒绝外部资源或动态内容",
    "SG-MISMATCH": "文件内容与所选格式不符",
}
