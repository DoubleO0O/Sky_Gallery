"""Private real-desktop fixture and observations for Gallery integration tests."""
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess as sp
import time

import gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib
from PIL import Image

from bench_support import private_seat
from peer_fixture import input_fixture


def require(condition, what):
    if not condition:
        raise AssertionError(what)


def wait(check, what, seconds=9):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        ctx = GLib.MainContext.default()
        for _ in range(60):
            if not ctx.pending():
                break
            ctx.iteration(False)
        if result := check():
            return result
        time.sleep(.028)
    raise TimeoutError(what)


def run(*args, **options):
    return sp.check_output(args, text=True, timeout=8, **options)


def identify_clients(folder, phase):
    names = ("sky-gallery", "sky-harbor", "sky-mirror")
    versions = dict(line.split(" ", 1) for line in run("pacman", "-Q", *names).splitlines())
    require(set(versions) == set(names) and phase in ("before", "after"), "peer receipt")
    owners, binaries = {}, {}
    for name in names:
        path = Path("/usr/bin")/name
        owners[name] = run("pacman", "-Qqo", str(path)).strip()
        require(owners[name] == name and path.is_file() and not path.is_symlink()
                and path.stat().st_uid == 0 and path.stat().st_mode & 0o7777 == 0o755, "application owner")
        with path.open("rb") as stream:
            binaries[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    record = dict(versions=versions, owners=owners, binaries=binaries,
                  boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                  source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(),
                  harbor=Path("/usr/share/doc/sky-harbor/source-commit").read_text().strip(),
                  ns=time.monotonic_ns())
    with (folder/("clients-"+phase+".json")).open("x") as file:
        json.dump(record, file, indent=2)


def screenshot_pixel(x, y):
    data = sp.check_output(["grim", "-t", "ppm", "-g", f"{x},{y} 3x3", "-"], timeout=5)
    with Image.open(BytesIO(data)) as image:
        return image.getpixel((1, 1))


def match(observed, expected):
    return max(abs(a-b) for a, b in zip(observed, expected)) <= 3


def nodes(node, depth=0):
    if node and depth <= 24:
        yield node
        for i in range(min(node.get_child_count(), 128)):
            yield from nodes(node.get_child_at_index(i), depth+1)


def application(pid):
    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        child = desktop.get_child_at_index(i)
        if child and child.get_process_id() == pid:
            return child
    return None


def selected(app, focused):
    endpoint = app.app.bus_name
    for node in nodes(app):
        if node.app.bus_name != endpoint:
            continue
        role = node.get_role()
        if role == Atspi.Role.TABLE_CELL:
            grid = node.get_parent()
            if not grid or grid.app.bus_name != endpoint or grid.get_role() != Atspi.Role.TABLE:
                continue
        elif role != Atspi.Role.LIST_ITEM:
            continue
        states = node.get_state_set()
        if states.contains(Atspi.StateType.SELECTED) and (not focused or states.contains(Atspi.StateType.FOCUSED)):
            labels = [n.get_name() for n in nodes(node)
                      if n.app.bus_name == endpoint and n.get_role() == Atspi.Role.LABEL]
            if labels:
                return labels
    return []


def count_tabs(app):
    return sum(n.get_role() == Atspi.Role.PUSH_BUTTON and n.get_name().startswith("关闭标签页")
               for n in nodes(app))


class DesktopTest:
    def __init__(self, output, installed):
        self.root = private_seat()
        require(output.resolve() == self.root/"journey", "use the private output directory")
        self.out = output
        self.out.mkdir(mode=0o700)
        self.photos = self.root/"photos 中文 # %"
        self.paths, self.rows = input_fixture(self.photos)
        self.viewer = "/usr/bin/sky-gallery" if installed else str(
            Path(os.environ["CARGO_TARGET_DIR"])/"debug/sky-gallery")
        self.env = dict(os.environ, GTK_A11Y="atspi", LANG="C.UTF-8", LC_ALL="C.UTF-8",
                        LIBGL_ALWAYS_SOFTWARE="1")
        self.events = []
        self.children = []
        self.streams = []
        self.versions = run("pacman", "-Q", "sky-harbor", "sky-mirror", "sky-gallery", "at-spi2-core")
        (self.out/"versions.txt").write_text(self.versions)
        if installed:
            identify_clients(self.out, "before")
        (self.out/"fixtures.json").write_text(json.dumps(self.rows, indent=2))
        self.record("setup", installed=installed, photos=len(self.rows), matches=20,
                    source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip()
                    if installed else "working-tree")
        Atspi.set_timeout(550, 1500)
        Atspi.init()

    def log(self, name):
        f = (self.out/(name+".log")).open("xb")
        self.streams.append(f)
        return f

    def start(self, key, args):
        child = sp.Popen(args, stdout=self.log(key), stderr=sp.STDOUT, env=self.env)
        self.children.append(child)
        return child

    def mirror(self):
        child = self.start("mirror", ["/usr/bin/sky-mirror"])
        log = self.out/"mirror.log"

        def ready():
            require(child.poll() is None, "Mirror exited")
            return re.search(r"SKY_MIRROR_WAYLAND_DISPLAY=(sky-mirror-[0-9]+)", log.read_text())

        display = wait(ready, "Mirror socket", 15)[1]
        require((Path(self.env["XDG_RUNTIME_DIR"])/display).is_socket(), "invalid nested socket")
        self.env["WAYLAND_DISPLAY"] = display
        info = run("wayland-info", env=self.env, stderr=sp.DEVNULL)
        (self.out/"protocols.txt").write_text(info)
        self.record("mirror", wl_seat="wl_seat" in info, xdg="xdg_wm_base" in info,
                    foreign="xdg_foreign" in info)
        return child

    def record(self, event, **details):
        entry = dict(event=event, ns=time.monotonic_ns(), **details)
        self.events.append(entry)
        (self.out/"events.json").write_text(json.dumps(self.events, ensure_ascii=False, indent=2))
        print(json.dumps(entry, ensure_ascii=False), flush=True)
        if event == "finished" and self.events[0]["installed"]:
            identify_clients(self.out, "after")

    def capture(self, label):
        time.sleep(.23)
        file = self.out/(label+".png")
        run("grim", "-l", "1", str(file))
        self.record(label, screenshot=hashlib.sha256(file.read_bytes()).hexdigest())

    def unchanged(self):
        require(all(hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]
                    for path, row in zip(self.paths, self.rows)), "changed input")

    def cleanup(self):
        for child in reversed(self.children):
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=4)
                except sp.TimeoutExpired:
                    child.kill()
                    child.wait()
        for stream in self.streams:
            stream.close()
