"""Performance and endurance require complete disk and installed package records."""
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_endurance import ROOT, TOOLS, collect, digest, driver, host_samples, match_machine
    from record_performance import host, scan_finish


class HostReceipts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        config = dict(cpu=4, memory=8192, disk="SSD", bus="NVMe", hypervisor="WHPX", pid=123)
        (self.folder/"host.json").write_text(json.dumps(config))
        self.setup = dict(boot="913983ae-63c4-48ab-a687-d4f277b812ff", source="b"*40, memory="MemTotal: 8100000 kB",
                          kernel="test-kernel", manifest="f"*64, utc_ns=0)
        names = ["sky-gallery"] + ["sky-gallery-"+suffix for suffix in
                                   "raster modern raw design hdr extra pages archives metadata editor library video".split()]
        guest = [self.setup["kernel"], "1000", self.setup["boot"], "4", self.setup["memory"],
                 self.setup["source"], self.setup["manifest"]+"  fixtures/photos01/manifest.json"]
        self.names = names
        self.checks = [f"{name}: 4 total files, 0 altered files" for name in names]
        self.guest = "\n".join(guest)+"\n"
        (self.folder/"guest.txt").write_text(self.guest+"\n".join(self.checks)+"\n")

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

    def test_first_breach_reports_its_sample_time_and_exact_bytes(self):
        for soak, number in ((False, 7), (True, 2)):
            self.write_samples(soak, minimum=(15 << 30)-1)
            path = self.folder/"host.csv"
            raw = path.read_text(encoding="utf-8-sig").splitlines()
            raw[-1] = raw[-1].rsplit(",", 1)[0]+",123"
            path.write_text("\n".join(raw)+"\n")
            with self.subTest(soak=soak), self.assertRaisesRegex(
                    ValueError, rf"disk reserve below 15 GiB at sample {number} .*00:00:30.*16106127359 bytes"):
                self.review(soak)

    def test_stopped_desktop_does_not_hide_a_disqualifying_host_sample(self):
        self.write_samples(True, minimum=100)
        lab = self.folder/"lab"
        monitor = lab/"evidence/soak-host-test"
        monitor.mkdir(parents=True)
        for name in ("host.csv", "host.json"):
            (monitor/name).write_bytes((self.folder/name).read_bytes())
        archives = (("ref", "commit", "version", None, None, ".pkg"), {})
        with patch("record_endurance.verified_archives", return_value=archives), \
                patch("record_endurance.session", side_effect=ValueError("journey error")):
            with self.assertRaisesRegex(ValueError, "disk reserve below 15 GiB at sample 2 .*100 bytes"):
                collect(lab, "35", "test", "test")
            self.write_samples(True)
            (monitor/"host.csv").write_bytes((self.folder/"host.csv").read_bytes())
            with self.assertRaisesRegex(ValueError, "journey error"):
                collect(lab, "35", "test", "test")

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

    def test_sampler_must_outlast_the_last_held_scan(self):
        self.write_samples(False)
        # The final reading is at 60s. Starting the directory test at 55s
        # does not cover a later desktop run that ends at 63s.
        self.assertEqual(host(self.folder, self.setup, 55*10**9)["n"], 13)
        with self.assertRaisesRegex(ValueError, "host coverage"):
            host(self.folder, self.setup, 63*10**9)

    def test_completion_is_bound_to_the_scan_events_and_boot(self):
        events = self.folder/"events.json"
        events.write_text('[{"event":"finished","status":0}]')
        path = self.folder/"completed.json"
        valid = dict(boot="boot-id", events_sha256=digest(events), started_utc_ns=8, utc_ns=13)
        with self.assertRaises(FileNotFoundError):
            scan_finish(self.folder, "boot-id", 5)
        path.write_text(json.dumps(valid))
        self.assertEqual(scan_finish(self.folder, "boot-id", 5), 13)
        for change in (dict(boot="another-boot"), dict(started_utc_ns=5), dict(utc_ns=7),
                       dict(utc_ns=8), dict(utc_ns=13.0), dict(started_utc_ns=True)):
            path.write_text(json.dumps(valid | change))
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "held scan completion"):
                scan_finish(self.folder, "boot-id", 5)
        path.write_text(json.dumps(valid))
        events.write_text("[]")
        with self.assertRaisesRegex(ValueError, "held scan completion"):
            scan_finish(self.folder, "boot-id", 5)

    def test_rejects_incomplete_or_ambiguous_host_counters_in_both_runs(self):
        target = self.folder/"host.csv"
        for soak in (False, True):
            self.write_samples(soak)
            original = target.read_text(encoding="utf-8-sig").splitlines()
            for field, value in (("FreeMB", ""), ("FreeMB", "-1"), ("FreeCommitMB", "-1"),
                                 ("Load", "101"), ("VMBytes", "0"), ("CPUSeconds", "0.5"),
                                 ("CPUSeconds", "NaN"), ("CPUSeconds", "inf"),
                                 ("UTC", "1970-01-01T00:00:10")):
                with self.subTest(soak=soak, field=field, value=value), self.assertRaises(ValueError):
                    lines = original.copy()
                    row = lines[3].split(",")
                    row[original[0].split(",").index(field)] = value
                    lines[3] = ",".join(row)
                    target.write_text("\n".join(lines)+"\n")
                    self.review(soak)
            for kind in ("duplicate", "extra", "blank", "missing", "malformed"):
                with self.subTest(soak=soak, kind=kind), self.assertRaises(ValueError):
                    lines = original.copy()
                    if kind == "duplicate":
                        lines = ["Load,"+lines[0], *("123,"+line for line in lines[1:])]
                    elif kind == "extra":
                        lines[2] += ",ignored"
                    elif kind == "blank":
                        lines.insert(1, "")
                    elif kind == "malformed":
                        lines[-1] = '"'+lines[-1]
                    else:
                        lines = [line.replace(",FreeMB,", ",") if i == 0 else line.replace(",4000,", ",")
                                 for i, line in enumerate(lines)]
                    target.write_text("\n".join(lines)+"\n")
                    self.review(soak)

    def test_accepts_utc_fractional_seconds_and_stationary_cpu_between_samples(self):
        for soak in (False, True):
            self.write_samples(soak)
            target = self.folder/"host.csv"
            lines = target.read_text(encoding="utf-8-sig").replace("+00:00", ".0000000Z").splitlines()
            for i in (2, 3):
                row = lines[i].split(",")
                row[5] = "4.1234567"
                lines[i] = ",".join(row)
            target.write_text("\n".join(lines)+"\n")
            self.review(soak)

    def test_guest_requires_each_package_once_in_one_clean_block(self):
        checks = self.checks
        for soak in (False, True):
            self.write_samples(soak)
            for rows in (checks[1:], [checks[1], *checks[1:]], [*checks, checks[0]],
                         [checks[0].replace("sky-gallery:", "sky-gallery-unknown:"), *checks[1:]],
                         [checks[0].replace("4 total", "0 total"), *checks[1:]],
                         [*checks, checks[0].replace("0 altered", "10 altered")],
                         ["warning: file changed", *checks], [*checks, "error: package not found"],
                         [*checks[:4], "unrecognized pacman output", *checks[4:]]):
                with self.subTest(soak=soak, rows=rows), self.assertRaisesRegex(ValueError, "package"):
                    (self.folder/"guest.txt").write_text(self.guest+"\n".join(rows)+"\n")
                    self.review(soak)

    def test_guest_cannot_borrow_a_digest_from_another_fixture_or_a_longer_identifier(self):
        target = self.folder/"guest.txt"
        original = target.read_text()
        env = self.setup
        for soak in (False, True):
            self.write_samples(soak)
            for key, value in (
                ("photos01", "other01"), (env["source"], "0"+env["source"]),
                (env["boot"], env["boot"]+"1"), ("4\nMemTotal:", "2\nMemTotal:"),
                (env["memory"], "MemTotal: 4100000 kB"),
                (env["manifest"], "1"+env["manifest"]),
                ("fixtures/photos01/manifest.json", "fixtures/photos01/manifest.json.backup"),
            ):
                target.write_text(original.replace(key, value))
                with self.subTest(soak=soak, key=key), self.assertRaises(ValueError):
                    self.review(soak)
            for extra in (env["boot"], "0"*40, "MemTotal: 4200000 kB",
                          "a"*64+"  fixtures/photos01/manifest.json"):
                target.write_text(original+extra+"\n")
                with self.subTest(soak=soak, extra=extra), self.assertRaises(ValueError):
                    self.review(soak)
            target.write_text(original.replace(env["manifest"], "a"*64)
                              +env["manifest"]+"  fixtures/large01/manifest.json\n")
            with self.subTest(soak=soak, swapped=True), self.assertRaises(ValueError):
                self.review(soak)

    def paired_inspections(self):
        config = self.folder/"host.json"
        config.write_text(json.dumps(json.loads(config.read_text()) | self.launch()))
        versions = ["sway 1:1.12-4", "gtk4 1:4.24.2-1", "imv 5.0.1-3", "grim 1.5.0-2", "wtype 0.4-2"]
        self.setup["versions"] = versions.copy()
        self.setup["disk"] = "NAME ROTA SIZE\nsda     0  10G\nsr0     1 366K\n"
        large = "a"*64+"  fixtures/large01/manifest.json"
        for name, time, percent in [("guest.txt", "00:00:00", 48), ("guest-after.txt", "08:00:01", 49)]:
            stamp = f"Thu Jan  1 {time} UTC 1970"
            rows = self.guest.splitlines()
            lines = [stamp, *rows[:5], "Filesystem Size Used Avail Use% Mounted on",
                     f"/dev/sda3 9.8G 4.7G 4.7G {percent}% /", *self.setup["disk"].splitlines(), rows[5],
                     *self.checks, *versions, "python-pillow 13.0.0-1", rows[6], large, stamp]
            (self.folder/name).write_text("\n".join(lines)+"\n")

    @staticmethod
    def launch():
        # The sampler prints microseconds. Keep the extra 100 ns digit in FILETIME.
        return dict(seat="seat-1", tag="run-1", probe=False, startedFileTime="116444735990000007",
                    startedUtc="1969-12-31T23:59:59.000000Z", utc="1969-12-31T23:59:59.999999Z")

    def test_samples_must_follow_the_named_launch_and_monitor_start(self):
        self.paired_inspections()
        target = self.folder/"host.json"
        original = json.loads(target.read_text())
        for soak in (False, True):
            self.write_samples(soak)
            target.write_text(json.dumps(original))
            self.review(soak)
            for name in self.launch():
                with self.subTest(soak=soak, missing=name), self.assertRaises(ValueError):
                    target.write_text(json.dumps({k: v for k, v in original.items() if k != name}))
                    self.review(soak)
            for change in (dict(startedFileTime="116444735990000010"), dict(startedFileTime=123),
                           dict(startedUtc="1969-12-31T23:59:59"), dict(seat="  "), dict(tag=""),
                           dict(tag=1), dict(utc="1969-12-31T23:59:58Z"), dict(utc="1970-01-01T00:00:00.000001Z")):
                with self.subTest(soak=soak, change=change), self.assertRaises(ValueError):
                    target.write_text(json.dumps(original | change))
                    self.review(soak)

    def test_guest_system_disk_matches_the_measured_nonrotating_device(self):
        self.paired_inspections()
        pre, post = (self.folder/name for name in ("guest.txt", "guest-after.txt"))
        first, last = pre.read_text(), post.read_text()
        for soak in (False, True):
            self.write_samples(soak)
            for old, new in (("sda     0", "sda     1"), ("/dev/sda3", "/dev/sdb3"),
                             ("10G", "11G"), ("NAME ROTA SIZE", "NAME ROTA SIZE\nsda     0  10G")):
                with self.subTest(soak=soak, change=new), self.assertRaises(ValueError):
                    post.write_text(last.replace(old, new))
                    self.review(soak)
            # Agreement between the two inventories cannot override the measured device.
            pre.write_text(first.replace("10G", "11G"))
            post.write_text(last.replace("10G", "11G"))
            with self.assertRaises(ValueError):
                self.review(soak)
            pre.write_text(first)
            post.write_text(last)

    def test_csv_must_be_a_private_regular_file(self):
        for soak in (False, True):
            self.write_samples(soak)
            samples = self.folder/"host.csv"
            other = self.folder/f"copy-{soak}.csv"
            samples.rename(other)
            samples.symlink_to(other.name)
            with self.assertRaises(ValueError):
                self.review(soak)
            samples.unlink()
            samples.hardlink_to(other)
            with self.assertRaises(ValueError):
                self.review(soak)
            samples.unlink()

    def test_post_run_guest_inspection_cannot_change_the_measured_installation(self):
        self.paired_inspections()
        post = self.folder/"guest-after.txt"
        original = post.read_text()
        for soak in (False, True):
            self.write_samples(soak)
            post.write_text(original)
            self.review(soak)
            for key, value in (("0 altered", "1 altered"), ("4 total", "9 total"),
                               ("large01", "other01"), ("a"*64, "0"*64),
                               (self.setup["source"], "2"*40), (self.setup["manifest"], "3"*64),
                               ("imv 5.0.1-3", "imv 5.0.1-4"), ("test-kernel", "other-kernel"),
                               (self.setup["boot"], "682f74b9-4493-43dc-a099-e6f414b3c77f"),
                               ("08:00:01", "00:00:49")):
                with self.subTest(soak=soak, field=key), self.assertRaises(ValueError):
                    post.write_text(original.replace(key, value, 1))
                    self.review(soak)
            post.unlink()
            with self.assertRaises((FileNotFoundError, ValueError)):
                self.review(soak)

    def test_guest_inspections_must_surround_the_run_and_match_the_viewer_versions(self):
        self.paired_inspections()
        self.write_samples(False)
        pre = self.folder/"guest.txt"
        original = pre.read_text()
        for stamp in ("00:01:00", "01:00:00", "not a time"):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                pre.write_text(original.replace("00:00:00", stamp))
                self.review(False)
        pre.write_text(original)
        self.setup["versions"][0] = "sway 1:1.12-5"
        with self.assertRaises(ValueError):
            self.review(False)

    def test_paired_inventory_cannot_be_downgraded_to_a_single_legacy_reading(self):
        self.paired_inspections()
        self.write_samples(False)
        config = self.folder/"host.json"
        old = json.loads(config.read_text())
        config.write_text(json.dumps({k: v for k, v in old.items()
                                      if k not in ("seat", "probe", "startedUtc", "startedFileTime")}))
        (self.folder/"guest-after.txt").unlink()
        with self.assertRaises(ValueError):
            self.review(False)
        (self.folder/"guest.txt").write_text(self.guest+"\n".join(self.checks)+"\n")
        self.setup["cpu_source"] = "cgroup-v2/cpu.stat:usage_usec"
        with self.assertRaises(ValueError):
            self.review(False)

    def test_matching_pre_and_post_records_must_also_match_the_actual_large_images(self):
        self.paired_inspections()
        self.write_samples(True)

        def review():
            return host_samples(self.folder, 0, 28800, self.setup, self.setup["manifest"], "a"*64)

        self.assertEqual(review()["samples"], 961)
        targets = [self.folder/name for name in ("guest.txt", "guest-after.txt")]
        originals = [p.read_text() for p in targets]
        for field, changed in (("a"*64, "b"*64), ("large01/", "large02/"), ("large01/", "large01//"),
                               ("  fixtures/large01", "  ignored  fixtures/large01"),
                               ("1:4.24.2-1", "1:4.24.3-1"), ("wtype 0.4-2\n", "")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                for target, original in zip(targets, originals):
                    target.write_text(original.replace(field, changed))
                review()

    def test_probe_or_invalid_host_pid_does_not_count_as_a_measurement(self):
        target = self.folder/"host.json"
        original = json.loads(target.read_text())
        for soak in (False, True):
            self.write_samples(soak)
            for edit in (dict(pid=True), dict(pid=21.5), dict(probe=True), dict(probe=0), dict(seat="standby")):
                target.write_text(json.dumps(original | edit))
                with self.subTest(soak=soak, edit=edit), self.assertRaises(ValueError):
                    self.review(soak)

    def test_disk_receipt_is_a_digest_bound_to_a_named_launch(self):
        self.paired_inspections()
        target = self.folder/"host.json"
        config = json.loads(target.read_text())
        self.write_samples(False)
        target.write_text(json.dumps(config | {"storage": "a"*64}))
        self.review(False)
        for bad in (None, False, 1, "", " ", "a"*63, "a"*65, "A"*64, "z"*64, "a"*64+"\n"):
            with self.subTest(value=bad), self.assertRaisesRegex(ValueError, "storage"):
                target.write_text(json.dumps(config | {"storage": bad}))
                self.review(False)
        target.write_text(json.dumps({k: v for k, v in config.items() if k not in self.launch()}
                                     | {"storage": "a"*64}))
        with self.assertRaisesRegex(ValueError, "launch"):
            self.review(False)

    def test_soak_cannot_use_another_viewer_machine_or_build_with_the_same_photos(self):
        start = self.folder/"host.json"
        soak = self.folder/"soak"
        soak.mkdir()
        config = json.loads(start.read_text()) | self.launch()
        start.write_text(json.dumps(config))
        target = soak/"host.json"
        setup = self.setup | dict(package="sky-gallery 0.1.0-34", processors=4)
        env = setup | dict(mem=setup["memory"], program="installed", vcpus=4)
        del env["memory"]

        def check(peer=config, viewed=env, installed=setup):
            target.write_text(json.dumps(peer))
            match_machine(self.folder, soak, viewed, installed, self.setup["manifest"])

        check()
        for field in ("tag", "seat", "startedFileTime", "startedUtc", "pid", "probe"):
            edit = {"pid": 234, "probe": True}.get(field, "other")
            with self.subTest(field=field), self.assertRaises(ValueError):
                check(config | {field: edit})
        for field in ("source", "package", "manifest", "program", "vcpus", "mem"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check(viewed=env | {field: "other"})
        # Copying a guest to another SSD preserves its guest name and virtual disk details.
        rebooted = setup | dict(boot="682f74b9-4493-43dc-a099-e6f414b3c77f")
        next_launch = config | dict(tag="run-2", pid=234)
        with self.assertRaisesRegex(ValueError, "after reboot"):
            check(next_launch, installed=rebooted)
        with self.assertRaisesRegex(ValueError, "storage"):
            check(config | dict(storage="a"*64))
        start.write_text(json.dumps(config | dict(storage="a"*64)))
        check(config | dict(storage="a"*64))
        check(next_launch | dict(storage="a"*64), installed=rebooted)
        for captured, installation in ((config, setup), (next_launch, rebooted)):
            for wrong in (captured, captured | dict(storage="b"*64)):
                with self.subTest(boot=installation["boot"], wrong=wrong), self.assertRaisesRegex(
                        ValueError, "storage"):
                    check(wrong, installed=installation)
        legacy = {k: v for k, v in config.items() if k not in ("seat", "probe", "startedFileTime", "startedUtc")}
        start.write_text(json.dumps(legacy))
        check(legacy)
        with self.assertRaisesRegex(ValueError, "after reboot"):
            check(legacy, installed=rebooted)

    def test_eight_hours_of_samples_must_cover_both_ends_of_the_actual_run(self):
        self.write_samples(True)
        for start, end in ((-1, 28799), (1, 28801)):
            with self.subTest(start=start), self.assertRaisesRegex(ValueError, "monitoring span"):
                host_samples(self.folder, start, end, self.setup, self.setup["manifest"])

    def test_driver_requires_distinct_checks_before_and_after_the_run(self):
        result = {"mixed": {"seconds": 28800}}
        setup = self.setup | {"pid": 420}
        header = ["Thu Jan  1 00:00:00 UTC 1970", "driver=321", setup["boot"]]
        header.extend(digest(ROOT/"tools"/tool)+"  tools/"+tool for tool in TOOLS)
        trailer = [json.dumps(result, indent=2), "Thu Jan  1 08:00:00 UTC 1970", "qualification-exit=0"]

        def review(rows):
            log = "\n".join([*header, *rows, *trailer])+"\n"
            return driver(log, setup, set(self.names), result)

        checks = self.checks
        valid = [*checks, "true", *checks]
        self.assertEqual(review(valid), (0, 28800))
        for rows in ([*checks, *checks, "true"], ["true", *checks, *checks],
                     [*checks, "true", *checks[1:], checks[1]], [*checks, "true", *checks[::-1]],
                     [*checks, "true", checks[0].replace("4 total", "5 total"), *checks[1:]],
                     [*checks, "warning: unreadable file", *checks],
                     [*checks, checks[0].replace("0 altered", "100 altered"), *checks]):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, "package"):
                review(rows)
