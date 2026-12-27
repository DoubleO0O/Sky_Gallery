"""Fixed keyboard actions exclusively for the Gallery VM's active KMS test seat."""
import fcntl
import os
from pathlib import Path
import struct
import subprocess as sp
import sys
import time


KEYS = {
    "grid": (56, 34), "stack": (56, 42, 3), "primary": (56, 2), "second": (56, 3),
    "next-card": (56, 36), "previous-card": (56, 37), "exit-seat": (56, 42, 1),
    "next": (106,), "previous": (105,), "close-view": (29, 17), "reveal": (29, 36),
    "next-row": (108,), "first-row": (102,), "close-manager": (29, 16),
    "save-session": (29, 42, 31), "restore-session": (29, 42, 19), "new-window": (29, 49),
    "next-tab": (29, 109), "tab": (15,), "accept": (28,), "third": (56, 4),
}


def guard():
    if (os.uname().nodename != "gallery-lab" or not Path("/etc/gallery-pacman.conf").is_file()
            or Path("/sys/class/tty/tty0/active").read_text().strip() != "tty8"
            or sp.check_output(["/usr/bin/systemd-detect-virt"], text=True).strip() != "qemu"):
        raise RuntimeError("private guest and active terminal required")


def main():
    guard()
    if len(sys.argv) != 1 or os.getuid() or os.environ.get("SUDO_UID") != "1000":
        raise RuntimeError("test seat required")
    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    os.setgroups([])
    os.setgid(1000)
    os.setuid(1000)
    if os.getresuid() != (1000,)*3 or os.getresgid() != (1000,)*3:
        raise RuntimeError("failed to drop privileges")
    # Advertise the standard key range so udev classifies the device as
    # a keyboard. Its command channel only accepts the fixed chords above.
    fcntl.ioctl(fd, 0x40045564, 1)
    for key in sorted(set(range(1, 59)) | {k for chord in KEYS.values() for k in chord}):
        fcntl.ioctl(fd, 0x40045565, key)
    fcntl.ioctl(fd, 0x405c5503, struct.pack("HHHH80sI", 3, 0xfeed, 0x5202, 1,
                                         b"Sky Gallery Lab Keys", 0))
    fcntl.ioctl(fd, 0x5501)

    def write(kind, code, value):
        event = struct.pack("llHHi", 0, 0, kind, code, value)
        if os.write(fd, event) != len(event):
            raise OSError("short input event")

    try:
        time.sleep(.8)
        print("ready", flush=True)
        for _ in range(96):
            command = sys.stdin.readline(40).strip()
            if not command:
                break
            guard()
            chord = KEYS[command]
            for state, sequence in ((1, chord), (0, reversed(chord))):
                for code in sequence:
                    write(1, code, state)
                    write(0, 0, 0)
                    time.sleep(.045)
            print(command, flush=True)
    finally:
        fcntl.ioctl(fd, 0x5502)
        os.close(fd)


if __name__ == "__main__":
    main()
