"""Reject old reconstructions and incomplete makepkg runs."""
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_rebuild import build_log, environment_matches, source_audit
    from payloads import NAMES


class RebuildReceipts(unittest.TestCase):
    def test_invalid_source_is_rejected_before_extraction_or_execution(self):
        name = "sky-gallery-0.1.0.tar.gz"
        expected = b"approved"
        proof = {"version": "0.1.0-26", "source": "e"*40, "sources": {name: sha256(expected).hexdigest()}}
        with tempfile.TemporaryDirectory() as tmp, patch("record_rebuild.audit_snapshot") as audit:
            path = Path(tmp)/name
            path.write_bytes(b"other source")
            with self.assertRaises(ValueError):
                source_audit(path.parent, proof, {})
            audit.assert_not_called()
            path.write_bytes(expected)
            result = source_audit(path.parent, proof, {"rebuilt": "b"*64})
            audit.assert_called_once_with(path.parent, expected, result)
            self.assertEqual(result["packages"], {"rebuilt": "b"*64})

    def stages(self):
        return ["PKGBUILD: OK", "sky-gallery-0.1.0.tar.gz: OK", "SOURCE_COMMIT: OK", "SOURCE_DATE_EPOCH: OK",
                "==> Making package: sky-gallery 0.1.0-25 (start)", "    sky-gallery-0.1.0.tar.gz ... Passed",
                "==> Starting build()...", "==> Starting check()...", "running 2 tests",
                "test sandbox::tests::first ... ok", "test sandbox::tests::second ... ok",
                "test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s",
                "test_one (test_suite.Check.test_one) ... ok", "test_two (test_suite.Check.test_two) ... ok",
                "Ran 2 tests in 34.26s", "", "OK", *[f'==> Creating package "{n}"...' for n in NAMES],
                "==> Finished making: sky-gallery 0.1.0-25 (finish)"]

    def test_evidence_requires_all_tests_and_every_split_package(self):
        steps = self.stages()
        self.assertEqual(build_log("\n".join(steps), "0.1.0-25"), (2, 2))
        for n in range(len(steps)):
            with self.subTest(omitted=steps[n]), self.assertRaises(ValueError):
                build_log("\n".join(steps[:n]+steps[n+1:]), "0.1.0-25")
        for extra in ('==> Creating package "unreviewed"...', "==> ERROR: package failed", "OK (skipped=1)",
                      "==> Starting check()...", "FAILED", "test result: FAILED.", steps[9], steps[13]):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                build_log("\n".join([*steps, extra]), "0.1.0-25")

    def test_identical_counts_cannot_hide_changed_repeated_or_skipped_cases(self):
        steps = self.stages()
        trace = "\n".join(steps)
        for before, after in ((steps[10], steps[9]), (steps[13], steps[12]), ("running 2", "running 3"),
                              ("0 filtered", "1 filtered"), ("::first ... ok", "::first ... ignored"),
                              ("test_one) ... ok", "test_one) ... skipped"), ("Ran 2 tests", "Ran 3 tests")):
            with self.subTest(change=after), self.assertRaises(ValueError):
                build_log(trace.replace(before, after), "0.1.0-25")

    def test_independent_rebuild_requires_the_original_test_identities_in_any_order(self):
        from record_rebuild import compare_checks
        steps = self.stages()
        trace = "\n".join(steps)
        steps[9], steps[10] = steps[10], steps[9]
        steps[12], steps[13] = steps[13], steps[12]
        self.assertEqual(compare_checks(trace, "\n".join(steps), "0.1.0-25"), (2, 2))
        for changed in (trace.replace("::first", "::another"), trace.replace("test_one", "test_another")):
            with self.assertRaises(ValueError):
                compare_checks(trace, changed, "0.1.0-25")

    def test_buildinfo_matches_the_entire_recorded_installation(self):
        inventory = ["gtk4 1:4.24.2-1", "gsettings-desktop-schemas 50-1"]
        expected = ["gsettings-desktop-schemas-50-1-any", "gtk4-1:4.24.2-1-x86_64"]
        environment_matches(inventory, expected)
        for bad in ([], expected[:1], expected*2, expected+["sky-gallery-0.1.0-24-x86_64"],
                    [expected[0], "gtk4-1:4.24.1-1-x86_64"], [expected[0], expected[1].replace("x86_64", "arm64")]):
            with self.subTest(data=bad), self.assertRaises(ValueError):
                environment_matches(inventory, bad)
