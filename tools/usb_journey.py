"""Observe removal and re-enumeration of a dedicated virtual USB disk.

The lab controller owns the device. This process is unprivileged and can only
request transitions over the socket inherited from the fixture.
"""
import argparse
import gc
import json
import os
from pathlib import Path
import socket
import time
import weakref

from destination_journey import DestinationJourney
from gtk_journey import check, digest


class Removable(DestinationJourney):
    def transition(self, name):
        self.control.sendall(name.encode("ascii"))
        start = time.monotonic()
        while True:
            try:
                data = json.loads(self.control.recv(4096))
                break
            except BlockingIOError:
                check(time.monotonic()-start < 45, "device transition timeout")
                yield
        check(data["action"] == name, "wrong transition")
        self.record(name, **data)
        return data

    def reject(self, dialog, plan, again=False):
        from gallery.storage import process_batch, MESSAGES
        dialog.submit.emit("clicked")
        code = "WRITE-CHANGED" if again else "WRITE-OFFLINE"
        yield from self.rejected(dialog, MESSAGES[code])
        outcomes = list(process_batch(plan, "export"))
        check([(r.status, r.code) for r in outcomes] == [("失败", code)]*2, "unsafe batch")
        self.record("remounted-save" if again else "offline-save", single=code,
                    batch=[r.code for r in outcomes], draft=True, notice=dialog.error.get_text())
        yield from self.capture("reselect" if again else "offline")

    def exercise(self):
        from gallery.app import Window
        from gallery.catalog import Catalog
        from gallery.catalog_scan import volume
        from gallery.edits import Edit
        from gallery.engine import decode
        from gallery.storage import batch_plan, process_batch
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        self.win = win = self.app.get_active_window()
        yield from self.ready()
        base = self.mount
        check(self.wayland and os.getuid() == 1000 and base.parent.parent == Path("/run")
              and base.name == self.folder.parent.name and not base.exists(), "new lab directory required")
        device = yield from self.transition("start")
        check(base.resolve() == base and base.stat().st_uid == os.getuid() and not list(base.iterdir())
              and base.stat().st_dev != self.folder.stat().st_dev and os.path.ismount(base.parent)
              and volume(base.stat().st_dev) == "uuid-"+device["volume"], "not the selected test volume")
        source, out = base/"相册", base/"输出"
        source.mkdir()
        out.mkdir()
        original = source/"外接照片.png"
        original.write_bytes(self.paths[1].read_bytes())
        catalog = Catalog(self.folder/"photos.sqlite3")
        check(not catalog.scan(source, {"png"}).errors, "catalog scan")
        item, = catalog.query()
        catalog.mark(item.id, favorite=True, rating=4)
        check(digest(original) == self.refs[1]["sha256"], "source")
        plan = batch_plan(self.paths, out, "照片-", extension="png")
        check(len(plan) == 2 and not any(r.conflict for r in plan), "batch preview")
        win.editor.apply(Edit("rotate", (90,)))
        yield from self.ready()
        self.draft = win.canvas.frame.rgba
        check(win.canvas.logical_size() == (640, 960), "rotation")
        dialog = yield from self.save()
        dialog.destination(out)
        dialog.name.set_text("已确认.png")
        yield from self.wait(dialog.selection.done, "folder selection")
        dialog.selection.result()
        self.record("before", source=digest(original), marked=item.id, preview=len(plan), draft=[640, 960])
        yield from self.capture("selected")
        result = yield from self.transition("drop")
        check(result["block_absent"] and result["link_absent"] and result["authorized"] is False
              and not base.exists() and not os.path.ismount(base.parent), "not disconnected")
        check(catalog.probe()[0]["state"] == "offline" and not catalog.query(), "catalog state")
        saved, = catalog.query(include_offline=True)
        check(saved.id == item.id and not saved.available and saved.rating == 4 and saved.favorite, "lost marks")
        self.record("detached", marked=saved.id, state="offline", rating=saved.rating, favorite=saved.favorite)
        yield from self.reject(dialog, plan)
        check(not list(base.parent.iterdir()), "wrote to underlying directory")
        back = yield from self.transition("attach")
        check(device["volume"] == back["volume"] and volume(base.stat().st_dev) == "uuid-"+back["volume"]
              and catalog.probe()[0]["state"] == "recheck" and not catalog.query(), "missing recheck")
        check(not catalog.scan(source, {"png"}).errors, "rescan")
        active, = catalog.query()
        check(active.id == item.id and active.rating == 4 and active.favorite and active.available
              and active.digest == digest(original) == self.refs[1]["sha256"], "device identity")
        self.record("checked", marked=active.id, state="ready", rating=active.rating, favorite=active.favorite,
                    recheck=True, source=digest(original))
        yield from self.reject(dialog, plan, again=True)
        check(not list(out.iterdir()), "unexpected output before explicit choice")
        dialog.destination(out)
        yield from self.wait(dialog.selection.done, "reselected folder")
        dialog.selection.result()
        dialog.submit.emit("clicked")
        yield from self.ready()
        target = out/"已确认.png"
        check(win.view.current == target and decode(target).rgba == self.draft, "reopen draft")
        rows = batch_plan(self.paths, out, "照片-", extension="png")
        check([r.status for r in process_batch(rows, "export")] == ["成功", "成功"], "new preview")
        check(set(out.iterdir()) == {target, *(r.target for r in rows)} and all(
            decode(r.target).rgba == decode(r.source).rgba for r in rows), "new exports")
        for path in out.iterdir():
            (self.folder/path.name).write_bytes(path.read_bytes())
        check(digest(original) == self.refs[1]["sha256"] and
              all(digest(p) == r["sha256"] for p, r in zip(self.paths, self.refs)), "sources changed")
        self.record("preserved", hashes=[digest(p) for p in self.paths], restored=digest(target),
                    exports=[digest(r.target) for r in rows], source=digest(original), premature_writes=0)
        yield from self.capture("saved")
        win.accept(self.paths, exact=True)
        yield from self.ready()
        # The two batch previews and the completed dialog each keep a
        # directory descriptor alive. Drop the driver's references before
        # asking for a normal unmount. Never close an application-owned fd.
        handles = [weakref.ref(plan[0].destination), weakref.ref(rows[0].destination),
                   weakref.ref(dialog.selection.result())]
        del plan, rows, dialog
        gc.collect()
        yield from self.wait(lambda: all(ref() is None for ref in handles), "release export folders")
        yield from self.transition("end")
        self.finished = True
        win.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--mount", required=True, type=Path)
    parser.add_argument("--control", required=True, type=int)
    args = parser.parse_args()
    with socket.socket(fileno=args.control) as control:
        check(control.family == socket.AF_UNIX and control.type == socket.SOCK_SEQPACKET, "private controller")
        control.setblocking(False)
        case = Removable(args.evidence, True)
        case.control, case.mount = control, args.mount
        case.run()
