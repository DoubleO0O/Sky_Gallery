"""Exercise real paste and navigation on a dedicated Xvfb, without a file manager."""
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import time

from gui_smoke import grab_window, x
from harbor_order import COPIED, URI, check, create, expected
from peer_replay import matches, paints
from record_modules import regular_bytes, require


def private_xvfb():
    display = os.environ.get("DISPLAY", "")
    require(display == os.environ.get("GALLERY_ISOLATED_DISPLAY") and re.fullmatch(r":[0-9]+", display)
            and os.environ.get("GDK_BACKEND") == "x11" and not os.environ.get("WAYLAND_DISPLAY")
            and os.getuid() != 0, "dedicated X11 test display required")
    pid = os.environ.get("GALLERY_XVFB_PID") or Path(f"/tmp/.X{display[1:]}-lock").read_text().strip()
    require(re.fullmatch(r"[1-9][0-9]*", pid), "missing test server PID")
    proc = Path("/proc")/pid
    argv = os.fsdecode((proc/"cmdline").read_bytes()).split("\0")
    require(proc.stat().st_uid == os.getuid() and (proc/"comm").read_text().strip() == "Xvfb"
            and argv[1] == display and "-auth" in argv and "-ac" not in argv and "-nolisten" in argv
            and ["-nolisten", "tcp"] == argv[argv.index("-nolisten"):argv.index("-nolisten")+2]
            and "-listen" not in argv, "dedicated Xvfb with authentication required")
    auth = Path(argv[argv.index("-auth")+1])
    require(auth.is_absolute() and ".." not in auth.parts, "expected absolute Xvfb authority")
    server = proc/"root"/auth.relative_to("/")
    authority = Path(os.environ["XAUTHORITY"])
    require(not server.is_symlink() and server.stat().st_uid == authority.stat().st_uid == os.getuid()
            and server.is_file()
            and server.stat().st_size <= 65536 and regular_bytes(authority, 65536) == server.read_bytes(),
            "test display authority mismatch")
    return display


def wait(context, check, label):
    deadline = time.monotonic()+16
    while time.monotonic() < deadline:
        for _ in range(16):
            if not context.pending():
                break
            context.iteration(False)
        if check():
            return
        time.sleep(.025)
    raise TimeoutError(label)


def windows():
    try:
        return x("search", "--onlyvisible", "--name", "Sky Gallery").splitlines()
    except sp.CalledProcessError as error:
        if error.returncode != 1:
            raise
        return []


def steps():
    # Position 7 to 8 and back, then both ends, then return to the original.
    return ([("Right", 7), ("Left", 6)] + [("Left", i) for i in range(5, -1, -1)]
            + [("Left", 0)] + [("Right", i) for i in range(1, 20)]
            + [("Right", 19)] + [("Left", i) for i in range(18, 5, -1)])


def navigate(app, fd, context, clipboard, provider, folder, order, rows):
    events = []
    buffer = b""

    def seen(kind, since=0, **fields):
        nonlocal buffer
        try:
            while chunk := os.read(fd, 65536):
                *lines, buffer = (buffer+chunk).split(b"\n")
                events.extend(json.loads(line) for line in lines)
        except BlockingIOError:
            pass
        require(app.poll() is None, "viewer exited unexpectedly")
        return any(e["event"] == kind and e["ns"] > since and all(e.get(k) == v for k, v in fields.items())
                   for e in events)

    wait(context, lambda: len(windows()) == 1 and seen("paint") and seen("scan_end"), "initial scan")
    wid, = windows()
    require(int(x("getwindowpid", wid)) == app.pid, "not the test window")
    x("windowfocus", wid)
    width, height = map(int, x("getdisplaygeometry").split())
    x("mousemove", str(width-5), str(height-5))

    def press(key):
        require(app.poll() is None and int(x("getwindowpid", wid)) == app.pid and x("getwindowfocus") == wid,
                "lost test window focus")
        start = time.monotonic_ns()
        x("key", "--clearmodifiers", key)
        return start

    def visible(position):
        screen = grab_window(wid)
        pixel = screen.getpixel((screen.width//2, screen.height//2+15))[:3]
        n = order[position]
        return matches(pixel, rows[n-1]["rgb"]) and x("getwindowname", wid).startswith(f"picked-{n:02}#")

    wait(context, lambda: visible(6), "wrong opening photo")
    require(clipboard.set_content(provider), "test clipboard unavailable")
    clipboard.get_display().flush()
    pasted = press("ctrl+v")
    wait(context, lambda: seen("selection", pasted, count=20, index=6)
         and seen("paint", pasted, count=20, index=6) and visible(6), "paste lost the anchor")
    grab_window(wid).save(folder/"01-seventh.png")
    shots = {1: "02-eighth", 2: "03-back", 9: "04-first", 29: "05-last", 42: "06-final"}
    turns, targets = [], [6]
    for step, (key, index) in enumerate(steps(), 1):
        start = press(key)
        if index == targets[-1]:
            wait(context, lambda: time.monotonic_ns()-start >= 330_000_000, "boundary pause")
            require(not seen("request", start) and visible(index), "escaped selection")
        else:
            wait(context, lambda: seen("paint", start, index=index, count=20) and visible(index), "wrong photo")
            targets.append(index)
        turns.append(dict(key=key, index=index, original=order[index], ns=start))
        if step in shots:
            grab_window(wid).save(folder/(shots[step]+".png"))
    seen("paint")
    paints([e for e in events if e["ns"] > pasted], targets)
    require(not any(e["event"] == "ordered" for e in events) and set(targets) == set(range(20)),
            "missing items or application-side sorting")
    press("ctrl+w")
    require(app.wait(timeout=10) == 0 and not windows(), "viewer did not close normally")
    (folder/"viewer.json").write_text(json.dumps(events, indent=2))
    return turns


def run(binary, folder):
    display = private_xvfb()
    import gi
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, GLib

    server = Gdk.Display.open(display)
    require(server and server.get_name() == display and not windows(), "unexpected display or existing viewer")
    clipboard = server.get_clipboard()
    require(not clipboard.get_formats().to_string(), "test clipboard is in use")
    paths, rows = create(folder)
    _, order = expected(folder)
    results = []
    for mode, mime, header in (("uris", URI, b""), ("copied", COPIED, b"copy\n")):
        dest = folder/mode
        dest.mkdir()
        data = header+b"".join(paths[n-1].as_uri().encode()+b"\r\n" for n in order)
        receipt = check(folder, data, mime)
        require(receipt["order"] == "capture-descending", "invalid control list")
        provider = Gdk.ContentProvider.new_for_bytes(mime, GLib.Bytes.new(data))
        env = os.environ.copy()
        for key in ("CONFIG", "STATE", "CACHE", "DATA"):
            env[f"XDG_{key}_HOME"] = str(dest/key.lower())
        rx, tx = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        env["SKY_GALLERY_COUNTER_FD"] = str(tx)
        with os.fdopen(rx, "rb", buffering=0), (dest/"gallery.log").open("xb") as log:
            try:
                app = sp.Popen([binary, "--", paths[order[6]-1]], pass_fds=(tx,), env=env,
                               stdout=log, stderr=log)
            finally:
                os.close(tx)
            try:
                turns = navigate(app, rx, GLib.MainContext.default(), clipboard, provider, dest, order, rows)
            finally:
                if clipboard.is_local():
                    clipboard.set_content(None)
                    server.flush()
                if app.poll() is None:
                    app.terminate()
                    app.wait(timeout=10)
        results.append(dict(mime=mime, diagnostic=receipt, turns=turns))
        print(mime, len(turns), "key events, 20 images, both boundaries")
    require(expected(folder) == (rows, order), "fixture changed")
    with (folder/"results.json").open("x") as stream:
        json.dump(dict(backend="Xvfb", harbor=False, mirror=False, cases=results), stream, indent=2)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]).absolute())
