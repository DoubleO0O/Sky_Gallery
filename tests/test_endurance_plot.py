"""The trend in the private index must retain spikes and compare like workloads."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from endurance_plot import plot
    from endurance_report import verify_resources


class EndurancePlot(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = "evidence/soak-full-unit/journey/"
        (self.root/self.path).mkdir(parents=True)
        self.start = 100_000_000_000
        self.mixed = dict(start=self.start, end=self.start+28_800_000_000_000,
                          seconds=28800, flips=11520, cycles=97, released=True)
        self.records = []
        for i in range(962):
            ns = self.start+(i-1)*30_000_000_000
            self.records.append(dict(index=i, ns=ns, ui_ns=ns, elapsed=30*i, processes=1, threads=12, handles=16,
                                     tabs=1, jobs=0, drafts=0, cache=100<<20, cache_limit=192<<20, thumb_limit=24<<20,
                                     thumbnails=0, cpu_ms=100*i, rss=(420+(i-1)//120)<<20))
        self.records[17].update(rss=612<<20, processes=3, jobs=1)
        self.records[-1].update(rss=100<<20, cache=0)
        self.build = dict(source="a"*40, version="0.1.0-34")
        self.report = dict(source=self.build["source"], package="sky-gallery "+self.build["version"],
                           mixed=self.mixed, pilot=False)
        self.pins = {}

    def write(self):
        self.report["resources"] = verify_resources(self.records, self.mixed) | {"unused_module": "sky-gallery-video"}
        for name, data in (("report.json", json.dumps(self.report)),
                           ("resources.jsonl", "".join(json.dumps(row)+"\n" for row in self.records))):
            path = self.path+name
            (self.root/path).write_bytes(data.encode())
            self.pins[path] = sha256(data.encode()).hexdigest()

    def draw(self):
        return plot(self.root, self.build, "unit", self.pins)

    def test_spike_is_visible_and_idle_release_is_outside_the_mixed_trace(self):
        self.write()
        body = self.draw()
        self.assertIn("612.00 MiB", body)
        self.assertIn("960 次采样", body)
        self.assertIn("959 个可比样本", body)
        points, = re.findall(r'<polyline points="([^"]+)"', body)
        values = [tuple(map(float, pair.split(","))) for pair in points.split()]
        self.assertEqual(len(values), 960)
        self.assertEqual(values[0][0], 0)
        self.assertLess(values[-1][0], 800)
        self.assertEqual(min(values, key=lambda p: p[1]), values[16])
        self.assertEqual(body.count("<circle "), 8)
        self.assertIn(">420.00</td>", body)
        self.assertIn(">427.00</td>", body)
        self.assertNotIn(">612.00</td>", body)
        self.assertNotIn("<script", body)

    def test_narrow_rows_label_the_same_metrics_as_the_column_headers(self):
        self.write()
        body = self.draw()
        columns = ["样本", "最低", "中位数", "最高", "线程", "句柄"]
        self.assertEqual(re.findall(r'<th scope="col">([^<]+)</th>', body), ["时段", *columns])
        self.assertEqual(re.findall(r'<td data-label="([^"]+)">', body), columns*8)
        self.assertEqual(re.findall(r'<th scope="row">([^<]+)</th>', body), [f"第 {i} 段" for i in range(1, 9)])

    def test_rejects_wrong_build_pilot_replaced_trace_and_incomplete_baseline(self):
        self.write()
        for field, value in (("source", "b"*40), ("package", "sky-gallery 0.1.0-33"), ("pilot", True)):
            original = self.report[field]
            self.report[field] = value
            self.write()
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.draw()
            self.report[field] = original
        self.write()
        (self.root/self.path/"resources.jsonl").write_bytes(b"{}\n")
        with self.assertRaises(ValueError):
            self.draw()
        for row in self.records[1:121]:
            row["jobs"] = 1
        self.write()
        with self.assertRaisesRegex(ValueError, "comparable"):
            self.draw()
