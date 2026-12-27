"""Display a live package failure on the installed GTK desktop before leaving its namespace."""
import json

from bench_support import private_seat
from clipboard_check import copy_diagnostic
from gtk_journey import Journey, check, digest


class Fault(Journey):
    def exercise(self):
        from gallery.app import Window
        from gallery.module_ui import size
        from gallery.transactions import Control

        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "baseline photo")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "wrong initial photo")
        win.manage_modules()
        dialog = win.modules_window
        yield from self.wait(dialog.is_active, "module management")
        dialog.stack.set_visible_child_name("management")
        dialog.current = ("extra", "install")
        dialog.control = Control()
        dialog.stage = self.stage
        dialog.set_busy(True)
        dialog.fail(self.failure)
        expected = self.diagnostic
        check(dialog.retry.get_visible() and dialog.copy.get_visible(), "missing diagnostic actions")
        check(json.loads(dialog.last_error) == expected, "different error after presentation")
        message = dialog.message.get_text()
        check(all(word in message for word in ("其他位图", self.stage, expected["code"], expected["next"])),
              "missing module, phase, code or remedy")
        values = expected["details"]
        if "short" in values:
            check(all(label+" "+size(values[key]) in message
                      for label, key in (("需要", "required"), ("可用", "free"), ("差", "short"))),
                  "missing capacity details")
        if "dependency" in values:
            check(values["dependency"] in message, "dependency not displayed")
        if "http" in values:
            check(f"HTTP {values['http']}" in message, "HTTP result not displayed")
        if self.failure.code == "M-LOADER":
            yield from self.wait(lambda: "故障" in dialog.statuses["extra"].get_text(), "fault indication")
            check(dialog.controls["extra"][1].get_label() == "修复", "repair action")
        copied = yield from copy_diagnostic(self, dialog, expected)
        yield from self.capture("diagnostic")
        dialog.close()
        yield from self.wait(win.is_active, "return from failure")
        win.navigate(1)
        yield from self.wait(lambda: not win.pending and win.canvas.frame and win.view.index == 1,
                             "sibling photo")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[1]["rgba"]) and
              all(digest(p) == ref["sha256"] for p, ref in zip(self.paths, self.refs)), "changed input")
        self.result = dict(copied=copied, message=message, sibling=True, originals=True)
        self.record("checked", **self.result)
        win.close()
        self.finished = True


def present(folder, failure, stage, info, diagnostic):
    private_seat()
    test = Fault(folder/"desktop", installed=True)
    test.failure, test.stage, test.diagnostic = failure, stage, diagnostic
    test.record("setup", source=info[0], version=info[1], package_sha256=info[4], installed=True)
    test.run()
    return test.result
