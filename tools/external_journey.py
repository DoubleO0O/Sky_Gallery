"""Check the installed helper's input allow-list and observe real external yay changes."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess as sp

from gtk_journey import check, digest
from system_journey import SystemChanges, package


MANAGER = "1364cf692b2596c7c2d898c8fda32c07de7e7e6dec89e79212a1ba907655cc28"
EXTRA = "sky-gallery-extra"
REPO = "gallery-lab"
HELPER = "/usr/lib/sky-gallery/package-helper"
INVALID = (("install", "missing-module"), ("remove", "NOT-AN-ID"), ("install", "extra not-a-module"),
           ("install", "extra;invalid"), ("install", "--help"), ("unknown", "extra"),
           ("update", "raster"), ("remove", "extra", "excess"), ("install",), ())


def inventory():
    listing = sp.check_output(["pacman", "-Q"], timeout=15)
    return hashlib.sha256(listing).hexdigest()


class External(SystemChanges):
    def __init__(self, directory, manager):
        super().__init__(directory)
        check(manager.is_absolute() and manager.resolve() == manager and manager.is_relative_to(Path.home()/"dev")
              and manager.name == "yay" and manager.is_file() and manager.stat().st_uid == os.getuid()
              and digest(manager) == MANAGER, "require audited guest-only manager")
        self.manager = manager
        self.tag = self.initial.split()[1]

    def guard(self):
        check(not Path("/var/lib/pacman/db.lck").exists(), "transaction in progress")
        check(sp.check_output(["pacman", "-Q", "sky-gallery"], text=True).strip() ==
              "sky-gallery "+self.tag, "core changed")
        plan = sp.check_output(["pacman", "-Sp", "--print-format", "%r|%n|%v", "--", REPO+"/"+EXTRA],
                               text=True, timeout=25)
        check(plan.strip() == "|".join((REPO, EXTRA, self.tag)), "only this test component can change")

    def invalid(self):
        self.guard()
        snapshot = inventory()
        sha = digest(Path(HELPER))
        results = []
        for args in INVALID:
            process = sp.run(["sudo", "-n", HELPER, *args], stdin=sp.DEVNULL, capture_output=True, timeout=12)
            check(process.returncode == 1 and process.stdout == b"M-INPUT\n" and process.stderr == b"",
                  "invalid request not refused")
            results.append([process.returncode, process.stdout.decode().strip()])
        after = inventory()
        check(snapshot == after and sha == digest(Path(HELPER)), "unexpected package transaction")
        self.record("refused", before=snapshot, after=after, results=results, helper=sha)

    def action(self, remove):
        self.guard()
        if remove:
            check(package() == self.initial and sp.check_output(
                ["pacman", "-Rp", "--print-format", "%n|%v", "--", EXTRA], text=True,
                timeout=25).strip() == EXTRA+"|"+self.tag, "unexpected removal plan")
            args = ["-R", "--noconfirm", "--", EXTRA]
        else:
            check(not package(), "unexpected existing package")
            args = ["-S", "--repo", "--noconfirm", "--", REPO+"/"+EXTRA]
        name = "remove" if remove else "install"
        with (self.folder/(name+".log")).open("xb") as log:
            with sp.Popen([self.manager, *args], stdin=sp.DEVNULL, stdout=log, stderr=sp.STDOUT) as cmd:
                yield from self.wait(lambda: cmd.poll() is not None, name, 120)
                check(cmd.returncode == 0, "yay "+name)
        self.record(name, status=cmd.returncode, observed=package(), log=digest(self.folder/(name+".log")))

    def exercise(self):
        from gallery.app import Window
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "initial pixels")
        win.manage_modules()
        panel = win.modules_window
        yield from self.wait(panel.is_active, "settings")
        panel.stack.set_visible_child_name("management")
        reg = self.app.registry
        yield from self.settle(lambda: reg.state("extra") == "启用")
        self.invalid()
        start = inventory()
        version = sp.check_output([self.manager, "--version"], text=True, timeout=15).strip()
        self.record("ready", manager=digest(self.manager), version=version, package=self.initial, packages=start)
        yield from self.action(True)
        yield from self.settle(lambda: reg.state("extra") == "未安装")
        check(not package() and "未安装" in panel.statuses["extra"].get_text()
              and reg.state("raster") == "启用" and "qoi" in reg.formats, "removal not detected")
        self.record("absent", state=reg.state("extra"), raster=reg.state("raster"), selected="qoi" in reg.formats)
        yield from self.capture("removed")
        yield from self.action(False)
        yield from self.settle(lambda: reg.state("extra") == "启用")
        check(package() == self.initial and "启用" in panel.statuses["extra"].get_text()
              and reg.verified["extra"] == self.tag and "qoi" in reg.formats and inventory() == start,
              "restore not detected")
        for key in ("raster", "extra"):
            reg.verify(key)
        yield from self.capture("restored")
        panel.close()
        yield from self.wait(win.is_active, "desktop")
        yield from self.key("Right")
        yield from self.wait(lambda: win.view.index == 1 and not win.pending and win.canvas.frame, "next picture")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[1]["rgba"])
              and all(digest(p) == r["sha256"] for p, r in zip(self.paths, self.refs)), "picture changed")
        self.record("checked", packages=inventory(), verified=reg.verified["extra"], selected="qoi" in reg.formats,
                    state=reg.state("extra"), raster=reg.state("raster"), images=["raster", "extra"],
                    originals=[digest(p) for p in self.paths])
        self.finished = True
        win.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--manager", required=True, type=Path)
    args = parser.parse_args()
    External(args.evidence, args.manager).run()