"""Drive the installed Mirror KMS session, without a host window or nested compositor."""
import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess as sp
import time

from PIL import Image

from bench_support import Process
from peer_support import (Atspi, application, count_tabs, identify_clients, input_fixture, match, nodes, require,
                          run, selected, wait)


class Login:
    def __init__(self, again):
        self.root = Path(os.environ["GALLERY_RUN"])
        runtime = Path(os.environ["XDG_RUNTIME_DIR"])
        require(os.uname().nodename == "gallery-lab" and os.getuid() == 1000
                and os.environ.get("GALLERY_TEST_GUEST") == "dedicated" and "SWAYSOCK" not in os.environ
                and not os.getenv("WAYLAND_DISPLAY") and self.root.resolve().parent == Path.home()/"runs"
                and runtime.parent == Path("/run/user/1000") and runtime.name.startswith("gallery-kms.")
                and runtime.resolve() == runtime and runtime.stat().st_uid == os.getuid()
                and runtime.stat().st_mode & 0o7777 == 0o700, "dedicated KMS runtime")
        self.out = self.root/"journey"
        self.out.mkdir(mode=0o700)
        identify_clients(self.out, "before")
        self.runtime = runtime
        self.again = again
        self.session = Path(os.environ["XDG_CONFIG_HOME"])/"sky-mirror/session-kms.json"
        require(self.session.is_file() == again, "wrong profile")
        self.browsing = Path(os.environ["XDG_STATE_HOME"])/"sky-gallery/resume/browsing.json"
        self.previous = Path(os.environ["XDG_CONFIG_HOME"]).parent.parent
        require(self.previous.resolve().parent == self.root.parent and self.browsing.is_file() == again,
                "unexpected browsing profile")
        self.medium = Path(os.environ["GALLERY_TEST_VOLUME"]) if os.environ.get("GALLERY_TEST_VOLUME") else None
        if self.medium:
            require(self.medium.parent == Path("/run/sg-test-stick") and self.medium.resolve() == self.medium
                    and self.medium.name.startswith("usb-real-kms-") and self.medium.is_dir() != again
                    and os.path.ismount(self.medium.parent) != again, "private removable medium")
        self.events, self.processes, self.logs, self.viewers = [], [], [], []
        self.keys = self.mirror = None
        self.record("setup", source=Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(),
                    again=again, removable=bool(self.medium), session=run("loginctl", "show-session", "self", "-p", "Id", "--value").strip(),
                    previous=self.hash_session() if again else None)

    def hash_session(self):
        return hashlib.sha256(self.session.read_bytes()).hexdigest()

    def log(self, name):
        stream = (self.out/(name+".log")).open("xb")
        self.logs.append(stream)
        return stream

    def start(self, name, command, **kwargs):
        child = sp.Popen(command, stderr=self.log(name), **kwargs)
        self.processes.append(child)
        return child

    def record(self, event, **kwargs):
        self.events.append(dict(event=event, ns=time.monotonic_ns(), **kwargs))
        (self.out/"events.json").write_text(json.dumps(self.events, ensure_ascii=False, indent=2))
        print(json.dumps(self.events[-1], ensure_ascii=False), flush=True)

    def key(self, name, delay=.35):
        require(self.mirror.poll() is None and self.keys.poll() is None, "seat inactive")
        sent = time.monotonic_ns()
        self.keys.stdin.write(name+"\n")
        self.keys.stdin.flush()
        require(self.keys.stdout.readline().strip() == name, "input receipt")
        self.record("key", action=name, sent=sent)
        time.sleep(delay)

    def capture(self, name):
        require(self.mirror.poll() is None and Path("/sys/class/tty/tty0/active").read_text().strip() == "tty8",
                "active KMS only")
        time.sleep(.35)
        data = sp.check_output(["sudo", "-n", "/usr/bin/ffmpeg", "-nostdin", "-hide_banner", "-loglevel",
                                "error", "-f", "kmsgrab", "-device", "/dev/dri/card0", "-i", "-",
                                "-vf", "hwdownload,format=bgr0,format=rgb24", "-frames:v", "1",
                                "-c:v", "png", "-f", "image2pipe", "pipe:1"], timeout=8)
        with Image.open(BytesIO(data)) as image:
            require(image.format == "PNG" and image.size == (1280, 800), "framebuffer geometry")
            pixels = [image.convert("RGB").getpixel((x, y))
                      for x, y in ((320, 200), (960, 200), (320, 600), (960, 600))]
        (self.out/(name+".png")).write_bytes(data)
        self.record(name, screenshot=hashlib.sha256(data).hexdigest(), pixels=pixels)
        return pixels

    def login(self):
        log = self.out/"mirror.log"
        mirror = self.log("mirror")
        self.mirror = sp.Popen(["/usr/bin/sky-mirror", "--session"], stdout=mirror, stderr=mirror)
        self.processes.append(self.mirror)

        def ready():
            require(self.mirror.poll() is None, "Mirror exited before startup")
            return "独立会话已初始化" in log.read_text()
        wait(ready, "DRM first frame", 16)
        sockets = [p for p in self.runtime.glob("sky-mirror-*") if p.is_socket()]
        require(len(sockets) == 1 and re.fullmatch("sky-mirror-[0-9]+", sockets[0].name), "private socket")
        os.environ["WAYLAND_DISPLAY"] = sockets[0].name
        run("dbus-update-activation-environment", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME",
            "XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "GDK_BACKEND", "GSK_RENDERER")
        info = run("wayland-info", stderr=sp.DEVNULL)
        (self.out/"protocols.txt").write_text(info)
        require("sky-mirror-kms-0" in info and "wl_seat" in info and "xdg_wm_base" in info, "KMS protocol")
        self.keys = self.start("keyboard", ["sudo", "-n", "/usr/bin/python3", "-IB",
                                          Path(__file__).with_name("kms_keys.py").resolve()],
                               stdin=sp.PIPE, stdout=sp.PIPE, text=True)
        require(self.keys.stdout.readline().strip() == "ready", "keyboard on tty8")
        self.record("kms", drm=True, private_socket=True, width=1280, height=800)
        background = self.capture("01-desktop")
        if self.again:
            text = log.read_text()
            require("已恢复会话" in text and "保留活动窗口=0" in text and "Assigned window" not in text,
                    "unexpected application restoration")
            require(background == [(15, 17, 23)]*4, "restored private pixels")
            self.record("empty-layout", mapped=0, relaunched=False, restored_cards=False)

    def work(self):
        self.paths, self.rows = input_fixture(self.root/"photos")
        (self.out/"fixtures.json").write_text(json.dumps(self.rows, indent=2))
        preferences = Path(os.environ["XDG_CONFIG_HOME"])/"sky-gallery"
        preferences.mkdir(mode=0o700, exist_ok=True)
        with (preferences/"settings.json").open("x") as prefs:
            json.dump({"mode": "tab"}, prefs)
        self.key("grid", delay=.45)
        self.start_harbor(self.paths[0].parent)
        self.capture("02-harbor")
        self.viewer(0, 1)
        self.verify("03-visible", 0)
        self.key("next")
        self.verify("04-next", 1)
        self.key("previous")
        self.verify("05-previous", 0)
        self.key("reveal")
        wait(lambda: selected(self.harbor, False)[:1] == [self.paths[0].name], "Harbor location row")
        self.record("located", index=0)
        self.capture("06-located")
        self.cards()
        self.save()

    def start_harbor(self, folder):
        manager = self.start("manager", ["/usr/bin/sky-harbor", "--file-manager", "--new-window", "--",
                                        str(folder)], stdout=sp.DEVNULL)
        self.harbor = wait(lambda: application(manager.pid), "real file manager", 12)
        wait(lambda: count_tabs(self.harbor) == 1, "folder ready")

    def viewer(self, i, j):
        command = ["/usr/bin/sky-gallery", "--", self.paths[i], self.paths[j]]
        proc = Process(command, self.log(f"gallery-{len(self.viewers)}"))
        self.viewers.append(proc)
        self.processes.append(proc.proc)
        self.active = proc

        def first():
            proc.read()
            return any(e["event"] == "paint" and e["index"] == 0 and e["count"] == 2 for e in proc.events)
        wait(first, "first installed picture", 15)
        self.record("launched", generation=len(self.viewers), index=i)

    def verify(self, name, index, slot=1):
        pixels = self.capture(name)
        require(match(pixels[slot], self.rows[index]["rgb"]), "KMS pixel "+name)
        self.active.read()
        self.record("visible", index=index, slot=slot)

    def cards(self):
        self.key("second")
        self.key("close-view")
        require(self.active.proc.wait(timeout=8) == 0, "close Gallery")
        self.viewer(6, 7)
        self.verify("07-reopened", 6)
        self.key("next")
        self.verify("08-reopened-next", 7)
        self.record("rebound", stage=2)
        other = self.paths[8]
        if self.medium:
            require(self.medium.stat().st_uid == os.getuid() and not list(self.medium.iterdir()),
                    "new test mount required")
            other = self.medium/"外接照片.jpg"
            with other.open("xb") as target:
                target.write(self.paths[8].read_bytes())
            require(hashlib.sha256(other.read_bytes()).hexdigest() == self.rows[8]["sha256"], "USB copy")
        tab = self.start("new-tab", ["/usr/bin/sky-gallery", "--", other, self.paths[9]],
                         stdout=sp.DEVNULL)
        require(tab.wait(timeout=9) == 0, "other tab launch")
        self.verify("08-tab", 8)
        self.key("next-tab")
        self.verify("08-back", 7)
        self.key("new-window", delay=.9)
        second = self.start("additional", ["/usr/bin/sky-gallery", "--", self.paths[10], self.paths[11]],
                            stdout=sp.DEVNULL)
        require(second.wait(timeout=9) == 0, "second window launch")
        self.verify("09-added", 10, 2)
        self.key("stack", delay=.7)
        self.verify("10-stack", 10)
        self.key("next-card", delay=.7)
        self.verify("11-exposed", 7)
        self.key("previous")
        self.verify("12-received", 6)
        self.key("previous-card", delay=.7)
        self.verify("13-returned", 10)
        self.key("next")
        self.verify("14-front", 11)
        self.key("next-card", delay=.7)
        self.verify("15-retained", 6)
        self.record("cards", first=6, other=11, selected=6)
        require(all(hashlib.sha256(p.read_bytes()).hexdigest() == row["sha256"]
                    for p, row in zip(self.paths, self.rows)), "changed fixture")
        self.record("preserved", count=30)

    def counter(self, name):
        self.active.read()
        return next((e for e in self.active.events if e["event"] == name), None)

    def has_label(self, text):
        app = application(self.active.proc.pid)
        return bool(app and any(text in (n.get_name() or "") for n in nodes(app)))

    def confirm(self, action, caption, scene):
        self.key(action, delay=.7)
        wait(lambda: self.has_label(caption), "visible consent prompt")
        self.capture(scene)
        self.key("tab")
        self.key("accept", delay=.9)

    def save(self):
        require(not self.browsing.exists(), "unexpected automatic persistence")
        self.confirm("save-session", "保存到本机", "16-consent")
        receipt = wait(lambda: self.counter("session_saved"), "persist opt-in")
        data = json.loads(self.browsing.read_bytes())
        require(receipt["windows"] == len(data["windows"]) == 2 and receipt["items"] == 6
                and [len(g["tabs"]) for g in data["windows"]] == [2, 1]
                and [g["active"] for g in data["windows"]] == [0, 0]
                and [t["index"] for g in data["windows"] for t in g["tabs"]] == [0, 0, 1]
                and self.browsing.stat().st_mode & 0o777 == 0o600, "saved tab state")
        self.record("opted-in", digest=hashlib.sha256(self.browsing.read_bytes()).hexdigest(),
                    tabs=[2, 1], positions=[0, 0, 1])
        self.key("second")
        self.verify("17-saved", 6)

    def resume(self):
        previous = self.previous/"journey"
        self.rows = json.loads((previous/"fixtures.json").read_text())
        (self.out/"fixtures.json").write_bytes((previous/"fixtures.json").read_bytes())
        record = hashlib.sha256(self.browsing.read_bytes()).hexdigest()
        self.start_harbor(self.previous/"photos"/"西 院")
        self.capture("02-harbor")
        proc = Process(["/usr/bin/sky-gallery"], self.log("gallery-0"))
        self.viewers.append(proc)
        self.processes.append(proc.proc)
        self.active = proc
        wait(lambda: self.counter("widgets"), "empty viewer", 12)
        empty = self.capture("03-empty")
        require(not self.counter("request") and not self.counter("session_restored")
                and not any(match(empty[1], row["rgb"]) for row in self.rows), "opened before user consent")
        self.record("unopened", digest=record, requests=0)
        self.confirm("restore-session", "继续浏览", "04-consent")
        receipt = wait(lambda: self.counter("session_restored"), "resume after consent", 12)
        require(receipt["windows"] == 2 and receipt["tabs"] == 3
                and receipt["unavailable"] == int(bool(self.medium)), "wrong session")
        wait(lambda: (self.active.read() or sum(e["event"] == "paint" for e in self.active.events)) >= 2,
             "two window contents", 12)
        pixels = self.capture("05-resumed")
        require(match(pixels[1], self.rows[6]["rgb"]) and match(pixels[2], self.rows[11]["rgb"]),
                "restored picture positions")
        self.record("continued", windows=2, tabs=3, active=[6, 11], stacked=False)
        self.key("second")
        self.key("next-tab")
        if self.medium:
            wait(lambda: self.has_label("SG-OFFLINE"), "offline indication")
            pixels = self.capture("06-offline")
            require(not match(pixels[1], self.rows[8]["rgb"]), "offline photo appeared")
            self.record("offline", message="SG-OFFLINE", displayed=False)
        else:
            self.verify("06-tab", 8)
        self.key("next")
        self.verify("07-next", 9)
        self.key("next-tab")
        self.verify("08-retained", 6)
        self.key("third")
        self.key("stack", delay=.65)
        self.verify("09-user-stack", 11)
        self.key("next-card", delay=.65)
        self.verify("10-user-visible", 6)
        require(hashlib.sha256(self.browsing.read_bytes()).hexdigest() == record, "record changed")
        self.record("manual-placement", explicit=True, visible=6, other=11)

    def finish(self):
        # Poll the actual children immediately before the final key. The first
        # viewer and both secondary launches have already exited on login one.
        before = [child.poll() for child in self.processes]
        expected = [None]*4 if self.again else [None, None, None, 0, None, 0, 0]
        require(before == expected, "client exited before logout")
        self.record("logout-ready", processes=before)
        self.key("exit-seat")
        require(self.mirror.wait(timeout=10) == 0 and self.session.is_file(), "normal session exit")
        self.keys.stdin.close()
        # A timeout reaches the failure cleanup below, never a logout receipt.
        exits = [child.wait(timeout=8) for child in self.processes]
        (self.out/"saved.json").write_bytes(self.session.read_bytes())
        self.record("logout", saved=self.hash_session(), status=0, exits=exits)
        identify_clients(self.out, "after")

    def run(self):
        try:
            self.login()
            Atspi.set_timeout(500, 1400)
            Atspi.init()
            if not self.again:
                self.work()
            else:
                self.resume()
            self.finish()
        finally:
            if self.keys and self.keys.stdin:
                self.keys.stdin.close()
            for n, proc in enumerate(self.viewers):
                proc.stopping.set()
                proc.thread.join(timeout=3)
                os.close(proc.fd)
                (self.out/f"viewer-{n}.json").write_text(json.dumps(proc.events))
            for child in reversed(self.processes):
                if child.poll() is None:
                    try:
                        child.wait(timeout=1)
                    except sp.TimeoutExpired:
                        child.terminate()
                        child.wait(timeout=8)
            (self.out/"exits.json").write_text(json.dumps([c.returncode for c in self.processes]))
            for log in self.logs:
                log.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--again", action="store_true")
    Login(parser.parse_args().again).run()
