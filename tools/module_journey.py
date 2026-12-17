"""Exercise module settings, per-user selection, resource release and draft guards."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from gtk_journey import Journey, check, digest


def paired_picture(path):
    from PIL import Image
    first, second = [Image.new("RGB", (96, 64), color) for color in ((172, 76, 4), (4, 82, 172))]
    if path.suffix == ".avif":
        with tempfile.TemporaryDirectory() as temp:
            left, right = Path(temp)/"first.png", Path(temp)/"second.png"
            first.save(left)
            second.save(right)
            subprocess.run(["avifenc", "-s", "9", "-j", "1", "-l", "--timescale", "1000",
                            "--repetition-count", "2", "--duration", "2500", left, "--duration", "2500", right, path],
                           check=True, timeout=30, stdout=subprocess.DEVNULL)
    else:
        first.save(path, save_all=True, append_images=[second], duration=2500, lossless=True, loop=1)


def batch_variant(path, key, ordinary):
    from gallery.storage import batch_plan, process_batch
    rows = batch_plan([path], path.parent, "saved-"+key+"-", extension="png")
    denied, = process_batch(rows, "export", allowed={ordinary})
    check(denied.status == "失败" and not rows[0].target.exists(), "disabled variant exported")
    saved, = process_batch(rows, "export", allowed={key})
    check(saved.status == "成功", "enabled variant export")
    return denied.code, saved.row.target


class ModuleJourney(Journey):
    def check_variants(self):
        from PIL import Image
        from gallery.formats import FORMATS, MODULES
        win = self.win
        reg = win.app.registry
        formats = [("png", "png", "apng"), ("webp", "webp", "webp-motion"), ("tif", "tiff", "tiff-pages")]
        if reg.inventory.managed or ".avif" in Image.registered_extensions():
            yield from self.manage()
            self.dialog.checkboxes["avif"].set_active(True)
            yield from self.apply()
            formats.append(("avif", "avif", "avif-motion"))
        for suffix, sibling, key in formats:
            path = self.folder/("pair."+suffix)
            fmt = FORMATS[key]
            previous = reg.formats.copy()
            check(sibling in previous and key not in previous, "need one active sibling")
            paired_picture(path)
            before = digest(path)
            win.accept([path], exact=True)
            yield from self.wait(lambda: not win.pending and win.view.current == path, "open "+suffix)
            prompt = win.explanation.get_text()
            yield from self.wait(win.prompt.get_mapped, "variant guidance")
            check(not win.canvas.frame and fmt.name in prompt
                  and MODULES[fmt.module].title in prompt and win.format_button.get_mapped(),
                  "incorrect format help "+prompt)
            for cache in (win.app.cache, win.app.thumb_cache):
                with cache.lock:
                    check(not any(k[0] == str(path) for k in cache.items), "disabled frame cached")
            yield from self.capture("disabled-"+key)
            win.format_button.emit("clicked")
            dialog = win.modules_window
            yield from self.wait(lambda: dialog.get_mapped() and not dialog.rows["jpeg"].get_visible(),
                                 "open filtered format list")
            matches = [k for k, row in dialog.rows.items() if row.get_visible()]
            check(matches == [key] and dialog.checkboxes[key].get_mapped()
                  and not dialog.checkboxes[key].get_active() and reg.formats == previous and not dialog.busy,
                  "partial choice, unintended install, or filter mismatch")
            yield from self.capture("select-"+key)
            dialog.checkboxes[key].set_active(True)
            dialog.save.emit("clicked")
            yield from self.wait(lambda: bool(dialog.last_error)
                                 or (not dialog.get_visible() and not win.pending and win.canvas.frame),
                                 "load enabled variant", 80)
            check(not dialog.last_error, dialog.message.get_text())
            win.pause_motion()
            check(reg.formats == previous | {key} and win.view.part == 0 and win.canvas.frame.info["parts"] == 2
                  and win.canvas.frame.pixel(16, 36) == (172, 76, 4, 255), "first part or other choices")
            win.playback.step(1)
            yield from self.wait(lambda: win.view.part == 1 and not win.pending, "second part")
            check(win.canvas.frame.pixel(16, 36) == (4, 82, 172, 255), "second part")
            task = win.app.io.submit(batch_variant, path, key, sibling)
            yield from self.wait(task.done, "batch variant")
            refusal, copy = task.result()
            with Image.open(copy) as result:
                check(result.size == (96, 64) and result.convert("RGB").getpixel((16, 36)) == (172, 76, 4),
                      "wrong batch pixels")
            check(digest(path) == before, "input changed")
            self.record("choice-"+key, prompt=prompt, row=matches, before=sorted(previous),
                        after=sorted(reg.formats), source=before, exported=digest(copy), filename=copy.name,
                        refusal=refusal, visited=[0, 1])
        win.accept(self.paths, exact=True)
        yield from self.wait(lambda: not win.pending and win.canvas.frame and win.view.current == self.paths[0],
                             "return to original")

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

    def check_catalogue(self, reg):
        from gallery.formats import CORE_DEPENDENCIES, MODULES, choices, plan_modules
        from gallery.transactions import resolve
        from PIL import Image
        dialog = self.dialog
        dialog.stack.set_visible_child_name("installation")
        details = dialog.install_details
        check(all(row.get_selectable() for row in details.values()), "copy package names")
        core = details["core"].get_text()
        check(all(dep in core for dep in CORE_DEPENDENCIES) and len(CORE_DEPENDENCIES) == 11,
              "core dependencies not listed")
        check("polkit" in details["manual"].get_text() and "pacman -U" in details["manual"].get_text()
              and "sky-gallery-raster" in details["steps"].get_text(), "manual installation")
        for key, entry in MODULES.items():
            text = details[key].get_text()
            check(text.splitlines()[0] == entry.package and all(dep in text for dep in entry.packages),
                  "package name or dependency mismatch")
        yield from self.capture("installation")
        dialog.stack.set_visible_child_name("formats")
        dialog.search.set_text("多页 TIFF")
        yield from self.wait(lambda: not dialog.rows["jpeg"].get_visible(), "filter by name")
        check([k for k, row in dialog.rows.items() if row.get_visible()] == ["tiff-pages"], "wrong format name")
        yield from self.capture("name-search")
        dialog.search.set_text("")
        yield from self.wait(lambda: dialog.rows["jpeg"].get_visible(), "clear name search")
        dialog.stack.set_visible_child_name("management")
        features = {k for k, module in MODULES.items() if not module.formats}
        for key in sorted(features):
            switch = dialog.controls[key][0]
            before = dialog.features.copy()
            switch.set_active(not switch.get_active())
            check(dialog.features == before ^ {key} and dialog.selection == choices(5), "dependent feature")
            switch.set_active(not switch.get_active())
            check(dialog.features == before, "restore feature")
        for key in sorted(features):
            dialog.controls[key][0].set_active(False)
        dialog.stack.set_visible_child_name("formats")
        dialog.dropdown.set_selected(1)
        dialog.dropdown.set_selected(5)
        check(not dialog.features and dialog.selection == choices(5), "all activated extra features")
        for key in sorted(reg.features):
            dialog.controls[key][0].set_active(True)
        check(dialog.features == reg.features, "feature restore")
        self.record("catalogue", core=list(CORE_DEPENDENCIES), components=len(MODULES),
                    features=sorted(features), all_features=[], name_match="tiff-pages")
        versions = reg.inventory.installed.copy()
        dialog.dropdown.set_selected(1)
        yield from self.apply()
        check(reg.formats == choices(1) and reg.inventory.installed == versions, "level change uninstalled packages")
        if reg.inventory.managed:
            check(reg.snapshot().installed == versions, "package files changed after level decrease")
        yield from self.check_variants()
        check(reg.inventory.installed == versions, "variant changed installed packages")
        yield from self.manage()
        dialog = self.dialog
        dialog.dropdown.set_selected(0)
        dialog.checkboxes["png"].set_active(True)
        only_png = plan_modules(dialog.selection)
        dialog.checkboxes["jpeg"].set_active(True)
        check(only_png == plan_modules(dialog.selection) and only_png[0] == ["raster"]
              and len(only_png[1]) == len(set(only_png[1])), "shared decoder counted twice")
        info = {}
        if reg.inventory.managed:
            plan = resolve(only_png[0][0], "install")
            check([p.name for p in plan.packages] == ["sky-gallery-raster"] and
                  plan.installed == plan.packages[0].installed_size > 0, "incorrect package space")
            info = dict(size=plan.installed, package=plan.packages[0].name, digest=plan.packages[0].sha256)
        dialog.checkboxes["jpeg"].set_active(False)
        yield from self.apply()
        check(reg.formats == {"png"} and reg.gate("test.jpg") == "SG-MODULE", "JPEG still enabled")
        win = self.win
        jpg = self.files/"实际照片.jpg"
        with Image.open(self.paths[1]) as im:
            im.save(jpg, "JPEG")
        win.accept([jpg], exact=True)
        yield from self.wait(lambda: not win.pending and win.prompt.get_visible(), "disabled JPEG")
        check(not win.canvas.frame and "JPEG" in win.explanation.get_text(), "missing JPEG prompt")
        yield from self.capture("jpeg-off")
        win.accept(self.paths, exact=True)
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "retained PNG")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[0]["rgba"]), "PNG sibling damaged")
        yield from self.capture("png-on")
        self.record("shared-raster", retained=len(versions), selected=sorted(reg.formats),
                    disabled="jpeg", pixel=list(win.canvas.frame.pixel(480, 320)), **info)
        yield from self.manage()
        self.dialog.dropdown.set_selected(5)
        yield from self.apply()
        yield from self.manage()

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
        yield from self.check_catalogue(reg)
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
