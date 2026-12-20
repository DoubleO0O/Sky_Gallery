"""Explicit opens stay scoped and delayed library choices cannot replace a later selection."""
from concurrent.futures import Future
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from gallery.app import Gallery, Window, open_files
from gallery.library_ui import Library
from gallery.model import View
from gallery.storage import batch_plan


class OpenSelection(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.a, self.b, self.video, self.note = [
            self.base / name for name in (os.fsdecode(b"a-\xff.png"), "相册 #2.JPG", "短片.AVI", "记录.txt")]
        for path in (self.a, self.b, self.video, self.note):
            path.write_bytes(b"unchanged")
        self.win = SimpleNamespace(view=None, tabs=[], settings={}, editor=SimpleNamespace(busy=False),
                                   saving=False, notify_user=Mock(), scan=Mock())
        self.win.activate_tab = lambda tab: setattr(self.win, "view", tab)

    def test_mixed_selection_preserves_order_and_excludes_non_images_from_rename(self):
        names = [self.video, self.b, self.a, self.b, self.note]
        Window.accept(self.win, names)
        rows = batch_plan(self.win.view.files, None, "已选-")
        self.assertEqual([r.source for r in rows], [self.b, self.a])
        self.assertEqual(self.win.view.current, self.b)
        self.assertTrue(self.win.view.step(1))
        self.assertEqual(self.win.view.current, self.a)
        self.assertFalse(self.win.view.step(1))
        self.win.scan.assert_not_called()
        self.assertEqual(names, [self.video, self.b, self.a, self.b, self.note])

    def test_filtered_selection_never_expands_to_the_unselected_directory(self):
        for names in ([self.video, self.a], [self.a, self.a]):
            with self.subTest(names=names):
                Window.accept(self.win, names)
                self.assertEqual(self.win.view.files, [self.a])
                self.win.scan.assert_not_called()

    def test_unusable_multiple_selection_cannot_replace_the_open_tab(self):
        Window.accept(self.win, [self.b], exact=True)
        previous = self.win.view
        Window.accept(self.win, [self.video, self.note])
        self.assertIs(self.win.view, previous)
        self.assertEqual(self.win.tabs, [previous])
        self.win.scan.assert_not_called()
        self.win.notify_user.assert_called_once()

    def test_unknown_single_file_and_optional_formats_still_reach_the_format_gate(self):
        Window.accept(self.win, [self.note])
        self.assertEqual(self.win.view.current, self.note)
        self.win.scan.assert_not_called()
        missing = self.base / "未安装.CR3"
        Window.accept(self.win, [self.video, missing, self.b])
        self.assertEqual(self.win.view.files, [missing, self.b])
        Window.accept(self.win, [self.b])
        self.win.scan.assert_called_once_with(self.win.view)

    def test_startup_keeps_the_original_scope_until_the_receiving_window(self):
        app = Mock()
        paths = [self.a, self.video, self.a, self.note]
        Gallery.run_local(app, ["sky-gallery", *map(str, paths)])
        Gallery.do_activate(app)
        app.instance.route.assert_called_once_with(paths)
        self.assertEqual(open_files(paths)[0], [self.a])
        self.assertEqual(open_files([]), ([], ""))

    def test_option_separator_does_not_change_the_size_of_a_selection(self):
        for paths in ([self.b], [self.a, self.b], []):
            with self.subTest(count=len(paths)):
                app = Mock()
                Gallery.run_local(app, ["sky-gallery", "--", *map(str, paths)])
                Gallery.do_activate(app)
                app.instance.route.assert_called_once_with(paths)
        app = Mock()
        Gallery.run_local(app, ["sky-gallery", "--", "--help.png"])
        Gallery.do_activate(app)
        app.instance.route.assert_called_once_with([Path.cwd()/"--help.png"])

    def test_mixed_remote_and_local_operands_do_not_turn_into_a_directory_scan(self):
        app = Mock()
        Gallery.run_local(app, ["sky-gallery", str(self.b), "https://example.invalid/other.png"])
        with patch("gallery.app.Window") as window:
            Gallery.do_activate(app)
        app.instance.route.assert_not_called()
        window.assert_called_once_with(app)
        window.return_value.notify_user.assert_called_once()

    def test_mixed_selection_retains_a_draft_and_never_changes_an_exact_list(self):
        Window.accept(self.win, [self.b], exact=True)
        previous = self.win.view
        previous.edit(object())
        Window.accept(self.win, [self.a, self.note])
        self.assertEqual(self.win.tabs, [previous, self.win.view])
        self.assertTrue(previous.edits)
        self.assertEqual(self.win.view.files, [self.a])
        Window.accept(self.win, [self.b, self.a], index=1, stamps={self.a: "selected"}, exact=True)
        self.assertEqual(self.win.view.current, self.a)
        self.assertEqual(self.win.view.stamps, {self.a: "selected"})
        self.win.scan.assert_not_called()


class LibraryActivation(unittest.TestCase):
    def setUp(self):
        self.host = Mock(alive=True, view=View([Path("one.png"), Path("two.png")]), load_number=3)
        self.lib = Library.__new__(Library)
        self.lib.host = self.host
        self.lib.jobs = {}
        self.lib.disposed = False
        self.lib.play_video = Mock()
        self.lib.catalog = Mock()
        self.lib.results = [SimpleNamespace(path=Path(p), stamp=p, available=True, video=p.endswith(".avi"))
                            for p in ("a.png", "clip.avi", "b.png")]
        self.enterContext(patch("gallery.library_ui.GLib.idle_add", side_effect=lambda f, *a: f(*a)))

    def pending(self, index):
        check = Future()
        check.set_running_or_notify_cancel()
        self.host.app.io.submit.return_value = check
        self.lib.activate(self.lib.results[index])
        return check

    def test_navigation_supersedes_a_slow_library_lookup(self):
        check = self.pending(0)
        self.assertTrue(self.host.view.step(1))
        self.host.load_number += 1
        check.set_result(True)
        self.host.open_here.assert_not_called()
        self.host.canvas.grab_focus.assert_not_called()

    def test_switching_tabs_supersedes_a_pending_video_and_error(self):
        for ok in (True, False):
            with self.subTest(ok=ok):
                check = self.pending(1)
                self.host.view = View([Path("new.png")])
                self.lib.refresh = Mock()
                check.set_result(ok)
                self.lib.play_video.assert_not_called()
                self.lib.refresh.assert_not_called()
                self.host.notify_user.assert_not_called()

    def test_only_the_latest_active_choice_opens_with_its_order_and_stamps(self):
        older, newer = self.pending(0), self.pending(2)
        newer.set_result(True)
        older.set_result(True)
        photos = [Path("a.png"), Path("b.png")]
        self.host.open_here.assert_called_once_with(photos, exact=True, index=1,
                                                   stamps={p: str(p) for p in photos})
        self.host.canvas.grab_focus.assert_called_once_with()

    def test_a_late_error_cannot_interrupt_a_new_open(self):
        check = self.pending(0)
        self.host.load_number += 1
        self.lib.report_error = Mock()
        check.set_exception(OSError("unavailable"))
        self.lib.report_error.assert_not_called()

    def test_favorite_consent_is_bound_to_the_original_file_and_pixels(self):
        self.lib.video = Mock()
        self.lib.video.get_active.return_value = False
        self.lib.busy = False
        self.lib.scan = Mock()
        self.host.pending = False
        self.host.canvas.frame.identity = (1, 2, 3, 4, 5)
        for name in ("Dialog", "box", "note", "Gtk"):
            self.enterContext(patch("gallery.library_ui." + name))
        buttons = self.enterContext(patch("gallery.library_ui.on"))
        for change in ("path", "identity", "none"):
            with self.subTest(change=change):
                before = self.lib.selection_identity()
                lookup = Future()
                binding = Future()
                self.host.app.io.submit.side_effect = [lookup, binding]
                self.lib.toggle_favorite()
                lookup.set_result(None)
                choice = SimpleNamespace(path=before[0].parent, favorite=before)
                binding.set_result(choice)
                confirm = buttons.call_args.args[2]
                if change == "path":
                    self.host.view.step(1)
                elif change == "identity":
                    self.host.canvas.frame.identity = (1, 2, 3, 4, 6)
                confirm()
                if change == "none":
                    self.assertIs(self.lib.scan.call_args.kwargs["selection"], choice)
                    self.assertEqual(self.lib.scan.call_args.kwargs["selection"].favorite, before)
                else:
                    self.lib.scan.assert_not_called()
