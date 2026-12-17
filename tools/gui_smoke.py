"""Exercise a private X11 desktop with real key events and screen pixels."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from PIL import ImageGrab, ImageChops

from samples import generate


def x(*args):
    return subprocess.check_output(["xdotool", *args], text=True).strip()


def run(binary, dest):
    if os.environ.get("GALLERY_ISOLATED_DISPLAY") != os.environ.get("DISPLAY") or not os.environ.get("DISPLAY"):
        sys.exit("请指定独立测试显示器 GALLERY_ISOLATED_DISPLAY，禁止向日常桌面发送按键")
    root = dest / "天空 图集"
    refs = generate(root)
    dest.mkdir(parents=True, exist_ok=True)
    rx, tx = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
    env = dict(os.environ, SKY_GALLERY_COUNTER_FD=str(tx))
    started = time.monotonic_ns()
    try:
        app = subprocess.Popen([binary, *sorted(root.glob("*.png"))], env=env, pass_fds=(tx,))
    finally:
        os.close(tx)
    with app, os.fdopen(rx, "rb", buffering=0) as counters:
        try:
            end = time.monotonic() + 15
            windows = []
            samples = []
            while time.monotonic() < end:
                if app.poll() is not None:
                    break
                try:
                    windows = x("search", "--onlyvisible", "--name", "Sky Gallery").splitlines()
                except subprocess.CalledProcessError:
                    windows = []
                samples.append([round((time.monotonic_ns()-started)/1e6, 2), len(windows)])
                if len(windows) == 1:
                    break
                time.sleep(.1)
            events = [json.loads(line) for line in (counters.read(65536) or b"").splitlines()]
            record = {"exit": app.poll(), "windows": samples, "stages_ms": [
                [e["event"], round((e["ns"]-started)/1e6, 2)] for e in events]}
            (dest/"startup.json").write_text(json.dumps(record, indent=2))
            print("startup", record["exit"], samples[-1:] or "no window", record["stages_ms"], flush=True)
            if app.poll() is not None or len(windows) != 1 or samples[-1][0] > 15000:
                raise RuntimeError("未在 15 秒内发现唯一应用窗口，请核对 startup.json")
            wid = windows[0]
            x("windowfocus", wid)
            x("mousemove", "1250", "830")

            def grab():
                dims = dict(line.split("=", 1) for line in x("getwindowgeometry", "--shell", wid).splitlines())
                left, top, width, height = (int(dims[key]) for key in ("X", "Y", "WIDTH", "HEIGHT"))
                return ImageGrab.grab(xdisplay=os.environ["DISPLAY"]).crop((left, top, left+width, top+height))

            for name, key, seq, ref in [("01-open", None, "01", refs[0]),
                                        ("02-next", "Right", "02", refs[1]),
                                        ("03-broken", "Right", "03", None),
                                        ("04-recover", "Left", "02", refs[1])]:
                if key:
                    x("key", key)
                end = time.monotonic() + 12
                while time.monotonic() < end:
                    im = grab()
                    cx, cy = im.width//2, im.height//2+15
                    color = im.getpixel((cx, cy))
                    if x("getwindowname", wid).startswith(seq):
                        if ref and color == tuple(ref["rgba"][:3]):
                            break
                        if not ref:
                            region = im.crop((cx-140, cy-120, cx+140, cy+115))
                            # Wait for the labelled error and its open button. Blank loading
                            # frames and either test image must all fail this check.
                            pixels = (region.get_flattened_data() if hasattr(region, "get_flattened_data")
                                      else region.getdata())
                            blue = sum(b > 230 and 95 < r < 175 and g > r for r, g, b in pixels)
                            white = sum(min(p) > 196 for p in pixels)
                            if blue > 600 and white > 150 and color == (29, 31, 36):
                                break
                    time.sleep(.1)
                else:
                    im.save(dest / (name + "-failed.png"))
                    raise AssertionError(name)
                im.save(dest / (name + ".png"))
                print(name, seq, color, flush=True)
            first = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
            x("key", "Left")
            time.sleep(.5)
            second = ImageGrab.grab(xdisplay=os.environ["DISPLAY"])
            assert ImageChops.difference(first, second).getbbox()
            x("key", "ctrl+w")
            assert app.wait(timeout=8) == 0
        finally:
            if app.poll() is None:
                app.terminate()


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]))
