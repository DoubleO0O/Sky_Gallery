"""Observe actual label and favorite behavior on a disposable Arch seat.

Use only visible Harbor controls and its public FileManager1 interface. Only
Gallery's own isolated database is inspected, in SQLite read-only mode.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import os
import sqlite3
import time
import xml.etree.ElementTree as ET

from peer_files import PeerFiles, digest, item, press
from peer_support import Atspi, nodes, require, run, selected, wait
from session_journey import MANAGER, focus, holder, login, owner


def visible(node):
    return node.get_state_set().contains(Atspi.StateType.VISIBLE)


def named(root, text, role=None):
    return next((n for n in nodes(root) if (role is None or n.get_role() == role)
                 and visible(n) and n.get_name() == text), None)


def checked(root, text):
    box = next((n for n in nodes(root) if visible(n) and n.get_role() == Atspi.Role.CHECK_BOX
                and n.get_name().split(" · ")[-1] == text), None)
    return bool(box and box.get_state_set().contains(Atspi.StateType.CHECKED))


def clear_membership(dialog, seat):
    # This GTK checkbox may expose zero AT-SPI actions. Navigate the actual
    # dialog and operate only the focused, still-checked synthetic tag.
    def target():
        return named(dialog, "紫色 · HarborViolet", Atspi.Role.CHECK_BOX)

    wait(target, "Harbor own tag")
    for _ in range(20):
        tag = target()
        require(tag and tag.get_state_set().contains(Atspi.StateType.CHECKED), "tag not selected")
        if tag.get_state_set().contains(Atspi.StateType.FOCUSED):
            seat.key("space")
            wait(lambda: target() and not checked(dialog, "HarborViolet"), "membership cleared")
            return
        seat.key("Tab")
    raise AssertionError("Harbor tag not reachable by keyboard")


def set_entry(dialog, name):
    entries = [n for n in nodes(dialog) if visible(n) and n.get_state_set().contains(Atspi.StateType.EDITABLE)]
    require(len(entries) == 1, "ambiguous label input")
    entry = entries[0]
    require(entry.get_editable_text_iface().set_text_contents(name), "enter label")
    wait(lambda: Atspi.Text.get_character_count(entry) == len(name)
         and Atspi.Text.get_text(entry, 0, len(name)) == name, "label input visible")


class PeerMarks(PeerFiles):
    def interface(self):
        unique = owner()
        require(unique and holder(unique) == self.h.pid and login(self.h.pid) == login(self.primary)
                == login(os.getpid()), "cross-login test")
        xml = run("busctl", "--user", "--no-pager", "--xml-interface", "introspect", unique,
                  "/org/freedesktop/FileManager1")
        interface = ET.fromstring(xml).find("interface[@name='"+MANAGER+"']")
        require(interface is not None and owner() == unique, "visible FileManager1 service")
        methods = sorted(n.attrib["name"] for n in interface.findall("method"))
        self.record("interface", methods=methods, same_login=True)

    def harbor_form(self):
        focus(self.h.pid)
        wait(lambda: selected(self.harbor, False)[:1] == [self.paths[0].name], "single photo in Harbor")
        self.seat.key("ctrl", "m", pause=.45)
        form = wait(lambda: named(self.harbor, "彩色标签", Atspi.Role.DIALOG), "label dialog")
        wait(lambda: item(form, "应用") and item(form, "取消")
             and named(form, "为 1 项设置彩色标签"), "exactly one photo")
        return form

    def observe_harbor(self, name):
        controls = [n.get_name().casefold() for n in nodes(self.harbor) if visible(n)]
        self.record(name, own=checked(self.harbor, "HarborViolet"), gallery=checked(self.harbor, "GalleryBlue"),
                    favorite_control=any("收藏" in s or "favorite" in s or "favourite" in s for s in controls))

    def observe_gallery(self, name):
        self.record(name, own=checked(self.app, "GalleryBlue"), harbor=checked(self.app, "HarborViolet"))

    def organizer(self):
        focus(self.primary)
        press(self.app, "整理…")
        dialog = wait(lambda: named(self.app, "整理图片"), "Gallery label editor")
        tab = wait(lambda: named(dialog, "彩色标签"), "Gallery labels tab")
        action = tab.get_action_iface()
        if not action or not action.get_n_actions() or not action.do_action(0):
            require(tab.get_component_iface().grab_focus(), "label tab focus")
            self.seat.key("space")
        wait(lambda: named(dialog, "选择标签颜色"), "label page")
        return dialog

    def read_local(self):
        require(self.db.is_file() and not self.db.is_symlink(), "Gallery catalogue")
        with closing(sqlite3.connect(self.db.as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            count, = db.execute("SELECT count(*) FROM pictures WHERE present").fetchone()
            rows = db.execute("""SELECT p.favorite,p.revision,c.name,c.color FROM pictures AS p
                JOIN memberships AS m ON m.picture=p.id JOIN collections AS c ON c.id=m.collection
                WHERE p.present AND p.digest=? AND c.kind='tag' ORDER BY c.name""", (self.rows[0]["sha256"],)
            ).fetchall()
            require(len(rows) == 1, "unique local label for original")
            favorite, revision, name, color = rows[0]
        return dict(count=count, selected=bool(favorite), revision=revision, tag=name, color=color)

    def present(self):
        config = Path(self.env["XDG_CONFIG_HOME"])/"sky-gallery"
        self.db = Path(self.env["XDG_DATA_HOME"])/"sky-gallery"/"library.sqlite3"
        require(not owner() and config.parent.parent == self.root and self.db.parents[2] == self.root
                and not self.db.exists() and not config.exists(), "new private test profile")
        config.mkdir(mode=0o700)
        (config/"settings.json").write_text(json.dumps(dict(features=["library"], formats=["jpeg"])))
        self.search()
        self.interface()
        self.locate(self.paths[0])
        dialog = self.harbor_form()
        set_entry(dialog, "HarborViolet")
        self.capture("02-harbor-create")
        press(dialog, "应用")
        wait(lambda: not named(self.harbor, "彩色标签", Atspi.Role.DIALOG), "Harbor label saved")
        time.sleep(.8)
        dialog = self.harbor_form()
        wait(lambda: checked(dialog, "HarborViolet"), "Harbor label membership")
        self.observe_harbor("harbor-selected")
        self.capture("03-harbor")
        press(dialog, "取消")

        focus(self.primary)
        require(not self.db.exists(), "implicit Gallery index")
        self.seat.key("f")
        wait(lambda: item(self.app, "添加目录并收藏"), "scope confirmation")
        self.capture("04-confirm")
        press(self.app, "添加目录并收藏")
        wait(lambda: item(self.app, "取消收藏") and self.db.is_file(), "indexed favorite", 90)
        dialog = self.organizer()
        self.observe_gallery("before-gallery-tag")
        self.capture("05-gallery-before")
        set_entry(dialog, "GalleryBlue")
        press(self.app, "新建并加入")
        wait(lambda: checked(self.app, "GalleryBlue"), "Gallery label membership")
        self.observe_gallery("gallery-selected")
        self.capture("06-gallery")
        press(self.app, "完成")
        self.record("local", **self.read_local())
        for name, caption in (("unstarred", "收藏当前图片"), ("restored", "取消收藏")):
            self.seat.key("f", pause=.45)
            wait(lambda: item(self.app, caption), "visible Gallery favorite state")
            self.record(name, **self.read_local())
            self.capture("07-"+name)

        dialog = self.harbor_form()
        self.observe_harbor("harbor-check")
        self.capture("08-harbor-check")
        clear_membership(dialog, self.seat)
        press(dialog, "应用")
        time.sleep(1)
        dialog = self.harbor_form()
        wait(lambda: named(dialog, "紫色 · HarborViolet", Atspi.Role.CHECK_BOX), "definition retained")
        self.observe_harbor("harbor-cleared")
        self.capture("09-cleared")
        press(dialog, "取消")
        self.organizer()
        self.observe_gallery("gallery-check")
        self.capture("10-gallery-check")
        press(self.app, "完成")
        time.sleep(3)
        self.record("settled", **self.read_local())
        self.unchanged()
        focus(self.primary)
        self.seat.key("ctrl", "w")
        require(self.gallery.proc.wait(timeout=8) == 0, "Gallery exit")
        focus(self.h.pid)
        self.seat.key("ctrl", "q")
        require(self.h.wait(timeout=8) == 0, "Harbor exit")
        self.unchanged()
        snapshot = self.out/"gallery.sqlite3"
        require(not snapshot.exists() and self.db.is_file() and not self.db.is_symlink(), "private evidence")
        with closing(sqlite3.connect(self.db.as_uri()+"?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(snapshot)) as copy:
                source.backup(copy)
        self.record("finished", preserved=30, status=0, snapshot=digest(snapshot))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--installed", action="store_true")
    options = parser.parse_args()
    PeerMarks(options.output, options.installed).exercise()
