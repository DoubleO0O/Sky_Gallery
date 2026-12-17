"""Check visible controls, menu access, real trash and cancellation on a hidden tab."""
import argparse
import os
from pathlib import Path
import threading
from unittest.mock import patch
from urllib.parse import unquote

from gtk_journey import check, digest
from layout_journey import sway
from seat_input import Seat
from view_journey import Viewport


class Controls(Viewport):
    def toolbar(self):
        win = self.win
        yield from self.click("full")
        yield from self.wait(win.is_fullscreen, "full screen", 5)
        yield from self.capture("fullscreen")
        yield from self.key("Escape")
        yield from self.wait(lambda: not win.is_fullscreen(), "exit", 5)
        self.record("exit-full", fullscreen=win.is_fullscreen())
        yield from self.click("edit")
        yield from self.wait(win.editor.widget.get_mapped, "edit", 5)
        yield from self.capture("editor")
        yield from self.click("rotate")
        yield from self.wait(lambda: not win.editor.busy and win.view.edits, "edit operation", 5)
        check((win.canvas.frame.width, win.canvas.frame.height) == (640, 960), "rotate")
        self.record("rotation", size=win.canvas.logical_size(), count=len(win.view.edits))
        win.canvas.grab_focus()
        yield from self.key("z", ctrl=True)
        yield from self.wait(lambda: not win.view.edits and not win.editor.busy, "undo rotation", 5)
        yield from self.frame(0)
        yield from self.click("info")
        yield from self.wait(lambda: win.inspector and win.inspector.widget.get_mapped(), "info", 5)
        panel = win.inspector
        yield from self.wait(lambda: panel.bins, "active photo")
        check(panel.filename.get_text() == self.paths[0].name and panel.frame is win.canvas.frame, "wrong details")
        yield from self.capture("information")
        yield from self.click("next")
        yield from self.frame(1)
        yield from self.wait(lambda: panel.bins and panel.frame is win.canvas.frame, "second details")
        check(panel.filename.get_text() == self.paths[1].name, "stale details")
        self.record("current", item=panel.filename.get_text(), bins=len(panel.bins), source=digest(self.paths[1]))
        yield from self.capture("changed")
        yield from self.click("info", "-close")
        yield from self.wait(lambda: not win.side.get_visible(), "close info")
        yield from self.click("previous")
        yield from self.frame(0)
        for narrow in (False, True):
            menu = win.commands
            if narrow:
                sway("floating enable, resize set width 430 px height 400 px, move position center")
                yield from self.wait(lambda: win.get_width() == 430, "narrow")
                yield from self.delay(.5)
            suffix = "-narrow" if narrow else "-wide"
            yield from self.click("more", suffix)
            yield from self.wait(lambda: menu.popover and menu.popover.get_mapped(), "open menu", 5)
            yield from self.capture("more"+suffix)
            check(menu.quick.get_mapped() and menu.search.get_mapped(), "quick commands")
            actions = [k for k, row in menu.rows.items() if row.get_mapped() and row.get_sensitive()]
            check(set(actions) == set(menu.actions)-{"modules", "preferences"}, "menu coverage")
            hidden = [k for k in menu.controls if not menu.controls[k].get_mapped()]
            check(bool(hidden) == narrow and set(hidden) <= set(actions), "hidden tools")
            self.record("commands"+suffix, width=win.get_width(), height=win.get_height(),
                        actions=actions, overflow=hidden, quick=["preferences", "modules"])
            if narrow:
                for key in hidden:
                    menu.search.set_text(menu.actions[key][0])
                    yield from self.wait(lambda: [k for k, row in menu.rows.items() if row.get_visible()] == [key],
                                         "unique overflow target "+key, 4)
                    check(menu.rows[key].get_mapped() and menu.rows[key].get_sensitive(), "unreachable "+key)
                yield from self.capture("narrow-trash")
            menu.popover.popdown()
            yield from self.wait(lambda: not menu.popover.get_mapped(), "close menu")
        sway("floating disable")
        yield from self.wait(lambda: win.get_width() == 1920, "full width")
        yield from self.delay(.5)

    def hidden(self):
        from gallery import loader
        win = self.win
        first = win.view
        private = self.files/"隐藏页"
        private.mkdir()
        copies = [private/p.name for p in self.paths]
        for path, source in zip(copies, self.paths):
            path.write_bytes(source.read_bytes())
        calls = []
        beginning, cancelled = threading.Event(), threading.Event()
        decode = loader.decode

        def observe(path, *args, **kwargs):
            if path in copies:
                calls.append(copies.index(path))
                if path == copies[1] and not beginning.is_set():
                    beginning.set()
                    if kwargs["cancel"].wait(7):
                        cancelled.set()
            return decode(path, *args, **kwargs)

        with patch.object(loader, "decode", observe):
            win.direction = 1
            win.accept(copies, exact=True, force_tab=True)
            tab = win.view
            yield from self.wait(beginning.is_set, "prefetch started", 8)
            check(tab is not first and len(win.tabs) == 2 and calls == [0, 1], "prefetch set")
            win.canvas.grab_focus()
            yield from self.key("Tab", ctrl=True)
            yield from self.frame(0)
            yield from self.wait(cancelled.is_set, "cancelled old prefetch", 5)
            check(win.view is first, "active tab")
            tab.files = copies[:1]
            win.scan(tab)
            yield from self.wait(lambda: len(tab.files) == 2, "hidden directory scan")
            yield from self.delay(1.2)
            check(calls == [0, 1] and win.view is first, "decoded hidden tab")
            self.record("inactive", calls=calls.copy(), cancelled=True, items=len(tab.files))
            yield from self.capture("hidden")
            yield from self.key("Tab", ctrl=True)
            yield from self.wait(lambda: not win.pending and win.view is tab, "reactivate")
            yield from self.wait(lambda: calls.count(1) == 2, "prefetch only after reactivation", 6)
            yield from self.wait(lambda: "prefetch" not in win.loader.requests, "finish prefetch", 6)
            self.record("reactivated", calls=calls.copy(), visible=win.view is tab)
            win.close_tab()
            yield from self.frame(0)

    def trash(self):
        win = self.win
        trash = Path(os.environ["XDG_DATA_HOME"])/"Trash"
        check(trash.parent.parent == self.folder and not trash.exists(), "isolated trash")
        target = self.files/"待回收 #20.png"
        target.write_bytes(self.paths[1].read_bytes())
        source = digest(target)
        win.accept([target, *self.paths], exact=True)
        yield from self.wait(lambda: win.view.current == target and not win.pending and win.canvas.frame, "copy")
        for accept in (False, True):
            tag = "-yes" if accept else "-no"
            yield from self.click("trash", tag)
            yield from self.wait(lambda: self.top("移到回收站？"), "trash prompt", 5)
            dialog = self.top("移到回收站？")
            check(digest(target) == source and not trash.exists(), "premature deletion")
            yield from self.capture("confirm"+tag)
            row = dialog.get_child().get_last_child()
            control = row.get_last_child() if accept else row.get_first_child()
            check(control.get_label() == ("移到回收站" if accept else "返回"), "confirmation")
            control.emit("clicked")
            yield from self.wait(lambda: win.is_active() and not win.saving, "trash response")
            if not accept:
                check(digest(target) == source and not trash.exists() and win.view.current == target, "cancel")
                self.record("cancelled", original=source, present=target.exists())
        yield from self.frame(0)
        check(not target.exists() and win.view.files == self.paths, "deleted item still in list")
        item, = (trash/"files").iterdir()
        info, = (trash/"info").iterdir()
        fields = dict(line.split("=", 1) for line in info.read_text().splitlines() if "=" in line)
        check(digest(item) == source and unquote(fields["Path"]) == str(target)
              and info.name == item.name+".trashinfo" and fields["DeletionDate"], "trash entry and original path")
        self.record("trashed", content=digest(item), metadata=digest(info), remaining=len(win.view.files),
                    listed=target in win.view.files, exists=target.exists())
        yield from self.capture("after-trash")

    def exercise(self):
        from gallery.app import Window
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        self.win = self.app.get_active_window()
        yield from self.frame(0)
        yield from self.delay(.55)
        with Seat() as self.seat:
            try:
                yield from self.toolbar()
                yield from self.hidden()
                yield from self.trash()
            except Exception:
                yield from self.capture("unexpected")
                raise
        check(all(digest(p) == r["sha256"] for p, r in zip(self.paths, self.refs)), "modified originals")
        self.record("preserved", hashes=[digest(p) for p in self.paths])
        self.finished = True
        self.win.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    options = parser.parse_args()
    Controls(options.evidence, options.installed).run()