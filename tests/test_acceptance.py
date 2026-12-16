"""Keep unverified, mixed-build or malformed rows out of a release decision."""
import unittest

from tools.acceptance import CASES, render, require_candidate


class Ledger(unittest.TestCase):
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
