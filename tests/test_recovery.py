"""Crash recovery inspects current state, never replays package commands."""
from dataclasses import replace
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from gallery.formats import Inventory
from gallery.modules import Registry
from gallery.recovery import Outcome
from gallery.transactions import Control, Failure, Package, Plan


class Recovery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root/"extra.json"
        self.record = self.root/"state"/"transaction.json"
        self.sample = self.root/"extra.qoi"
        self.pref = {"formats": ["qoi", "jpeg"], "features": ["editor"]}
        self.version = "1.0.0-2"
        self.package = Package("sky-gallery-extra", self.version, "example", "https://example.org",
                               "0"*64, "", 10, 50)
        self.plan = Plan("extra", "install", (self.package,))

    def registry(self):
        return Registry(self.pref, Inventory(self.root), journal=self.record)

    def install(self, version=None):
        self.path.write_text(json.dumps({"module": "extra", "abi": 1, "version": version or self.version}))
        self.sample.write_bytes(b"sample")

    def test_same_version_replacement_invalidates_a_previous_success_or_failure(self):
        self.install()
        registry = self.registry()
        registry.accepted("extra")
        self.assertEqual(registry.state("extra"), "启用")
        replacement = self.root/"new.qoi"
        replacement.write_bytes(b"second")
        replacement.replace(self.sample)
        registry.probe()
        self.assertNotIn("extra", registry.verified)
        registry.problems["extra"] = "M-LOADER"
        self.install()
        registry.probe()
        self.assertNotIn("extra", registry.problems)

    def test_unfinished_download_has_no_automatic_retry(self):
        registry = self.registry()
        registry.journal.begin(self.plan, "")
        registry.journal.progress("下载中")
        self.assertEqual(self.record.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("example.org", self.record.read_text())
        with patch("gallery.transactions.transact") as tx:
            result = self.registry().reconcile()
            self.assertEqual((result.key, result.stage, result.status), ("extra", "下载中", "retry"))
            tx.assert_not_called()
        self.assertFalse(self.record.exists())
        self.assertIn("qoi", self.pref["formats"])

    def test_uncertain_commit_preserves_journal_under_a_live_lock(self):
        registry = self.registry()
        registry.journal.begin(self.plan, "")
        registry.journal.progress("安装中")
        with registry.journal.exclusive():
            with self.assertRaisesRegex(Failure, "M-LOCK"):
                self.registry().reconcile()
        self.assertTrue(self.record.exists())
        self.assertEqual(self.registry().reconcile().status, "retry")

    def test_record_swap_must_stop_the_request_before_starting_the_authorization_helper(self):
        registry = self.registry()
        authorized = []

        def request(_plan, control, report, helper):
            control.authorize()
            replacement = self.root/"other"
            replacement.write_bytes(b"separate transaction")
            replacement.replace(self.record)
            report("等待授权", 0, 0)
            authorized.append(True)

        with patch("gallery.transactions.transact", side_effect=request):
            with self.assertRaisesRegex(Failure, "M-STATE-ENTRY"):
                registry.perform(self.plan, Control(), lambda *_: None)
        self.assertFalse(authorized)
        self.assertEqual(self.record.read_bytes(), b"separate transaction")

    def test_lock_swap_after_commit_does_not_cut_off_the_transaction_or_report_success(self):
        registry = self.registry()
        stages = []

        def commit(_plan, control, report, helper):
            control.authorize()
            report("等待授权", 0, 0)
            swap = self.root/"replacement"
            swap.write_bytes(b"another lock")
            swap.replace(self.record.with_name(".operation.lock"))
            report("安装中", 0, 0)
            self.install()
            report("验证中", 0, 0)

        with patch("gallery.transactions.transact", side_effect=commit), patch.object(Registry, "verify") as verify:
            with self.assertRaisesRegex(Failure, "M-RESTART"):
                registry.perform(self.plan, Control(), lambda stage, *_: stages.append(stage))
            self.assertEqual(stages, ["等待授权", "安装中", "验证中"])
            self.assertEqual(self.record.with_name(".operation.lock").read_bytes(), b"another lock")
            self.assertEqual(registry.journal.read().stage, "等待授权")
            verify.assert_called_once_with("extra")

    def test_installed_after_crash_is_verified_without_reinstall(self):
        self.registry().journal.begin(self.plan, "")
        self.install()
        registry = self.registry()
        with patch.object(Registry, "verify") as verify, patch("gallery.transactions.transact") as tx:
            result = registry.reconcile()
            self.assertEqual(result.status, "verified")
            verify.assert_called_once_with("extra")
            tx.assert_not_called()
        self.assertFalse(self.record.exists())

    def test_replaced_probe_during_recovery_cannot_certify_another_package(self):
        self.install()
        registry = self.registry()
        registry.journal.begin(self.plan, "")
        original = self.record.read_bytes()

        def replace_sample(key):
            self.assertEqual(key, "extra")
            swap = self.root/"replacement"
            swap.write_bytes(b"damaged replacement")
            swap.replace(self.sample)

        with patch.object(Registry, "verify", side_effect=replace_sample):
            with self.assertRaisesRegex(Failure, "M-CHANGED"):
                registry.reconcile()
        self.assertEqual(self.record.read_bytes(), original)
        with patch.object(Registry, "verify", side_effect=Failure("M-LOADER")):
            self.assertEqual(registry.reconcile().status, "broken")
        self.assertTrue(self.record.exists())

    def test_late_package_lock_keeps_recovery_record_for_the_next_scan(self):
        registry = self.registry()
        registry.journal.begin(self.plan, "")
        registry.journal.progress("下载中")
        original = self.record.read_bytes()
        with patch.object(registry, "snapshot", side_effect=[registry.inventory, Failure("M-LOCK")]):
            with self.assertRaisesRegex(Failure, "M-LOCK"):
                registry.reconcile()
        self.assertEqual(self.record.read_bytes(), original)
        with patch("gallery.transactions.transact") as tx:
            self.assertEqual(registry.reconcile().status, "retry")
            tx.assert_not_called()
        self.assertFalse(self.record.exists())

    def test_explicit_verify_rejects_manifest_changed_while_decoding(self):
        self.install()
        registry = self.registry()
        with patch.object(registry, "check_sample", side_effect=lambda *_: self.path.unlink()):
            with self.assertRaisesRegex(Failure, "M-CHANGED"):
                registry.verify("extra")
        self.assertNotIn("extra", registry.verified)

    def test_package_change_after_commit_leaves_a_recoverable_receipt(self):
        registry = self.registry()

        def commit(_plan, control, report, helper):
            control.authorize()
            report("安装中", 0, 0)
            self.install()
            report("验证中", 0, 0)

        with patch("gallery.transactions.transact", side_effect=commit) as execute:
            with patch.object(Registry, "verify", side_effect=lambda key: self.install("2.0.0-1")):
                with self.assertRaisesRegex(Failure, "M-CHANGED"):
                    registry.perform(self.plan, Control(), lambda *_: None)
            self.assertEqual(registry.journal.read().stage, "验证中")
            self.assertEqual(registry.reconcile().status, "changed")
            execute.assert_called_once()

    def test_same_version_after_unknown_exit_is_not_a_success_receipt(self):
        self.install()
        registry = self.registry()
        registry.journal.begin(self.plan, self.version)
        registry.journal.progress("等待授权")
        with patch.object(Registry, "verify") as verify:
            result = self.registry().reconcile()
            self.assertEqual(result.status, "unconfirmed")
            self.assertNotIn("成功", result.message)
            verify.assert_called_once_with("extra")

    def test_loader_failure_does_not_claim_a_rollback(self):
        self.registry().journal.begin(self.plan, "")
        self.install()
        with patch.object(Registry, "verify", side_effect=Failure("M-LOADER")):
            result = self.registry().reconcile()
            self.assertEqual(result.status, "broken")
            self.assertEqual(result.version, self.version)
        self.assertTrue(self.record.exists())
        with patch.object(Registry, "verify"):
            self.assertEqual(self.registry().reconcile().status, "verified")

    def test_rollback_refusal_preserves_the_original_failed_install_across_restart(self):
        retained = {}
        for code in ("M-AUTH", "M-LOCK", "M-CANCEL", "M-INPUT", "M-HASH"):
            with self.subTest(code=code), patch.object(Registry, "verify", side_effect=Failure("M-LOADER")):
                self.record = self.root/"state"/code/"transaction.json"
                self.install()
                registry = self.registry()
                registry.journal.begin(self.plan, "")
                registry.journal.progress("验证中")
                registry.recovery = registry.reconcile()
                original = self.record.read_bytes()
                plan = Plan("extra", "remove", (), previous=self.version)

                def refuse(_plan, control, report, helper):
                    if code != "M-CANCEL":
                        control.authorize()
                        report("等待授权", 0, 0)
                    raise Failure(code)

                with patch("gallery.transactions.transact", side_effect=refuse):
                    with self.assertRaisesRegex(Failure, code):
                        registry.perform(plan, Control(), lambda *_: None)
                self.assertTrue(self.record.exists(), code)
                self.assertEqual(self.record.read_bytes(), original)
                with patch("gallery.transactions.transact") as replay:
                    self.assertEqual(self.registry().reconcile(), registry.recovery)
                    replay.assert_not_called()
                retained[self.record] = original
        self.assertEqual(len(retained), 5)
        self.assertEqual({path: path.read_bytes() for path in retained}, retained)

    def test_rollback_observes_the_real_package_after_an_uncertain_exit(self):
        self.install()
        registry = self.registry()
        registry.journal.begin(self.plan, "")
        plan = Plan("extra", "remove", (), previous=self.version)

        def interrupted(_plan, control, report, helper):
            control.authorize()
            report("卸载中", 0, 0)
            raise Failure("M-UNKNOWN")

        with patch.object(Registry, "verify", side_effect=Failure("M-LOADER")):
            registry.recovery = registry.reconcile()
            with patch("gallery.transactions.transact", side_effect=interrupted):
                with self.assertRaises(Failure) as caught:
                    registry.perform(plan, Control(), lambda *_: None)
            self.assertIn("无法确认回退结果", caught.exception.advice)
            self.assertNotIn("仍已安装", caught.exception.advice)
            self.assertEqual(self.registry().reconcile().status, "broken")
            self.assertTrue(self.record.exists())
        self.path.unlink()
        self.sample.unlink()
        with patch("gallery.transactions.transact") as replay:
            self.assertEqual(self.registry().reconcile().status, "removed")
            replay.assert_not_called()
        self.assertFalse(self.record.exists())

    def test_rollback_reports_a_confirmed_residual_only_after_rechecking_it(self):
        self.install()
        registry = self.registry()
        registry.journal.begin(self.plan, "")
        plan = Plan("extra", "remove", (), previous=self.version)
        with patch.object(Registry, "verify", side_effect=Failure("M-LOADER")):
            registry.recovery = registry.reconcile()
            for changed in (False, True):
                def refuse(_plan, control, report, helper):
                    control.authorize()
                    if changed:
                        self.install("2.0-1")
                    raise Failure("M-AUTH")

                with patch("gallery.transactions.transact", side_effect=refuse):
                    with self.assertRaises(Failure) as caught:
                        registry.perform(plan, Control(), lambda *_: None)
                public = json.loads(caught.exception.public("extra", "等待授权"))
                expected = "rollback-unknown" if changed else "rollback-blocked"
                self.assertEqual(public["details"], {"recovery": expected})
                self.assertEqual("仍已安装" in public["next"], not changed)
                self.assertIn("修复", public["next"])
                self.assertNotIn(self.version, str(public))
                self.assertNotIn(str(self.root), str(public))
        self.assertEqual(self.registry().reconcile().status, "changed")

    def test_rollback_of_an_upgrade_is_not_a_removal(self):
        self.install()
        registry = self.registry()
        registry.journal.begin(self.plan, "1.0.0-1")
        plan = Plan("extra", "remove", (), previous=self.version)
        with patch.object(Registry, "verify", side_effect=Failure("M-LOADER")):
            registry.recovery = registry.reconcile()
            with patch("gallery.transactions.transact", side_effect=Failure("M-AUTH")):
                with self.assertRaises(Failure) as caught:
                    registry.perform(plan, Control(), lambda *_: None)
            self.assertNotIn("回退", caught.exception.advice)
            self.assertEqual(registry.journal.read().previous, "1.0.0-1")

    def test_rollback_never_replaces_a_different_pending_module(self):
        self.install()
        registry = self.registry()
        registry.journal.begin(self.plan, "")
        with patch.object(Registry, "verify", side_effect=Failure("M-LOADER")):
            registry.recovery = registry.reconcile()
            original = self.record.read_bytes()
            package = replace(self.package, name="sky-gallery-raster")
            with patch("gallery.transactions.transact") as tx:
                with self.assertRaisesRegex(Failure, "M-RESTART"):
                    registry.perform(Plan("raster", "install", (package,)), Control(), lambda *_: None)
                tx.assert_not_called()
            self.assertEqual(self.record.read_bytes(), original)

    def test_copyable_recovery_reports_the_outcome_and_safe_next_step(self):
        for status, code, text in (("retry", "M-RESTART", "手动重试"), ("verified", "M-RESTART", "验证通过"),
                                   ("broken", "M-LOADER", "未自动卸载"), ("unconfirmed", "M-RESTART", "无法确定")):
            with self.subTest(status=status):
                recovery = Outcome(status, "extra", "install", "安装中", self.version)
                payload = json.loads(recovery.diagnostic())
                self.assertEqual(recovery.code, code)
                if status == "retry":
                    self.assertIn("若服务器支持且文件未变", recovery.message)
                    self.assertNotIn("分段保留", recovery.message)
                self.assertEqual((payload["module"], payload["stage"], payload["code"]),
                                 ("extra", "安装中", code))
                self.assertEqual(payload["details"], {"recovery": status})
                self.assertIn(text, payload["next"])
                self.assertNotIn(self.version, payload["next"])
        unknown = json.loads(Outcome("invalid", "/private/path", "", "unsafe").diagnostic())
        self.assertEqual((unknown["module"], unknown["stage"]), ("unknown", "检查"))
        self.assertNotIn("private", str(unknown))
        self.assertFalse(self.record.exists())

    def test_other_installed_version_is_not_reported_as_success(self):
        registry = self.registry()
        registry.journal.begin(self.plan, "1.0.0-1")
        registry.journal.progress("安装中")
        self.install("1.0.0-3")
        result = self.registry().reconcile()
        self.assertEqual(result.status, "changed")
        self.assertEqual(result.version, "1.0.0-3")

    def test_remove_must_match_the_real_installed_state(self):
        self.install()
        plan = replace(self.plan, action="remove", packages=())
        self.registry().journal.begin(plan, self.version)
        self.assertEqual(self.registry().reconcile().status, "unchanged")
        self.registry().journal.begin(plan, self.version)
        self.path.unlink()
        self.sample.unlink()
        self.assertEqual(self.registry().reconcile().status, "removed")
        self.assertEqual(self.pref["formats"], ["qoi", "jpeg"])

    def test_corrupt_and_legacy_records_never_supply_a_command_or_path(self):
        self.record.parent.mkdir()
        for raw in ('{"module":"extra","action":"install"}', "bad", "a"*8192,
                    '{"module":"extra","action":"exec","command":"/private/abc"}'):
            self.record.write_text(raw)
            result = self.registry().reconcile()
            self.assertIn(result.status, ("legacy", "invalid"))
            self.assertNotIn("private", str(result))
            self.assertNotIn("exec", str(result))
            self.assertFalse(self.record.exists())
