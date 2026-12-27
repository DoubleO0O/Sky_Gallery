"""Installed desktop and argv launch, keyboard chooser, accessibility and private logs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import time

from PIL import Image
from bench_support import private_seat
from peer_support import Atspi, application, match, nodes, require, run, screenshot_pixel, wait
from seat_input import Seat


ENTRY = Path("/usr/share/applications/io.github.DoubleO0O.SkyGallery.desktop")
APP = "/usr/bin/sky-gallery"
NAMES = ("-星空 #17% '月' \"光\".png", "黄昏 海面.png", "蓝色.png", "不在多选范围.png")
COLORS = ((35, 91, 191), (218, 114, 32), (61, 172, 137), (174, 54, 77))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def surfaces():
    def visit(node):
        if node.get("pid"):
            yield node
        for child in node.get("nodes", [])+node.get("floating_nodes", []):
            yield from visit(child)
    return list(visit(json.loads(run("swaymsg", "-t", "get_tree", "-r"))))


def prepare(output):
    root = private_seat()
    require(output == root/"journey" and os.getuid() == 1000 and not output.exists(), "unshared test folder")
    output.mkdir(mode=0o700)
    stamp = dict(source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(),
                 version=run("pacman", "-Q", "sky-gallery").split()[1])
    (output/"installed.json").write_text(json.dumps(stamp))
    config = Path(os.environ["XDG_CONFIG_HOME"])
    require(config.parent == root and not (config/"mimeapps.list").exists(), "test profile")
    (config/"mimeapps.list").write_text("[Default Applications]\nimage/png=imv.desktop\nimage/jpeg=imv.desktop\n")
    require(run("xdg-mime", "query", "default", "image/png").strip() == "imv.desktop", "control default")
    require("Exec=sky-gallery -- %F" in ENTRY.read_text().splitlines(), "desktop Exec")
    locale = root/"locale"
    locale.mkdir()
    sp.run(["localedef", "-i", "zh_CN", "-f", "UTF-8", "--no-archive", locale/"zh_CN.UTF-8"],
           check=True, timeout=30)
    env = dict(os.environ, LOCPATH=str(locale), LANG="zh_CN.UTF-8", LC_ALL="zh_CN.UTF-8",
               GTK_A11Y="atspi", LANGUAGE="zh_CN")
    require(run("locale", "charmap", env=env).strip() == "UTF-8"
            and "星期" in run("date", "+%A", env=env), "private Chinese locale")
    # Only update the just-created private bus. Portal file choosers are
    # activated on demand and otherwise inherit the test shell's locale.
    run("dbus-update-activation-environment", "LANG", "LANGUAGE", "LOCPATH", "LC_ALL", env=env)
    Atspi.set_timeout(750, 1800)
    Atspi.init()
    return env


class Open:
    def __init__(self, output, development=False):
        self.env = prepare(output)
        self.viewer = str(Path(os.environ["CARGO_TARGET_DIR"])/"debug/sky-gallery") if development else APP
        if development:
            (output/"process.json").write_text(json.dumps(dict(mode="development", installed_desktop=True)))
        self.out = output
        self.files = self.out/"只读 相册 #A%"
        self.files.mkdir()
        self.events = []
        self.paths = [self.files/n for n in NAMES]
        for path, color in zip(self.paths, COLORS):
            Image.new("RGB", (720, 480), color).save(path)
            path.chmod(0o444)
        self.files.chmod(0o555)
        require(not os.access(self.files, os.W_OK) and all(not os.access(p, os.W_OK) for p in self.paths),
                "read-only inputs")
        self.hashes = [digest(p) for p in self.paths]
        self.record("setup", uid=os.getuid(), locale=self.env["LANG"], hashes=self.hashes,
                    installed=self.viewer == APP,
                    directory=self.files.stat().st_mode & 0o777,
                    modes=[p.stat().st_mode & 0o777 for p in self.paths], desktop=digest(ENTRY))

    def record(self, event, **values):
        row = dict(event=event, **values)
        self.events.append(row)
        (self.out/"events.json").write_text(json.dumps(self.events, ensure_ascii=False, indent=2))
        print(json.dumps(row, ensure_ascii=False), flush=True)

    def capture(self, name):
        time.sleep(.25)
        path = self.out/(name+".png")
        run("grim", "-l", "1", str(path))
        self.record(name, screenshot=digest(path))

    def show(self, index, event):
        title = NAMES[index]+" — Sky Gallery"
        node = wait(lambda: next((n for n in surfaces() if n.get("name") == title and n.get("focused")), None),
                    "title "+event, 14)
        area = node["rect"]
        x, y = area["x"]+area["width"]//2, area["y"]+area["height"]//2
        wait(lambda: match(screenshot_pixel(x, y), COLORS[index]), "wrong pixels "+event)
        self.record(event, index=index, title=title, pid=node["pid"], rgb=screenshot_pixel(x, y))
        return node["pid"]

    def accessible(self, pid):
        app = wait(lambda: application(pid), "AT-SPI application")
        time.sleep(.25)
        buttons, details = [], []
        for n in nodes(app):
            if n.get_role() in (Atspi.Role.PUSH_BUTTON, Atspi.Role.TOGGLE_BUTTON):
                if n.get_state_set().contains(Atspi.StateType.VISIBLE):
                    buttons.append(n.get_name())
                    details.append(dict(name=n.get_name(), role=n.get_role_name(),
                                        parent=n.get_parent().get_role_name(),
                                        focusable=n.get_state_set().contains(Atspi.StateType.FOCUSABLE)))
        self.record("buttons", names=buttons, details=details)
        require(buttons and all(v and v.strip() for v in buttons) and len(set(buttons)) == len(buttons),
                "unnamed or duplicate visible button")
        for caption in ("打开", "上一张", "下一张", "缩小", "放大", "适应窗口", "向右旋转", "切换全屏",
                        "轻编辑", "图片信息", "切换收藏", "移到回收站", "更多"):
            require(any(caption in value for value in buttons), "missing accessible name "+caption)

    def choose(self, toolbar=False):
        prefix = "toolbar-" if toolbar else ""
        index = 3 if toolbar else 2
        if toolbar:
            self.seat.click(25, 24)
        else:
            self.seat.key("ctrl", "o", pause=.6)
        wait(lambda: any("打开图片" in (n.get("name") or "") for n in surfaces()), "file chooser", 14)
        self.seat.key("ctrl", "l", pause=.3)
        with sp.Popen(["wl-copy", "--foreground", "--type", "text/plain;charset=utf-8", str(self.paths[index])],
                      stdout=sp.DEVNULL, stderr=sp.DEVNULL) as clip:
            try:
                time.sleep(.4)
                require(clip.poll() is None, "test clipboard owner")
                self.seat.key("ctrl", "v", pause=.6)
                self.capture(prefix+"chooser")
                self.seat.key("Return", pause=.6)
                self.show(index, prefix+"chosen")
            finally:
                if clip.poll() is None:
                    clip.terminate()
        self.capture(prefix+"selected")
        if not toolbar:
            self.seat.key("Right")
            self.show(1, "after-chooser")

    def standalone(self):
        counts = {}
        for scope in ("user", "system"):
            listing = run("busctl", "--"+scope, "--no-pager", "--no-legend", "--acquired", "list").splitlines()
            names = [row.split()[0] for row in listing if row.strip() and not row.startswith(":")]
            require("org.freedesktop.DBus" in names and not any("sky" in n.lower() for n in names), scope+" bus")
            counts[scope] = len(names)
        processes = run("ps", "-eo", "comm=").splitlines()
        require("sway" in processes and not any(p.lower().startswith("sky") for p in processes), "Sky process")
        self.record("standalone", processes=len(processes), buses=counts, peers=[])

    def run(self):
        with Seat() as self.seat, (self.out/"viewer.log").open("xb") as log:
            try:
                require(not surfaces(), "private seat already occupied")
                self.standalone()
                with sp.Popen([self.viewer, "--", *(NAMES[i] for i in (0, 2, 1))], cwd=self.files, env=self.env,
                              stdout=log, stderr=sp.STDOUT) as viewer:
                    try:
                        pid = self.show(0, "argv")
                        require(pid == viewer.pid, "wrong desktop process")
                        self.capture("special")
                        self.accessible(pid)
                        for n, (key, index) in enumerate((("Left", 0), ("Right", 2), ("Right", 1),
                                                          ("Right", 1), ("Left", 2), ("Left", 0))):
                            self.seat.key(key, pause=.25)
                            require(self.show(index, "key-"+str(n)) == pid, "unexpected new process")
                        self.capture("ordered")
                        self.choose()
                        self.seat.key("ctrl", "w")
                        require(viewer.wait(timeout=8) == 0 and not surfaces(), "keyboard close")
                    except BaseException:
                        self.record("windows", surfaces=[(n.get("name"), n.get("focused"), n.get("app_id"))
                                                         for n in surfaces()], status=viewer.poll())
                        self.capture("during-viewer")
                        raise
                    finally:
                        if viewer.poll() is None:
                            viewer.terminate()
                sp.run(["gio", "launch", ENTRY, self.paths[1], self.paths[0]], env=self.env,
                       stdout=log, stderr=sp.STDOUT, timeout=12, check=True)
                other = self.show(1, "desktop")
                require(other != pid, "desktop reused exited process")
                self.capture("desktop-launch")
                self.seat.key("Right")
                require(self.show(0, "desktop-next") == other, "desktop selection")
                self.choose(toolbar=True)
                self.seat.key("ctrl", "w")
                wait(lambda: not surfaces(), "desktop close")
            except BaseException:
                self.capture("unexpected")
                raise
        require([digest(p) for p in self.paths] == self.hashes and set(self.files.iterdir()) == set(self.paths),
                "changed originals")
        default = run("xdg-mime", "query", "default", "image/png").strip()
        require(default == "imv.desktop", "MIME changed")
        log = (self.out/"viewer.log").read_bytes()
        require(all(str(s).encode() not in log for s in [self.files, self.files.name, *NAMES])
                and b"Traceback" not in log, "private path or error in default log")
        self.record("preserved", hashes=self.hashes, default=default, log=digest(self.out/"viewer.log"))
        self.record("finished", status=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args()
    Open(args.evidence, args.development).run()
