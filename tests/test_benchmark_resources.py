"""Exercise benchmark bookkeeping offline. Never write to a real cgroup."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import bench_support as support
    import benchmark
    import record_performance as review


class DirectoryTiming(unittest.TestCase):
    def setUp(self):
        self.sample = dict(rgb=[76, 160, 100])
        self.row = dict(start_ns=1000000, index=0, count=10000, request_ms=2, dispatch_ms=2,
                        scan_start_ms=3, scan_end_ms=8, paint_ms=4, detail_paint_ms=6,
                        visible_ms=5, full_ms=7, rgb=self.sample["rgb"], contrast=2, full_contrast=45,
                        pixels=750000, hit=False, preview=True, prefetched=False,
                        checks=[[5, self.sample["rgb"], 2], [7, self.sample["rgb"], 45]])
        frame = dict(event="paint", number=1, index=0, edited=False, part=0, hit=False, count=1)
        self.events = [dict(event="request", ns=3000000, number=1, count=1, index=0),
                       dict(event="scan_begin", ns=4000000, number=1),
                       frame | dict(ns=5000000, preview=True, width=1000, height=750),
                       frame | dict(ns=7000000, preview=False, width=4000, height=3000),
                       dict(event="scan_end", ns=9000000, index=0, count=10000)]

    def test_actual_enumeration_can_finish_before_or_after_the_first_frame(self):
        review.directory_timing(self.row, self.events, self.sample)
        frames = [e | dict(count=10000) for e in self.events[2:4]]
        early = self.events[:2]+[self.events[-1] | dict(ns=4500000)]+frames
        review.directory_timing(self.row | dict(scan_end_ms=3.5), early, self.sample)

    def test_scan_can_finish_between_preview_and_detail(self):
        events = self.events[:3]+[self.events[-1] | dict(ns=6000000), self.events[3] | dict(count=10000)]
        review.directory_timing(self.row | dict(scan_end_ms=5), events, self.sample)
        with self.assertRaises(ValueError):
            review.directory_timing(self.row | dict(scan_end_ms=3.5), events[:3]+[
                events[3] | dict(ns=4500000), events[4]], self.sample)
        for index, wrong in ((2, 10000), (4, 1)):
            changed = deepcopy(events)
            changed[index]["count"] = wrong
            with self.subTest(index=index), self.assertRaises(ValueError):
                review.directory_timing(self.row | dict(scan_end_ms=5), changed, self.sample)

    def test_held_scan_needs_visible_detail_even_when_the_center_color_matches(self):
        rgb = self.sample["rgb"]
        image = Image.new("RGB", (1920, 1080), tuple(rgb))
        with self.assertRaises(ValueError):
            review.scan_screen(image, rgb)
        for x in range(610, 665, 2):
            image.putpixel((x, 540), (255, 255, 255))
        review.scan_screen(image, rgb)
        with self.assertRaises(ValueError):
            review.scan_screen(image, [120, 181, 95])

    def test_one_scan_and_both_display_times_belong_to_the_requested_photo(self):
        for index, change in ((0, dict(number=2)), (1, dict(number=2)), (2, dict(index=1)),
                              (2, dict(ns=6020000)), (3, dict(width=1000, height=750)),
                              (3, dict(number=2)), (3, dict(edited=True)), (3, dict(ns=9000000))):
            events = deepcopy(self.events)
            events[index].update(change)
            with self.subTest(index=index, change=change), self.assertRaises(ValueError):
                review.directory_timing(self.row, events, self.sample)
        for events in (self.events[:2]+self.events[-1:], self.events[:3]+self.events[-1:],
                       self.events+[self.events[-1]], self.events+[self.events[0]]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                review.directory_timing(self.row, events, self.sample)
        for change in (dict(dispatch_ms=0), dict(request_ms=1), dict(detail_paint_ms=5),
                       dict(visible_ms=6), dict(index=1), dict(prefetched=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                review.directory_timing(self.row | change, self.events, self.sample)


class ViewerAccounting(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.scope = Path(tmp.name)/"sky-gallery-bench-test.scope"
        self.scope.mkdir()
        with patch.object(support, "delegated_scope", return_value=self.scope):
            self.meter = support.ViewerMeter()

    def test_scope_rejects_shared_or_unconfined_callers(self):
        with patch.object(support.os, "geteuid", return_value=1000), patch.object(Path, "read_text") as read:
            for name in ("/", "/user.slice/session-1.scope", "/sky-gallery-bench-x.scope/subgroup",
                         "/../sky-gallery-bench-x.scope", "/sky-gallery-bench-x.service"):
                read.return_value = "0::"+name+"\n"
                with self.subTest(path=name), self.assertRaises(RuntimeError):
                    support.delegated_scope()
            read.return_value = "0::/user.slice/sky-gallery-bench-x.scope\n"
            self.assertEqual(support.delegated_scope().name, "sky-gallery-bench-x.scope")

    def test_only_the_child_writes_the_migration_descriptor_and_empty_group_is_removed(self):
        meter = self.meter
        command = ["/usr/bin/imv-wayland", "photo.jpg"]
        fake = Mock(pid=7654)
        # Keep the launcher out of the child callback in this offline test.
        with (patch.object(support.threading, "active_count", return_value=1),
              patch.object(support.sp, "Popen", return_value=fake) as popen,
              patch.object(support.os, "open", return_value=59),
              patch.object(support.os, "close") as close, patch.object(support.os, "write", return_value=1) as write,
              patch.object(Path, "read_text", return_value=""),
              patch.object(support, "counter", return_value=0), meter):
            _, proc = meter.launch(command, (23,))
            self.assertIs(proc, fake)
            self.assertEqual(popen.call_args.args, (command,))
            self.assertEqual(popen.call_args.kwargs["pass_fds"], (23, 59))
            write.assert_not_called()
            close.assert_called_once_with(59)
            popen.call_args.kwargs["preexec_fn"]()
            write.assert_called_once_with(59, b"0")
            self.assertEqual(close.call_count, 2)
        self.assertFalse(meter.folder.exists())
        self.assertTrue(meter.receipt["removed"])
        self.assertTrue(self.scope.is_dir())

    def test_busy_or_replaced_group_is_left_alone(self):
        with (patch.object(support, "counter", return_value=1),
              patch.object(support.time, "monotonic", side_effect=[0, 6]),
              self.assertRaisesRegex(RuntimeError, "still populated"), self.meter):
            pass
        self.assertTrue(self.meter.folder.is_dir())
        self.assertFalse(self.meter.receipt["removed"])
        self.meter.folder.rename(self.scope/"original")
        self.meter.folder.mkdir()
        with self.assertRaisesRegex(RuntimeError, "changed"):
            self.meter.empty()

    def test_exec_keeps_the_counter_pipe_but_closes_the_migration_descriptor(self):
        # A temporary ordinary file stands in for cgroup.procs. The actual exec
        # must see the write and must not inherit the open migration handle.
        folder = self.meter.folder
        folder.mkdir()
        target = folder/"cgroup.procs"
        target.touch()
        program = (
            "import os,sys; from pathlib import Path\n"
            "p=Path(sys.argv[1]); assert p.read_bytes()==b'0'\n"
            "assert all(not f.exists() or not f.samefile(p) for f in Path('/proc/self/fd').iterdir())\n"
            "os.write(int(sys.argv[2]), b'OK')\n")
        rx, tx = support.os.pipe()
        try:
            with (patch.object(self.meter, "empty", return_value=True),
                  patch.object(support, "counter", return_value=0)):
                _, child = self.meter.launch([sys.executable, "-IB", "-c", program, target, str(tx)], (tx,))
                with child:
                    self.assertEqual(child.wait(timeout=5), 0)
            support.os.set_blocking(rx, False)
            self.assertEqual(support.os.read(rx, 2), b"OK")
        finally:
            support.os.close(rx)
            support.os.close(tx)

    def test_unmetered_directory_observations_keep_the_original_format(self):
        viewer = Mock(events=[], meter=None, usage=[dict(ns=102, cpu_ms=4, rss=51)])
        with (patch.object(support.time, "monotonic_ns", return_value=101),
              patch.object(benchmark, "screen", return_value=(4000100, [1, 2, 3], 18))):
            row = benchmark.observe(viewer, 1, {"rgb": [1, 2, 3]}, 100, reference=True)
        self.assertEqual((row["peak_rss"], row["cpu_ms"]), (51, 4))
        self.assertNotIn("first_sample", row)

    def test_malformed_or_regressing_cpu_data_is_refused(self):
        path = self.scope/"cpu.stat"
        for content in ("", "usage_usec -1\n", "usage_usec 12x\n", "usage_usec 1\nusage_usec 2\n"):
            path.write_text(content)
            with self.subTest(content=content), self.assertRaises(RuntimeError):
                support.counter(path, "usage_usec")
        path.write_text("usage_usec 412015\nuser_usec 340904\nsystem_usec 71111\n")
        self.assertEqual(support.counter(path, "usage_usec"), 412015)
        with patch.object(support, "counter", side_effect=[100, 99]):
            self.meter.append("before", 5, 1)
            with self.assertRaisesRegex(RuntimeError, "backwards"):
                self.meter.append("after", 6, 2)

    def test_collector_or_missing_viewer_in_leaf_aborts(self):
        self.meter.receipt["pid"] = 7654
        for members in ("", "1\n", f"7654\n{support.os.getpid()}\n"):
            with (self.subTest(members=members), patch.object(Path, "read_text", return_value=members),
                  self.assertRaisesRegex(RuntimeError, "wrong cgroup")):
                self.meter.sample("before")

    def test_sub_tick_flip_captures_boundaries_without_changing_visible_time(self):
        meter = self.meter
        meter.receipt["pid"] = support.os.getpid()+1
        viewer = Mock(events=[], meter=meter)
        pixel = [17, 23, 89]
        with (patch.object(Path, "read_text", return_value=str(meter.receipt["pid"])+"\n"),
              patch.object(support, "tree", side_effect=[dict(rss=51, processes=1), dict(rss=79, processes=2)]) as tree,
              patch.object(support, "counter", side_effect=[189007, 189628]),
              patch.object(support.time, "monotonic_ns", side_effect=[1, 3, 4_002_400]),
              patch.object(benchmark, "screen", return_value=(4_002_002, pixel, 18))):
            meter.sample("before")
            row = benchmark.observe(viewer, 1, {"rgb": pixel}, 2, reference=True)
            meter.sample("tick")
        self.assertEqual([s["kind"] for s in meter.samples], ["before", "after"])
        self.assertTrue(all(call.kwargs == {"process_cpu": False} for call in tree.call_args_list))
        self.assertEqual((row["cpu_ms"], row["peak_rss"]), (.621, 79))
        self.assertEqual((row["visible_ms"], row["end_ns"], row["checks_ns"]), (4.0, 4_002_002, [4_002_002]))
        self.assertEqual((row["first_sample"], row["last_sample"]), (0, 1))


class ResourceReplay(unittest.TestCase):
    def setUp(self):
        def sample(kind, ns, usec, rss):
            return dict(kind=kind, ns=ns, cpu_usec=usec, rss=rss, processes=int(bool(rss)))
        self.samples = [sample("empty", 1, 0, 0), sample("tick", 4000, 3, 500),
                        sample("after", 5000021, 4001, 220), sample("before", 5000022, 4008, 330),
                        sample("after", 6000035, 4025, 290), sample("closed", 8000000, 4045, 0)]
        self.receipt = dict(source="cgroup-v2/cpu.stat:usage_usec", scope="sky-gallery-bench-test.scope",
                            group="gallery-viewer-"+"a"*24, pid=13, samples=self.samples, removed=True)
        self.start = dict(start_ns=13, end_ns=5000020, checks_ns=[5000020], checks=[[5.0, [1, 2, 3], 30]],
                          first_sample=0, last_sample=2, cpu_ms=4.001, peak_rss=500)
        self.flip = dict(start_ns=5000025, end_ns=6000025, checks_ns=[6000025], checks=[[1.0, [2, 3, 4], 25]],
                         first_sample=3, last_sample=4, cpu_ms=.017, peak_rss=330)

    def test_adjacent_samples_do_not_bleed_across_rounded_millisecond_cutoff(self):
        groups = set()
        samples = review.resource_trace(self.receipt, 13, groups)
        cursor = review.operation_resources(self.start, samples, 0)
        self.assertEqual(review.operation_resources(self.flip, samples, cursor), len(samples)-1)
        with self.assertRaises(ValueError):
            review.resource_trace(self.receipt, 13, groups)

    def test_replay_all_launches_and_flips_from_disk(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"journey"
            path.mkdir()
            stamp = dict(source="c"*40, version="0.1.0-32")
            photos = [dict(source="tools/photos.py", name=f"{i:03} 山景.jpg", width=4000, height=3000,
                           rgb=[i*10, 7, 23], sha256="e"*64) for i in range(12)]
            (path/"manifest.json").write_text(json.dumps(photos))
            env = dict(program="imv", uid=1000, vcpus=4, source=stamp["source"], image_count=12,
                       package="sky-gallery "+stamp["version"], renderer="cairo", compositor="pixman",
                       cpu_source=self.receipt["source"], mem="MemTotal: 8123456 kB", disk="sda 0 10G",
                       boot="boot", utc_ns=100, manifest=review.digest(path/"manifest.json"))
            (path/"environment.json").write_text(json.dumps(env))
            (path/"completed.json").write_text(json.dumps(dict(boot="boot", utc_ns=3000000000)))
            rows = []
            for n in range(30):
                offset = n*10000000
                pid = n+10
                cache = "hot" if n % 2 else "cold"
                rows.append(self.start | dict(start_ns=offset+13, end_ns=offset+5000020, checks_ns=[offset+5000020],
                            run=n, pid=pid, pages=1, resident=n % 2, file_cache=cache, group="launch-"+cache,
                            visible_ms=5.0, contrast=30, index=0, rgb=photos[0]["rgb"],
                            checks=[[5.0, photos[0]["rgb"], 30]]))
                samples = [s | {"ns": s["ns"]+offset} for s in self.samples[:3]]
                if n == 29:
                    for flip in range(200):
                        index = 11-abs((flip+1) % 22-11)
                        first = len(samples)
                        rgb = photos[index]["rgb"]
                        rows.append(self.flip | dict(number=flip+1, index=index, group="flip-reference",
                                    start_ns=offset+5000025, end_ns=offset+6000025, checks_ns=[offset+6000025],
                                    first_sample=first, last_sample=first+1, visible_ms=1.0, contrast=25,
                                    rgb=rgb, checks=[[1.0, rgb, 25]]))
                        samples.extend(s | {"ns": s["ns"]+offset, "cpu_usec": s["cpu_usec"]+flip*20}
                                       for s in self.samples[3:-1])
                        offset += 2000000
                samples.append(self.samples[-1] | {"ns": offset+8000000, "cpu_usec": 9000})
                receipt = self.receipt | dict(pid=pid, group=f"gallery-viewer-{n:024x}", samples=samples)
                (path/f"usage-{n:03}.json").write_text(json.dumps(receipt))
                (path/f"events-{n:03}.json").write_text("[]")
            (path/"measurements.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows))
            summary = {name: {field: support.quantiles([r[field] for r in group if field in r])
                              for field in ("visible_ms", "full_ms", "cpu_ms", "peak_rss")}
                       for name, group in (("launch-cold", rows[:30:2]), ("launch-hot", rows[1:30:2]),
                                           ("launch-all", rows[:30]), ("flip-reference", rows[30:]))}
            (path/"summary.json").write_text(json.dumps(summary))
            with patch.object(review, "session"):
                self.assertEqual(review.viewer(Path(folder), "imv", stamp)[2], summary)
                receipt["samples"][0]["ns"] = 1
                (path/"usage-029.json").write_text(json.dumps(receipt))
                with self.assertRaisesRegex(ValueError, "overlapping"):
                    review.viewer(Path(folder), "imv", stamp)

    def test_truncated_reordered_or_inconsistent_receipts_are_rejected(self):
        for update in ({"pid": 14}, {"removed": False}, {"source": "proc"}, {"group": "viewer"},
                       {"scope": "other.scope"}, {"samples": self.samples[:-1]}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                review.resource_trace(self.receipt | update, 13, set())
        for n, change in ((0, {"cpu_usec": 1}), (1, {"ns": True}), (1, {"processes": 0}),
                          (2, {"cpu_usec": 2}), (3, {"ns": 5000021}), (-1, {"processes": 1})):
            changed = deepcopy(self.receipt)
            changed["samples"][n].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                review.resource_trace(changed, 13, set())
        for update in ({"first_sample": 2}, {"last_sample": 5}, {"checks_ns": [6000024]},
                       {"start_ns": 5000021}, {"end_ns": 6000040, "checks_ns": [6000040]},
                       {"cpu_ms": .018}, {"peak_rss": 290}, {"checks": [[1.01, [2, 3, 4], 25]]}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                review.operation_resources(self.flip | update, self.samples, 3)
