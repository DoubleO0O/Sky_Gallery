import unittest
import tempfile
from pathlib import Path

from gallery.model import View
from gallery.engine import decode
from PIL import Image
from gallery.sequence import next_part, translated_transform


class Paging(unittest.TestCase):
    def test_predecoded_frames_and_individual_reads_match(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)/"anim.png"
            frames = [Image.new("RGBA", (60, 40), color) for color in ("blue", "red", "green")]
            frames[0].save(target, save_all=True, append_images=frames[1:], duration=[125,250,375], loop=2)
            following = []
            first = decode(target, following=following, kind="apng")
            self.assertEqual(len(following), 2)
            for i, frame in enumerate([first, *following]):
                direct = decode(target, part=i, kind="apng")
                self.assertEqual(frame.rgba, direct.rgba)
                self.assertEqual(frame.info, direct.info)
            following.clear()
            decode(target, edge=16, following=following, kind="apng")
            self.assertFalse(following)

    def test_exact_finite_and_infinite_repetition(self):
        for plays in (0, 1, 2, 3):
            index = rounds = 0
            seen = [0]
            for _ in range(20):
                step = next_part(index, 3, rounds, plays)
                if step is None:
                    break
                index, rounds = step
                seen.append(index)
            self.assertEqual(seen, list(range(3))*(plays or 7))

    def test_apng_poster_excluded_from_loop(self):
        self.assertEqual(next_part(0, 4, 0, 2, 1), (1, 0))
        self.assertEqual(next_part(3, 4, 0, 2, 1), (1, 1))
        self.assertIsNone(next_part(3, 4, 1, 2, 1))
        for args in [(-1, 5, 0, 1), (3, 3, 0, 1), (0, 0, 0, 1), (0, 2, -1, 1)]:
            with self.assertRaises(ValueError):
                next_part(*args)

    def test_inspection_lock_and_compare(self):
        v = View([Path("a.jpg"), Path("b.jpg")], zoom=2, dx=15, dy=-5, lock=True)
        v.step(1)
        self.assertEqual((v.zoom, v.dx, v.dy), (2, 15, -5))
        self.assertEqual(translated_transform(v, (100, 50), (200, 200)), (2, 30, -20))
        v.lock = False
        v.step(-1)
        self.assertEqual((v.zoom, v.dx, v.dy), (0, 0, 0))
