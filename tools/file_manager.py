"""Navigate an actual file manager and send selected local images to the installed viewer."""
import argparse
import json
from pathlib import Path
import subprocess as sp
import time

from PIL import Image
from open_journey import Open, prepare, digest, surfaces
from peer_support import Atspi, application, match, nodes, require, run, screenshot_pixel, wait
from seat_input import Seat


class FileManager(Open):
    def __init__(self, output):
        self.env = prepare(output)
        self.out, self.events = output, []
        self.files = self.out/"拖放 相册"
        self.files.mkdir()
        self.paths = []
        self.colors = [(29, 125, 206), (231, 153, 59), (151, 67, 159)]
        for i, color in enumerate(self.colors, 1):
            path = self.files/f"0{i} 天空 #{i}%.png"
            Image.new("RGB", (480, 360), color).save(path)
            self.paths.append(path)
        self.hashes = [digest(p) for p in self.paths]
        self.record("setup", version=run("pacman", "-Q", "thunar").strip(), hashes=self.hashes)

    def tree(self, app, key):
        found = []
        for n in nodes(app):
            if not n.get_name() or not n.get_state_set().contains(Atspi.StateType.VISIBLE):
                continue
            rect = n.get_extents(Atspi.CoordType.WINDOW)
            found.append(dict(name=n.get_name(), role=n.get_role_name(),
                              rect=[rect.x, rect.y, rect.width, rect.height],
                              selected=n.get_state_set().contains(Atspi.StateType.SELECTED)))
        (self.out/(key+".json")).write_text(json.dumps(found, ensure_ascii=False, indent=2))
        return found

    def present(self, app):
        self.seat.key("ctrl", "2", pause=.6)
        self.seat.key("Home", pause=.5)
        self.capture("browser")
        entries = self.tree(app, "initial")
        self.seat.click(*self.row(entries, 2), button=273)
        self.capture("context")
        entries = self.tree(app, "files")
        row = self.row(entries, 2)
        require(any(e["name"] == self.paths[2].name and e["selected"] for e in entries), "right-click row")
        menu, = [e for e in entries if e["role"] == "menu" and e["name"].startswith("打开方式")
                 and e["rect"][0] >= 0]
        require(menu["rect"][2] > 100 and row[1] > 0, "visible open-with menu")
        self.seat.key("n", pause=.65)
        self.tree(app, "actions")
        self.capture("open-with")
        options = [n for n in nodes(app) if n.get_role() == Atspi.Role.MENU_ITEM and n.get_name() == "天空画廊"
                   and n.get_extents(Atspi.CoordType.WINDOW).width > 1]
        require(len(options) == 1 and options[0].get_n_actions() and options[0].do_action(0), "open with Gallery")
        time.sleep(.5)
        viewer = self.picture(2, "right-click")
        self.capture("opened")
        listing = self.tree(app, "resized")
        self.seat.click(*self.row(listing, 0))
        self.seat.stroke("ctrl", True)
        try:
            time.sleep(.08)
            self.seat.click(*self.row(listing, 1))
        finally:
            self.seat.stroke("ctrl", False)
        time.sleep(.2)
        selected = [e["name"] for e in self.tree(app, "selection") if e["role"] == "table cell"
                    and e["selected"] and e["name"].endswith(".png")]
        require(selected == [p.name for p in self.paths[:2]], "two selected Thunar rows")
        self.record("drag-start", selected=selected)
        self.capture("selected")
        x, y = self.row(listing, 0)
        dest = self.center(viewer)
        self.seat.point(x, y)
        time.sleep(.15)
        self.seat.button(True)
        try:
            time.sleep(.2)
            for i in range(1, 21):
                self.seat.point(round(x+(dest[0]-x)*i/20), round(y+(dest[1]-y)*i/20))
                time.sleep(.045)
            time.sleep(.3)
            self.capture("drag")
        finally:
            self.seat.button(False)
        self.picture(0, "drop")
        self.capture("dropped")
        self.seat.click(*dest)
        for i, (key, index) in enumerate((("Left", 0), ("Right", 1), ("Right", 1), ("Left", 0))):
            self.seat.key(key, pause=.25)
            self.picture(index, "step-"+str(i))
        self.seat.key("ctrl", "w", pause=.4)
        wait(lambda: len(surfaces()) == 1, "close Gallery")
        self.seat.key("ctrl", "w")
        wait(lambda: not surfaces(), "close Thunar")
        default = run("xdg-mime", "query", "default", "image/png").strip()
        require(default == "imv.desktop" and [digest(p) for p in self.paths] == self.hashes
                and set(self.files.iterdir()) == set(self.paths), "source or MIME changed")
        self.record("preserved", hashes=self.hashes, default=default)
        self.record("finished", status=0)

    @staticmethod
    def center(viewer):
        area = viewer["rect"]
        return area["x"]+area["width"]//2, area["y"]+area["height"]//2

    def picture(self, index, name):
        wanted = self.paths[index].name+" — Sky Gallery"
        viewer = wait(lambda: next((n for n in surfaces() if n["name"] == wanted), None), name, 14)
        center = self.center(viewer)
        wait(lambda: match(screenshot_pixel(*center), self.colors[index]), name+" pixel")
        self.record(name, pid=viewer["pid"], index=index, center=center, rgb=screenshot_pixel(*center))
        return viewer

    def row(self, entries, index):
        x, y, w, h = next(v["rect"] for v in entries if v["role"] == "table cell"
                          and v["name"] == self.paths[index].name)
        require(0 <= x < 800 and 0 <= y < 1000 and w >= 120 and h > 0, "visible file row")
        return x+42, y+h//2

    def run(self):
        require(not surfaces(), "private seat not empty")
        with Seat() as self.seat, (self.out/"manager.log").open("xb") as log:
            with sp.Popen(["/usr/bin/thunar", "--window", self.files], env=self.env,
                          stdout=log, stderr=sp.STDOUT) as thunar:
                try:
                    app = wait(lambda: application(thunar.pid), "Thunar AT-SPI")
                    wait(lambda: any(n["pid"] == thunar.pid and n.get("focused") for n in surfaces()), "Thunar")
                    time.sleep(.8)
                    self.present(app)
                except BaseException:
                    self.capture("unexpected")
                    raise
                finally:
                    if thunar.poll() is None:
                        thunar.terminate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    FileManager(args.evidence).run()
