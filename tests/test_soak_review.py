"""A nominal duration or one matching sample cannot qualify a combined workload."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_endurance import comparable_windows, counters, minute_samples, release_state


class SoakReview(unittest.TestCase):
    def test_minute_boundary_and_real_activity_required(self):
        def row(start, end):
            return dict(start=start*10**9, end=end*10**9)
        readings = [dict(ns=i*10**9, index=i//5, elapsed=i, processes=1, tabs=1, jobs=0,
                         drafts=0, rss=525000000, handles=18, threads=12, cache=150000000)
                    for i in range(0, 130, 5)]
        flips = [dict(ns=i*10**9, event="flip") for i in range(2, 121, 3)]
        report = minute_samples(readings, flips, row(1, 121))
        self.assertEqual(report["minute_count"], 2)
        self.assertEqual(report["min_flips"], 20)
        self.assertEqual(report["min_samples"], 12)
        with self.assertRaises(ValueError):
            minute_samples(readings, flips[:20], row(1, 121))
        with self.assertRaises(ValueError):
            minute_samples(readings[:13], flips, row(1, 121))
        readings[10]["elapsed"] += 3
        with self.assertRaises(ValueError):
            minute_samples(readings, flips, row(1, 121))

    def test_trends_do_not_mix_in_workers_or_variable_cache_sizes(self):
        samples = [dict(ns=i*100, processes=1, tabs=1, jobs=0, drafts=0, thumbnails=0,
                        cache=1000, rss=5000+i, handles=14, threads=8) for i in range(32)]
        samples[0].update(processes=3, rss=100000)
        samples[1].update(cache=2000, rss=200000)
        result = comparable_windows(samples, dict(start=0, end=3200))
        self.assertEqual(result["fixed_cache"], 1000)
        self.assertEqual(result["eighths"][0]["n"], 2)
        self.assertEqual(result["eighths"][0]["rss"], 5002.5)
        self.assertEqual(result["eighths"][-1]["max"], 5031)

    def test_cycle_counts_cannot_be_relabelled(self):
        rows = [dict(event="begin", flips=0, cycles=0), dict(event="export", flips=0, cycles=0),
                dict(event="cycle-complete", flips=0, cycles=1), dict(event="flip", flips=1, cycles=1),
                dict(event="mixed-complete", flips=1, cycles=1), dict(event="released", flips=1, cycles=1)]
        counters(rows)
        for i in (0, 1, 2, 3, 4, 5):
            with self.subTest(row=i), self.assertRaises(ValueError):
                counters([*rows[:i], rows[i] | dict(cycles=33), *rows[i+1:]])

    def test_only_one_last_idle_receipt_and_no_leftover_children(self):
        usage = dict(processes=1, threads=10, handles=16, rss=250000000, ns=2000000)
        done = dict(event="mixed-complete", ns=1000000)
        released = dict(event="released", cache=0, ns=2100000, usage=usage)
        release_state([done, released])
        for sample in ([done], [done, released, released], [done, released | dict(cache=1)],
                       [done, released | dict(usage=usage | dict(processes=2))],
                       [done, released | dict(usage=usage | dict(ns=0))]):
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                release_state(sample)
