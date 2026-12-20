"""Performance and endurance must both retain a complete disk-space record."""
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_endurance import host_samples
    from record_performance import host


class HostReceipts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        config = dict(cpu=4, memory=8192, disk="SSD", bus="NVMe", hypervisor="WHPX", pid=123)
        (self.folder/"host.json").write_text(json.dumps(config))
        self.setup = dict(boot="boot-id", source="b"*40, memory="MemTotal: 8100000 kB",
                          kernel="test-kernel", manifest="f"*64, utc_ns=0)
        names = ["sky-gallery"] + ["sky-gallery-"+suffix for suffix in
                                   "raster modern raw design hdr extra pages archives metadata editor library video".split()]
        guest = [str(value) for value in self.setup.values()]
        guest.extend(f"{name}: 4 total files, 0 altered files" for name in names)
        (self.folder/"guest.txt").write_text("\n".join(guest)+"\n")

    def write_samples(self, soak, *, minimum=15 << 30, missing_column=False, gap=False):
        fields = "UTC Load FreeMB FreeCommitMB VMBytes CPUSeconds SpaceE".split()
        if missing_column:
            fields.remove("SpaceE")
        times = range(0, 28801, 30) if soak else range(0, 61, 5)
        with (self.folder/"host.csv").open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream)
            writer.writerow(fields)
            for sec in times:
                if gap and 10 <= sec <= 30:
                    continue
                row = [datetime.fromtimestamp(sec, timezone.utc).isoformat(), 21, 4000, 3000, 4096, sec]
                if not missing_column:
                    row.append(minimum if sec == 30 else 64 << 30)
                writer.writerow(row)

    def review(self, soak):
        if soak:
            return host_samples(self.folder, 0, 28800, self.setup, self.setup["manifest"])
        return host(self.folder, self.setup, 60*10**9)

    def test_exact_reserve_is_allowed_and_the_lowest_sample_counts(self):
        for soak in (False, True):
            with self.subTest(soak=soak):
                self.write_samples(soak)
                result = self.review(soak)
                if soak:
                    self.assertEqual(result["free_disk_min"], 15 << 30)
                else:
                    self.assertEqual(result["n"], 13)
                self.write_samples(soak, minimum=(15 << 30)-1)
                with self.assertRaisesRegex(ValueError, "disk"):
                    self.review(soak)

    def test_missing_or_invalid_disk_samples_do_not_qualify(self):
        for soak in (False, True):
            for change in (dict(minimum=None), dict(minimum="16 GiB"), dict(missing_column=True)):
                with self.subTest(soak=soak, change=change), self.assertRaisesRegex(ValueError, "disk"):
                    self.write_samples(soak, **change)
                    self.review(soak)

    def test_empty_sample_set_or_duplicate_column_is_not_evidence(self):
        for soak in (False, True):
            for data in ("", "UTC,SpaceE\n", "UTC,SpaceE,SpaceE\n1,0,68719476736\n"):
                with self.subTest(soak=soak, data=data), self.assertRaisesRegex(ValueError, "disk"):
                    (self.folder/"host.csv").write_text(data)
                    self.review(soak)

    def test_missing_interval_still_fails_with_enough_space(self):
        for soak in (False, True):
            with self.subTest(soak=soak), self.assertRaises(ValueError):
                self.write_samples(soak, gap=True)
                self.review(soak)
