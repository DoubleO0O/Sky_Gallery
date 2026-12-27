"""Save and restore a private, installed Gallery profile across two real Btrfs boots.

Run under tools/arch_session.sh with volume-save-real-TAG and then, after a
normal guest restart, volume-restore-real-TAG. Keep both runs and the separate
volume-profile-TAG. Never supply a user directory or initialize the second run.
"""
import argparse
from contextlib import closing
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import time

from PIL import Image, ImageChops

from bench_support import private_seat
from edit_matrix import controls
from gtk_journey import check, digest
from seat_input import Seat
from view_journey import Viewport


MODULES = ("app", "atomic", "catalog", "catalog_db", "catalog_scan", "engine", "library_ui",
           "resume", "resume_ui", "user_files")
SHOTS = {
    "save": ("01-first", "02-add", "03-tag", "04-second", "05-save"),
    "restore": ("01-empty", "02-continue", "03-second", "04-first", "05-tag", "06-unaffected", "07-refused"),
}
ORDER = {
    "save": ("setup", *SHOTS["save"], "saved", "finished"),
    "restore": ("setup", *SHOTS["restore"][:5], "rescanned", "replaced", *SHOTS["restore"][5:], "rejected", "finished"),
}
TAG = "Btrfs33"


def private_folder(folder):
    st = folder.lstat()
    check(folder.resolve() == folder and stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid()
          and stat.S_IMODE(st.st_mode) == 0o700, "private folder required")


def read_private(path, limit=512*1024):
    st = path.lstat()
    check(path.resolve() == path and stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid()
          and st.st_nlink == 1 and not st.st_mode & 0o077 and 0 < st.st_size <= limit, "private file required")
    return path.read_bytes()


def write_once(path, data):
    with path.open("xb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())


def identity(path):
    from gallery.catalog_scan import birth, version
    with open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
        st = os.fstat(f.fileno())
        created = birth(f.fileno())
        check(created and stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "unstable test file")
        return dict(version=version(st), birth=created)


def tree_info(folder):
    from gallery.catalog_scan import birth, directory
    with directory(folder) as fd:
        info, subvol = bytearray(1024), bytearray(504)
        fcntl.ioctl(fd, 0x8400941F, info)
        fcntl.ioctl(fd, 0x81F8943C, subvol)
        volume = dict(fsid=info[16:32].hex(), tree=int.from_bytes(subvol[:8], "little"),
                      uuid=subvol[296:312].hex())
        root = dict(ino=os.fstat(fd).st_ino, birth=birth(fd))
    check(root["birth"] and volume["tree"] and int(volume["fsid"], 16) and int(volume["uuid"], 16),
          "Btrfs subvolume and creation time required")
    return volume, root


class Volume(Viewport):
    def __init__(self, phase, tag):
        root = private_seat()
        check(phase in ORDER and re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", tag)
              and root == Path.home()/"runs"/f"volume-{phase}-real-{tag}"
              and os.geteuid() == os.getuid() == 1000 and os.getenv("GDK_BACKEND") == "wayland"
              and subprocess.check_output(["systemd-detect-virt"], timeout=5).strip() == b"qemu",
              "dedicated Arch guest and matching run name required")
        private_folder(root)
        os.umask(0o077)
        self.phase = phase
        self.keys = []
        self.profile = profile = root.parent/("volume-profile-"+tag)
        self.prior = root.parent/("volume-save-real-"+tag)/"journey"
        self.photos = profile/"桌面试图"
        self.boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        check(re.fullmatch("[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", self.boot), "boot ID")
        first = phase == "save"
        if first:
            profile.mkdir(mode=0o700)
        private_folder(profile)
        for part in ("CONFIG", "DATA", "STATE", "CACHE"):
            folder = profile/f"XDG_{part}_HOME"
            if first:
                folder.mkdir(mode=0o700)
            private_folder(folder)
        if not first:
            private_folder(self.prior)
            prior = json.loads(read_private(self.prior/"events.json"))
            check(tuple(e["event"] for e in prior) == ORDER["save"] and prior[-1]["status"] == 0
                  and prior[0]["boot"] != self.boot, "successful save on a different boot required")
        super().__init__(root/"journey", installed=True, profile=profile, initialize=first)
        from gallery import (app, atomic, catalog, catalog_db, catalog_scan, engine, library_ui,
                             resume, resume_ui, user_files)
        modules = {}
        for module in (app, atomic, catalog, catalog_db, catalog_scan, engine, library_ui, resume, resume_ui, user_files):
            path = Path(module.__file__).resolve()
            check(path.parent == Path("/usr/lib/sky-gallery/gallery"), "uninstalled application code")
            modules[path.stem] = digest(path)
        stamp = read_private(self.folder/"installed.json")
        package = json.loads(stamp)
        check(tuple(modules) == MODULES and re.fullmatch(r"\d+\.\d+\.\d+-[1-9]\d*", package["version"])
              and re.fullmatch("[0-9a-f]{40}", package["source"]), "wrong installed build")
        self.db, self.session = catalog.data_path(), resume.path()
        check(self.db == profile/"XDG_DATA_HOME/sky-gallery/library.sqlite3"
              and self.session == profile/"XDG_STATE_HOME/sky-gallery/resume/browsing.json", "wrong private profile")
        self.originals = [self.photos/p.name for p in self.paths]
        if first:
            self.photos.mkdir(mode=0o700)
            for src, dst in zip(self.paths, self.originals, strict=True):
                write_once(dst, src.read_bytes())
            check(not self.db.exists() and not self.session.exists(), "unexpected prior state")
        private_folder(self.photos)
        check(set(self.photos.iterdir()) == set(self.originals) and all(
            read_private(path) == src.read_bytes() for path, src in zip(self.originals, self.paths, strict=True)),
            "not the two dedicated samples")
        volume, folder = tree_info(self.photos)
        check(tree_info(profile)[0] == volume, "different profile volume")
        self.files_before = [identity(p) for p in self.originals]
        self.device_changed = False
        facts = dict(modules=modules, volume=volume, root=folder, files=self.files_before,
                     originals=[digest(p) for p in self.originals])
        if not first:
            check(stamp == read_private(self.prior/"installed.json") and all(
                facts[k] == prior[0][k] for k in ("modules", "volume", "root", "originals")),
                "different package, volume or folder")
            for current, previous in zip(self.files_before, prior[0]["files"], strict=True):
                check(current["birth"] == previous["birth"] and current["version"].split(",")[1:] ==
                      previous["version"].split(",")[1:], "sample changed across restart")
            self.device_changed = self.files_before[0]["version"].split(",")[0] != (
                prior[0]["files"][0]["version"].split(",")[0])
            for key, ext, path in (("database", "sqlite3", self.db), ("session", "json", self.session)):
                data = read_private(path)
                check(data == read_private(self.prior/("saved."+ext))
                      and sha256(data).hexdigest() == prior[-2][key], "profile changed between boots")
        self.record("setup", phase=phase, boot=self.boot, **facts)
        # Journey.run_local reads argv before the first GTK timeout. Pass no
        # operands on restart, so a restored image can only come from consent.
        self.paths = self.originals if first else []

    def record(self, event, **details):
        if event in ("03-second", "06-unaffected"):
            # Two fresh windows may legitimately paint the exact same pixels.
            # Bind each full-size capture to its own focused Wayland container.
            def focused(node):
                if node.get("focused") and node.get("pid") == os.getpid():
                    yield node["id"]
                for child in node.get("nodes", [])+node.get("floating_nodes", []):
                    yield from focused(child)

            tree = json.loads(subprocess.check_output(["swaymsg", "-r", "-t", "get_tree"], timeout=5))
            window, = focused(tree)
            check(type(window) is int and window > 0, "unexpected focused container")
            details.update(ns=time.monotonic_ns(), window=window)
        super().record(event, **details)

    def press(self, *keys):
        self.keys.append("+".join(keys))
        self.seat.key(*keys, pause=0)
        yield from self.delay(.16)

    def shortcut(self, *keys):
        yield from self.wait(self.win.is_active, "window focus")
        self.win.canvas.grab_focus()
        yield from self.press(*keys)

    def button(self, control):
        yield from self.wait(lambda: control.get_mapped() and control.is_sensitive() and
                             control.get_root().is_active(), "active button")
        check(control.grab_focus(), "button focus")
        yield from self.press("space")

    def consent(self, title, caption, shot=None):
        yield from self.wait(lambda: self.top(title), title)
        dialog = self.top(title)
        button, = [w for w in controls(dialog) if isinstance(w, self.Gtk.Button) and w.get_label() == caption]
        if shot:
            yield from self.capture(shot)
        yield from self.button(button)
        yield from self.wait(lambda: not self.top(title) and not self.app.session_busy, "consent settled")

    def picture(self, index, shot=None):
        win = self.win
        yield from self.wait(lambda: win.view and win.view.index == index and not win.pending and win.canvas.frame
                             and win.is_active(), "decoded image")
        check(win.view.files == self.originals and win.view.current == self.originals[index]
              and len(win.tabs) == 1 and not win.view.edits, "wrong selection")
        with Image.open(self.files/self.originals[index].name) as source:
            check(win.canvas.frame.rgba == source.convert("RGBA").tobytes(), "wrong decoded pixels")
            if shot:
                yield from self.capture(shot)
                x, y, _, _ = self.rectangle(win.canvas)
                ox, oy, scale = win.canvas.geometry()
                x, y = round(x+ox), round(y+oy)
                with Image.open(self.folder/(shot+".png")) as screen:
                    shown = screen.convert("RGB").crop((x, y, x+960, y+640))
                    check(scale == 1 and not ImageChops.difference(shown, source).getbbox(), "wrong visible pixels")

    def ready(self):
        lib = self.win.library
        return (lib and not lib.busy and not lib.jobs and len(lib.rows) == 2
                and sorted(row.path for row, _, _ in lib.rows) == self.originals)

    def generation(self, number):
        if not self.ready():
            return False
        root, = self.win.library.data["root"]
        return root["generation"] == number and root["state"] == "ready"

    def tag(self, shot, *, create):
        lib = self.win.library
        yield from self.button(lib.organize)
        yield from self.wait(lambda: lib.dialog and not lib.dialog.busy and lib.dialog.is_active(), "organizer")
        dialog = lib.dialog
        switcher, = [w for w in controls(dialog) if isinstance(w, self.Gtk.StackSwitcher)]
        _, toggle = [w for w in controls(switcher) if isinstance(w, self.Gtk.ToggleButton)]
        yield from self.button(toggle)
        yield from self.wait(lambda: dialog.tabs.get_visible_child_name() == "tag", "tag page")
        if create:
            check(dialog.name.grab_focus(), "tag input")
            for char in TAG:
                yield from self.press(*(("shift", char.lower()) if char.isupper() else (char,)))
            check(dialog.name.get_text() == TAG, "typed tag")
            yield from self.press("Return")
        yield from self.wait(lambda: not dialog.busy and not lib.jobs and dialog.checks, "tag saved")
        (kind, _), control = next(iter(dialog.checks.items()))
        check(len(dialog.checks) == 1 and kind == "tag" and control.get_active()
              and control.get_label() == TAG and dialog.item.rating == 4 and dialog.item.favorite,
              "tag or marks missing")
        yield from self.capture(shot)
        yield from self.button(dialog.done)
        yield from self.wait(lambda: lib.dialog is None and self.ready() and lib.active, "return to gallery")

    def snapshot(self, name, generation):
        check({p.name for p in self.db.parent.iterdir()} == {self.db.name}, "unsettled catalogue")
        raw = read_private(self.db)
        data = read_private(self.session)
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(raw)
            db.executescript("PRAGMA query_only=ON; PRAGMA trusted_schema=OFF;")
            check(db.execute("SELECT path,state,generation FROM roots").fetchall() ==
                  [(str(self.photos), "ready", generation)], "wrong scan generation")
            live = db.execute("SELECT id,rel,favorite,rating,revision FROM pictures WHERE present=1 ORDER BY rel"
                              ).fetchall()
            ids = [row[0] for row in live]
            check([row[1] for row in live] == [p.name for p in self.originals]
                  and live[1][2:] == (0, 0, 0), "other image changed")
            original = self.prior_ids[0] if self.phase == "restore" else ids[0]
            check(db.execute("SELECT id,present,rating,revision FROM pictures WHERE favorite=1").fetchall() ==
                  [(original, int(name != "rejected"), 4, 3)] and
                  db.execute("SELECT picture FROM memberships").fetchall() == [(original,)], "lost private marks")
            if self.phase == "restore":
                check(data == read_private(self.prior/"saved.json") and ids[1] == self.prior_ids[1]
                      and (ids[0] != original) == (name == "rejected"), "wrong restored identity")
            if name == "rejected":
                check(live[0][2:] == (0, 0, 0), "replacement inherited marks")
        window, = json.loads(data)["windows"]
        tab, = window["tabs"]
        check(window["active"] == 0 and tab["index"] == tab["zoom"] == 1 and
              [r[0] for r in tab["files"]] == list(map(str, self.originals)), "wrong saved list or position")
        write_once(self.folder/(name+".sqlite3"), raw)
        write_once(self.folder/(name+".json"), data)
        self.record(name, database=sha256(raw).hexdigest(), session=sha256(data).hexdigest(),
                    ids=ids, index=self.win.view.index, blocked=self.win.view.blocked.get(self.originals[0], ""),
                    keys=self.keys)
        self.keys = []

    def save(self):
        yield from self.picture(0, "01-first")
        yield from self.shortcut("f")
        yield from self.consent("添加到本地图库", "添加目录并收藏", "02-add")
        yield from self.wait(lambda: self.ready() and self.win.library.active and self.win.library.active.favorite,
                             "first favorite")
        lib = self.win.library
        check(lib.rating.get_selected() == 0 and lib.rating.grab_focus(), "unrated entry")
        yield from self.press("space")
        yield from self.press("Home")
        for _ in range(4):
            yield from self.press("Down")
        yield from self.press("Return")
        yield from self.wait(lambda: self.ready() and lib.active and lib.active.rating == 4, "four stars")
        yield from self.tag("03-tag", create=True)
        yield from self.shortcut("ctrl", "l")
        yield from self.shortcut("Right")
        yield from self.picture(1)
        yield from self.shortcut("1")
        yield from self.picture(1, "04-second")
        check(not self.session.exists(), "saved without consent")
        yield from self.shortcut("ctrl", "shift", "s")
        yield from self.consent("保存本次浏览会话？", "保存到本机", "05-save")
        self.snapshot("saved", 1)

    def replace_sample(self):
        from gallery import atomic
        from gallery.catalog_scan import directory
        source = self.originals[0]
        data = read_private(source)
        check(data == (self.files/source.name).read_bytes() and identity(source) == self.files_before[0],
              "refuse to replace an unexpected file")
        old = self.profile/"retained-original.png"
        write_once(old, data)
        with directory(self.photos) as parent, directory(self.profile) as other:
            atomic.rename(parent, source.name, old.name, exchange=True, target_dir=other)
        after = identity(source)
        check(read_private(old) == read_private(source) == data and
              old.stat().st_ino != source.stat().st_ino and old.stat().st_ino ==
              int(self.files_before[0]["version"].split(",")[1]), "same bytes, distinct file required")
        self.record("replaced", before=self.files_before[0], after=after, digest=digest(source))

    def restore(self):
        win = self.win
        self.prior_ids = json.loads(read_private(self.prior/"events.json"))[-2]["ids"]
        check(not win.tabs and not win.view and not win.canvas.frame, "reopened without consent")
        yield from self.capture("01-empty")
        yield from self.shortcut("ctrl", "shift", "r")
        yield from self.consent("继续上次浏览？", "继续浏览", "02-continue")
        yield from self.picture(1, "03-second")
        check(win.view.zoom == 1 and not win.view.blocked, "wrong restored position")
        yield from self.shortcut("Left")
        yield from self.picture(0, "04-first")
        yield from self.shortcut("ctrl", "l")
        lib = win.library
        yield from self.wait(lambda: lib.root.get_mapped() and not lib.busy and not lib.jobs and lib.data["root"],
                             "pre-scan catalogue")
        root, = lib.data["root"]
        if self.device_changed:
            check(root["state"] == "recheck" and not lib.rows, "stale device stamps must stay offline")
        else:
            check(root["state"] == "ready" and [(r.id, r.favorite, r.rating) for r, _, _ in lib.rows] ==
                  [(self.prior_ids[0], True, 4), (self.prior_ids[1], False, 0)], "marks lost before rescan")
        yield from self.button(lib.rescan)
        yield from self.wait(lambda: self.generation(2) and lib.active and lib.active.id == self.prior_ids[0]
                             and lib.rating.get_selected() == 4, "restored favorite")
        yield from self.tag("05-tag", create=False)
        self.snapshot("rescanned", 2)
        yield from self.shortcut("Right")
        yield from self.picture(1)
        yield from self.wait(self.ready, "other photo")
        self.replace_sample()
        yield from self.button(lib.rescan)
        yield from self.wait(lambda: self.generation(3) and lib.rows[0][0].id != self.prior_ids[0], "replacement scan")
        yield from self.shortcut("ctrl", "l")
        yield from self.shortcut("ctrl", "n")
        yield from self.wait(lambda: self.app.get_active_window() and self.app.get_active_window() is not win,
                             "new blank viewer")
        self.win = self.app.get_active_window()
        check(not self.win.tabs, "new window is not empty")
        win.close()
        yield from self.wait(lambda: self.win.is_active() and self.win.get_width() == 1920, "single blank viewer")
        yield from self.shortcut("ctrl", "shift", "r")
        yield from self.consent("继续上次浏览？", "继续浏览")
        yield from self.picture(1, "06-unaffected")
        check(self.win.view.blocked == {self.originals[0]: "SG-CHANGED"}, "same-name replacement not blocked")
        yield from self.shortcut("Left")
        yield from self.wait(lambda: self.win.view.index == 0 and not self.win.pending, "refused image")
        check(self.win.canvas.frame is None and self.win.prompt.get_mapped()
              and self.win.explanation.get_text().endswith("SG-CHANGED"), "displayed a replacement")
        yield from self.capture("07-refused")
        self.snapshot("rejected", 3)

    def exercise(self):
        from gallery.app import Window
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "viewer")
        self.win = self.app.get_active_window()
        yield from self.wait(lambda: self.win.is_active() and self.win.get_width() == 1920, "full desktop")
        with Seat() as self.seat:
            yield from self.delay(.35)
            yield from (self.save() if self.phase == "save" else self.restore())
        check(tuple(e["event"] for e in self.events) == ORDER[self.phase][:-1]
              and [digest(p) for p in self.originals] == self.events[0]["originals"], "incomplete run")
        self.win.close()
        self.finished = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=tuple(ORDER))
    parser.add_argument("tag")
    args = parser.parse_args()
    Volume(args.phase, args.tag).run()
