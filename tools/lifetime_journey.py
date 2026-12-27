"""Detect retained GTK windows, exported frames and inactive tab models using weak references."""
import argparse
from collections import defaultdict
import gc
from pathlib import Path
import weakref

from gtk_journey import Journey, check


class Lifetime(Journey):
    def exercise(self):
        from gallery.app import Window
        from gallery.edit_ui import BatchDialog
        from gallery.edits import Edit
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "viewer")
        win = self.app.get_active_window()
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "source")
        refs = defaultdict(list)
        for turn in range(self.rounds):
            win.accept(self.paths, exact=True, force_tab=True)
            yield from self.wait(lambda: not win.pending and win.canvas.frame, "tab")
            refs["tab"].append(weakref.ref(win.view))
            win.editor.apply(Edit("rotate", (90,)))
            yield from self.wait(lambda: not win.editor.busy and win.view.edits, "edit")
            refs["edited"].append(weakref.ref(win.canvas.frame))
            win.editor.save()
            yield from self.wait(lambda: self.top("另存与压缩"), "export")
            export = self.top("另存与压缩")
            refs["export"].append(weakref.ref(export))
            if turn % 2 == 0:
                export.close()
                win.editor.history(False)
                yield from self.wait(lambda: not win.editor.busy and not win.view.edits, "undo")
            else:
                export.name.set_text(f"saved-{turn}.png")
                export.submit.emit("clicked")
                yield from self.wait(lambda: not win.saving and not win.pending and not win.view.edits, "saved")
            del export
            win.close_tab()
            yield from self.wait(lambda: len(win.tabs) == 1 and not win.pending and win.canvas.frame, "close")
            for label, create in (("batch", lambda: BatchDialog(win)), ("preferences", win.preferences),
                                  ("modules", lambda: self.manage(win)),
                                  ("window", lambda: Window(self.app, self.paths if turn % 2 else ()))):
                dialog = create()
                refs[label].append(weakref.ref(dialog))
                dialog.present()
                yield from self.wait(dialog.get_mapped, "map "+label)
                if label == "window" and turn % 2:
                    yield from self.wait(lambda: dialog.canvas.frame and not dialog.pending, "other frame")
                    dialog.show_information()
                    dialog.reference.toggle()
                    yield from self.wait(lambda: dialog.canvas.frame and not dialog.pending, "other pair")
                    dialog.editor.show()
                    dialog.commands.build_menu()
                    yield from self.delay(.2)
                dialog.close()
                yield from self.wait(lambda: not dialog.get_visible(), "close "+label)
                del dialog
            self.record("round", count=turn+1, retained={k: sum(r() is not None for r in v)
                                                       for k, v in refs.items()})
        yield from self.delay(1.2)
        gc.collect()
        yield from self.delay(.3)
        gc.collect()
        alive = {k: sum(r() is not None for r in v) for k, v in refs.items()}
        self.record("after-collection", retained=alive)
        check(not any(alive.values()), "closed windows or frames retained")
        win.close()
        self.finished = True

    @staticmethod
    def manage(win):
        win.manage_modules()
        return win.modules_window


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    test = Lifetime(args.evidence, args.installed)
    test.rounds = args.rounds
    test.run()
