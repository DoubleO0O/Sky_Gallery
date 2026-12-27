"""Verify the installed application after a real reboot, without external networking."""
from functools import partial
import json
import os
from pathlib import Path
import socket
import subprocess as sp

import arch_faults as lab
from bench_support import private_seat
from clipboard_check import copy_diagnostic
from gtk_journey import Journey, check, digest


def offline():
    links = json.loads(sp.check_output(["ip", "-j", "link", "show"]))
    check([link["ifname"] for link in links] == ["lo"] and "UP" in links[0]["flags"], "loopback only")
    check(not json.loads(sp.check_output(["ip", "-j", "route", "list"])), "unexpected routes")
    check(not json.loads(sp.check_output(["ip", "-j", "-6", "route", "list", "default"])), "IPv6 route")
    with socket.socket() as test:
        test.settimeout(.5)
        check(test.connect_ex(("192.0.2.1", 80)) != 0, "network is reachable")


class Rebooted(Journey):
    def retry(self, dialog):
        registry = self.app.registry
        check(dialog.retry.get_visible() and dialog.current == ("extra", "install"), "missing manual retry")
        requests = []
        previous, review = registry.perform, dialog.review
        # The transport is the same private loopback mirror as before shutdown.
        # The installed privileged helper resolves and verifies the signed plan.
        with lab.mirror(lab.INFO[3], 16, requests) as url:
            def reroute(plan):
                local = lab.make_plan(url)
                check(plan.fingerprint == local.fingerprint, "new retry plan")
                review(local)
            try:
                registry.perform = partial(previous, helper=lab.HELPER)
                dialog.review = reroute
                dialog.retry.emit("clicked")
                yield from self.wait(lambda: self.top("其他位图"), "retry review")
                confirmation = self.top("其他位图")
                yield from self.wait(confirmation.is_active, "review active")
                check(not requests and lab.count() == self.setup["start"], "unexpected automatic install")
                approve = confirmation.get_child().get_last_child().get_last_child()
                check(approve.get_label() == "下载并安装", "wrong action")
                approve.emit("clicked")
                yield from self.wait(lambda: not dialog.busy and dialog.is_active(), "signed retry", 90)
                check("已安装并通过实图验证" in dialog.message.get_text(), "retry failed")
            finally:
                registry.perform, dialog.review = previous, review
        offset = self.mark["bytes"]
        check(requests == [{"range": f"bytes={offset}-", "validator": '"original"', "offset": offset}],
              "unexpected restart offset "+repr(requests))
        self.record("manual-retry", requests=requests, offset=offset, total=len(lab.INFO[3]))

    def exercise(self):
        from gallery.app import Window
        from gallery import settings
        case = self.setup["case"]
        registry = self.app.registry
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending and registry.recovery
                             and not self.app.module_watch.active, "automatic startup reconciliation", 60)
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "offline photo")
        prefs = settings.read()
        check(prefs.get("mode") == "tab" and prefs["formats"] == ["png", "qoi"], "offline settings")
        outcome = registry.recovery
        expected = "retry" if case == 16 else "verified"
        check(outcome.key == "extra" and outcome.status == expected and outcome.stage == lab.CRASH[case]
              and outcome.action == "install" and not registry.journal_path.exists(), "automatic outcome")
        check(lab.count() == self.setup["start"]+int(case != 16) and not lab.LOCK.exists()
              and registry.state("extra") == ("未安装" if case == 16 else "启用"), "unexpected package state")
        self.record("offline-start", previous=self.setup["boot"], current=self.current_boot,
                    before=self.mark, build=self.setup["build"], verified_first_image=True,
                    interfaces=["lo"], status=expected, commits=lab.count()-self.setup["start"])
        yield from self.capture("offline")
        win.manage_modules()
        dialog = win.modules_window
        yield from self.wait(dialog.is_active, "module management")
        dialog.stack.set_visible_child_name("management")
        message = dialog.message.get_text()
        check(all(value in message for value in ("其他位图", outcome.stage, "M-RESTART", outcome.message)),
              "missing public code, stage or next step")
        check(dialog.retry.get_visible() == (case == 16), "offered duplicate install")
        copied = yield from copy_diagnostic(self, dialog, json.loads(outcome.diagnostic()))
        self.record("diagnostic", copied=copied, message=message, retry=dialog.retry.get_visible())
        yield from self.capture("recovery")
        if case == 16:
            yield from self.retry(dialog)
        dialog.close()
        yield from self.wait(win.is_active, "photo focus")
        yield from self.wait(lambda: not self.app.module_watch.active and registry.state("extra") == "启用",
                             "verification", 45)
        win.accept([lab.LIB/"modules/extra.qoi", self.paths[1]], exact=True)
        yield from self.wait(lambda: win.canvas.frame and not win.pending and win.view.current.suffix == ".qoi",
                             "extra after recovery")
        frame = win.canvas.frame
        check((frame.width, frame.height) == (96, 64) and
              max(abs(v-e) for v, e in zip(frame.pixel(48, 32)[:3], (41, 134, 211))) <= 5, "QOI pixels")
        yield from self.capture("extra")
        win.navigate(1)
        yield from self.wait(lambda: not win.pending and win.view.current == self.paths[1] and win.canvas.frame,
                             "sibling image")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[1]["rgba"])
              and all(digest(p) == ref["sha256"] for p, ref in zip(self.paths, self.refs)), "input changed")
        yield from self.capture("sibling")
        check(lab.count() == self.setup["start"]+1 and lab.installed() == lab.INFO[1]
              and not registry.journal_path.exists() and not lab.LOCK.exists(), "duplicate install")
        self.record("verified", images=lab.verify(), commits=lab.count()-self.setup["start"],
                    startup_replay=False, unchanged=True, journal=False, signed=True)
        win.close()
        self.finished = True


def verify(folder, setup, mark, current_boot):
    offline()
    seat = private_seat()
    check(os.getuid() == 1000 and folder.parent == Path.home()/"runs" and seat != folder, "test context")
    test = Rebooted(seat/"journey", True, profile=folder, initialize=False)
    test.setup, test.mark, test.current_boot = setup, mark, current_boot
    check(test.app.registry.journal_path.exists() and setup["boot"] != current_boot, "missing boot boundary")
    test.run()
