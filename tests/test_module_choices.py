"""Exercise transitions in the component dialog without starting a package helper."""
from functools import partial
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from gallery.module_ui import Modules
from gallery.recovery import Outcome
from gallery.transactions import Failure


class ChoiceReview(unittest.TestCase):
    def setUp(self):
        dialog = self.dialog = SimpleNamespace(
            registry=SimpleNamespace(running=None, restart=False, available=lambda key: key != "extra",
                                     problems={}),
            selection={"png"}, previous={}, features=set(), before_choice=None, pending=[],
            applying=False, busy=False, updating=False, watch=Mock(), sync=Mock(),
            review=Mock(), run=Mock(), copy=Mock(), retry=Mock(), message=Mock(),
            protected=Mock(return_value=False), current=None,
        )
        dialog.set_busy = lambda value: setattr(dialog, "busy", value)
        for name in ("snapshot_choice", "request_missing", "begin", "toggled", "feature", "abandon", "fail"):
            setattr(dialog, name, partial(getattr(Modules, name), dialog))

    def choose_missing_format(self):
        toggle = Mock()
        toggle.get_active.return_value = True
        self.dialog.toggled(toggle, "qoi")
        self.assertEqual(self.dialog.current, ("extra", "install"))
        self.assertTrue(self.dialog.busy)

    def test_cancel_initial_review_restores_only_the_original_choice(self):
        self.choose_missing_format()
        self.dialog.begin("raster", "remove")
        self.dialog.run.assert_called_once()
        self.dialog.abandon()
        self.assertEqual(self.dialog.selection, {"png"})
        self.assertIsNone(self.dialog.before_choice)

    def test_failed_plan_cannot_roll_back_later_edits_on_unrelated_cancel(self):
        self.choose_missing_format()
        self.dialog.fail(Failure("M-LOCK"))
        switch = Mock()
        switch.get_active.return_value = True
        self.dialog.feature(switch, "editor")
        self.dialog.previous["raster"] = ["png"]
        pending = self.dialog.snapshot_choice()
        self.dialog.begin("raster", "remove")
        self.assertEqual(self.dialog.current, ("raster", "remove"))
        self.dialog.abandon()
        self.assertEqual(self.dialog.snapshot_choice(), pending)
        self.assertEqual(self.dialog.features, {"editor"})
        self.assertIsNone(self.dialog.before_choice)

    def test_blocked_plan_does_not_arm_a_later_rollback(self):
        self.dialog.registry.restart = True
        self.dialog.request_missing("extra", True, self.dialog.snapshot_choice())
        self.dialog.run.assert_not_called()
        self.assertIsNone(self.dialog.before_choice)

    def test_new_non_retryable_notice_hides_the_previous_action(self):
        Modules.show_recovery(self.dialog, Outcome("retry", "extra", "install"))
        self.dialog.retry.set_visible.assert_called_with(True)
        Modules.show_recovery(self.dialog, Outcome("changed", "raster", "install"))
        self.dialog.retry.set_visible.assert_called_with(False)
        self.assertIsNone(self.dialog.current)
