"""Mutate only generated copies via the installed file manager on a private seat."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import time

from bench_support import Process
from peer_support import (Atspi, application, count_tabs, match, nodes, require, run,
                          screenshot_pixel, selected, wait)
from session_journey import Sessions, focus, holder, owner, surface


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def item(app, caption, role=Atspi.Role.PUSH_BUTTON):
    return next((n for n in nodes(app) if n.get_role() == role and n.get_name() == caption
                 and n.get_state_set().contains(Atspi.StateType.VISIBLE)), None)


def press(app, caption):
    node = wait(lambda: item(app, caption), caption, 5)
    action = node.get_action_iface()
    require(action and action.do_action(0), "button "+caption)
    time.sleep(.38)


class PeerFiles(Sessions):
    def locate(self, expected):
        focus(self.primary)
        since = time.monotonic_ns()
        self.seat.key("ctrl", "j")
        wait(lambda: self.event("reveal", since, accepted=True), "reveal")
        wait(lambda: selected(self.harbor, False)[:1] == [expected.name], "correct Harbor row")
        focus(self.h.pid)
        self.record("located", name=expected.name, tabs=count_tabs(self.harbor))

    def search(self):
        key = self.seat.key
        self.h = self.start("harbor", ["/usr/bin/sky-harbor", "--file-manager", "--new-window", "--",
                                      str(self.photos)])
        wait(lambda: owner() and holder(owner()) == self.h.pid, "Harbor on private bus")
        self.harbor = wait(lambda: application(self.h.pid), "Harbor application")
        wait(lambda: count_tabs(self.harbor) == 1, "folder")
        time.sleep(.35)
        key("ctrl", "f", pause=.28)
        for char in "picked":
            key(char, pause=.04)
        key("Return", pause=.87)
        key("Tab")
        key("Down")
        wait(lambda: selected(self.harbor, True)[:2] == [self.paths[0].name, str(self.paths[0].parent)],
             "first search result")
        key("ctrl", "a")
        key("ctrl", "c", pause=.34)
        self.gallery = Process(["env", "GTK_A11Y=atspi", self.viewer, "--", self.paths[0]], self.log("viewer"))
        self.primary = self.gallery.proc.pid
        self.children.append(self.gallery.proc)
        wait(lambda: self.picture(self.primary, 0), "first picture")
        self.app = wait(lambda: application(self.primary), "Gallery application")
        key("ctrl", "v")
        wait(lambda: self.event("selection", count=20, index=0), "exact Harbor selection")
        wait(lambda: self.picture(self.primary, 0), "after selection")
        self.capture("01-list")
        self.record("import", count=20, index=0, intact=True)

    def move(self):
        key = self.seat.key
        source, neighbour = self.paths[:2]
        before = source.stat()
        self.locate(source)
        key("F2", pause=.45)
        wait(lambda: item(self.harbor, "重命名"), "rename question")
        key("ctrl", "a")
        run("wtype", "--", "renamed.jpg")
        time.sleep(.25)
        self.capture("02-name")
        press(self.harbor, "重命名")
        renamed = source.with_name("renamed.jpg")
        wait(lambda: renamed.exists() and not source.exists(), "real rename")
        require(renamed.stat().st_ino == before.st_ino and digest(renamed) == self.rows[0]["sha256"],
                "source after rename")
        self.paths[0] = renamed
        self.record("harbor-rename", same_inode=True, sha256=digest(renamed))
        wait(lambda: self.picture(self.primary, 0), "Gallery still displays old name", 5)
        self.capture("03-renamed")
        self.locate(renamed)
        self.record("rename", correct=True)
        key("ctrl", "x", pause=.32)
        focus(self.primary)
        key("Right")
        wait(lambda: self.picture(self.primary, 1), "next picture in other folder")
        self.locate(neighbour)
        focus(self.primary)
        key("Left")
        wait(lambda: self.picture(self.primary, 0), "return before move")
        focus(self.h.pid)
        key("ctrl", "v", pause=.42)
        moved = neighbour.parent/renamed.name
        wait(lambda: moved.exists() and not renamed.exists(), "real move")
        require(moved.stat().st_ino == before.st_ino and digest(moved) == self.rows[0]["sha256"],
                "source after move")
        self.paths[0] = moved
        wait(lambda: self.event("relocated", count=1, index=0, across=True), "cross-folder transfer", 5)
        self.locate(moved)
        require(self.picture(self.primary, 0) and count_tabs(self.harbor) == 3, "correct folder for new path")
        self.capture("04-moved")
        self.record("move", same_inode=True, sha256=digest(moved), tabs=3)

    def recycle(self):
        key = self.seat.key
        original = self.paths[0]
        trash = Path(self.env["XDG_DATA_HOME"])/"Trash"
        require(trash.parent.parent == self.root and not list((trash/"files").glob("*")), "private trash")
        key("Delete", pause=.45)
        wait(lambda: item(self.harbor, "移入回收站"), "recycle confirmation")
        require(original.exists(), "premature delete")
        self.capture("05-confirm")
        press(self.harbor, "移入回收站")
        wait(lambda: not original.exists(), "Harbor recycled")
        recycled, = (trash/"files").iterdir()
        info, = (trash/"info").iterdir()
        require(digest(recycled) == self.rows[0]["sha256"] and info.name == recycled.name+".trashinfo",
                "recycled original")
        self.paths[0] = recycled
        wait(lambda: self.event("changed", index=0, draft=False), "retire recycled pixels", 6)
        require(not self.picture(self.primary, 0), "showing deleted file")
        self.capture("06-recycled")
        self.record("recycle", sha256=digest(recycled), recovery_info=digest(info), displayed=False)
        focus(self.primary)
        key("Right")
        wait(lambda: self.picture(self.primary, 1), "next item after recycling")
        self.locate(self.paths[1])

    def replace(self):
        key = self.seat.key
        source = self.paths[1]
        folder = self.root/"kept"
        folder.mkdir()
        # Preserve the original in the fixture directory, then atomically
        # install a differently coloured file at the very same pathname.
        saved = folder/source.name
        os.link(source, saved)
        temp = folder/"replacement.jpg"
        temp.write_bytes(self.paths[9].read_bytes())
        when = time.monotonic_ns()
        temp.replace(source)
        self.paths[1] = saved
        wait(lambda: self.event("changed", when, index=1, draft=False), "reject changed identity", 6)
        require(source.stat().st_ino != saved.stat().st_ino and digest(saved) == self.rows[1]["sha256"]
                and digest(source) == self.rows[9]["sha256"], "wrong replacement file")
        node = surface(self.primary)["rect"]
        color = screenshot_pixel(node["x"]+node["width"]//2, node["y"]+node["height"]//2)
        require(not any(match(color, self.rows[i]["rgb"]) for i in (1, 9)), "mixed identities")
        self.capture("07-replaced")
        focus(self.primary)
        key("Right")
        wait(lambda: self.picture(self.primary, 2), "recovery after replacement")
        start = time.monotonic_ns()
        key("Left")
        wait(lambda: self.event("loaded", start) and not self.picture(self.primary, 2), "return")
        time.sleep(.45)
        color = screenshot_pixel(node["x"]+node["width"]//2, node["y"]+node["height"]//2)
        require(not self.event("paint", start) and not any(match(color, self.rows[i]["rgb"]) for i in (1, 9)),
                "silent substitution")
        self.capture("08-refused")
        focus(self.h.pid)
        key("F5", pause=.5)
        key("Home", pause=.3)
        wait(lambda: selected(self.harbor, False)[:1] == [source.name], "replacement row")
        key("ctrl", "c", pause=.38)
        focus(self.primary)
        start = time.monotonic_ns()
        key("ctrl", "v")
        wait(lambda: self.event("selection", start, index=0, count=1), "user reselected replacement")
        wait(lambda: match(screenshot_pixel(node["x"]+node["width"]//2, node["y"]+node["height"]//2),
                           self.rows[9]["rgb"]), "explicit replacement content")
        self.capture("09-reselected")
        self.record("replace", new=digest(source), prior=digest(saved), substituted=False, recovered=True,
                    selected_again=True)

    def present(self):
        require(not owner(), "file manager service already in use")
        self.search()
        self.move()
        self.recycle()
        self.replace()
        self.unchanged()
        focus(self.primary)
        self.seat.key("ctrl", "w")
        require(self.gallery.proc.wait(timeout=8) == 0, "Gallery close")
        focus(self.h.pid)
        self.seat.key("ctrl", "q")
        require(self.h.wait(timeout=8) == 0, "Harbor close")
        self.record("finished", preserved=30, status=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--installed", action="store_true")
    options = parser.parse_args()
    PeerFiles(options.output, options.installed).exercise()
