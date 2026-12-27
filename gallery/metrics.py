"""Optional anonymous-pipe counters for the local verification harness.

No filenames, user-entered text, pixel data or metadata travel on this pipe.
Absent an inherited nonblocking pipe, no events are produced or persisted.
"""
import json
import os
import stat
import time


def _pipe():
    raw = os.environ.pop("SKY_GALLERY_COUNTER_FD", "")
    if raw.isdecimal() and len(raw) < 8:
        fd = int(raw)
        try:
            if fd >= 3 and stat.S_ISFIFO(os.fstat(fd).st_mode) and not os.get_blocking(fd):
                os.set_inheritable(fd, False)
                return fd
        except OSError:
            pass
    return None


FD = _pipe()


def emit(event, **counts):
    global FD
    if FD is None:
        return
    try:
        packet = {"event": event, "ns": time.monotonic_ns()}
        packet.update((key, value) for key, value in counts.items() if type(value) in (int, bool))
        os.write(FD, (json.dumps(packet, separators=(",", ":"))+"\n").encode("ascii"))
    except BlockingIOError:
        pass
    except OSError:
        FD = None
