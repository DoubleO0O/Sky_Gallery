import unittest
from unittest.mock import patch

from gallery.engine import Frame
from gallery.loader import Cache


class FrameCache(unittest.TestCase):
    def setUp(self):
        self.cache = Cache(12)
        self.frame = Frame(1, 1, bytes(4), {}, ())

    def test_clear_rejects_late_frames(self):
        generation = self.cache.generation
        self.cache.put("a", self.frame, generation)
        self.cache.clear()
        self.cache.put("late", self.frame, generation)
        self.assertEqual(self.cache.bytes, 0)
        self.assertIsNone(self.cache.get("late"))
        self.cache.put("new", self.frame, self.cache.generation)
        self.assertEqual(self.cache.bytes, 4)

    def test_idle_timeout_counts_from_last_hit(self):
        with patch("gallery.loader.time.monotonic", side_effect=[0, 50, 100, 111]):
            self.cache.put("a", self.frame, 0)
            self.assertIs(self.cache.get("a"), self.frame)
            self.cache.clear(idle_seconds=60)
            self.assertEqual(self.cache.bytes, 4)
            self.cache.clear(idle_seconds=60)
            self.assertEqual(self.cache.bytes, 0)

    def test_recent_frames_take_priority_and_replacements_are_bounded(self):
        for key in "abcaad":
            self.cache.put(key, self.frame, 0)
        self.assertIsNone(self.cache.get("b"))
        self.assertEqual(self.cache.bytes, self.cache.limit)
        self.assertIs(self.cache.get("a"), self.frame)
