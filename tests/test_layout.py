"""Preferences must be safe to reopen even after an interrupted or older installation."""
import os
import tempfile
import unittest
from unittest.mock import patch

from gallery import settings
from gallery.layout import TOOLBAR, clamp_layout, normalize_order, visible_tools


class LayoutTests(unittest.TestCase):
    def test_invalid_settings_are_bounded_without_inventing_selection(self):
        prefs = clamp_layout({"side_width": -50, "strip_height": None, "library_width": 200000,
                              "mode": "third-party", "formats": [None, "jpeg", [], "png"],
                              "features": "library", "status": "false", "slide_seconds": float("inf"),
                              "previous_formats": {"raster": 22}})
        self.assertEqual(prefs["formats"], ["jpeg", "png"])
        self.assertEqual(prefs["features"], [])
        self.assertTrue(235 <= prefs.get("side_width", 300) <= 720)
        self.assertTrue(65 <= prefs.get("strip_height", 112) <= 360)
        self.assertTrue(238 <= prefs.get("library_width", 284) <= 650)
        self.assertTrue(prefs.get("status", True))
        self.assertEqual(prefs.get("mode", "replace"), "replace")
        self.assertEqual(prefs.get("slide_seconds", 4), 4)
        self.assertNotIn("formats", clamp_layout({}))
        self.assertEqual(clamp_layout({"formats": []})["formats"], [])

    def test_toolbar_recovers_missing_actions_and_collapses_in_order(self):
        order = normalize_order(["info", "edit", "info", "bogus", ["open"]])
        self.assertEqual(order[:2], ["info", "edit"])
        self.assertCountEqual(order, TOOLBAR)
        self.assertEqual(visible_tools(order, 1600, False), order)
        narrow = visible_tools(order, 420, False)
        self.assertTrue(1 <= len(narrow) <= 5)
        self.assertEqual(narrow, order[:len(narrow)])
        self.assertGreaterEqual(len(visible_tools(order, 760, True)), len(visible_tools(order, 760, False)))

    def test_atomic_write_latest_snapshot_wins(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"XDG_CONFIG_HOME": root}):
            pref = settings.Preferences()
            data = {"mode": "tab", "toolbar": list(TOOLBAR)}
            old = pref.snapshot(data)
            data["mode"] = "window"
            new = pref.snapshot(data)
            data["toolbar"].clear()
            new()
            old()
            self.assertEqual(settings.read(), {"mode": "window", "toolbar": list(TOOLBAR)})
            self.assertEqual(settings.config_path().stat().st_mode & 0o777, 0o600)
            settings.config_path().write_bytes(b"{broken")
            self.assertEqual(settings.read(), {})
