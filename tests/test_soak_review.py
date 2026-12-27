"""A nominal duration or one matching sample cannot qualify a combined workload."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_endurance import (comparable_windows, counters, minute_samples, progress_checks,
                                  release_state, screen_receipts, sample_types)


class SoakReview(unittest.TestCase):
    def test_both_logs_must_match_the_operation_that_precedes_each_print(self):
        activity = [dict(event="begin", ns=10**9, interval=48)]
        for i in range(1, 49):
            activity.append(dict(event="flip", flips=i, cycles=1, ns=(1+i)*10**9))
        activity.append(dict(event="cycle-complete", flips=48, cycles=2, ns=53*10**9))
        first = dict(flips=24, cycles=1, seconds=24, cache=1200)
        last = dict(flips=48, cycles=2, seconds=52, cache=700)
        def log(*rows):
            return "\n".join(["unrelated desktop diagnostic", *map(json.dumps, rows)])
        valid = log(first, last)
        progress_checks(activity, valid, valid, 1500)
        for bad in ("", log(first), log(last, first), log(first, last, last),
                    log(first, last | dict(seconds=48)), log(first | dict(flips=24.0), last),
                    log(first | dict(cycles=True), last), log(first | dict(cache=-1), last),
                    log(first, last | dict(cycles=1)), log(first, last | dict(cache=1501)),
                    valid.replace('"cache": 700', '"cache": 701, "cache": 700')):
            with self.subTest(log=bad), self.assertRaises(ValueError):
                progress_checks(activity, bad, bad, 1500)
        for other in ("", log(first, last | dict(cache=712))):
            for a, b in ((other, valid), (valid, other)):
                with self.subTest(session=a, driver=b), self.assertRaises(ValueError):
                    progress_checks(activity, a, b, 1500)

    def test_screen_receipts_require_real_pixels_and_consecutive_requests(self):
        a = dict(event="flip", ns=10, cycles=1, index=1, request=13, rgb=[234, 80, 60], contrast=23.14)
        b = a | dict(ns=20, index=2, request=14)
        c = b | dict(ns=30, cycles=2, index=1, request=25)
        screen_receipts([a, b, c])
        for bad in (dict(request=14.5), dict(request=15), dict(index=True), dict(ns=20.0),
                    dict(rgb=[234, 80, -1]), dict(rgb=[234, 80, 60.0]), dict(rgb=[234, 80, 256]),
                    dict(contrast=float("inf")), dict(contrast=128), dict(contrast=14.99)):
            with self.subTest(change=bad), self.assertRaises(ValueError):
                screen_receipts([a, b | bad, c])

    def test_cache_limits_and_monitor_counters_are_not_flags(self):
        row = dict(ns=50, ui_ns=49, index=0, elapsed=0.001, processes=1, tabs=1, jobs=0,
                   threads=10, handles=22, rss=1024, cpu_ms=8, cache=128, thumbnails=0,
                   drafts=0, cache_limit=192 << 20, thumb_limit=24 << 20)
        sample_types([row, row | dict(index=1, ns=55)])
        for change in (dict(cache_limit=2**40), dict(thumb_limit=1), dict(jobs=False),
                       dict(cache=3.14), dict(ui_ns=42.0), dict(threads=True), dict(elapsed=float("nan"))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                sample_types([row, row | change])

    def test_minute_boundary_and_real_activity_required(self):
        def row(start, end):
            return dict(start=start*10**9, end=end*10**9)
        readings = [dict(ns=i*10**9, index=i//5, elapsed=i, processes=1, tabs=1, jobs=0,
                         drafts=0, rss=525000000, handles=18, threads=12, cache=150000000)
                    for i in range(0, 130, 5)]
        flips = [dict(ns=i*10**9, event="flip") for i in range(2, 121, 3)]
        release = dict(event="released", ns=126*10**9)
        report = minute_samples(readings, flips+[release], row(1, 121))
        self.assertEqual(report["minute_count"], 2)
        self.assertEqual(report["min_flips"], 20)
        self.assertEqual(report["min_samples"], 12)
        with self.assertRaises(ValueError):
            minute_samples(readings, flips[:20]+[release], row(1, 121))
        with self.assertRaises(ValueError):
            minute_samples(readings[:13], flips+[release], row(1, 121))
        readings[10]["elapsed"] += 3
        with self.assertRaises(ValueError):
            minute_samples(readings, flips+[release], row(1, 121))

    def test_resource_clock_must_cover_the_wait_for_idle_release(self):
        second = 10**9
        mixed = dict(start=101*second, end=221*second)
        flips = [dict(ns=i*second, event="flip") for i in range(102, 221, 3)]
        release = dict(event="released", ns=295*second)
        readings = [dict(ns=(100+i)*second, elapsed=i+.003, processes=1, tabs=1, jobs=0, drafts=0)
                    for i in range(0, 200, 5)]
        activity = flips + [release]
        # The final cache release may happen between ordinary samples.
        minute_samples(readings[:-1], activity, mixed)
        minute_samples(readings, activity, mixed)
        minute_samples(readings+[readings[-1] | dict(ns=296*second, elapsed=196)], activity, mixed)
        for label, stream in (
            ("no idle samples", readings[:25]),
            ("exactly a minute missing", readings[:28]),
            ("one trailing sample after release", readings[:25]+[readings[-1] | dict(ns=296*second, elapsed=196)]),
            ("shifted elapsed origin", [s | dict(elapsed=s["elapsed"]+86400) for s in readings]),
            ("clock origin one minute early", [s | dict(elapsed=59+i*5) for i, s in enumerate(readings)]),
            ("late start", readings[1:]),
            ("late unrelated tail", readings+[readings[-1] | dict(ns=355*second, elapsed=255)]),
        ):
            with self.subTest(label=label), self.assertRaises(ValueError):
                minute_samples(stream, activity, mixed)
        minute_samples(readings[:29], activity, mixed)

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
                       [done, released | dict(usage=usage | dict(threads=True))],
                       [done, released | dict(usage=usage | dict(processes=2))],
                       [done, released | dict(usage=usage | dict(ns=0))]):
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                release_state(sample)
