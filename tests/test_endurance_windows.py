"""A reviewed soak needs one comparable cache size across the entire mixed run."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import record_endurance as soak


MIXED = dict(start=100, end=900)


def readings(cache, counts, offset=0):
    return [dict(ns=100+100*i+offset+j, processes=1, tabs=1, jobs=0, drafts=0, thumbnails=0,
                 cache=cache, rss=5000+i*10+j, handles=16+j, threads=9+j)
            for i, count in enumerate(counts) for j in range(count)]


class EnduranceWindows(unittest.TestCase):
    def test_less_frequent_baseline_can_cover_a_gap_in_the_mode(self):
        data = readings(1000, [8]*7+[0]) + readings(1001, [1]*8, 10)
        result = soak.comparable_windows(data, MIXED)
        self.assertEqual(result["fixed_cache"], 1001)
        self.assertEqual([p["n"] for p in result["eighths"]], [1]*8)
        soak.require_comparable(result)

    def test_balanced_coverage_then_total_then_cache_break_ties_without_using_rss(self):
        data = (readings(1000, [10]*7+[1]) + readings(2000, [2]*8, 10)
                + readings(4000, [2]*7+[3], 20) + readings(3000, [2]*7+[3], 30))
        for s in data:
            if s["cache"] == 3000:
                s["rss"] *= 100
        expected = soak.comparable_windows(data, MIXED)
        self.assertEqual(expected["fixed_cache"], 3000)
        self.assertEqual(expected, soak.comparable_windows(reversed(data), MIXED))
        self.assertEqual(expected["eighths"][0],
                         dict(n=2, min=500000, rss=500050, max=500100, handles=16.5, threads=9.5))
        soak.require_comparable(expected)

    def test_mixed_period_is_half_open_and_only_settled_samples_count(self):
        data = readings(1024, [1]*8)
        for i, change in enumerate((dict(processes=2), dict(tabs=2), dict(jobs=1),
                                    dict(drafts=1), dict(thumbnails=1))):
            data.append(data[0] | dict(ns=101+i) | change)
        data.extend([data[0] | dict(ns=t) for t in (99, 899, 900, 901)])
        result = soak.comparable_windows(data, MIXED)
        self.assertEqual([p["n"] for p in result["eighths"]], [1]*7+[2])
        with self.assertRaisesRegex(ValueError, "no settled samples"):
            soak.comparable_windows(data[8:13], MIXED)

    def test_partial_coverage_is_visible_but_cannot_be_registered(self):
        data = readings(1000, [1]*7+[0]) + readings(1001, [0]*4+[12]*4, 1)
        partial = soak.comparable_windows(data, MIXED)
        # The broader settled_eighths observations alone would cover all eight.
        report = dict(comparable=partial, resources=dict(settled_eighths=[dict(n=1)]*8))
        args = (Path("unused"), "build", "run", "bench")
        with (patch.object(soak, "collect", return_value=("ref", "soak-full-run", report)),
              patch.object(soak, "render") as render):
            diagnostic = soak.review(*args)
            self.assertEqual(diagnostic["comparable"]["fixed_cache"], 1000)
            self.assertEqual(diagnostic["comparable"]["eighths"][-1], {"n": 0})
            with self.assertRaisesRegex(ValueError, "period 8/8"):
                soak.review(*args, reviewed=True)
            render.assert_not_called()

    def test_all_eight_resources_and_fixed_cache_must_be_present_and_valid(self):
        valid = soak.comparable_windows(readings(1024, [1]*8), MIXED)
        periods = valid["eighths"]
        for change in (dict(eighths=periods[:-1]), dict(eighths=periods+[periods[0]]),
                       dict(fixed_cache=-1), dict(fixed_cache=True), dict(fixed_cache=(192 << 20)+1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                soak.require_comparable(valid | change)
        for key in ("n", "min", "rss", "max", "handles", "threads"):
            for value in (None, 0, -1, True, float("inf"), float("nan")):
                bad = periods[3].copy()
                if value is None:
                    del bad[key]
                else:
                    bad[key] = value
                with self.subTest(field=key, value=value), self.assertRaisesRegex(ValueError, "period 4/8"):
                    soak.require_comparable(valid | dict(eighths=periods[:3]+[bad]+periods[4:]))
        for change in (dict(min=6000), dict(max=4000), dict(n=1.5)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                soak.require_comparable(valid | dict(eighths=[periods[0] | change]+periods[1:]))

    def test_coverage_does_not_bypass_manual_review(self):
        report = dict(comparable=soak.comparable_windows(readings(1024, [2]*8), MIXED),
                      mixed=dict(seconds=28801, flips=11520, cycles=97),
                      resources=dict(samples=5776), coverage=dict(minute_count=480))
        args = (Path("unused"), "build", "run", "bench")
        with (patch.object(soak, "collect", return_value=("ref", "soak-full-run", report)),
              patch.object(soak, "render") as render):
            self.assertEqual(soak.review(*args), report)
            render.assert_not_called()
            rows = soak.review(*args, reviewed=True)
            self.assertEqual(set(rows), {"PERF-08", "M2-14"})
            render.assert_called_once_with(rows)
