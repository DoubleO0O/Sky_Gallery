"""Bounded protocol for the external decoder."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import stat
import subprocess
import threading
import time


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
    return os.environ.get("SKY_GALLERY_ENGINE", str(
        Path(os.environ.get("CARGO_TARGET_DIR", "target")) / "debug/sky-gallery"))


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


def decode(path, *, part=0, edge=0, cancel=None, **options):
    request = json.dumps(dict(part=part, edge=edge, **options), separators=(",", ":"))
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
                deadline = time.monotonic() + 22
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
                expected = width * height * 4
                data = child.stdout.read(expected + 1)
                if len(data) != expected or child.wait() != 0:
                    raise DecodeError("SG-WIRE")
                if identity(os.fstat(stream.fileno())) != before or identity(os.stat(path)) != before:
                    raise DecodeError("SG-CHANGED")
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
    "SG-IO": "文件不可读或设备已离线",
    "SG-INPUT": "只接受非空普通文件，最大 512 MiB",
    "SG-SANDBOX": "解码隔离环境不可用，请检查 bubblewrap 和用户命名空间",
    "SG-WIRE": "解码结果不完整，请检查组件",
    "SG-CANCEL": "本次加载已取消",
    "SG-TIME": "处理时间过长，已安全停止",
    "SG-DECODE": "图片损坏或编码暂不支持",
    "SG-LIMIT": "超出安全解码限额",
    "SG-CHANGED": "文件已变化，请重新加载",
    "SG-PART": "帧或页超出范围",
    "SG-MODULE": "需要先安装并启用对应格式组件",
}
