"""Clipboard exercises must fail closed before opening a desktop connection."""
from pathlib import Path
import os
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from clipboard_smoke import private_xvfb, steps


class Paste(unittest.TestCase):
    def test_never_select_an_unidentified_display_or_use_an_unrelated_server(self):
        env = dict(GDK_BACKEND="x11", DISPLAY=":184", GALLERY_ISOLATED_DISPLAY=":184",
                   GALLERY_XVFB_PID=str(os.getpid()))
        for change in ({}, dict(DISPLAY=":0"), dict(GALLERY_ISOLATED_DISPLAY=""),
                       dict(WAYLAND_DISPLAY="wayland-1"), dict(GDK_BACKEND="wayland"),
                       dict(GALLERY_XVFB_PID="../other"),
                       dict(DISPLAY="localhost:10", GALLERY_ISOLATED_DISPLAY="localhost:10")):
            with self.subTest(change=change), patch.dict(os.environ, env | change, clear=True):
                with self.assertRaises(ValueError):
                    private_xvfb()

    def test_all_positions_and_exactly_two_attempts_outside_the_selection(self):
        sequence = steps()
        self.assertEqual(sequence[:2], [("Right", 7), ("Left", 6)])
        pos = 6
        edges, shown = [], set()
        for i, (key, target) in enumerate(sequence, 1):
            nxt = pos+{"Right": 1, "Left": -1}[key]
            self.assertEqual(min(19, max(0, nxt)), target)
            if nxt != target:
                edges.append((i, pos))
            pos = target
            shown.add(pos)
        self.assertEqual((len(sequence), pos), (42, 6))
        self.assertEqual(edges, [(9, 0), (29, 19)])
        self.assertEqual(shown, set(range(20)))
