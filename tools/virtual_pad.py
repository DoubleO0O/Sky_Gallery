"""A fixed pair of two-contact gestures for the disposable Gallery seat."""
import ctypes as c
import os
from pathlib import Path
import subprocess
import sys
import time


class Axis(c.Structure):
    _fields_ = [(name, c.c_int) for name in ("value", "minimum", "maximum", "fuzz", "flat", "resolution")]


def require(ok):
    if not ok:
        raise RuntimeError("touchpad laboratory precondition or input error")


def prepare():
    require(len(sys.argv) == 1 and os.getuid() == 0 and os.environ.get("SUDO_UID") == "1000"
            and os.uname().nodename == "gallery-lab" and Path("/etc/gallery-pacman.conf").is_file()
            and Path("/sys/class/tty/tty0/active").read_text().strip() == "tty8"
            and subprocess.check_output(["/usr/bin/systemd-detect-virt"], text=True).strip() == "qemu")
    fd = os.open("/dev/uinput", os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    os.setgroups([])
    os.setgid(1000)
    os.setuid(1000)
    require(os.getresuid() == (1000,)*3 and os.getresgid() == (1000,)*3)
    return fd


def gesture(write, expanding):
    def emit(kind, code, value):
        require(write(kind, code, value) == 0)

    def frame(radius, first=False):
        if first:
            emit(1, 330, 1)  # BTN_TOUCH
            emit(1, 333, 1)  # BTN_TOOL_DOUBLETAP
        for slot, x in enumerate((2000-radius, 2000+radius)):
            emit(3, 47, slot)
            if first:
                emit(3, 57, 10+slot+(0 if expanding else 2))
            emit(3, 53, x)
            emit(3, 54, 1100)
        emit(3, 0, 2000-radius)
        emit(3, 1, 1100)
        emit(0, 0, 0)

    radius = 420 if expanding else 1060
    frame(radius, True)
    time.sleep(.12)
    for _ in range(32):
        radius += 20 if expanding else -20
        frame(radius)
        time.sleep(.032)
    for slot in (0, 1):
        emit(3, 47, slot)
        emit(3, 57, -1)
    emit(1, 330, 0)
    emit(1, 333, 0)
    emit(0, 0, 0)


def main():
    fd = prepare()
    lib = c.CDLL("libevdev.so.2")
    ptr, num = c.c_void_p, c.c_int

    def api(name, result, *args):
        function = getattr(lib, "libevdev_"+name)
        function.restype, function.argtypes = result, list(args)
        return function

    device = api("new", ptr)()
    require(device)
    api("set_name", None, ptr, c.c_char_p)(device, b"Sky Gallery Lab Touchpad")
    api("set_id_bustype", None, ptr, num)(device, 3)
    api("set_id_vendor", None, ptr, num)(device, 0xfeed)
    api("set_id_product", None, ptr, num)(device, 0x5201)
    feature = api("enable_property", num, ptr, num)
    require(feature(device, 0) == feature(device, 2) == 0)  # pointer, buttonpad
    enable = api("enable_event_code", num, ptr, num, num, ptr)
    for code in (272, 325, 330, 333, 334):
        require(enable(device, 1, code, None) == 0)
    for code, limit, resolution in ((0, 4000, 40), (1, 2400, 40), (47, 1, 0), (53, 4000, 40),
                                    (54, 2400, 40), (57, 65535, 0)):
        axis = Axis(0, 0, limit, 0, 0, resolution)
        require(enable(device, 3, code, c.byref(axis)) == 0)
    pad = ptr()
    try:
        require(api("uinput_create_from_device", num, ptr, num, c.POINTER(ptr))(device, fd, c.byref(pad)) == 0)
        write = api("uinput_write_event", num, ptr, num, num, num)
        print("ready", flush=True)
        for name in ("expand", "contract"):
            if sys.stdin.readline().strip() != name:
                return
            gesture(lambda *event: write(pad, *event), name == "expand")
            print(name, flush=True)
        sys.stdin.readline()
    finally:
        if pad.value:
            api("uinput_destroy", None, ptr)(pad)
        api("free", None, ptr)(device)
        os.close(fd)


if __name__ == "__main__":
    main()
