"""Black-box observations for a dedicated, headless Wayland test seat."""
import ctypes
from io import BytesIO
import json
import math
import mmap
import os
from pathlib import Path
import re
import secrets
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


def tree(pid, *, process_cpu=True):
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
            if process_cpu:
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


def counter(path, key):
    entries = [line for line in path.read_text(encoding="ascii").splitlines() if line.split()[:1] == [key]]
    if len(entries) != 1 or not re.fullmatch(key+r" [0-9]+", entries[0]):
        raise RuntimeError("Missing or ambiguous cgroup counter "+key)
    return int(entries[0].split()[1])


def delegated_scope():
    lines = Path("/proc/self/cgroup").read_text().splitlines()
    if len(lines) != 1 or not lines[0].startswith("0::/") or os.geteuid() == 0:
        raise RuntimeError("A dedicated user cgroup v2 scope is required")
    base = Path("/sys/fs/cgroup")
    path = base/lines[0][4:]
    if (not path.is_relative_to(base) or path.resolve() != path
            or not re.fullmatch(r"sky-gallery-bench-[a-zA-Z0-9_-]+\.scope", path.name)):
        raise RuntimeError("Use systemd-run --user --scope -p Delegate=yes --unit=sky-gallery-bench-...")
    return path


class ViewerMeter:
    """Only the exec child enters the new leaf. Its exited decoders remain in cpu.stat."""
    def __init__(self):
        self.folder = delegated_scope()/("gallery-viewer-"+secrets.token_hex(12))
        self.lock = threading.Lock()
        self.samples = []
        self.first = None
        self.receipt = dict(source="cgroup-v2/cpu.stat:usage_usec", scope=self.folder.parent.name,
                            group=self.folder.name, samples=self.samples, removed=False)

    def __enter__(self):
        self.folder.mkdir(mode=0o700)
        self.identity = self.folder.stat()
        return self

    def empty(self):
        if not os.path.samestat(self.identity, self.folder.lstat()):
            raise RuntimeError("Viewer cgroup changed")
        return (counter(self.folder/"cgroup.events", "populated") == 0
                and not (self.folder/"cgroup.procs").read_text().strip())

    def __exit__(self, *_):
        deadline = time.monotonic()+5
        while not self.empty():
            if time.monotonic() >= deadline:
                raise RuntimeError("Viewer cgroup still populated; leaving it intact")
            time.sleep(.05)
        try:
            self.append("closed", 0, 0)
        finally:
            # Never remove a parent, a replacement, or a group with surviving children.
            if self.empty():
                self.folder.rmdir()
                self.receipt["removed"] = True
        if not self.receipt["removed"]:
            raise RuntimeError("Viewer cgroup did not stay empty")

    def append(self, kind, rss, processes):
        usec = counter(self.folder/"cpu.stat", "usage_usec")
        ns = time.monotonic_ns()
        if self.samples and (usec < self.samples[-1]["cpu_usec"] or ns <= self.samples[-1]["ns"]):
            raise RuntimeError("Viewer CPU or clock moved backwards")
        self.samples.append(dict(kind=kind, ns=ns, cpu_usec=usec, rss=rss, processes=processes))

    def launch(self, command, descriptors, **kwargs):
        if threading.active_count() != 1 or self.samples or not self.empty():
            raise RuntimeError("Require a single-threaded launcher and a new empty viewer group")
        fd = os.open(self.folder/"cgroup.procs", os.O_WRONLY | os.O_CLOEXEC)
        try:
            # Before exec, only issue the migration write and close the passed descriptor.
            # Linux interprets PID 0 as the writing process, never the parent collector.
            def enter():
                if os.write(fd, b"0") != 1:
                    raise OSError("Short cgroup migration write")
                os.close(fd)

            self.append("empty", 0, 0)
            if self.samples[0]["cpu_usec"]:
                raise RuntimeError("New viewer cgroup already consumed CPU")
            self.first = 0
            start = time.monotonic_ns()
            child = sp.Popen(command, pass_fds=(*descriptors, fd), preexec_fn=enter, **kwargs)
            self.receipt["pid"] = child.pid
            return start, child
        finally:
            os.close(fd)

    def sample(self, kind):
        with self.lock:
            if kind == "tick" and self.first is None:
                return
            if (kind == "before") != (self.first is None):
                raise RuntimeError("Unpaired viewer sample")
            pid = self.receipt["pid"]
            members = (self.folder/"cgroup.procs").read_text().split()
            if str(pid) not in members or str(os.getpid()) in members:
                raise RuntimeError("Viewer or collector has the wrong cgroup")
            usage = tree(pid, process_cpu=False)
            self.append(kind, usage["rss"], usage["processes"])
            if kind == "before":
                self.first = len(self.samples)-1
            elif kind == "after":
                begin, self.first = self.first, None
                rows = self.samples[begin:]
                return dict(first_sample=begin, last_sample=len(self.samples)-1,
                            cpu_ms=(rows[-1]["cpu_usec"]-rows[0]["cpu_usec"])/1000,
                            peak_rss=max(s["rss"] for s in rows))


class Process:
    """One viewer invocation. Track the full parent/decoder tree and optional anonymous events."""
    def __init__(self, command, log, counters=True, *, meter=None):
        self.events, self.usage = [], []
        self.meter = meter
        self.monitor_error = None
        self.stopping = threading.Event()
        self.buffer = b""
        self.fd, tx = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        env = os.environ.copy()
        if counters:
            env["SKY_GALLERY_COUNTER_FD"] = str(tx)
        try:
            descriptors = (tx,) if counters else ()
            if meter is None:
                self.start = time.monotonic_ns()
                self.proc = sp.Popen(command, stdout=log, stderr=log, pass_fds=descriptors, env=env)
            else:
                self.start, self.proc = meter.launch(command, descriptors, stdout=log, stderr=log, env=env)
        except BaseException:
            os.close(self.fd)
            raise
        finally:
            os.close(tx)
        self.thread = threading.Thread(target=self.monitor, daemon=True)
        self.thread.start()

    def monitor(self):
        while not self.stopping.is_set():
            if self.meter is None:
                self.usage.append(tree(self.proc.pid))
            else:
                try:
                    self.meter.sample("tick")
                except Exception as exc:
                    self.monitor_error = exc
                    return
            self.stopping.wait(.05)

    def read(self):
        if self.monitor_error:
            raise self.monitor_error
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
        if self.monitor_error:
            raise self.monitor_error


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
