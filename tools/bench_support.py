"""Black-box observations for a dedicated, headless Wayland test seat."""
import ctypes
from io import BytesIO
import json
import math
import mmap
import os
from pathlib import Path
import statistics
import subprocess as sp
import threading
import time

from PIL import Image


def private_seat():
    root = Path(os.environ["GALLERY_RUN"])
    seat = Path(os.environ["XDG_RUNTIME_DIR"])
    if not (os.environ.get("GALLERY_TEST_GUEST") == "dedicated" and os.getuid() != 0
            and os.uname().nodename == "gallery-lab" and root.resolve().parent == Path.home()/"runs"
            and seat.name.startswith("gallery-seat.") and Path(os.environ["SWAYSOCK"]).parent == seat
            and os.environ.get("WLR_BACKENDS") == "headless"):
        raise RuntimeError("Only run this test on the dedicated seat")
    return root


def file_cache(path, cold):
    """Request a local eviction and measure actual resident pages without faulting in data."""
    with path.open("rb") as f:
        size = os.fstat(f.fileno()).st_size
        if cold:
            os.fsync(f.fileno())
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        else:
            while f.read(262144):
                pass
        pages = math.ceil(size/mmap.PAGESIZE)
        vec = (ctypes.c_ubyte * pages)()
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_COPY) as mapping:
            address = ctypes.addressof(ctypes.c_char.from_buffer(mapping))
            if ctypes.CDLL(None).mincore(ctypes.c_void_p(address), ctypes.c_size_t(size), vec):
                raise OSError("mincore")
        resident = sum(v & 1 for v in vec)
        return dict(pages=pages, resident=resident,
                    file_cache="cold" if not resident else "hot" if resident == pages else "partial")


def tree(pid):
    pending = [pid]
    seen = set()
    rss = ticks = threads = handles = 0
    while pending:
        parent = pending.pop()
        if parent in seen:
            continue
        seen.add(parent)
        process = Path("/proc")/str(parent)
        try:
            fields = (process/"stat").read_text().rsplit(")", 1)[-1].split()
            ticks += sum(int(fields[i]) for i in range(11, 15))
            rss += int(fields[21]) * os.sysconf("SC_PAGESIZE")
            threads += int(fields[17])
            handles += len(list((process/"fd").iterdir()))
            for thread in (process/"task").iterdir():
                pending.extend(int(n) for n in (thread/"children").read_text().split())
        except (OSError, ValueError, IndexError):
            continue
    return dict(rss=rss, cpu_ms=ticks*1000//os.sysconf("SC_CLK_TCK"), threads=threads, handles=handles,
                processes=len(seen), ns=time.monotonic_ns())


class Process:
    """One viewer invocation. Track the full parent/decoder tree and optional anonymous events."""
    def __init__(self, command, log, counters=True):
        self.events, self.usage = [], []
        self.stopping = threading.Event()
        self.buffer = b""
        self.fd, tx = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        env = os.environ.copy()
        if counters:
            env["SKY_GALLERY_COUNTER_FD"] = str(tx)
        try:
            self.start = time.monotonic_ns()
            self.proc = sp.Popen(command, stdout=log, stderr=log,
                                 pass_fds=(tx,) if counters else (), env=env)
        except BaseException:
            os.close(self.fd)
            raise
        finally:
            os.close(tx)
        self.thread = threading.Thread(target=self.monitor, daemon=True)
        self.thread.start()

    def monitor(self):
        while not self.stopping.is_set():
            self.usage.append(tree(self.proc.pid))
            self.stopping.wait(.05)

    def read(self):
        while True:
            try:
                chunk = os.read(self.fd, 65536)
                if not chunk:
                    break
                lines = (self.buffer + chunk).split(b"\n")
                self.buffer = lines.pop()
                self.events.extend(json.loads(line) for line in lines)
            except BlockingIOError:
                break
        if self.proc.poll() is not None:
            raise RuntimeError(f"Viewer exited early with code {self.proc.returncode}")

    def close(self):
        self.stopping.set()
        self.thread.join()
        os.close(self.fd)
        if self.proc.poll() is None:
            try:
                sp.run(["swaymsg", "[pid=%d]" % self.proc.pid, "kill"],
                       stdout=sp.DEVNULL, timeout=3)
                self.proc.wait(timeout=6)
            except (OSError, sp.TimeoutExpired):
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=2)
                except sp.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
                raise RuntimeError("Viewer failed to close gracefully")
        if self.proc.returncode:
            raise RuntimeError(f"Viewer failed while closing with code {self.proc.returncode}")


def press(key):
    start = time.monotonic_ns()
    sp.run(["wtype", "-k", key], check=True, timeout=4)
    return start


def screen():
    data = sp.check_output(["grim", "-t", "ppm", "-g", "545,530 438x20", "-"], timeout=4)
    end = time.monotonic_ns()
    with Image.open(BytesIO(data)) as image:
        pixel = image.getpixel((415, 10))
        stripe = image.crop((65, 10, 120, 11)).convert("L").tobytes()
    contrast = round(statistics.pstdev(stripe), 2)
    return end, pixel, contrast


def quantiles(values):
    data = sorted(values)
    return {**{f"p{p}": data[math.ceil(p*len(data)/100)-1] for p in (50, 95)},
            "max": data[-1], "n": len(data)} if data else {"n": 0}
