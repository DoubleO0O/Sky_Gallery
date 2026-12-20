"""Swap a synthetic folder while its real Gallery consent dialog is visible."""
import argparse
from pathlib import Path

from PIL import Image
from gtk_journey import Journey, check, digest


class Consent(Journey):
    def __init__(self, folder, installed):
        super().__init__(folder, installed)
        from gallery import app, catalog, catalog_db, catalog_scan, library_ui
        code = (Path("/usr/lib/sky-gallery") if installed else Path(__file__).resolve().parents[1])/"gallery"
        loaded = [Path(module.__file__).resolve() for module in (app, catalog, catalog_db, catalog_scan, library_ui)]
        check(all(path.parent == code for path in loaded), "unexpected library module origin")
        self.record("setup", installed=installed, modules={path.stem: digest(path) for path in loaded})

    def exercise(self):
        from gallery.app import Window
        from gallery.catalog import data_path
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "initial window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "initial photo")
        win.show_library()
        lib = win.library
        yield from self.wait(lambda: not lib.jobs, "library ready")
        check(not data_path().exists() and win.view.current == self.paths[0], "new profile")
        other = self.folder/"未选择的目录"
        other.mkdir(mode=0o700)
        decoy = other/"不可索引.png"
        Image.new("RGB", (140, 75), (240, 11, 14)).save(decoy)
        backup = self.folder/"原目录"
        original = [digest(p) for p in self.paths]
        private = digest(decoy)
        errors = []
        report = lib.report_error

        def observed(exc):
            errors.append(str(exc))
            report(exc)
        lib.report_error = observed

        def ask():
            if self.favorite:
                win.favorite_button.emit("clicked")
            else:
                lib.confirm_directory(self.files)

        ask()
        title = "添加到本地图库"
        yield from self.wait(lambda: self.top(title), "scope approval")
        dialog = self.top(title)
        yield from self.capture("01-before")
        self.files.rename(backup)
        other.rename(self.files)
        try:
            dialog.get_child().get_last_child().get_last_child().emit("clicked")
            yield from self.wait(lambda: not lib.busy and not lib.jobs, "refusal")
            roots = lib.catalog.roots()
            entries = lib.catalog.query(include_offline=True)
            self.record("replaced", roots=len(roots), indexed=len(entries), favorite=self.favorite,
                        decoy=any(p.path.name == decoy.name for p in entries), errors=list(errors),
                        created=data_path().exists())
            yield from self.capture("02-refused")
            check(not roots and not entries and not data_path().exists(), "indexed unapproved folder")
            check(errors == ["LIB-SELECTION"], "missing request to select again")
        finally:
            self.files.rename(other)
            backup.rename(self.files)
        ask()
        yield from self.wait(lambda: self.top(title), "fresh approval")
        self.top(title).get_child().get_last_child().get_last_child().emit("clicked")
        yield from self.wait(lambda: not lib.busy and not lib.jobs and lib.rows, "selected directory")
        found = lib.catalog.query()
        check({item.path for item in found} == set(self.paths[:2]), "unexpected entries")
        check([item.path for item in found if item.favorite] == ([self.paths[0]] if self.favorite else []),
              "wrong favorite")
        check([digest(p) for p in self.paths] == original and digest(decoy) == private, "originals changed")
        check(len(lib.catalog.roots()) == 1 and "已索引 2 项" in win.toast.get_text(), "fresh status")
        self.record("selected-again", roots=len(lib.catalog.roots()), indexed=len(found),
                    favorites=sum(p.favorite for p in found), originals=original, unselected=private)
        yield from self.capture("03-approved")
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--installed", action="store_true")
    parser.add_argument("--favorite", action="store_true")
    args = parser.parse_args()
    case = Consent(args.folder, args.installed)
    case.favorite = args.favorite
    case.run()
