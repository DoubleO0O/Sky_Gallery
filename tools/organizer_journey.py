"""Exercise two real Gallery windows and a disposable private SQLite catalogue."""
import argparse
from pathlib import Path
import stat

from gtk_journey import Journey, check, digest


class OrganizerJourney(Journey):
    def __init__(self, folder, installed):
        super().__init__(folder, installed)
        from gallery import app, catalog, catalog_db, catalog_scan, library_ui
        code = (Path("/usr/lib/sky-gallery") if installed else Path(__file__).resolve().parents[1])/"gallery"
        paths = [Path(m.__file__).resolve() for m in (app, catalog, catalog_db, catalog_scan, library_ui)]
        check(all(p.parent == code for p in paths), "unexpected library module origin")
        self.record("setup", installed=installed, modules={p.stem: digest(p) for p in paths})

    def exercise(self):
        from gallery.app import Window
        from gallery.catalog import Catalog, data_path
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "primary window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: not win.pending and win.canvas.frame, "first image")
        db = data_path()
        check(db == self.folder/"XDG_DATA_HOME/sky-gallery/library.sqlite3" and not db.exists()
              and win.view.current == self.paths[0], "fresh test profile")
        win.show_library()
        lib = win.library
        yield from self.wait(lambda: not lib.jobs, "ready for explicit consent")
        win.favorite_button.emit("clicked")
        yield from self.wait(lambda: self.top("添加到本地图库"), "consent prompt")
        self.top("添加到本地图库").get_child().get_last_child().get_last_child().emit("clicked")
        yield from self.wait(lambda: lib.active and lib.active.favorite and not lib.jobs, "favorite indexed")
        check(db.resolve() == db and db.is_file() and db.stat().st_nlink == 1
              and stat.S_IMODE(db.stat().st_mode) == 0o600, "test catalogue only")
        reader = Catalog(db)
        original = lib.active.id
        lib.organize.emit("clicked")
        dialog = lib.dialog
        yield from self.wait(lambda: not dialog.busy, "list albums")

        def settled():
            return not dialog.busy and not lib.jobs

        def album():
            toggle, = [v for (kind, _), v in dialog.checks.items() if kind == "album"]
            return toggle

        def snapshot():
            photo, = [r for r in reader.query() if r.id == original]
            row, = reader.collections("album", original)
            check(row["name"] == "远足" and photo.path == self.paths[0] and photo.favorite, "wrong record")
            return photo, bool(row["selected"])

        def code(expected):
            value = dialog.note.get_text().split()[-1]
            check(value == expected, "unexpected recovery message "+value)
            return value

        dialog.name.set_text("远足")
        dialog.add.emit("clicked")
        yield from self.wait(settled, "create and join")
        photo, selected = snapshot()
        check(photo.revision == 2 and selected and album().get_active(), "album not saved")
        self.record("created", revision=photo.revision, selected=selected, favorite=photo.favorite)
        db.chmod(0o400)
        try:
            album().set_active(False)
            yield from self.wait(settled, "read-only failure")
        finally:
            db.chmod(0o600)
        photo, selected = snapshot()
        self.record("readonly", revision=photo.revision, selected=selected, checked=album().get_active(),
                    code=code("LIB-DATABASE"))
        yield from self.capture("01-readonly")
        check(selected and album().get_active() and photo.revision == 2, "false removal on write error")

        dialog.tabs.set_visible_child_name("tag")
        dialog.name.set_text("青蓝")
        with reader.connect() as conn:
            conn.execute("""CREATE TRIGGER fail_join BEFORE INSERT ON memberships
                            BEGIN SELECT RAISE(ABORT,'synthetic write failure'); END""")
        try:
            dialog.add.emit("clicked")
            yield from self.wait(settled, "failed membership insert")
        finally:
            with reader.connect() as conn:
                conn.execute("DROP TRIGGER fail_join")
        photo, selected = snapshot()
        tags = reader.collections("tag", original)
        self.record("aborted", revision=photo.revision, tags=len(tags), name=dialog.name.get_text(),
                    code=code("LIB-DATABASE"))
        yield from self.capture("02-aborted")
        check(not tags and photo.revision == 2 and dialog.name.get_text() == "青蓝", "partial label")

        other = win.new_window()
        other.accept([self.paths[0]])
        other.show_library()
        peer = other.library
        yield from self.wait(lambda: not other.pending and peer.active and not peer.jobs, "other window")
        check(peer.active.id == original and peer.active.revision == 2, "other selection")
        peer.rating.set_selected(4)
        yield from self.wait(lambda: peer.active and peer.active.rating == 4 and not peer.jobs and settled(),
                             "independent rating")
        photo, selected = snapshot()
        count = sum(isinstance(w, Window) and w.get_visible() for w in self.app.get_windows())
        self.record("concurrent", revision=photo.revision, windows=count, rating=photo.rating, selected=selected)
        check(count == 2 and photo.revision == 3 and selected, "concurrent write missing")
        other.close()
        dialog.present()
        dialog.tabs.set_visible_child_name("album")
        album().set_active(False)
        yield from self.wait(settled, "stale click rejected")
        photo, selected = snapshot()
        self.record("conflict", revision=photo.revision, rating=photo.rating, selected=selected,
                    checked=album().get_active(), name=dialog.name.get_text(), code=code("LIB-CONFLICT"))
        yield from self.capture("03-conflict")
        check(selected and album().get_active() and photo.revision == 3 and photo.rating == 4, "stale removal")
        album().set_active(False)
        yield from self.wait(settled, "explicit retry")
        photo, selected = snapshot()
        self.record("retried", revision=photo.revision, selected=selected, checked=album().get_active(),
                    name=dialog.name.get_text())
        check(not selected and not album().get_active() and photo.revision == 4
              and dialog.name.get_text() == "青蓝", "retry changed another input")
        album().set_active(True)
        yield from self.wait(settled, "join album again")
        dialog.tabs.set_visible_child_name("tag")
        dialog.add.emit("clicked")
        yield from self.wait(settled, "retry label")
        photo, selected = snapshot()
        tag, = reader.collections("tag", original)
        originals = [digest(p) for p in self.paths]
        check(photo.revision == 6 and selected and photo.rating == 4 and album().get_active()
              and tag["name"] == "青蓝" and tag["color"] == "#397acc" and tag["selected"]
              and dialog.checks["tag", tag["id"]].get_active() and not dialog.name.get_text()
              and originals == [row["sha256"] for row in self.refs], "retry did not persist")
        self.record("restored", revision=photo.revision, selected=selected, tag=bool(tag["selected"]),
                    name=dialog.name.get_text(), originals=originals)
        yield from self.capture("04-restored")
        dialog.done.emit("clicked")
        yield from self.wait(lambda: not lib.jobs and lib.active == photo, "refresh after close")
        win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    OrganizerJourney(args.folder, args.installed).run()
