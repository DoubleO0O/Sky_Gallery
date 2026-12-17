"""An installed contract is distinct from an integration with external services."""
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_catalogue import check_transitions, check_catalogues, expected_catalogue


class InstalledCatalogue(unittest.TestCase):
    def test_deny_escalation_untyped_flags_and_private_data(self):
        raw = expected_catalogue("1-2", False)
        verified = expected_catalogue("1-2", True)
        check_catalogues([raw]*3, verified, "1-2")
        for key, bad in (("owns_first_login", True), ("read_only", 1), ("uri", "private"),
                         ("schema", True), ("install", False)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_catalogues([raw, raw | {key: bad}, raw], verified, "1-2")
        with self.assertRaises(ValueError):
            check_catalogues([raw]*2, verified, "1-2")
        for key, bad in (("state", "故障"), ("verified", False), ("package", "other"),
                         ("selected_formats", ["jpg"]), ("dependencies", []), ("version", "1-1")):
            wrong = copy.deepcopy(verified)
            wrong["modules"]["raster"][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_catalogues([raw]*3, wrong, "1-2")

    def test_real_order_and_one_inline_reminder_only(self):
        steps = []
        for sequence in (("skip", "offline", "online", "continue"),
                         ("offline", "offline", "online", "online", "offline", "online", "continue")):
            state = "initial"
            for event in sequence:
                from gallery.desktop_catalogue import transition
                change = transition(state, event)
                steps.append(dict(before=state, event=event, **change))
                state = change["state"]
        check_transitions(steps)
        for index, bad in ((0, dict(install=True)), (2, dict(hint="inline")),
                           (3, dict(offer_catalogue=False)), (4, dict(offer_catalogue=True)),
                           (6, dict(hint="none")), (8, dict(state="deferred")),
                           (9, dict(hint="inline")), (10, dict(owns_first_login=True))):
            with self.subTest(index=index), self.assertRaises(ValueError):
                check_transitions([*steps[:index], steps[index] | bad, *steps[index+1:]])
        with self.assertRaises(ValueError):
            check_transitions(steps[:-1])
