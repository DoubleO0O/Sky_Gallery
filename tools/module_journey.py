"""Exercise module settings, per-user selection, resource release and draft guards."""
import argparse
from pathlib import Path

from gtk_journey import Journey, check, digest


class ModuleJourney(Journey):
    def manage(self):
        self.win.manage_modules()
        self.dialog = dialog = self.win.modules_window
        yield from self.wait(dialog.is_active, "settings focus")
        check(not dialog.busy, "unexpected transaction")

    def apply(self):
        self.dialog.save.emit("clicked")
        yield from self.wait(lambda: not self.dialog.get_visible() or bool(self.dialog.last_error),
                             "save selection", 80)
        check(not self.dialog.last_error, self.dialog.message.get_text())
        yield from self.wait(lambda: not self.win.pending and self.win.canvas.frame, "viewer restored")
        check(self.win.canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "viewer pixels")

    def exercise(self):
        from gallery import settings
        from gallery.app import Window
        from gallery.edits import Edit
        from gallery.formats import MODULES, choices
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "first window")
        self.win = win = self.app.get_active_window()
        yield from self.wait(lambda: win.canvas.frame and not win.pending, "first picture")
        reg = self.app.registry
        yield from self.manage()
        dialog = self.dialog
        check(dialog.selection == choices(5) and "video" not in dialog.features, "initial preference")
        for level in (2, 4, 1, 5, 3, 5):
            dialog.dropdown.set_selected(level)
            check(dialog.selection == choices(level), "cumulative level")
        dialog.search.set_text(".jp2")
        yield from self.wait(lambda: not dialog.rows["jpeg"].get_visible(), "filter by extension")
        check([k for k, row in dialog.rows.items() if row.get_visible()] == ["jp2"], "suffix filter")
        dialog.checkboxes["jp2"].set_active(False)
        check(dialog.dropdown.get_selected() == 6, "custom format selection")
        yield from self.capture("01-custom")
        dialog.search.set_text("")
        dialog.dropdown.set_selected(0)
        dialog.save.emit("clicked")
        warning = "不启用任何图片格式？"
        yield from self.wait(lambda: self.top(warning), "zero format warning")
        yield from self.capture("02-empty")
        self.top(warning).close()
        yield from self.wait(dialog.is_active, "return to settings")
        check(reg.formats == choices(5), "zero format selection escaped the page")
        dialog.dropdown.set_selected(5)
        dialog.stack.set_visible_child_name("management")
        dialog.controls["extra"][0].set_active(False)
        check(not any(f.key in dialog.selection for f in MODULES["extra"].formats), "not deselected")
        dialog.close()
        yield from self.wait(win.is_active, "dismiss")
        check(reg.formats == choices(5) and "previous_formats" not in self.app.prefs, "dismiss changed preferences")
        self.record("format-search-levels-cancel", levels=5, video=False, retained=True)
        yield from self.manage()
        dialog = self.dialog
        dialog.checkboxes["jp2"].set_active(False)
        dialog.stack.set_visible_child_name("management")
        dialog.controls["extra"][0].set_active(False)
        dialog.controls["library"][0].set_active(False)
        if not reg.inventory.source:
            yield from self.wait(lambda: not self.app.module_watch.active and not self.app.module_watch.timer,
                                 "initial sample verification", 100)
            check(not reg.problems and all(reg.state(k) == "启用" for k in MODULES if k != "video"),
                  "unverified component")
        yield from self.apply()
        check(reg.state("extra") == "已安装停用" and reg.state("library") == "已安装停用", "stopped state")
        check(reg.inventory.available("extra") and reg.enabled("editor"), "shared dependency damaged")
        check(reg.gate(Path("preview.qoi")) == "SG-MODULE" and reg.gate(Path("preview.png")) is None,
              "disabled sibling gate")
        check(not win.library, "library resources survived disable")
        saved = settings.read()
        check("jp2" not in saved["previous_formats"]["extra"] and "qoi" in saved["previous_formats"]["extra"],
              "group preference")
        self.record("disabled", sibling=True, saved_subset=saved["previous_formats"]["extra"])
        yield from self.manage()
        dialog = self.dialog
        dialog.stack.set_visible_child_name("management")
        yield from self.capture("03-disabled")
        dialog.controls["extra"][0].set_active(True)
        dialog.controls["library"][0].set_active(True)
        check(dialog.selection == choices(5)-{"jp2"}, "restored format subset")
        yield from self.apply()
        check(reg.state("extra") == "启用" and reg.enabled("library"), "re-enable")
        check("jp2" not in settings.read()["formats"], "persist exact subset")
        self.record("enabled", verified=True, subset=True)
        win.editor.show()
        win.editor.apply(Edit("rotate", (90,)))
        yield from self.wait(lambda: win.view.edits and not win.editor.busy, "create draft")
        edited = win.canvas.frame.rgba
        other = Window(self.app, self.paths[1:])
        other.present()
        yield from self.wait(lambda: other.canvas.frame and other.is_active(), "other window")
        other.manage_modules()
        dialog = other.modules_window
        yield from self.wait(dialog.is_active, "other settings")
        win.manage_modules()
        check(self.top("格式与组件") is dialog, "duplicate settings window")
        dialog.stack.set_visible_child_name("management")
        dialog.controls["extra"][2].emit("clicked")
        check(not dialog.busy and "草稿" in dialog.message.get_text() and not self.app.registry.running,
              "uninstall did not protect the other window")
        dialog.save.emit("clicked")
        check("草稿" in dialog.message.get_text() and not dialog.busy, "apply during draft")
        yield from self.capture("04-protect")
        dialog.close()
        other.close()
        check(win.view.edits and win.canvas.frame.rgba == edited, "draft changed by module management")
        self.record("draft-in-other-window", blocked=True, single_dialog=True)
        win.editor.history(False)
        yield from self.wait(lambda: not win.editor.busy and not win.view.edits, "undo")
        check(digest(self.paths[0]) == self.refs[0]["sha256"], "original changed")
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    ModuleJourney(args.evidence, args.installed).run()
