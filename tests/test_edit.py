"""Real encodes, isolated reopens and original-file preservation checks."""
import fcntl
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from gallery.engine import decode
from gallery.model import View
from gallery.edits import Edit, apply_edits, loss_notes
from gallery.storage import (Destination, SaveError, export, batch_plan, process_batch,
                             safe_rename, checked_trash)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Editor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "有 空格 #1.png"
        im = Image.new("RGBA", (120, 80), (0, 0, 255, 255))
        ImageDraw.Draw(im).rectangle((0, 0, 59, 39), fill=(255, 0, 0, 255))
        im.putpixel((119, 79), (0, 0, 0, 0))
        im.save(self.src)
        self.frame = decode(self.src, kind="png")
        self.initial = sha(self.src)

    def unchanged(self):
        self.assertEqual(sha(self.src), self.initial)

    def reopen(self, label, operations, size=None, fmt="png", q=92):
        target = self.root / (label+"."+fmt)
        frame = apply_edits(self.frame, operations)
        result = export(self.src, target, frame, quality=q)
        again = decode(target, kind=fmt)
        self.assertEqual(result, again.identity)
        self.assertEqual(again.info["format"], fmt.upper())
        self.assertEqual((again.width, again.height), size or (120, 80))
        if fmt == "png":
            self.assertEqual(again.rgba, frame.rgba)
        self.unchanged()
        return again

    def test_geometry_history_and_roundtrip(self):
        v = View([self.src, self.src])
        v.edit(Edit("crop", (10, 20, 80, 55)))
        self.assertFalse(v.step(1))
        self.assertEqual(self.reopen("裁剪", v.edits, (80, 55)).pixel(0, 0), (255, 0, 0, 255))
        v.edit(Edit("rotate", (90,)))
        self.assertEqual(self.reopen("旋转", v.edits, (55, 80)).pixel(54, 0), (255, 0, 0, 255))
        self.assertTrue(v.undo())
        self.assertTrue(v.undo())
        self.assertFalse(v.undo())
        self.assertEqual(apply_edits(self.frame, v.edits).rgba, self.frame.rgba)
        self.assertTrue(v.redo_edit())
        self.assertTrue(v.redo_edit())
        self.assertEqual(self.reopen("恢复", v.edits, (55, 80)).pixel(54, 0), (255, 0, 0, 255))
        for axis, point in (("horizontal",(119, 0)), ("vertical",(0, 79))):
            f = self.reopen(axis, [Edit("flip", (axis,))])
            self.assertEqual(f.pixel(*point), (255, 0, 0, 255))
        self.reopen("缩放", [Edit("resize", (64, 56))], (64, 56))

    def test_marks_mosaic_and_adjustment(self):
        red = (255, 60, 12, 255)
        text = self.reopen("标注", [Edit("text", (5, 4, "Sky", 20, red))])
        self.assertNotEqual(self.frame.rgba, text.rgba)
        for kind, args in [("arrow", (10, 10, 100, 60, 4, red)),
                           ("brush", (((10, 10), (50, 60), (100, 60)), 6, red))]:
            frame = self.reopen(kind, [Edit(kind, args)])
            self.assertEqual(frame.pixel(100, 60), red)
            self.assertEqual(frame.pixel(5, 70), self.frame.pixel(5, 70))
        masked = self.reopen("局部", [Edit("mosaic", (30, 15, 60, 50, 16))])
        self.assertNotEqual(masked.rgba, self.frame.rgba)
        self.assertEqual(masked.pixel(20, 10), self.frame.pixel(20, 10))
        dark = self.reopen("调色", [Edit("adjust", (.5, 1., 1.))])
        self.assertLess(dark.pixel(5, 5)[0], 135)
        self.assertEqual(dark.pixel(119, 79)[3], 0)

    def test_opaque_channel_does_not_warn_of_transparent_pixels(self):
        opaque = self.root/"不透明.png"
        im = Image.new("RGBA", (120, 80), (7, 40, 120, 255))
        im.save(opaque)
        frame = decode(opaque, kind="png")
        self.assertTrue(frame.info["alpha"])
        self.assertNotIn("透明区域", "".join(loss_notes(frame, "jpeg")))
        self.assertFalse(frame.info["transparent"])
        im.putpixel((2, 2), (1, 2, 3, 250))
        im.save(opaque)
        translucent = decode(opaque, kind="png")
        self.assertTrue(translucent.info["transparent"])
        self.assertIn("透明区域", "".join(loss_notes(translucent, "jpeg")))
        cropped = apply_edits(translucent, [Edit("crop", (10, 10, 30, 30))])
        self.assertFalse(cropped.info["transparent"])
        self.assertNotIn("透明区域", "".join(loss_notes(cropped, "jpeg")))

    def test_preloaded_animation_checks_alpha_on_each_frame(self):
        movie = self.root/"逐帧.png"
        images = [Image.new("RGBA", (16, 12), (i*70, 32, 150, 255)) for i in range(3)]
        images[1].putpixel((9, 7), (90, 60, 87, 80))
        images[0].save(movie, save_all=True, append_images=images[1:], duration=150, loop=0)
        upcoming = []
        start = decode(movie, kind="apng", following=upcoming)
        frames = [start, *upcoming]
        self.assertEqual([f.pixel(9, 7)[3] for f in frames], [255, 80, 255])
        self.assertEqual([f.info["transparent"] for f in frames], [False, True, False])
        self.assertEqual(["透明区域" in "".join(loss_notes(f, "jpeg")) for f in frames],
                         [False, True, False])

    def test_quality_metadata_and_alpha_warnings(self):
        self.assertIn("透明", "".join(loss_notes(self.frame, "jpeg")))
        other = dict(self.frame.info, icc="sRGB", parts=3, embedded_metadata=True, media="animation")
        from dataclasses import replace
        notes = "".join(loss_notes(replace(self.frame, info=other), "png"))
        for word in ("ICC", "动画", "元数据"):
            self.assertIn(word, notes)
        lo = self.reopen("低", [], fmt="jpeg", q=15)
        hi = self.reopen("高", [], fmt="jpeg", q=95)
        self.assertLess(lo.identity[2], hi.identity[2])
        self.assertNotEqual(lo.rgba, hi.rgba)
        self.reopen("网页", [], fmt="webp")
        for action in [Edit("crop", (-1, 0, 10, 10)), Edit("resize", (400000, 1000)),
                       Edit("adjust", (float("nan"), 1., 1.)), Edit("bad", ())]:
            with self.assertRaises(ValueError):
                apply_edits(self.frame, [action])
        self.unchanged()

    def test_recover_edited_pixels_only_to_a_new_explicitly_selected_destination(self):
        frame = apply_edits(self.frame, [Edit("rotate", (90,))])
        recovered = self.root/"recovered.png"
        other = self.root/"elsewhere"
        other.mkdir()
        self.src.write_bytes(b"another file")
        with self.assertRaises(SaveError):
            export(self.src, recovered, frame)
        selected = Destination(self.root)
        for dest, image, opts in ((self.src, frame, {"destination": selected}),
                                  (self.src, frame, {"destination": selected, "replace_source": True}),
                                  (recovered, self.frame, {"destination": selected}),
                                  (recovered, frame, {}), (other/"else.png", frame, {"destination": selected})):
            with self.subTest(dest=dest, opts=opts), self.assertRaises(SaveError):
                export(self.src, dest, image, recover=True, **opts)
        self.assertFalse(recovered.exists())
        export(self.src, recovered, frame, recover=True, destination=selected)
        self.assertEqual(decode(recovered).rgba, frame.rgba)
        self.assertEqual(self.src.read_bytes(), b"another file")
        self.src.unlink()
        with self.assertRaises(SaveError):
            export(self.src, recovered, frame, recover=True, destination=selected)
        second = self.root/"deleted.png"
        export(self.src, second, frame, recover=True, destination=selected)
        self.assertEqual(decode(second).rgba, frame.rgba)
        self.assertFalse(self.src.exists())

    def test_default_refuses_overwrite_symlinks_and_changed_source(self):
        target = self.root/"taken.png"
        target.write_bytes(b"owned")
        for dest in (self.src, target):
            with self.assertRaises(SaveError):
                export(self.src, dest, self.frame)
        with self.assertRaises(SaveError):
            export(self.src, target, self.frame, replace_source=True)
        symlink = self.root/"pointer.png"
        symlink.symlink_to(self.src)
        with self.assertRaises(SaveError):
            export(self.src, symlink, self.frame)
        with self.assertRaises(SaveError):
            export(symlink, self.root/"new.png", self.frame)
        self.assertEqual(target.read_bytes(), b"owned")
        self.unchanged()
        self.src.write_bytes(b"external edit")
        with self.assertRaises(SaveError):
            export(self.src, self.src, self.frame, replace_source=True)
        self.assertEqual(self.src.read_bytes(), b"external edit")

    def test_confirmed_overwrite_reopens_and_rejects_locks(self):
        updated = apply_edits(self.frame, [Edit("rotate", (90,))])
        with self.src.open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(SaveError):
                export(self.src, self.src, updated, replace_source=True)
        self.unchanged()
        export(self.src, self.src, updated, replace_source=True)
        self.assertEqual(decode(self.src).rgba, updated.rgba)

    def test_interruption_conflicts_no_space_and_disconnect(self):
        target = self.root/"new.png"
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(SaveError):
            export(self.src, target, self.frame, cancel=cancel)
        with patch("gallery.storage.os.fsync", side_effect=OSError(28, "full")):
            with self.assertRaises(SaveError):
                export(self.src, target, self.frame)
        self.assertFalse(target.exists())
        self.assertFalse(list(self.root.glob(".sky-gallery-*")))
        self.unchanged()
        directory = self.root/"device"
        directory.mkdir()
        with self.assertRaises(SaveError):
            export(self.src, directory/target.name, self.frame,
                   before_commit=lambda: directory.rename(self.root/"disconnected"))
        self.unchanged()
        with self.assertRaises(SaveError):
            export(self.src, target, self.frame, before_commit=lambda: target.write_bytes(b"winner"))
        self.assertEqual(target.read_bytes(), b"winner")
        self.unchanged()
        with self.assertRaises(SaveError):
            export(self.src, self.src, self.frame, replace_source=True,
                   before_commit=lambda: self.src.write_bytes(b"external"))
        self.assertEqual(self.src.read_bytes(), b"external")

    def test_subprocess_exit_before_commit(self):
        script = """import os, sys
from pathlib import Path
from gallery.engine import decode
from gallery.storage import export
p = Path(sys.argv[1])
export(p, p, decode(p), replace_source=True, before_commit=lambda: os._exit(17))
"""
        result = subprocess.run([sys.executable, "-B", "-c", script, self.src], timeout=20)
        self.assertEqual(result.returncode, 17)
        self.unchanged()

    def test_no_exchange_never_uses_blind_replace(self):
        with patch("gallery.storage._rename", side_effect=OSError(22, "no exchange")):
            with self.assertRaises(SaveError) as reply:
                export(self.src, self.src, self.frame, replace_source=True)
        self.assertEqual(reply.exception.code, "WRITE-UNSAFE")
        self.unchanged()

    def test_roundtrip_tiff_readonly_and_unrelated_link(self):
        self.reopen("无损", [], fmt="tiff")
        alias = self.root/"alias.png"
        os.link(self.src, alias)
        with self.assertRaises(SaveError):
            export(self.src, self.src, decode(self.src), replace_source=True)
        self.unchanged()
        self.assertEqual(sha(alias), self.initial)
        alias.unlink()
        try:
            self.src.chmod(0o444)
            readonly = decode(self.src)
            with self.assertRaises(SaveError):
                export(self.src, self.src, readonly, replace_source=True)
            self.unchanged()
        finally:
            self.src.chmod(0o600)

    def test_batch_conflicts_cancel_rename_and_verified_export(self):
        second = self.root/"2.png"
        second.write_bytes(self.src.read_bytes())
        inputs = [self.src, second]
        conflict = self.root/"编号-001.png"
        conflict.write_bytes(b"conflict")
        plan = batch_plan(inputs, self.root, "编号-", start=1)
        self.assertTrue(plan[0].conflict)
        self.assertFalse(plan[1].conflict)
        reply = list(process_batch(plan, "rename"))
        self.assertEqual([r.status for r in reply], ["跳过", "成功"])
        self.assertEqual(sha(plan[1].target), self.initial)
        self.assertEqual(conflict.read_bytes(), b"conflict")
        inputs[1] = plan[1].target
        plan = batch_plan(inputs, self.root, "导出-", extension="jpeg")
        token = threading.Event()
        token.set()
        self.assertEqual([r.status for r in process_batch(plan, "export", cancel=token)], ["取消"]*2)
        self.assertEqual([r.status for r in process_batch(plan, "export")], ["成功"]*2)
        for row in plan:
            self.assertEqual(decode(row.target).info["format"], "JPEG")
        with self.assertRaises(ValueError):
            batch_plan(inputs, self.root, "../outside")
        self.unchanged()

    def test_stale_selection_never_renames_or_exports_a_replacement(self):
        from gallery.exchange import prepare
        selected = prepare([self.src])
        other = self.root/"replacement.png"
        other.write_bytes(self.src.read_bytes())
        other.replace(self.src)
        for operation in ("rename", "export"):
            with self.subTest(operation=operation):
                plan = batch_plan(selected.files, self.root, "result-", stamps=selected.stamps)
                result = next(process_batch(plan, operation))
                self.assertEqual(result.status, "跳过")
                self.assertIn("已变化", result.code)
                self.assertFalse(plan[0].target.exists())
                self.unchanged()

    def test_replacement_after_review_and_identity_after_rename(self):
        from gallery.exchange import prepare, same_file
        selected = prepare([self.src])
        plan = batch_plan(selected.files, None, "result-", stamps=selected.stamps)
        fresh = self.root/"other.png"
        fresh.write_bytes(self.src.read_bytes())
        fresh.replace(self.src)
        result = next(process_batch(plan, "rename"))
        self.assertEqual((result.status, result.code), ("失败", "WRITE-CHANGED"))
        self.unchanged()
        self.assertFalse(plan[0].target.exists())
        updated = prepare([self.src])
        plan = batch_plan(updated.files, None, "accepted-", stamps=updated.stamps)
        result = next(process_batch(plan, "rename"))
        self.assertEqual(result.status, "成功")
        self.assertTrue(same_file(result.row.target, result.stamp))
        self.assertEqual(sha(result.row.target), self.initial)

    def test_no_trash_never_falls_back_to_unlink(self):
        with patch("gallery.trash.permitted", return_value=False), self.assertRaises(SaveError):
            checked_trash(self.src, self.frame.identity)
        self.unchanged()
        with self.assertRaises(SaveError):
            safe_rename(self.src, self.root/"new.png", (0,)*5)
        self.unchanged()

    def test_batch_does_not_publish_to_a_replaced_destination_after_preview(self):
        chosen, detached = self.root/"drive", self.root/"old-drive"
        chosen.mkdir()
        plan = batch_plan([self.src], chosen, "result-", extension="png")
        self.assertFalse(plan[0].conflict)
        chosen.rename(detached)
        chosen.mkdir()
        result = next(process_batch(plan, "export"))
        self.unchanged()
        self.assertEqual((result.status, result.code), ("失败", "WRITE-CHANGED"))
        self.assertFalse(list(chosen.iterdir()))
        self.assertFalse(list(detached.iterdir()))

    def test_save_as_rejects_recreated_folder_even_with_same_name(self):
        directory = self.root/"chosen"
        directory.mkdir()
        selected = Destination(directory)
        directory.rmdir()
        directory.mkdir()
        with self.assertRaises(SaveError) as error:
            export(self.src, directory/"single.png", self.frame, destination=selected)
        self.assertEqual(error.exception.code, "WRITE-CHANGED")
        with self.assertRaises(SaveError) as error:
            batch_plan([self.src], directory, "copy-", extension="png", destination=selected)
        self.assertEqual(error.exception.code, "WRITE-CHANGED")
        self.assertEqual(list(directory.iterdir()), [])
        self.unchanged()
        export(self.src, directory/"approved.png", self.frame, destination=Destination(directory))
        self.assertEqual(decode(directory/"approved.png").rgba, self.frame.rgba)

    def test_one_shared_destination_for_the_whole_batch(self):
        import gc
        import weakref
        directory = self.root/"out"
        directory.mkdir()
        plan = batch_plan([self.src]*4, directory, "copy-", extension="png")
        anchor = weakref.ref(plan[0].destination)
        self.assertTrue(all(row.destination is anchor() for row in plan))
        with patch("gallery.storage._mount", side_effect=["100", "101"]):
            with self.assertRaises(SaveError) as error:
                export(self.src, plan[0].target, self.frame, destination=anchor())
        self.assertEqual(error.exception.code, "WRITE-CHANGED")
        self.assertFalse(list(directory.iterdir()))
        self.assertEqual([r.status for r in process_batch(plan, "export")], ["成功"]*4)
        self.unchanged()
        del plan
        gc.collect()
        self.assertIsNone(anchor())

    def test_selected_destination_is_not_silently_redirected_to_a_symlink(self):
        chosen = self.root/"folder"
        chosen.mkdir()
        guard = Destination(chosen)
        other = self.root/"unrelated"
        other.mkdir()
        chosen.rename(self.root/"old")
        chosen.symlink_to(other)
        with self.assertRaises(SaveError) as error:
            export(self.src, chosen/"wrong.png", self.frame, destination=guard)
        self.assertEqual(error.exception.code, "WRITE-UNSAFE")
        self.assertFalse(list(other.iterdir()))
        self.unchanged()
