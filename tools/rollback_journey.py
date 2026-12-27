"""Refuse an explicit rollback after a real first install fails its image probe."""
import argparse
import json
import os
from pathlib import Path
import subprocess as sp

import arch_faults as lab
from auth_journey import Authorization
from clipboard_check import copy_diagnostic
from gtk_journey import check, digest
from system_journey import SystemChanges


class Rollback(Authorization):
    def prepare(self):
        from gallery.transactions import Control, Failure, resolve
        from gallery.modules import Registry

        lab.guard()
        check(self.folder.parent == Path(os.environ["GALLERY_RUN"]) and lab.isolated("mnt")
              and self.folder.is_relative_to(Path.home()/"runs") and not lab.LOCK.exists(),
              "dedicated private mount namespace required")
        lab.INFO = lab.package_info()
        self.version = lab.INFO[1]
        check(lab.installed() == self.version and lab.verify() == ["raster", "extra"], "initial installation")
        self.sample = lab.LIB/"modules/extra.qoi"
        self.original = digest(self.sample)
        self.start = lab.count()
        registry = Registry({})
        check(registry.inventory.managed and not registry.journal_path.exists(), "fresh profile")
        lab.make_plan(None)
        registry.perform(resolve("extra", "remove"), Control(), lambda *_: None, lab.HELPER)
        check(not lab.installed() and lab.verify(False) == ["raster"], "absent baseline")
        self.record("baseline", installed=False, sibling=True, source=lab.INFO[0], version=self.version,
                    package=lab.INFO[4], sample=self.original)
        steps = []

        def report(stage, *_):
            if not steps or steps[-1] != stage:
                steps.append(stage)
            if stage == "验证中":
                check(lab.installed() == self.version and digest(self.sample) == self.original, "package changed")
                self.bad = self.folder/"invalid.qoi"
                self.bad.write_bytes(b"invalid test image")
                lab.bind(self.bad, self.sample)
                check(self.sample.samefile(self.bad), "private sample")

        try:
            registry.perform(lab.make_plan(None), Control(), report, lab.HELPER)
        except Failure as error:
            check(error.code == "M-LOADER" and "安装中" in steps and steps[-1] == "验证中", error.code)
        else:
            raise AssertionError("invalid sample accepted")
        self.journal = registry.journal_path
        self.first = digest(self.journal)
        check(lab.count() == self.start+1 and registry.journal.read().previous == "", "first install")
        self.record("broken", code="M-LOADER", stages=steps, previous="", journal=self.first, installs=1)

    def exercise(self):
        from gallery.app import Window
        from gallery.modules import Registry
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "desktop")
        win = self.app.get_active_window()
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "first image")
        win.manage_modules()
        self.dialog = dialog = win.modules_window
        yield from self.wait(dialog.is_active, "settings")
        dialog.stack.set_visible_child_name("management")
        reg = self.app.registry
        yield from SystemChanges.settle(self, lambda: reg.recovery and reg.recovery.status == "broken")
        check(reg.state("extra") == "故障" and reg.state("raster") == "启用"
              and reg.recovery.version == self.version and dialog.controls["extra"][1].get_label() == "修复",
              "unavailable package")
        yield from self.capture("detected")
        dialog.controls["extra"][2].emit("clicked")
        yield from self.review("remove-denied")
        yield from self.challenge(False)
        yield from SystemChanges.settle(self, lambda: not dialog.busy)
        check(lab.installed() == self.version and lab.count() == self.start+1, "denial changed packages")
        copied = yield from copy_diagnostic(self, dialog, json.loads(dialog.last_error))
        text = dialog.message.get_text()
        survived = self.journal.is_file() and digest(self.journal) == self.first
        self.record("declined", copied=copied, message=text, journal_preserved=survived,
                    version=lab.installed(), state=reg.state("extra"), retry=dialog.retry.get_visible())
        yield from self.capture("residual")
        check(survived and Registry({}).reconcile().status == "broken", "lost original failure")
        check(copied["code"] == "M-AUTH" and copied["stage"] == "等待授权"
              and copied["details"] == {"recovery": "rollback-blocked"}
              and all(phrase in copied["next"] and phrase in text for phrase in ("回退未完成", "仍已安装", "修复", "重试"))
              and reg.state("extra") == "故障" and self.version in dialog.statuses["extra"].get_text()
              and dialog.retry.get_visible(), "missing residual or recovery information")
        check(self.sample.samefile(self.bad) and lab.isolated("mnt"), "wrong private sample")
        sp.run(["sudo", "-n", "umount", "--", self.sample], check=True, timeout=15)
        check(digest(self.sample) == self.original, "sample not restored")
        dialog.refresh.emit("clicked")
        yield from SystemChanges.settle(self, lambda: reg.state("extra") == "启用" and not self.journal.exists())
        check(lab.count() == self.start+1 and dialog.retry.get_visible(), "no automatic changes")
        dialog.retry.emit("clicked")
        yield from self.review("remove-retry")
        yield from self.challenge(True)
        check(not lab.installed() and lab.verify(False) == ["raster"] and "qoi" in reg.formats,
              "manual rollback")
        self.record("rolled-back", installed=False, raster=True, preferences=True, installs=lab.count()-self.start)
        yield from self.capture("absent")
        dialog.controls["extra"][1].emit("clicked")
        yield from self.review("install")
        yield from self.challenge(True)
        yield from SystemChanges.settle(self, lambda: reg.state("extra") == "启用")
        check(lab.installed() == self.version and lab.count() == self.start+2 and not self.journal.exists()
              and not lab.LOCK.exists() and digest(self.sample) == self.original, "final package")
        images = lab.verify()
        yield from self.capture("repaired")
        dialog.close()
        yield from self.wait(win.is_active, "viewer")
        yield from self.key("Right")
        yield from self.wait(lambda: win.view.index == 1 and win.canvas.frame and not win.pending, "second image")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[1]["rgba"])
              and all(digest(p) == e["sha256"] for p, e in zip(self.paths, self.refs)), "original images")
        self.record("preserved", hashes=[digest(p) for p in self.paths], images=images, installs=2,
                    sample=digest(self.sample), version=lab.installed(), journal=False)
        self.finished = True
        win.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--approval-fd", type=int, required=True)
    args = parser.parse_args()
    run = Rollback(args.evidence, args.approval_fd)
    run.prepare()
    run.authenticated_run()
