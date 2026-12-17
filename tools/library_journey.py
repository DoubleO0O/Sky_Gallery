"""Use real GTK controls, an isolated MIME association and an actual viewer/player."""
import argparse
import json
import os
from pathlib import Path
import subprocess as sp
import sys

from PIL import Image

from gtk_journey import Journey, check, digest


def player():
    def visit(node):
        if node.get("name") == "GalleryPlaybackCheck":
            return node
        for child in node.get("nodes", [])+node.get("floating_nodes", []):
            result = visit(child)
            if result:
                return result
    return visit(json.loads(sp.check_output(["swaymsg", "-r", "-t", "get_tree"])))


class LibraryJourney(Journey):
    def prepare(self):
        # probes imports gallery.formats. Select the installed package in
        # Journey first so a source checkout cannot shadow the real worker.
        from probes import video
        import gi
        gi.require_version("GioUnix", "2.0")
        from gi.repository import GioUnix
        from gallery.gtk import Gio
        from gallery import settings
        check(self.wayland, "use only the private Arch seat")
        self.app.prefs["features"].append("video")
        settings.write(self.app.prefs)
        for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME"):
            check(Path(os.environ[name]).resolve().parent == self.folder, "MIME association scope")
        self.clip = self.files/"02 视频.avi"
        self.clip.write_bytes(video())
        self.copy = self.files/"04 副本.png"
        self.copy.write_bytes(self.paths[0].read_bytes())
        self.near = self.files/"05 近似.png"
        with Image.open(self.copy) as im:
            changed = im.copy()
            changed.paste((60, 166, 98), (1, 5, 12, 15))
            changed.save(self.near)
        self.marked = self.files/"06 带日期.jpg"
        exif = Image.Exif()
        exif[36867] = "2024:02:19 03:04:05"
        Image.new("RGB", (300, 190), (34, 103, 193)).save(self.marked, exif=exif)
        self.digests = {path: digest(path) for path in self.files.iterdir() if path.is_file()}
        apps = Path(os.environ["XDG_DATA_HOME"])/"applications"
        apps.mkdir(mode=0o700, parents=True)
        desktop = apps/"gallery-test-player.desktop"
        mime = Gio.content_type_guess(self.clip.name, None)[0]
        desktop.write_text("[Desktop Entry]\nName=Local FFplay Test\nType=Application\n"
                           "Exec=/usr/bin/ffplay -an -loglevel error -loop 0 -window_title GalleryPlaybackCheck %f\n"
                           f"Terminal=false\nMimeType={mime};\n")
        app = GioUnix.DesktopAppInfo.new_from_filename(str(desktop))
        check(app and app.set_as_default_for_type(mime), "isolated player association")
        check(Gio.AppInfo.get_default_for_type(mime, False).get_executable() == "/usr/bin/ffplay", "default")
        self.mime = mime

    def exercise(self):
        from gallery.app import Window
        from gallery.catalog import data_path
        from gallery import settings
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: bool(win.canvas.frame), "ready")
        win.accept([self.paths[0]])
        yield from self.wait(lambda: not win.pending and len(win.view.files) > 2, "folder scan")
        check(not data_path().exists(), "unexpected library creation")
        check(self.clip not in win.view.files, "regular browsing included a video")
        yield from self.key("l", ctrl=True)
        yield from self.wait(lambda: win.left.get_visible(), "sidebar")
        lib = win.library
        yield from self.wait(lambda: not lib.jobs, "initial refresh")
        check(not data_path().exists(), "opening the sidebar created a database")
        yield from self.key("t")
        yield from self.wait(lambda: win.filmstrip.items and not win.thumbnails.loader.requests, "filmstrip")
        check(len(win.filmstrip.items) == len(win.view.files), "filmstrip page")
        win.filmstrip.items[1].emit("clicked")
        yield from self.wait(lambda: win.view.index == 1 and not win.pending, "strip item")
        check(win.canvas.frame.pixel(480, 320) == tuple(self.refs[1]["rgba"]), "wrong strip image")
        win.navigate(-1)
        yield from self.wait(lambda: not win.pending, "first")
        self.record("no-implicit-index", strip=len(win.view.files), skipped_video=True)
        win.favorite_button.emit("clicked")
        yield from self.wait(lambda: self.top("添加到本地图库"), "explicit scope")
        scope = self.top("添加到本地图库")
        scope.get_child().get_last_child().get_first_child().emit("clicked")
        yield from self.delay(.4)
        check(not data_path().exists(), "declined indexing")
        win.favorite_button.emit("clicked")
        yield from self.wait(lambda: self.top("添加到本地图库"), "request again")
        scope = self.top("添加到本地图库")
        scope.get_child().get_last_child().get_last_child().emit("clicked")
        yield from self.wait(lambda: lib.active and lib.active.favorite and lib.rows, "scan and favorite", 90)
        check(len(lib.results) == 5, "unexpected index size")
        expected = lib.active.id
        lib.rating.set_selected(4)
        yield from self.wait(lambda: lib.active and lib.active.rating == 4 and not lib.jobs, "rating")
        lib.organize.emit("clicked")
        dialog = lib.dialog
        yield from self.wait(lambda: not dialog.busy, "organizer")
        for slug, name in (("album", "远足"), ("tag", "青蓝")):
            dialog.tabs.set_visible_child_name(slug)
            dialog.name.set_text(name)
            dialog.add.emit("clicked")
            yield from self.wait(lambda: not dialog.busy, "collection")
            toggle = next(b for (kind, _), b in dialog.checks.items() if kind == slug)
            check(toggle.get_active(), "not added")
            toggle.set_active(False)
            yield from self.wait(lambda: not dialog.busy, "remove member")
            toggle = next(b for (kind, _), b in dialog.checks.items() if kind == slug)
            check(not toggle.get_active(), "not removed")
            toggle.set_active(True)
            yield from self.wait(lambda: not dialog.busy, "restore member")
        yield from self.capture("01-tag")
        dialog.done.emit("clicked")
        yield from self.wait(lambda: lib.data["album"] and lib.data["tag"] and not lib.jobs, "facets")
        lib.refine.set_expanded(True)
        for slug in ("album", "tag"):
            lib.filters[slug].set_selected(1)
        lib.minimum.set_selected(4)
        lib.only_favorite.set_active(True)
        yield from self.wait(lambda: not lib.jobs and len(lib.rows) == 1, "combined filter")
        check(lib.rows[0][0].id == expected, "wrong filter")
        yield from self.capture("02-filters")
        for slug in ("album", "tag"):
            lib.filters[slug].set_selected(0)
        lib.only_favorite.set_active(False)
        lib.minimum.set_selected(0)
        lib.taken.set_text("2024-02")
        yield from self.wait(lambda: not lib.jobs and len(lib.rows) == 1, "date filter")
        check(lib.rows[0][0].path == self.marked, "wrong timestamp")
        lib.taken.set_text("")
        lib.search.set_text("云海")
        yield from self.delay(.4)
        yield from self.wait(lambda: not lib.jobs and len(lib.rows) == 1, "text filter")
        check(lib.rows[0][0].path == self.paths[0], "wrong text match")
        lib.search.set_text("")
        yield from self.wait(lambda: not lib.jobs and len(lib.rows) == 5, "clear filters")
        self.record("catalog-filter", favorite=True, rating=4, signed_color=lib.data["tag"][0]["color"])
        lib.duplicates.emit("clicked")
        yield from self.wait(lambda: self.top("核对重复和相似图片"), "duplicate report")
        text = lib.dialog.get_child().get_first_child().get_text()
        check("1 组内容相同" in text and "0 对视觉相似" not in text, "duplicate buckets "+text)
        yield from self.capture("03-duplicates")
        lib.dialog.close()
        self.record("duplicates", summary=text)
        lib.video.set_active(True)
        lib.rescan.emit("clicked")
        yield from self.wait(lambda: not lib.busy and not lib.jobs and len(lib.rows) == 6, "include clip", 60)
        yield from self.wait(lambda: not win.thumbnails.loader.requests, "thumbnails", 60)
        clip, playback, picture = next(row for row in lib.rows if row[0].video)
        check(picture.get_paintable(), "missing video thumbnail")
        check(not player(), "video launched without click")
        lib.refine.set_expanded(False)
        yield from self.capture("04-library")
        playback.emit("clicked")
        yield from self.wait(player, "ffplay launch", 20)
        active_player = player()
        check(active_player["pid"] != os.getpid(), "unexpected player")
        yield from self.capture("05-player")
        sp.run(["swaymsg", "[con_id=%d]" % active_player["id"], "kill"], check=True, stdout=sp.DEVNULL)
        yield from self.wait(lambda: not player(), "player closed")
        self.record("user-video-launch", mime=self.mime, player="ffplay", prior_windows=0)
        row = next(r for r in lib.rows if r[0].path == self.paths[1])
        row[1].emit("clicked")
        yield from self.wait(lambda: not win.pending and win.view.current == self.paths[1], "open result")
        check(win.view.stamps and self.clip not in win.view.files, "wrong open scope")
        # A result can rebuild the tab bar. Wait for mapped handles and GTK
        # allocation, then use actual pointer events from the private seat.
        from seat_input import Seat
        yield from self.wait(lambda: settled(win), "mapped panes")
        with Seat() as seat:
            for pane, target, axis in ((win.panels, 304, 0), (win.bottom, win.bottom.get_height()-132, 1)):
                ok, bounds = pane.compute_bounds(win)
                check(ok, "pane bounds")
                point = [int(bounds.get_x()+bounds.get_width()/2),
                         int(bounds.get_y()+bounds.get_height()/2)]
                point[axis] = int((bounds.get_x(), bounds.get_y())[axis])+pane.get_position()
                delta = target-pane.get_position()
                check(abs(delta) >= 12, "nontrivial pointer movement")
                seat.point(*point)
                yield from self.delay(.13)
                seat.button(True)
                for step in range(1, 6):
                    dest = point.copy()
                    dest[axis] += round(delta*step/5)
                    seat.point(*dest)
                    yield from self.delay(.09)
                seat.button(False)
                yield from self.delay(.2)
                self.record("pointer-resize", axis=axis, delta=delta, actual=pane.get_position(), target=target)
                check(pane.get_position() == target, "dragged pane")
                yield from self.wait(lambda: settled(win), "layout after drag")
        yield from self.wait(lambda: settings.read().get("library_width") == 304
                             and settings.read().get("strip_height") == 132, "panel geometry saved")
        for path, value in self.digests.items():
            check(digest(path) == value, "source changed")
        self.record("saved", left=304, strip=132, unchanged=len(self.digests), process=os.getpid())
        yield from self.capture("06-adjusted")
        win.close()
        self.finished = True


def settled(win):
    return (win.is_active() and win.left.get_mapped() and win.filmstrip.root.get_mapped()
            and not win.commands.idle and win.pane_sizes() == win.pane_geometry
            and win.can_save_pane(0) and win.can_save_pane(2))


class Reopened(Journey):
    def __init__(self, root, installed):
        super().__init__(root/"reopened", installed, profile=root, initialize=False)
        self.paths = [root/"桌面试图"/ref["name"] for ref in self.refs]
        check(all(digest(p) == r["sha256"] for p, r in zip(self.paths, self.refs)), "original inputs")

    def exercise(self):
        from gallery.app import Window
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        win = self.app.get_active_window()
        yield from self.wait(lambda: settled(win) and win.library and not win.pending and win.canvas.frame
                             and win.library.active and not win.library.jobs, "reopened library")
        lib = win.library
        check(win.panels.get_position() == 304 and win.bottom.get_height()-win.bottom.get_position() == 132,
              "reopened sizes")
        check(win.view.current == self.paths[0] == lib.active.path and lib.active.favorite
              and lib.active.rating == lib.rating.get_selected() == 4, "reopened marks")
        check(len(lib.data["root"]) == 1 and len(lib.rows) == 6 and lib.video.get_active(), "reopened scope")
        lib.refine.set_expanded(True)
        for slug, name in (("album", "远足"), ("tag", "青蓝")):
            check(len(lib.data[slug]) == 1 and lib.data[slug][0]["name"] == name, "saved name")
            lib.filters[slug].set_selected(1)
            yield from self.wait(lambda: not lib.jobs and len(lib.rows) == 1, "saved membership")
            check(lib.rows[0][0].path == self.paths[0], "wrong saved member")
            lib.filters[slug].set_selected(0)
            yield from self.wait(lambda: not lib.jobs and len(lib.rows) == 6, "unfiltered")
        color = lib.data["tag"][0]["color"]
        check(color == "#397acc" and not player(), "color and playback")
        self.record("restored", left=304, strip=132, favorite=True, rating=4, color=color,
                    collections=2, roots=1, items=6, process=os.getpid())
        yield from self.capture("07-restored")
        win.close()
        self.finished = True


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("evidence", type=Path)
    p.add_argument("--installed", action="store_true")
    p.add_argument("--phase", choices=("first", "reopen"))
    args = p.parse_args()
    if args.phase == "first":
        case = LibraryJourney(args.evidence, args.installed)
        case.prepare()
        case.run()
    elif args.phase:
        Reopened(args.evidence.resolve(), args.installed).run()
    else:
        for phase in ("first", "reopen"):
            sp.run([sys.executable, "-B", __file__, args.evidence, "--phase", phase,
                    *(["--installed"] if args.installed else [])], check=True, timeout=180)
