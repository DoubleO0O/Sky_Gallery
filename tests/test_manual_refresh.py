"""A manual module scan must end, without a stale callback or lost failure diagnostics."""
from concurrent.futures import Future
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

from gallery.app import Window
from gallery.formats import Inventory
from gallery.module_ui import Modules
from gallery.module_watch import ModuleWatch
from gallery.modules import Registry
from gallery.recovery import Outcome
from gallery.transactions import Control, Failure


def done(value=None, error=None):
    future = Future()
    if error:
        future.set_exception(error)
    else:
        future.set_result(value)
    return future


class StartupProbe(unittest.TestCase):
    def test_empty_profile_does_not_load_transaction_code_even_after_background_probe(self):
        # Other tests load the whole component manager. Start with an empty
        # interpreter and wait for the real, single-worker startup queue.
        code = """
from pathlib import Path
from types import SimpleNamespace
import sys
from gallery.app import ModuleWatch, Registry
from gallery.formats import Inventory

base = Path(sys.argv[1])
path = base/'state'/'transaction.json'
watch = ModuleWatch(SimpleNamespace(registry=Registry({}, Inventory(base), journal=path)))
try:
    watch.pool.submit(lambda: None).result(timeout=8)
    assert not path.parent.exists()
    assert not (set(sys.modules) & {'gallery.recovery', 'gallery.transactions', 'gallery.module_ui'})
finally:
    watch.stop()
"""
        with tempfile.TemporaryDirectory() as root:
            subprocess.run([sys.executable, "-B", "-c", code, root], check=True, timeout=20,
                           cwd=Path(__file__).resolve().parents[1])

    def test_deferred_probe_reports_pending_or_unsafe_state_without_reading_the_target(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            path = base/"transaction.json"
            watch = SimpleNamespace(registry=Registry({}, Inventory(base), journal=path), request=Mock())
            with patch("gallery.module_watch.GLib.idle_add") as schedule:
                ModuleWatch.check_for_record(watch)
                schedule.assert_not_called()
                path.write_bytes(b"{}")
                ModuleWatch.check_for_record(watch)
                schedule.assert_called_once_with(watch.request)
                schedule.reset_mock()
                path.unlink()
                path.symlink_to(base/"missing")
                ModuleWatch.check_for_record(watch)
                schedule.assert_called_once_with(watch.request)
                self.assertTrue(path.is_symlink())
                self.assertFalse((base/"missing").exists())


class ManualRefresh(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.inv = Inventory(Path(tmp.name))
        self.inv.installed = {"raster": "1-1"}
        self.reg = Registry(dict(formats=["png", "qoi"]), self.inv, journal=Path(tmp.name)/"journal")
        self.win = SimpleNamespace(alive=True, modules_changed=Mock(), notify_user=Mock())
        self.watch = ModuleWatch(SimpleNamespace(registry=self.reg, get_windows=lambda: [self.win]))
        self.addCleanup(self.watch.stop)
        self.dialog = SimpleNamespace(registry=self.reg, watch=self.watch, waiting_for=0, busy=False,
                                      disposed=False, message=Mock(), copy=Mock(), last_error=None,
                                      refresh=Mock(), sync=Mock(), show_recovery=Mock())
        self.dialog.redetected = lambda *args: Modules.redetected(self.dialog, *args)
        self.dialog.status_message = lambda text: Modules.status_message(self.dialog, text)
        self.win.modules_window = self.dialog
        self.enterContext(patch("gallery.module_watch.GLib.timeout_add", return_value=0))
        self.enterContext(patch("gallery.module_watch.GLib.idle_add", side_effect=lambda f, *a: f(*a)))
        self.submit = self.enterContext(patch.object(self.watch.pool, "submit"))

    def request(self):
        Modules.redetect(self.dialog)
        self.assertIn("正在", self.dialog.message.set_text.call_args.args[0])
        self.dialog.refresh.set_sensitive.assert_called_with(False)
        self.assertGreater(self.dialog.waiting_for, 0)

    def response(self):
        self.assertEqual(self.dialog.waiting_for, 0)
        return self.dialog.message.set_text.call_args.args[0]

    def test_duplicate_pause_clicks_cannot_resume_a_download_before_acknowledgement(self):
        dialog = self.dialog
        dialog.control = Control()
        dialog.busy = True
        for stage, expected in (("下载中", True), ("已暂停", False)):
            dialog.stage = stage
            for _ in range(2):
                Modules.pause_or_resume(dialog, None)
                self.assertEqual(dialog.control.paused.is_set(), expected)
        self.assertTrue(dialog.control.authorize())
        dialog.stage = "下载中"
        Modules.pause_or_resume(dialog, None)
        self.assertFalse(dialog.control.paused.is_set())

    def test_cancelled_or_inactive_download_does_not_accept_a_late_pause(self):
        dialog = self.dialog
        dialog.control = Control()
        dialog.stage = "下载中"
        Modules.pause_or_resume(dialog, None)
        self.assertFalse(dialog.control.paused.is_set())
        dialog.busy = True
        dialog.control.stop()
        Modules.pause_or_resume(dialog, None)
        self.assertFalse(dialog.control.paused.is_set())

    def test_completion_waits_for_actual_verification_and_counts_gaps(self):
        self.request()
        delayed = Future()
        self.submit.side_effect = [done((self.inv, None)), delayed]
        self.watch.refresh()
        self.assertTrue(self.watch.active)
        self.assertIn("正在", self.dialog.message.set_text.call_args.args[0])
        delayed.set_result(None)
        text = self.response()
        self.assertIn("重新检测完成", text)
        self.assertIn("1 个通过样本验证", text)
        self.assertIn("1 个未安装", text)
        self.assertNotIn("正在", text)
        self.assertFalse(self.watch.active)

    def test_viewing_a_cached_preview_does_not_replace_the_installed_probe(self):
        view = SimpleNamespace(current=Path("photo.png"), stamps={}, lock=False)
        window = Mock(constructing=False, view=view, load_number=1, inspector=None)
        window.app.registry = self.reg
        frame = SimpleNamespace(width=10, height=20, identity=(1, 2), info={"preview": True})
        Window.loaded(window, frame, None, True)
        window.canvas.display.assert_called_once_with(frame)
        self.assertEqual(self.reg.state("raster"), "待验证")
        self.submit.side_effect = [done((self.inv, None)), done(error=Failure("M-LOADER"))]
        self.watch.refresh()
        self.assertEqual(self.submit.call_count, 2)
        self.assertEqual(self.reg.state("raster"), "故障")

    def test_foreground_retry_cannot_swallow_an_interrupted_download_notice(self):
        outcome = Outcome("retry", "extra", "install", "下载中")
        self.reg.running = ("raster", "install")
        self.watch.invalidate()
        self.watch.scanned(done((self.inv, outcome)), 0, False)
        self.dialog.show_recovery.assert_not_called()
        self.reg.running = None
        self.submit.side_effect = [done((self.inv, None)), done(None)]
        self.watch.refresh()
        self.dialog.show_recovery.assert_called_once_with(outcome)
        self.assertEqual(self.reg.recovery, outcome)
        self.watch.scanned(done((self.inv, None)), self.watch.generation, False)
        self.dialog.show_recovery.assert_called_once_with(outcome)

    def test_deferred_notice_cannot_certify_a_same_version_replacement(self):
        old = Inventory(self.inv.directory)
        old.installed = dict(self.inv.installed)
        old.stamps["raster"] = ((1, 2, 3, 4, 5), None)
        self.watch.invalidate()
        self.watch.scanned(done((old, Outcome("verified", "raster", "install", "验证中", "1-1"))), 0, False)
        self.submit.side_effect = [done((self.inv, None)), done(error=Failure("M-LOADER"))]
        self.watch.refresh()
        self.assertEqual(self.reg.recovery.status, "changed")
        self.assertEqual(self.reg.state("raster"), "故障")
        self.assertFalse(self.reg.verified)

    def test_changed_sample_invalidates_old_success_and_waits_for_new_inventory(self):
        self.reg.accepted("raster")
        self.request()
        self.submit.side_effect = [done((self.inv, None)), done(error=Failure("M-CHANGED")),
                                   done((self.inv, None)), done(None)]
        self.watch.refresh()
        self.assertTrue(self.dialog.waiting_for)
        self.assertFalse(self.reg.checking)
        self.assertFalse(self.watch.active)
        self.assertEqual(self.reg.state("raster"), "待验证")
        self.watch.refresh()
        self.assertIn("1 个通过样本验证", self.response())
        self.assertEqual(self.submit.call_count, 4)

    def test_stale_scan_with_an_exception_does_not_obscure_the_newer_outcome(self):
        self.watch.invalidate()
        self.watch.scanned(done(error=Failure("M-LOCK")), 0, True)
        self.assertIsNone(self.watch.deferred)
        self.assertTrue(self.watch.recheck)
        self.dialog.show_recovery.assert_not_called()

    def test_failed_sample_is_not_counted_as_a_success(self):
        self.request()
        self.submit.side_effect = [done((self.inv, None)), done(error=Failure("M-LOADER"))]
        self.watch.refresh()
        text = self.response()
        self.assertIn("0 个通过样本验证", text)
        self.assertIn("1 个故障", text)
        self.assertEqual(self.reg.state("raster"), "故障")

    def test_earlier_scan_cannot_finish_a_new_request(self):
        old = Future()
        self.submit.side_effect = [old, done(None), done((self.inv, None)), done(None)]
        self.watch.refresh()
        self.request()
        old.set_result((self.inv, None))
        self.assertTrue(self.dialog.waiting_for)
        self.assertEqual(self.submit.call_count, 2)
        self.watch.refresh()
        self.assertIn("重新检测完成", self.response())
        self.assertEqual(self.submit.call_count, 4)

    def test_late_sample_during_install_queues_one_fresh_verification(self):
        self.request()
        delayed = Future()
        self.submit.side_effect = [done((self.inv, None)), delayed, done((self.inv, None)), done(None)]
        self.watch.refresh()
        self.assertEqual(self.reg.checking, {"raster"})
        self.watch.invalidate()
        self.reg.running = ("extra", "install")
        with patch.object(self.watch, "request", wraps=self.watch.request) as retry:
            delayed.set_exception(Failure("M-LOADER"))
            retry.assert_called_once_with(500, verify=True)
        self.assertIs(self.watch.recheck, True)
        self.assertFalse(self.watch.active)
        self.assertFalse(self.reg.checking)
        self.assertFalse(self.reg.problems)
        self.assertFalse(self.reg.verified)
        self.watch.refresh()
        self.assertEqual(self.submit.call_count, 2)
        self.reg.running = None
        self.watch.refresh()
        self.assertEqual(self.submit.call_count, 4)
        self.assertIs(self.watch.recheck, False)
        self.assertIn("1 个通过样本验证", self.response())

    def test_closed_watch_discards_verification_without_scheduling_another(self):
        self.request()
        delayed = Future()
        self.submit.side_effect = [done((self.inv, None)), delayed]
        self.watch.refresh()
        self.watch.stop()
        with patch.object(self.watch, "request") as retry:
            delayed.set_result(None)
            retry.assert_not_called()
        self.assertFalse(self.reg.verified)
        self.assertFalse(self.reg.checking)
        self.assertFalse(self.watch.active)

    def test_busy_defers_and_unknown_or_restart_never_announce_success(self):
        self.request()
        self.submit.side_effect = [done(error=Failure("M-LOCK")), done(error=RuntimeError()), done((None, None))]
        self.watch.refresh()
        self.assertTrue(self.dialog.waiting_for)
        self.assertIn("事务", self.dialog.message.set_text.call_args.args[0])
        self.watch.refresh()
        self.assertIn("无法核实", self.response())
        self.request()
        self.watch.refresh()
        self.assertIn("重启", self.response())
        self.assertTrue(self.reg.restart)

    def test_keep_recovery_and_existing_diagnostics(self):
        self.request()
        outcome = Outcome("broken", "raster", "install")
        self.submit.side_effect = [done((self.inv, outcome)), done(error=Failure("M-LOADER"))]
        self.watch.refresh()
        self.dialog.show_recovery.assert_called_once_with(outcome)
        self.assertEqual(self.dialog.waiting_for, 0)
        self.dialog.last_error = "diagnostic"
        self.dialog.copy.get_visible.return_value = True
        self.dialog.message.get_text.return_value = "回退未完成 · M-AUTH\n旧检测信息"
        self.request()
        self.submit.side_effect = [done((self.inv, None)), done(None)]
        self.watch.refresh()
        text = self.response()
        self.assertIn("回退未完成 · M-AUTH", text)
        self.assertIn("重新检测完成", text)
        self.assertNotIn("旧检测信息", text)

    def test_inventory_only_does_not_claim_real_sample_checks(self):
        self.inv.source = True
        self.request()
        self.submit.side_effect = [done((self.inv, None))]
        self.watch.refresh()
        self.assertIn("组件清单", self.response())
        self.assertNotIn("通过", self.response())
        self.assertEqual(self.submit.call_count, 1)

    def test_unsafe_record_is_reported_without_replaying_and_can_be_rechecked(self):
        self.request()
        self.submit.side_effect = [done(error=Failure("M-STATE-ENTRY")), done((self.inv, None)), done(None)]
        self.watch.refresh()
        self.dialog.show_recovery.assert_called_once_with(Outcome("unsafe"))
        self.assertIn("M-STATE-ENTRY", self.reg.recovery.diagnostic())
        self.assertIn("个人事务记录", self.reg.recovery.message)
        self.assertEqual(self.dialog.waiting_for, 0)
        self.request()
        self.watch.refresh()
        self.assertIn("重新检测完成", self.response())
        self.assertIsNone(self.reg.recovery)

    def test_no_choice_and_duplicate_request_do_not_claim_any_sample_checks(self):
        self.reg.prefs["formats"] = []
        self.request()
        Modules.redetect(self.dialog)
        self.assertEqual(self.dialog.refresh.set_sensitive.call_count, 1)
        self.submit.side_effect = [done((self.inv, None))]
        self.watch.refresh()
        self.assertIn("没有启用组件", self.response())
        self.assertEqual(self.submit.call_count, 1)
