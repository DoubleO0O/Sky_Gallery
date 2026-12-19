"""Candidate exports must not inherit historical passes or carry private material."""
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from acceptance import CASES
    from delivery import (archive, case_page, check_archive, check_links, current_cases, digest_set, inventory_directory,
                          source_member, write_files)


class DeliveryTests(unittest.TestCase):
    def test_historical_pass_counts_as_open_and_never_approves_a_build(self):
        results = {case: ["old", "old receipt", "通过", "—"] for case in CASES}
        results["I2-01"] = ["current", "unavailable", "阻塞", "needs peer"]
        results["I2-02"] = ["current", "observed", "通过", "—"]
        del results["I2-03"]
        status = current_cases(results, "current")
        self.assertFalse(status["approved"])
        self.assertEqual(status["counts"], {"通过": 1, "失败": 0, "阻塞": 1, "未测": len(CASES)-2})
        self.assertEqual(status["rows"]["U1-01"][0], "未测")
        self.assertNotIn("old receipt", status["rows"]["U1-01"])
        all_pass = current_cases({case: ["build", "ok", "通过", "—"] for case in CASES}, "build")
        self.assertFalse(all_pass["approved"])

    def test_evidence_has_no_markup_injection_or_external_links(self):
        state = current_cases({"I3-07": ["current", "<img src=x>", "阻塞", "do <not> release"]}, "current")
        html = case_page(state, "1"*40)
        self.assertEqual(html.count(b"<details "), len(CASES))
        self.assertNotIn(b"<img", html)
        self.assertIn(b"&lt;img", html)
        files = {"docs/CANDIDATE.html": html, "index.html": b'<a href="docs/CANDIDATE.html">test</a>',
                 "docs/ACCEPTANCE.md": b"table"}
        check_links(files)
        for href in ("#missing", "../docs/ACCEPTANCE.md", "https://example.org", "javascript:void(0)"):
            with self.assertRaises(ValueError):
                check_links(files | {"index.html": f'<a href="{href}">bad</a>'.encode()})

    def test_source_archive_allowlist_is_path_specific(self):
        for name in (".github/workflows/linux.yml", "docs/TEST_REPORT.md", "gallery/app.py", "tools/offline_guide.html",
                     "src/main.rs", "tests/guide_browser.cjs", "packaging/arch/package-helper"):
            self.assertTrue(source_member(name), name)
        for name in (".github/workflows/deploy.yml", ".github/workflows/linux.yml.bak", ".github/notes.md",
                     "/docs/GUIDE.md", "tools/../other.py", "secret.key", "docs/results.json.bak",
                     "docs/screenshot.png", "docs/PRIVATE.md", ".git/config", "tools/notes.txt",
                     "gallery/__pycache__/app.pyc", "tests/anything.cjs", "tools/run.log", "docs//GUIDE.md"):
            self.assertFalse(source_member(name), name)

    def test_manifest_and_zip_have_identical_bytes_and_reject_extras(self):
        data = {"README.txt": "测试\n".encode(), "samples/01 云海 #1.png": b"abc"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root/"test"
            write_files(out, data)
            inventory_directory(out, data)
            self.assertEqual(digest_set(data), "".join(
                f"{sha256(body).hexdigest()}  {name}\n" for name, body in sorted(data.items())).encode())
            with self.assertRaises(FileExistsError):
                write_files(out, data)
            first, second = root/"a.zip", root/"b.zip"
            for zip_path in (first, second):
                archive(zip_path, data, 1700000000)
                check_archive(zip_path, data)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with zipfile.ZipFile(second, "a") as z:
                z.writestr("private.log", b"unused")
            with self.assertRaises(ValueError):
                check_archive(second, data)
            (out/"other.log").write_text("nothing")
            with self.assertRaises(ValueError):
                inventory_directory(out, data)
            (out/"other.log").unlink()
            (out/"README.txt").write_text("different")
            with self.assertRaises(ValueError):
                inventory_directory(out, data)
            (out/"README.txt").unlink()
            (out/"README.txt").symlink_to(out/"samples/01 云海 #1.png")
            with self.assertRaises(ValueError):
                inventory_directory(out, data)

    def test_names_cannot_escape_or_conflict_on_windows(self):
        for name in ("../outside", "/absolute", "source/../../bad", "docs\\guide.md",
                     "x\nsecond", "x\rsecond", "source//README", "a/./b", "docs:alternate", "PRN", "x."):
            with self.subTest(name=name), self.assertRaises(ValueError):
                digest_set({name: b"data"})
        with self.assertRaises(ValueError):
            digest_set({"README.txt": b"1", "readme.txt": b"2"})
