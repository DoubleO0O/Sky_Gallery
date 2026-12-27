"""Operate the real GTK transfer controls against the disposable signed package."""
import argparse
from functools import partial
import json
from pathlib import Path

from bench_support import private_seat
from clipboard_check import copy_diagnostic
from gtk_journey import Journey, check, digest

import arch_faults as lab


class Transfer(Journey):
    def confirm(self):
        yield from self.wait(lambda: self.top("其他位图"), "confirmation")
        review = self.top("其他位图")
        yield from self.wait(review.is_active, "review active")
        proceed = review.get_child().get_last_child().get_last_child()
        check(proceed.get_label() == "下载并安装", "review")
        proceed.emit("clicked")
        yield from self.wait(self.dialog.is_active, "management focus")

    def transfer(self, mode, http):
        from gallery.transactions import Control
        dialog = self.dialog
        check(not dialog.busy and not dialog.registry.running, "already running")
        with lab.mirror(lab.INFO[3], mode, http) as url:
            # Keep the exact package, version, digest and signature from the real
            # index. Only the loopback transfer address differs from the mirror.
            plan = lab.make_plan(url)
            check(plan.download == len(lab.INFO[3]), "fresh network transfer required")
            dialog.current = ("extra", "install")
            dialog.control = Control()
            dialog.set_busy(True)
            dialog.review(plan)
            yield from self.confirm()
            if mode == 3:
                yield from self.wait(lambda: not dialog.busy, "server error")
                return
            yield from self.wait(lambda: dialog.pause.get_visible() and 0 < dialog.progress.get_fraction() < 1
                                 and "/秒" in dialog.message.get_text(), "live progress")
            label = dialog.message.get_text()
            check("剩余" in label and "下载中" in label and dialog.cancel.get_visible(), "download details")
            self.record("transfer-"+str(mode), label=label, fraction=dialog.progress.get_fraction())
            dialog.pause.emit("clicked")
            yield from self.wait(lambda: dialog.stage == "已暂停" and dialog.pause.get_label() == "继续",
                                 "pause received")
            paused = dialog.progress.get_fraction()
            yield from self.capture("paused-"+str(mode))
            check(dialog.progress.get_fraction() == paused and 0 < paused < 1, "pause ineffective")
            self.record("stable-"+str(mode), fraction=paused)
            if mode == 13:
                dialog.cancel.emit("clicked")
            else:
                dialog.pause.emit("clicked")
            yield from self.wait(lambda: not dialog.busy, "signed operation", 90)

    def error(self, code):
        dialog = self.dialog
        check(dialog.last_error and dialog.retry.get_visible(), "missing diagnostic")
        error = json.loads(dialog.last_error)
        check(error["code"] == code and error["module"] == "extra", "code or module")
        check(code in dialog.message.get_text(), "visible failure")
        copied = yield from copy_diagnostic(self, dialog, error)
        self.record(code.lower(), copied=copied, unchanged=lab.count() == self.start)
        check(lab.count() == self.start and lab.installed() == lab.INFO[1], "unexpected commit")
        yield from self.capture(code.lower())

    def exercise(self):
        from gallery.app import Window
        from gallery.transactions import Control
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "first frame")
        check(lab.installed() == lab.INFO[1] and not lab.LOCK.exists(), "initial version or package lock")
        self.start = lab.count()
        self.record("setup", installed=True, source=lab.INFO[0], version=lab.INFO[1],
                    package_sha256=lab.INFO[4], baseline=lab.verify())
        win.manage_modules()
        self.dialog = dialog = win.modules_window
        yield from self.wait(dialog.is_active, "module manager")
        dialog.stack.set_visible_child_name("management")
        stages = []
        barriers = []

        def observe(*_):
            if not dialog.busy:
                return
            if not stages or stages[-1] != dialog.stage:
                stages.append(dialog.stage)
            if dialog.stage == "安装中":
                barriers.append(dict(committed=dialog.control.committed,
                                     cancel_visible=dialog.cancel.get_visible(),
                                     explained="安全停止点" in dialog.message.get_text()))
                dialog.control.stop()
                check(not dialog.control.cancelled.is_set(), "unsafe stop")

        dialog.message.connect("notify::label", observe)
        # The installed helper still re-resolves and verifies everything. This
        # private test account invokes it with sudo. Polkit is exercised separately.
        registry = self.app.registry
        previous = registry.perform
        registry.perform = partial(previous, helper=lab.HELPER)
        try:
            yield from self.transfer(3, [])
            yield from self.error("M-SERVER")
            check(json.loads(dialog.last_error)["stage"] == "下载中", "server stage")
            dialog.retry.emit("clicked")
            yield from self.wait(lambda: self.top("其他位图"), "manual retry review")
            check(not dialog.last_error and not dialog.copy.get_visible(), "stale diagnosis")
            self.top("其他位图").close()
            yield from self.wait(lambda: dialog.is_active() and not dialog.busy, "review cancelled")
            yield from self.transfer(13, [])
            yield from self.error("M-CANCEL")
            requests = []
            stages.clear()
            yield from self.transfer(20, requests)
            check(not dialog.last_error and "通过实图验证" in dialog.message.get_text(),
                  "unverified installation")
            check(len(requests) == 2 and requests[-1]["offset"] > 0, "missing range continuation")
            check(stages[-1] == "验证中" and {"下载中", "已暂停", "校验中", "等待授权", "安装中"}.issubset(stages),
                  "missing visible phase")
            check(barriers and all(b["committed"] and not b["cancel_visible"] and b["explained"]
                                   for b in barriers), "unprotected commit")
            previous_message = dialog.message.get_text()
            dialog.progress_changed(Control(), "下载中", 1, 1)
            check(dialog.message.get_text() == previous_message, "late progress")
            check(lab.count() == self.start+1 and lab.installed() == lab.INFO[1], "commit count")
            self.record("verified", stages=stages, barriers=barriers, requests=requests, installs=1,
                        samples=lab.verify(), original=digest(self.paths[0]))
            yield from self.capture("signed")
        finally:
            registry.perform = previous
        dialog.close()
        yield from self.wait(win.is_active, "focus returned")
        win.navigate(1)
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "next image")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[1]["rgba"])
              and digest(self.paths[0]) == self.refs[0]["sha256"], "original or next image")
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    private_seat()
    lab.guard()
    lab.INFO = lab.package_info()
    Transfer(args.evidence, installed=True).run()
