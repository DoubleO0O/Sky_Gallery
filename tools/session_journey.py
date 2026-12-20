"""Verify file handoff between two real logins of the *same* disposable account."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
import time

from bench_support import Process
from open_journey import surfaces
from peer_support import (DesktopTest, application, count_tabs, match, require, run,
                          screenshot_pixel, selected, wait)
from seat_input import Seat


MANAGER = "org.freedesktop.FileManager1"
HARBOR = "/usr/bin/sky-harbor"


def login(pid):
    return run("busctl", "--system", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
               "org.freedesktop.login1.Manager", "GetSessionByPID", "u", str(pid)).strip()


def owner():
    try:
        return run("busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                   "org.freedesktop.DBus", "GetNameOwner", "s", MANAGER, stderr=sp.DEVNULL).split('"')[1]
    except sp.CalledProcessError:
        return None


def holder(name):
    return int(run("busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                   "org.freedesktop.DBus", "GetConnectionUnixProcessID", "s", name).split()[1])


def surface(pid):
    return next((s for s in surfaces() if s["pid"] == pid), None)


def focus(pid):
    run("swaymsg", "-q", f"[pid={pid}] focus")
    wait(lambda: surface(pid) and surface(pid)["focused"], "keyboard focus")


class Sessions(DesktopTest):
    def foreign(self, key, command):
        require(os.getuid() == 1000 and run("id", "-un").strip() == "gallery"
                and run("systemd-detect-virt").strip() == "qemu" and command[0] in (HARBOR, self.viewer),
                "dedicated guest only")
        env = {k: self.env[k] for k in ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "WAYLAND_DISPLAY",
                                        "GTK_A11Y", "GDK_BACKEND", "GSK_RENDERER", "LC_ALL")}
        for k in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME"):
            folder = self.root/key/k
            folder.mkdir(mode=0o700, parents=True)
            env[k] = str(folder)
        return self.start(key, ["sudo", "-n", "systemd-run", "--wait", "--collect", "--quiet", "--pipe",
                                "--uid=gallery", "--property=PAMName=login", "--property=RuntimeMaxSec=120",
                                "/usr/bin/env", *(k+"="+v for k, v in env.items()), *command])

    def event(self, key, since=0, **values):
        self.gallery.read()
        return next((e for e in reversed(self.gallery.events) if e["event"] == key and e["ns"] >= since
                     and all(e.get(k) == v for k, v in values.items())), None)

    def picture(self, pid, index, label=None):
        node = surface(pid)
        if not node or node.get("name") != (label or self.paths[index].name)+" — Sky Gallery":
            return False
        r = node["rect"]
        return match(screenshot_pixel(r["x"]+r["width"]//2, r["y"]+r["height"]//2), self.rows[index]["rgb"])

    def handoff_frame(self, start, index):
        request = wait(lambda: self.event("request", start, index=index, count=2), "byte handoff request")
        wait(lambda: self.event("paint", request["ns"], index=index, count=2, number=request["number"]),
             "byte handoff paint")

    def byte_transfer(self, primary):
        with TemporaryDirectory(prefix="gallery-handoff-") as temporary:
            raw = Path(temporary)/os.fsdecode(b"02-\xff.jpg")
            literal = Path(temporary)/r"02-\xff.jpg"
            raw.write_bytes(self.paths[2].read_bytes())
            literal.write_bytes(self.paths[5].read_bytes())
            start = time.monotonic_ns()
            second = self.start("byte-gallery", [self.viewer, "--", raw, literal])
            require(second.wait(timeout=10) == 0, "byte argument invocation")
            self.handoff_frame(start, 0)
            wait(lambda: self.picture(primary, 2, r"02-\xff.jpg"), "byte filename")
            require(len(surfaces()) == 1 and surface(primary)["focused"], "handoff replaced viewer")
            self.capture("05-byte")
            start = time.monotonic_ns()
            self.seat.key("Right")
            self.handoff_frame(start, 1)
            wait(lambda: self.picture(primary, 5, r"02-\\xff.jpg"), "literal backslash")
            self.capture("06-literal")
            self.record("byte-open", reused=True, names=[os.fsencode(p.name).hex() for p in (raw, literal)],
                        hashes=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (raw, literal)])

    def present(self):
        empty = self.root/"empty"
        empty.mkdir()
        args = [HARBOR, "--file-manager", "--new-window", "--", str(empty)]
        require(not surfaces() and not owner(), "private bus and seat")
        foreign = self.foreign("other-harbor", args)
        remote = wait(owner, "foreign FileManager1")
        pid = holder(remote)
        require(Path(f"/proc/{pid}/exe").samefile(HARBOR) and Path(f"/proc/{pid}").stat().st_uid == os.getuid()
                and login(pid) != login(os.getpid()), "foreign login identity")
        other = wait(lambda: application(pid), "foreign Harbor")
        wait(lambda: count_tabs(other) == 1, "empty foreign tab")
        self.gallery = Process(["env", "GTK_A11Y=atspi", self.viewer, "--", self.paths[0], self.paths[1]],
                               self.log("viewer"))
        primary = self.gallery.proc.pid
        self.children.append(self.gallery.proc)
        wait(lambda: self.picture(primary, 0), "test picture")
        require(login(primary) == login(os.getpid()), "primary login")
        self.record("separate", same_uid=True, distinct_sessions=True, shared_bus=True, real_harbor=True)
        key = self.seat.key
        focus(primary)
        begin = time.monotonic_ns()
        key("ctrl", "j", pause=.65)
        reply = wait(lambda: self.event("reveal", begin), "foreign reveal decision", 10)
        time.sleep(.28)
        delivered = selected(other, False)[:1] == [self.paths[0].name]
        tabs = count_tabs(other)
        self.record("foreign-reveal", accepted=reply["accepted"], selected=delivered, tabs=tabs)
        self.capture("01-foreign")
        focus(pid)
        key("ctrl", "q", pause=.36)
        require(foreign.wait(timeout=10) == 0 and not owner(), "foreign logout")
        focus(primary)
        start = time.monotonic_ns()
        peer = self.foreign("other-gallery", [self.viewer, "--", str(self.paths[7])])
        other_pid = wait(lambda: next((n["pid"] for n in surfaces() if n["pid"] != primary), 0)
                         or (-1 if peer.poll() is not None else 0), "second Gallery decision")
        if other_pid > 0:
            wait(lambda: self.picture(other_pid, 7), "other image")
            require(login(other_pid) != login(primary), "second Gallery login")
        else:
            wait(lambda: self.picture(primary, 7), "remote forwarding")
        self.record("foreign-open", isolated=other_pid > 0, primary_intact=self.picture(primary, 0),
                    forwarded=bool(self.event("request", start)))
        self.capture("02-logins")
        if other_pid > 0:
            focus(other_pid)
            key("ctrl", "w")
            require(peer.wait(timeout=10) == 0, "other viewer logout")
        require(not delivered and tabs == 1 and reply["accepted"] is False, "revealed across login")
        require(other_pid > 0 and self.picture(primary, 0) and not self.event("request", start),
                "forwarded between logins")
        focus(primary)
        begin = time.monotonic_ns()
        key("ctrl", "j")
        wait(lambda: self.event("reveal", begin, accepted=False), "offline rejection")
        require(not owner() and self.picture(primary, 0), "activated an offline peer")
        self.capture("03-offline")
        self.record("offline", retained=True, started=False)
        interface = "io.github.DoubleO0O.SkyGallery.Open1"
        names = [line.split()[0] for line in run("busctl", "--user", "--no-legend", "--no-pager",
                                                "--acquired", "list").splitlines()
                 if line.startswith(interface+".s")]
        require(len(names) == 1 and holder(names[0]) == primary, "primary Gallery service")
        begin = time.monotonic_ns()
        raw = os.fsencode(self.paths[9])
        for arguments in (("Open", "as", "1", str(self.paths[9])),
                          ("OpenBytes", "ay", str(len(raw)), *map(str, raw))):
            response = run("sudo", "-n", "systemd-run", "--quiet", "--collect", "--wait", "--pipe",
                           "--uid=gallery", "--property=PAMName=login", "--property=RuntimeMaxSec=12",
                           "/usr/bin/busctl", "--address="+self.env["DBUS_SESSION_BUS_ADDRESS"],
                           "--auto-start=no", "call", names[0], "/io/github/DoubleO0O/SkyGallery/Open1",
                           interface, *arguments)
            require(response.strip() == "b false" and self.picture(primary, 0)
                    and not self.event("request", begin), "direct cross-login message")
        self.record("foreign-direct", rejected=True, retained=True, byte_rejected=True)
        second = self.start("same-gallery", [self.viewer, "--", str(self.paths[2]), str(self.paths[5])])
        require(second.wait(timeout=10) == 0, "second invocation")
        wait(lambda: self.picture(primary, 2), "same-login handoff")
        require(len(surfaces()) == 1, "unexpected extra viewer")
        key("Right")
        wait(lambda: self.picture(primary, 5), "second item")
        self.record("same-open", reused=True, second=5)
        for n in range(2):
            h = self.start(f"same-harbor-{n}", args)
            current = wait(owner, "local FileManager1")
            require(holder(current) == h.pid and login(h.pid) == login(primary)
                    and current != remote, "new same-login owner")
            local = wait(lambda: application(h.pid), "local Harbor")
            wait(lambda: count_tabs(local) == 1, "local initial folder")
            focus(primary)
            begin = time.monotonic_ns()
            key("ctrl", "j")
            wait(lambda: self.event("reveal", begin, accepted=True), "same-session reveal")
            wait(lambda: selected(local, False)[:1] == [self.paths[5].name], "local selected item")
            require(count_tabs(local) == 2 and self.picture(primary, 5), "local reveal results")
            self.capture(f"04-local-{n}")
            self.record("local-reveal", attempt=n+1, unique=True, selected=5, tabs=2)
            focus(h.pid)
            key("ctrl", "q", pause=.25)
            require(h.wait(timeout=10) == 0 and not owner(), "local Harbor stopped")
            remote = current
        focus(primary)
        self.byte_transfer(primary)
        key("ctrl", "w")
        require(self.gallery.proc.wait(timeout=8) == 0, "Gallery exit")
        self.unchanged()
        self.record("finished", preserved=30, status=0)

    def exercise(self):
        self.gallery = None
        try:
            with Seat() as self.seat:
                self.present()
        except BaseException:
            self.capture("unexpected")
            raise
        finally:
            if self.gallery:
                self.gallery.stopping.set()
                self.gallery.thread.join(timeout=3)
                os.close(self.gallery.fd)
                (self.out/"viewer.json").write_text(json.dumps(self.gallery.events))
            self.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--installed", action="store_true")
    options = parser.parse_args()
    Sessions(options.output, options.installed).exercise()
