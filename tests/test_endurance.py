import unittest

from tools.endurance_report import verify_resources


class EnduranceEvidence(unittest.TestCase):
    @staticmethod
    def trace():
        return [
            dict(index=i, ns=i*5*10**9, ui_ns=i*5*10**9, tabs=1, processes=1, jobs=0,
                 cache=200, cache_limit=240, thumbnails=0, thumb_limit=12,
                 cpu_ms=i*34, rss=500, threads=11, handles=17)
            for i in range(37)
        ]

    def verify(self, readings):
        return verify_resources(readings, dict(start=0, end=180*10**9))

    def test_peaks_include_children_but_idle_medians_do_not(self):
        readings = self.trace()
        readings[5].update(rss=1250, processes=5, handles=44)
        summary = self.verify(readings)
        self.assertEqual(summary["peak"]["rss"], 1250)
        self.assertEqual(summary["peak"]["handles"], 44)
        self.assertTrue(all(s["rss"] == 500 for s in summary["settled_eighths"]))

    def test_minute_gap_rejected_even_if_indices_are_continuous(self):
        readings = self.trace()
        del readings[9:22]
        for i, entry in enumerate(readings):
            entry["index"] = i
        with self.assertRaisesRegex(ValueError, "sampling gap"):
            self.verify(readings)

    def test_counter_overflow_and_stalled_ui_are_not_success(self):
        for change in (dict(cache=241), dict(thumbnails=13), dict(ui_ns=1), dict(handles=0)):
            with self.subTest(change=change):
                readings = self.trace()
                readings[18].update(change)
                with self.assertRaisesRegex(ValueError, "resource record"):
                    self.verify(readings)
