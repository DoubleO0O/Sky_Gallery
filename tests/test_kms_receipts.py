"""A compositor logout is distinct from killing or losing an application early."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_kms import login_pair, logout_status


class KmsReceipts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.manager = "Gdk-Message: 11:42:09.253: Lost connection to Wayland compositor.\n"
        self.disconnect = "Gdk-Message: 11:42:09.253: Error flushing display: Broken pipe\n"
        (self.folder/"manager.log").write_text(self.manager)
        (self.folder/"gallery-0.log").write_text("")
        self.events = [dict(event="logout-ready", processes=[None]*4),
                       dict(event="key", action="exit-seat"),
                       dict(event="logout", status=0, exits=[0, 0, 1, 0])]

    def check(self, events=None, exits=None, again=True):
        logout_status(self.folder, self.events if events is None else events,
                      [0, 0, 1, 0] if exits is None else exits, again, current=True)

    def test_clean_and_disconnected_viewers_have_different_evidence(self):
        self.check()
        self.events[-1]["exits"][-1] = 1
        with self.assertRaises(ValueError):
            self.check(exits=[0, 0, 1, 1])
        (self.folder/"gallery-0.log").write_text(self.disconnect)
        self.check(exits=[0, 0, 1, 1])
        self.events[-1]["exits"][-1] = 0
        with self.assertRaises(ValueError):
            self.check()

    def test_first_login_requires_explicit_close_and_successful_secondary_launches(self):
        (self.folder/"gallery-1.log").write_text(self.disconnect)
        self.events[0]["processes"] = [None, None, None, 0, None, 0, 0]
        codes = [0, 0, 1, 0, 1, 0, 0]
        self.events[-1]["exits"] = codes
        self.check(exits=codes, again=False)
        for index in (0, 1, 3, 5, 6):
            with self.subTest(index=index), self.assertRaises(ValueError):
                wrong = list(codes)
                wrong[index] = 1
                self.events[-1]["exits"] = wrong
                self.check(exits=wrong, again=False)

    def test_partial_early_forced_or_contradictory_exit_is_not_a_logout(self):
        for before in ([None, None, None, 0], [None]*3, [0, None, None, None]):
            events = deepcopy(self.events)
            events[0]["processes"] = before
            with self.subTest(before=before), self.assertRaises(ValueError):
                self.check(events)
        for codes in ([0, 0, 1, -15], [0, 0, 1, 2], [1, 0, 1, 0], [0, 0, 1, False], [0, 0, 1]):
            events = deepcopy(self.events)
            events[-1]["exits"] = codes
            with self.subTest(codes=codes), self.assertRaises(ValueError):
                self.check(events, codes)
        for events in (self.events[1:], self.events[::-1], [self.events[0], *self.events]):
            with self.assertRaises(ValueError):
                self.check(events)
        with self.assertRaises(ValueError):
            self.check(exits=[0, 0, 1, 1])
        with self.assertRaises(ValueError):
            logout_status(self.folder, self.events[1:], [0, 0, 1, 0], True, current=False)
        (self.folder/"gallery-0.log").write_text(self.disconnect)
        self.events[-1]["exits"][-1] = 1
        logout_status(self.folder, self.events[1:], [0, 0, 1, 1], True, current=False)
        for text in ("Broken pipe", self.manager+"Traceback\n", "panicked\n"+self.manager):
            (self.folder/"manager.log").write_text(text)
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.check(exits=[0, 0, 1, 1])

    def test_numeric_login_ids_are_scoped_to_a_boot(self):
        first, second = "11ed6834-2ba1-43a3-8c88-10aa385110d0", "f5368411-e57b-4920-ae25-7814f91369cf"
        sessions = login_pair((first, "11"), (first, "15"))
        sessions.update(login_pair((second, "10"), (second, "15")))
        self.assertEqual(len(sessions), 4)
        for left, right in (((first, "1"), (first, "1")), ((first, "1"), (second, "2")),
                            ((first, "01"), (first, "1")), ((first, "0"), (first, "3"))):
            with self.subTest(pair=(left, right)), self.assertRaises(ValueError):
                login_pair(left, right)
