"""A newer screenshot set must include access to the saved-session commands."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_view import menu_coverage


class ViewMenu(unittest.TestCase):
    def setUp(self):
        self.base = ("open paste reveal follow capture_order previous next out in fit actual rotate full edit info "
                     "favorite trash strip status library histogram lock compare slides pause prev_page next_page "
                     "crop resize adjust text arrow brush mosaic save batch window tab close").split()
        self.current = self.base + ["save_session", "resume_session", "forget_session"]
        self.wide = dict(width=1920, height=1080, actions=self.current, quick=["preferences", "modules"], overflow=[])
        self.small = dict(self.wide, width=430, height=400,
                          overflow="fit rotate full edit info favorite trash".split())

    def test_session_menu_is_mandatory_since_build_25(self):
        for build in (20, 24, 25, 28):
            for keys in (self.current, self.base):
                args = f"0.1.0-{build}", dict(self.wide, actions=keys), dict(self.small, actions=keys)
                if (build >= 25) == (keys == self.current):
                    menu_coverage(*args)
                else:
                    with self.assertRaises(ValueError):
                        menu_coverage(*args)
        for invalid in ("0.1.0-024", "0.1.0-0", "patched-28", "0.1.0-28.2"):
            with self.assertRaises(ValueError):
                menu_coverage(invalid, self.wide, self.small)

    def test_each_window_requires_the_same_complete_order(self):
        for i in range(len(self.current)):
            for target in (0, 1, 2):
                for change in ("missing", "duplicate", "wrong"):
                    windows = [deepcopy(self.wide), deepcopy(self.small)]
                    for j, window in enumerate(windows):
                        if target in (j, 2):
                            actions = window["actions"]
                            if change == "missing":
                                actions.pop(i)
                            elif change == "duplicate":
                                actions.insert(i, actions[i])
                            else:
                                actions[i] = self.current[i-1]
                    with self.subTest(i=i, target=target, change=change), self.assertRaises(ValueError):
                        menu_coverage("0.1.0-28", *windows)
        for j in (0, 1):
            for key, value in (("width", 431), ("height", 600), ("quick", ["modules"]), ("overflow", ["fit"])):
                windows = [dict(self.wide), dict(self.small)]
                windows[j][key] = value
                with self.assertRaises(ValueError):
                    menu_coverage("0.1.0-28", *windows)
