"""Virtual input for the private, headless Arch test seat only.

Use evdev key positions, including physical modifier events. Nested compositors
may translate positions again, so a symbol-only remap is insufficient.
"""
import array
import ctypes as ct
import os
from pathlib import Path
import socket
import struct
import time


def keymap():
    lib = ct.CDLL("libxkbcommon.so.0")

    def call(name, result, arguments, *values):
        f = getattr(lib, "xkb_" + name)
        f.argtypes, f.restype = arguments, result
        return f(*values)

    ptr, flag = ct.c_void_p, ct.c_int
    ctx = call("context_new", ptr, [flag], 2)
    if not ctx:
        raise RuntimeError("XKB context")
    try:
        layout = call("keymap_new_from_names", ptr, [ptr, ptr, flag], ctx, None, 0)
        if not layout:
            raise RuntimeError("test keyboard layout")
        try:
            string = call("keymap_get_as_string", ptr, [ptr, flag], layout, 1)
            if not string:
                raise RuntimeError("test keymap text")
            try:
                return ct.string_at(string) + b"\0"
            finally:
                ct.CDLL(None).free(ct.c_void_p(string))
        finally:
            call("keymap_unref", None, [ptr], layout)
    finally:
        call("context_unref", None, [ptr], ctx)


def words(*values):
    return struct.pack("=" + "I"*len(values), *values)


def wire_name(value):
    return words(len(value)+1) + value + bytes(4-len(value) % 4)


CODES = {**dict(zip("1234567890", range(2, 12))), **dict(zip("qwertyuiop", range(16, 26))),
         **dict(zip("asdfghjkl", range(30, 39))), **dict(zip("zxcvbnm", range(44, 51))),
         "Esc": 1, "BackSpace": 14, "Tab": 15, "Return": 28, "ctrl": 29, "shift": 42,
         "alt": 56, "space": 57, "F2": 60, "F3": 61, "F5": 63, "F9": 67, "F11": 87,
         "Home": 102, "Up": 103, "Left": 105, "Right": 106, "End": 107, "Down": 108, "Delete": 111}
MODIFIERS = {"shift": 1, "ctrl": 4, "alt": 8}


def tick():
    return int(time.monotonic()*1000) & 0xffffffff


class Seat:
    def __init__(self):
        runtime = Path(os.environ["XDG_RUNTIME_DIR"])
        display = os.environ["WAYLAND_DISPLAY"]
        if not (os.getuid() == 1000 and os.uname().nodename == "gallery-lab"
                and os.environ.get("GALLERY_TEST_GUEST") == "dedicated"
                and os.environ.get("WLR_BACKENDS") == "headless"
                and runtime.parent == Path("/run/user/1000") and runtime.name.startswith("gallery-seat.")
                and runtime.stat().st_uid == os.getuid() and runtime.stat().st_mode & 0o077 == 0
                and display.startswith("wayland-") and display[8:].isdigit()
                and (runtime/display).is_socket() and Path(os.environ["SWAYSOCK"]).parent == runtime):
            raise RuntimeError("private seat required")
        self.conn = socket.socket(socket.AF_UNIX)
        self.conn.settimeout(4)
        self.conn.connect(str(runtime/display))
        self.send(1, 1, words(2))  # get_registry
        self.send(1, 0, words(3))  # sync
        globals_seen = {}
        while True:
            obj, header = struct.unpack("=II", self.read(8))
            body = self.read((header >> 16)-8)
            if obj == 3:
                break
            if obj == 2 and not header & 65535:
                name, size = struct.unpack("=II", body[:8])
                globals_seen[body[8:7+size]] = name
        for interface, index in ((b"wl_seat", 4), (b"zwp_virtual_keyboard_manager_v1", 5),
                                 (b"zwlr_virtual_pointer_manager_v1", 6)):
            self.send(2, 0, words(globals_seen[interface]) + wire_name(interface) + words(1, index))
        self.send(5, 0, words(4, 7))
        self.send(6, 0, words(4, 8))
        fd = os.memfd_create("gallery-test-keymap", os.MFD_CLOEXEC)
        try:
            data = keymap()
            if os.write(fd, data) != len(data):
                raise RuntimeError("keymap write")
            self.send(7, 0, words(1, len(data)), fd)
        finally:
            os.close(fd)
        self.modifiers = 0
        time.sleep(.25)

    def read(self, n):
        if not 0 <= n <= 65536:
            raise RuntimeError("seat protocol size")
        data = self.conn.recv(n, socket.MSG_WAITALL) if n else b""
        if len(data) != n:
            raise RuntimeError("seat disconnected")
        return data

    def send(self, obj, opcode, body=b"", fd=None):
        data = words(obj, ((len(body)+8) << 16) | opcode) + body
        if fd is None:
            self.conn.sendall(data)
        else:
            count = self.conn.sendmsg([data], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [fd]))])
            if count != len(data):
                raise RuntimeError("seat keymap transfer")

    def stroke(self, key, down):
        self.send(7, 1, words(tick(), CODES[key], int(down)))
        if key in MODIFIERS:
            bit = MODIFIERS[key]
            self.modifiers = self.modifiers | bit if down else self.modifiers & ~bit
            self.send(7, 2, words(self.modifiers, 0, 0, 0))

    def key(self, *keys, pause=.08, hold=.032):
        for key in keys:
            self.stroke(key, True)
            time.sleep(hold)
        for key in reversed(keys):
            self.stroke(key, False)
            time.sleep(hold/3)
        time.sleep(pause)

    def point(self, x, y, *, center=False):
        if center:
            # Avoid fixed-point rounding at the boundary of adjacent pixels.
            self.send(8, 1, words(tick(), 2*x+1, 2*y+1, 3840, 2160))
        else:
            self.send(8, 1, words(tick(), x, y, 1920, 1080))
        self.send(8, 4)

    def button(self, down, button=272):
        self.send(8, 2, words(tick(), button, int(down)))
        self.send(8, 4)

    def wheel(self, steps):
        if not isinstance(steps, int) or steps not in (-1, 1):
            raise ValueError("one vertical wheel detent per frame")
        self.send(8, 5, words(0))  # wl_pointer.axis_source.wheel
        self.send(8, 7, struct.pack("=IIii", tick(), 0, steps*15*256, steps))
        self.send(8, 4)

    def click(self, x, y, button=272):
        self.point(x, y)
        time.sleep(.08)
        self.button(True, button)
        time.sleep(.08)
        self.button(False, button)
        time.sleep(.22)

    def close(self):
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
