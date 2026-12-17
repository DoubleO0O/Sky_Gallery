"""Watch external pacman changes from the actual installed desktop in a test guest."""
import argparse
import os
from pathlib import Path
import subprocess as sp

from gtk_journey import Journey, check, digest


def package():
    return sp.run(["pacman", "-Q", "sky-gallery-extra"], capture_output=True, text=True).stdout.strip()


class SystemChanges(Journey):
    def __init__(self, directory):
        check(os.getenv("GALLERY_TEST_GUEST") == "dedicated" and os.getuid() == 1000
              and os.uname().nodename == "gallery-lab" and Path("/etc/gallery-pacman.conf").is_file()
              and sp.check_output(["systemd-detect-virt"], text=True).strip() == "qemu"
              and "SigLevel = Required TrustedOnly" in Path("/etc/pacman.conf").read_text()
              and not Path("/var/lib/pacman/db.lck").exists()
              and directory.resolve().is_relative_to(Path.home()/"runs"), "dedicated lab only")
        super().__init__(directory, True)
        self.initial = package()
        check(self.wayland and self.initial and self.app.registry.inventory.managed, "installed package required")

    def external(self, action, key):
        check((action, key) in (("-R", "sky-gallery-extra"), ("-S", "sky-gallery-extra"),
                                ("-S", "sky-gallery")), "unexpected package action")
        with sp.Popen(["sudo", "-n", "pacman", action, "--noconfirm", "--noprogressbar", "--", key],
                      stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.PIPE) as process:
            yield from self.wait(lambda: process.poll() is not None, "system package action", 100)
            check(not process.returncode, "external pacman failed")
        self.record("package", action=action, key=key)

    def settle(self, expectation):
        watch = self.app.module_watch
        yield from self.wait(lambda: not watch.timer and not watch.active and expectation(),
                             "application package state", 120)

    def exercise(self):
        from gallery.app import Window
        from gallery.formats import MODULES
        from gallery import settings
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "initial pixels")
        win.manage_modules()
        dialog = win.modules_window
        yield from self.wait(dialog.is_active, "settings focus")
        reg = self.app.registry
        dialog.stack.set_visible_child_name("management")
        yield from self.settle(lambda: reg.state("extra") == "启用")
        yield from self.external("-R", "sky-gallery-extra")
        yield from self.settle(lambda: reg.state("extra") == "未安装")
        check(not package() and not reg.available("extra") and "qoi" in reg.formats, "external removal")
        check(reg.state("raster") == "启用" and "未安装" in dialog.statuses["extra"].get_text(),
              "external change not visible")
        yield from self.capture("01-removed")
        dialog.stack.set_visible_child_name("formats")
        dialog.search.set_text(".qoi")
        yield from self.wait(lambda: not dialog.rows["png"].get_visible(), "filter")
        dialog.checkboxes["qoi"].set_active(False)
        dialog.checkboxes["qoi"].set_active(True)
        first = dialog.job
        dialog.begin("extra", "install")
        check(dialog.job is first and dialog.busy, "duplicate install")
        title = MODULES["extra"].title
        yield from self.wait(lambda: self.top(title) or not dialog.busy, "missing component review")
        review = self.top(title)
        check(review is not None, dialog.message.get_text())
        details = review.get_child().get_first_child().get_next_sibling().get_child()
        while not isinstance(details, self.Gtk.Label):
            details = details.get_first_child()
        text = details.get_text()
        check(all(label in text for label in ("管理员授权", "已缓存", "增量下载 0 B", "暂存", "openjpeg2",
                                              "python-pillow", "sky-gallery-extra", self.initial.split()[1])),
              "incomplete review details")
        yield from self.capture("02-review")
        review.close()
        yield from self.wait(lambda: dialog.is_active() and not dialog.busy, "cancel review")
        check("qoi" not in dialog.selection and not package(), "cancel should restore selection")
        dialog.checkboxes["png"].set_active(True)
        dialog.save.emit("clicked")
        yield from self.wait(lambda: not dialog.get_visible() or self.top(title), "save unrelated preferences", 100)
        check(not self.top(title) and not package() and "qoi" not in settings.read()["formats"],
              "unrelated apply installed a package")
        self.record("missing-review", duplicated=False, cancelled=True, installed=False)
        yield from self.external("-S", "sky-gallery-extra")
        yield from self.settle(lambda: reg.state("extra") == "启用")
        check(package() == self.initial and "qoi" not in reg.formats and reg.available("extra"),
              "external install lost preferences")
        reg.verify("extra")
        reg.verify("raster")
        win.manage_modules()
        dialog = win.modules_window
        yield from self.wait(dialog.is_active, "reopen settings")
        dialog.stack.set_visible_child_name("management")
        yield from self.capture("03-restored")
        before = reg.inventory.stamps["extra"]
        yield from self.external("-S", "sky-gallery-extra")
        yield from self.settle(lambda: reg.inventory.stamps["extra"] != before and reg.state("extra") == "启用")
        check(reg.verified["extra"] == self.initial.split()[1], "replacement not rechecked")
        self.record("same-version-replacement", reprobed=True, preference_unchanged=True)
        yield from self.external("-S", "sky-gallery")
        yield from self.settle(lambda: reg.state("extra") == "需重启")
        check(not dialog.stack.get_sensitive() and not dialog.save.get_sensitive(), "restart protection")
        yield from self.capture("04-restart")
        dialog.close()
        check(digest(self.paths[0]) == self.refs[0]["sha256"] and self.initial == package(), "sample or package")
        self.record("restart", displayed=reg.restart, files_intact=True)
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    SystemChanges(args.evidence).run()
