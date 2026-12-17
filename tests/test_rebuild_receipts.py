"""Reject old reconstructions and incomplete makepkg runs."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_rebuild import build_log, environment_matches
    from payloads import NAMES


class RebuildReceipts(unittest.TestCase):
    def test_evidence_requires_all_tests_and_every_split_package(self):
        steps = ["PKGBUILD: OK", "sky-gallery-0.1.0.tar.gz: OK", "SOURCE_COMMIT: OK", "SOURCE_DATE_EPOCH: OK",
                 "==> Making package: sky-gallery 0.1.0-25 (start)", "    sky-gallery-0.1.0.tar.gz ... Passed",
                 "==> Starting build()...", "==> Starting check()...", "test result: ok. 2 passed; 0 failed; 0 ignored;",
                 "Ran 153 tests in 34.26s", "OK", *[f'==> Creating package "{n}"...' for n in NAMES],
                 "==> Finished making: sky-gallery 0.1.0-25 (finish)"]
        self.assertEqual(build_log("\n".join(steps), "0.1.0-25"), (2, 153))
        for n in range(len(steps)):
            with self.subTest(omitted=steps[n]), self.assertRaises(ValueError):
                build_log("\n".join(steps[:n]+steps[n+1:]), "0.1.0-25")
        for extra in ('==> Creating package "unreviewed"...', "==> ERROR: package failed", "OK (skipped=1)",
                      "==> Starting check()...", "FAILED", "test result: FAILED."):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                build_log("\n".join([*steps, extra]), "0.1.0-25")

    def test_buildinfo_matches_the_entire_recorded_installation(self):
        inventory = ["gtk4 1:4.24.2-1", "gsettings-desktop-schemas 50-1"]
        expected = ["gsettings-desktop-schemas-50-1-any", "gtk4-1:4.24.2-1-x86_64"]
        environment_matches(inventory, expected)
        for bad in ([], expected[:1], expected*2, expected+["sky-gallery-0.1.0-24-x86_64"],
                    [expected[0], "gtk4-1:4.24.1-1-x86_64"], [expected[0], expected[1].replace("x86_64", "arm64")]):
            with self.subTest(data=bad), self.assertRaises(ValueError):
                environment_matches(inventory, bad)
