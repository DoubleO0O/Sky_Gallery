"""Keep unverified, mixed-build or malformed rows out of a release decision."""
import unittest

from tools import acceptance
from tools.acceptance import CASES, render, require_candidate


class Ledger(unittest.TestCase):
    def test_auxiliary_stress_inputs_are_separate_from_the_fixed_benchmark(self):
        for n in range(1, 9):
            self.assertIn("4 vCPU 8 GiB SSD 1920×1080 Arch Wayland，12MP JPEG", CASES[f"PERF-{n:02}"][0])
        for n, source in enumerate(("9600 万像素", "9600 万像素", "512 MiB", "USB", "SSHFS"), 9):
            self.assertIn(source, CASES[f"PERF-{n:02}"][0])
            self.assertNotIn("12MP", CASES[f"PERF-{n:02}"][0])

    def test_dependency_batch_summary_never_inherits_an_old_pass(self):
        ref = "1234567890 / 0.1.0-31 / 0123456789ab / fedcba987654"
        rows = {key: ["old", "prior", "通过", "test"] for key in CASES}
        rows["DEL-02"] = [ref, "dependencies", "通过", "test"]
        rows["U1-01"] = [ref, "measured", "通过", "test"]
        rows["I2-01"] = [ref, "unavailable", "阻塞", "test"]
        rows["I2-02"] = [ref, "failed", "失败", "test"]
        del rows["DEL-06"]
        header, table = render(rows).split("| 编号 |", 1)
        self.assertIn(ref, header)
        self.assertIn(f"通过 2，失败 1，阻塞 1，未测 {len(CASES)-4}", header)
        self.assertIn("I2-01", header)
        self.assertIn("I2-02", header)
        self.assertIn("old | prior | 通过", table)
        self.assertEqual(acceptance.current_cases(rows, ref)["rows"]["U1-02"][0], "未测")
        with self.assertRaises(ValueError):
            require_candidate(rows, ref)

    def test_each_current_row_matches_the_candidate_summary_and_retains_history_separately(self):
        results = {
            "DEL-02": ["current", "reviewed packages", "通过", "check"],
            "I3-07": ["current", "awaiting peer", "阻塞", "recheck"],
            "PERF-08": ["previous", "eight hours", "通过", "archive"],
            "U2-09": ["previous", "unresolved", "失败", "repeat"],
            "U2-01": ["previous", "not ready", "未测", "pending"],
        }
        report = render(results)
        current, separator, history = report.partition("## 其他批次记录")
        self.assertTrue(separator)
        self.assertNotIn("previous", current)
        rows = [line.strip("|").split(" | ") for line in current.splitlines() if line.startswith("| ")]
        observed = {row[0].strip(): row[6] for row in rows[1:]}
        self.assertEqual(len(rows), len(CASES)+1)
        self.assertEqual(observed, {k: v[0] for k, v in acceptance.current_cases(results, "current")["rows"].items()})
        self.assertIn("PERF-08 | previous | eight hours | 通过 | archive", history)
        self.assertIn("U2-09 | previous | unresolved | 失败 | repeat", history)
        self.assertNotIn("I3-07", history)
        self.assertNotIn("其他批次记录", render({"DEL-02": results["DEL-02"]}))

    def test_summary_requires_a_verified_dependency_row(self):
        for state in ("失败", "阻塞", "未测"):
            rows = {"DEL-02": ["unverified", "no lock", state, "test"]}
            self.assertNotIn("unverified", render(rows).split("| 编号 |", 1)[0])
            self.assertIn("缺少已核对的构建标识", acceptance.summary(rows))

    def test_reading_the_ledger_rejects_duplicate_ids_and_empty_passes(self):
        duplicate = '{"I2-01":["a","failed","失败","x"],"I2-01":["a","ok","通过","y"]}'
        for raw in (duplicate, "[]", "null", '{"I2-01":["a","  ","通过","x"]}',
                    '{"I2-01":["   ","ok","通过","x"]}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                acceptance.read_results(raw)

    def test_mixed_builds_do_not_pass(self):
        rows = {key: ["build-A", "verified fixture", "通过", "test"] for key in CASES}
        require_candidate(rows, "build-A")
        rows["I3-02"][0] = "build-B"
        with self.assertRaisesRegex(ValueError, "I3-02"):
            require_candidate(rows, "build-A")

    def test_missing_or_partial_is_incomplete(self):
        for status in ("阻塞", "未测", "失败"):
            with self.subTest(status=status), self.assertRaises(ValueError):
                require_candidate({"M4-01": ["build-A", "partial", status, "pending"]}, "build-A")

    def test_reject_ambiguous_evidence(self):
        for case, row in (("M4-01", ["a", "—", "通过", "test"]),
                          ("M4-01", ["a", "a|b", "通过", "test"]),
                          ("M4-01", ["a", "line\nbreak", "通过", "test"]),
                          ("M4-99", ["a", "unknown", "通过", "test"])):
            with self.subTest(case=case, row=row), self.assertRaises(ValueError):
                render({case: row})
