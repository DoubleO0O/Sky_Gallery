"""One new desktop process at each step in a signed, two-build package rehearsal."""
import argparse
from pathlib import Path
import os

from gtk_journey import Journey, check, digest


class Profile(Journey):
    def __init__(self, root, phase, attempt):
        self.phase = phase
        fresh = phase in ("core", "minimum")
        profile = root/("first" if fresh else "profile")
        super().__init__(root/attempt, installed=True, profile=profile, initialize=False)
        self.paths = [root/"sources"/ref["name"] for ref in self.refs]
        check(all(digest(p) == ref["sha256"] for p, ref in zip(self.paths, self.refs)), "source changed")

    def exercise(self):
        from gallery.app import Window
        from gallery import settings
        from gallery.formats import choices
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: win.is_active() and not win.pending, "initial content")
        reg = self.app.registry
        check(reg.inventory.managed, "not an installed package")
        if self.phase == "core":
            check(not reg.inventory.installed and not win.canvas.frame and not reg.active_formats,
                  "unexpected core codec")
            check(win.prompt.get_visible() and "PNG" in win.explanation.get_text()
                  and "常规图像" in win.explanation.get_text(), "unhelpful missing component")
            yield from self.capture("missing")
            # This process used Pillow only in the test sample generator.
            # A separate public desktop launch hides the dependency entirely.
            win.prompt.get_last_child().emit("clicked")
            yield from self.wait(lambda: win.modules_window and win.modules_window.is_active(), "manual entry")
            dialog = win.modules_window
            check(not dialog.selection, "unrequested selection")
            dialog.stack.set_visible_child_name("management")
            check(dialog.controls["raster"][1].get_label() == "安装"
                  and "未安装" in dialog.statuses["raster"].get_text(), "missing installation control")
            yield from self.capture("core")
            dialog.close()
            self.record("core-only", codec=False, manual=True, component="常规图像",
                        settings=bool(settings.read().get("formats")))
        else:
            yield from self.wait(lambda: win.canvas.frame and not win.pending, "regular photo")
            check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "incorrect photo")
            if self.phase == "minimum":
                check(set(reg.inventory.installed) == {"raster"} and reg.active_formats == choices(1)
                      and not reg.features, "minimal selection")
                self.record("minimal", formats=sorted(reg.active_formats), features=[])
            else:
                if self.phase == "original":
                    check(not settings.read().get("formats"), "not a fresh profile")
                    win.manage_modules()
                    yield from self.wait(lambda: win.modules_window and win.modules_window.is_active(), "settings")
                    dialog = win.modules_window
                    check(dialog.selection == choices(1) and not dialog.features, "unexpected initial settings")
                    dialog.dropdown.set_selected(0)
                    dialog.checkboxes["png"].set_active(True)
                    dialog.checkboxes["jpeg"].set_active(True)
                    dialog.stack.set_visible_child_name("management")
                    dialog.controls["library"][0].set_active(True)
                    yield from self.capture("first")
                    dialog.save.emit("clicked")
                    yield from self.wait(lambda: not dialog.get_visible() and not win.pending and win.canvas.frame,
                                         "first configuration", 50)
                    win.favorite_button.emit("clicked")
                    yield from self.wait(lambda: self.top("添加到本地图库"), "library consent")
                    self.top("添加到本地图库").get_child().get_last_child().get_last_child().emit("clicked")
                    yield from self.wait(lambda: win.library and win.library.active and win.library.active.favorite,
                                         "first favorite", 65)
                    win.library.rating.set_selected(3)
                    yield from self.wait(lambda: not win.library.jobs and win.library.active
                                         and win.library.active.rating == 3, "first rating")
                check(reg.formats == {"png", "jpeg"} and reg.features == {"library"}, "preference mismatch")
                if not win.left.get_visible():
                    win.show_library()
                yield from self.wait(lambda: win.library and win.library.active and not win.library.jobs,
                                     "library after package change")
                item = win.library.active
                check(item.path == self.paths[0] and item.favorite and item.rating == 3, "lost catalogue data")
                self.record("preserved", phase=self.phase, rating=item.rating, favorite=item.favorite,
                            formats=sorted(reg.formats), features=sorted(reg.features), process=os.getpid())
            yield from self.capture("photo")
        check(all(digest(p) == ref["sha256"] for p, ref in zip(self.paths, self.refs)), "changed after test")
        win.close()
        self.finished = True


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("phase", choices=("original", "rollback", "upgrade", "core", "minimum", "reinstall"))
    p.add_argument("attempt")
    options = p.parse_args()
    check(options.attempt.isalnum() and (options.root/"sources").is_dir(), "evidence scope")
    Profile(options.root.resolve(), options.phase, options.attempt).run()
