"""Candidate exports must not inherit historical passes or carry private material."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

TOOLS = str(Path(__file__).resolve().parents[1]/"tools")
with patch.object(sys, "path", [TOOLS, *sys.path]):
    from acceptance import CASES
    import delivery
    import qualification
    from delivery import (archive, case_page, check_archive, check_links, current_cases, digest_set, inventory_directory,
                          source_member, write_files)


class DeliveryTests(unittest.TestCase):
    def test_replay_compares_every_current_row_including_notes_and_blocks(self):
        observed = {"I3-07": ["this", "two windows", "阻塞", "manual stack"],
                    "M4-15": ["this", "one transaction", "通过", "rebooted"]}
        history = observed | {"PERF-01": ["older", "old run", "通过", "old"]}
        delivery.compare_evidence(history, observed, "this")
        for edit in ({"I3-07": ["this", "two windows", "通过", "manual stack"]},
                     {"M4-15": ["this", "different event", "通过", "rebooted"]},
                     {"M4-15": ["this", "one transaction", "通过", "different note"]},
                     {"M4-15": ["older", "one transaction", "通过", "rebooted"]},
                     {"PERF-01": ["this", "old run", "通过", "old"]},
                     {"DEL-06": ["this", "approved", "通过", "untested"]}):
            with self.subTest(edit=edit), self.assertRaisesRegex(ValueError, "ledger"):
                delivery.compare_evidence(history | edit, observed, "this")
        with self.assertRaisesRegex(ValueError, "ledger"):
            delivery.compare_evidence({"M4-15": observed["M4-15"]}, observed, "this")

    def test_manual_reviews_cannot_substitute_for_incomplete_measurements(self):
        row = ["this", "review", "通过", "checked"]
        manual = {"DEL-05": row, "DEL-06": row}
        observed = {key: row for key in CASES if key not in manual}
        ledger = observed | manual
        self.assertEqual(delivery.compare_evidence(ledger, observed, "this"),
                         {"DEL-05": "通过", "DEL-06": "通过"})
        self.assertEqual(delivery.compare_evidence({"DEL-05": row}, {}, "this"),
                         {"DEL-05": "通过", "DEL-06": "未测"})
        for key in ("DEL-05", "PERF-08"):
            for state in ("失败", "阻塞", "未测"):
                with self.subTest(key=key, state=state), self.assertRaisesRegex(ValueError, "sign-off"):
                    delivery.compare_evidence(ledger | {key: ["this", "pending", state, "retry"]},
                                              observed, "this")
        with self.assertRaisesRegex(ValueError, "ledger"):
            delivery.compare_evidence(ledger, observed | manual, "this")

    def test_private_replay_is_pinned_and_never_exports_the_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/"evidence").mkdir()
            build = dict(candidate="this", source="1"*40, version="0.1.0-32", packages={})
            proof = qualification.encoded(build)
            plan = dict(schema=1, build="32", source=build["source"], proof=sha256(proof).hexdigest(),
                        inputs="32a", repositories="private-snapshot", runs={}, inspected={}, sky_linux="unknown")
            observed = {"DEL-02": ["this", "manifest", "通过", "verified"]}
            reviewed = qualification.save_review(root, "one", plan, build, {}, observed)
            data = {"BUILD.json": proof, "docs/results.json": qualification.encoded(observed)}
            args = (root, "one", reviewed["plan_sha256"], data)
            with patch.object(qualification, "evaluate", return_value=(build, {}, observed)) as replay:
                result = delivery.replay_evidence(*args)
                replay.assert_called_once_with(root, plan)
                self.assertEqual(result["groups"], 0)
                self.assertEqual(result["rows"], 1)
                self.assertEqual(result["manual"], {"DEL-05": "未测", "DEL-06": "未测"})
                self.assertEqual(result["plan_sha256"], reviewed["plan_sha256"])
                self.assertNotIn("private-snapshot", json.dumps(result))
                self.assertNotIn(str(root), json.dumps(result))
                replay.reset_mock()
                for other in ((root, "../one", args[2], data), (root, "one", "f"*64, data),
                              (*args[:3], data | {"BUILD.json": proof+b" "})):
                    with self.assertRaises(ValueError):
                        delivery.replay_evidence(*other)
                replay.assert_not_called()
                (root/"evidence/qualification-one/results.json").write_bytes(b"{}")
                with self.assertRaisesRegex(ValueError, "changed review receipt"):
                    delivery.replay_evidence(*args)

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

    def test_guide_replay_cannot_silently_ship_different_instructions_or_first_run_inputs(self):
        # The real rehearsal reader is imported lazily, after test discovery.
        self.enterContext(patch.object(sys, "path", [TOOLS, *sys.path]))
        build = dict(candidate="this", source="1"*40, version="0.1.0-34", packages={})
        observed = {"DEL-04": ["this", "installed from guide", "通过", "reviewed"]}
        groups = {"guide": observed}
        proof = qualification.encoded(build)

        def files(revision):
            readme = f"Install these packages\n    verification/review.tar.gz   复核代码与文档，提交 {revision}\n"
            return {"BUILD.json": proof, "docs/results.json": qualification.encoded(observed),
                    "packages/core.pkg.tar.zst": b"tested package", "packages/packages.sha256": b"sums",
                    "source/PKGBUILD": b"original recipe", "samples/01.png": b"sample",
                    "PAYLOADS.json": b"payload", "docs/GUIDE.md": b"user guide", "docs/DEPENDENCIES.md": b"deps",
                    "index.html": b"working picker", "README.txt": readme.encode(),
                    "docs/CANDIDATE.json": qualification.encoded(dict(review=revision)),
                    "docs/CANDIDATE.html": revision.encode(), "verification/review.tar.gz": revision.encode(),
                    "docs/TEST_REPORT.md": revision.encode()}

        def package(data):
            return data | {"SHA256SUMS": digest_set(data)}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/"evidence").mkdir()
            tested = package(files("a"*40))
            write_files(root/"evidence"/"trial", tested)
            pin = sha256(tested["SHA256SUMS"]).hexdigest()
            plan = dict(schema=1, build="34", source=build["source"], proof=sha256(proof).hexdigest(),
                        inputs="34a", repositories="snapshot", runs={"guide": ["34c"]}, inspected={},
                        exports={"current": ["trial", pin], "prior": ["previous", "f"*64]}, sky_linux="unknown")
            report = qualification.save_review(root, "one", plan, build, groups, observed)
            args = root, "one", report["plan_sha256"]
            current = files("b"*40)
            with patch.object(qualification, "evaluate", return_value=(build, groups, observed)):
                delivery.replay_evidence(*args, package(current))
                for name in ("index.html", "docs/GUIDE.md", "docs/DEPENDENCIES.md", "README.txt",
                             "samples/01.png", "packages/core.pkg.tar.zst", "packages/packages.sha256",
                             "source/PKGBUILD", "PAYLOADS.json"):
                    with self.subTest(name=name), self.assertRaisesRegex(ValueError, "rehearsal"):
                        delivery.replay_evidence(*args, package(current | {name: current[name]+b"changed"}))
                for edits in ({"samples/new.png": b"new"}, {"README.txt": tested["README.txt"]},
                              {"README.txt": current["README.txt"]*2}):
                    with self.subTest(edit=list(edits)), self.assertRaisesRegex(ValueError, "rehearsal"):
                        delivery.replay_evidence(*args, package(current | edits))
                del current["samples/01.png"]
                with self.assertRaisesRegex(ValueError, "rehearsal"):
                    delivery.replay_evidence(*args, package(current))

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
                     "src/main.rs", "tests/guide_browser.cjs", "tests/evidence_browser.cjs",
                     "packaging/arch/package-helper",
                     "tools/sample_host.ps1", "tests/test_sample_host.ps1"):
            self.assertTrue(source_member(name), name)
        for name in (".github/workflows/deploy.yml", ".github/workflows/linux.yml.bak", ".github/notes.md",
                     "/docs/GUIDE.md", "tools/../other.py", "secret.key", "docs/results.json.bak",
                     "docs/screenshot.png", "docs/PRIVATE.md", ".git/config", "tools/notes.txt",
                     "gallery/__pycache__/app.pyc", "tests/anything.cjs", "tests/evidence_browser.cjs.bak",
                     "tools/run.log", "docs//GUIDE.md",
                     "tools/launch.ps1", "tests/other.ps1", "tools/sample_host.ps1.bak", "sample_host.ps1"):
            self.assertFalse(source_member(name), name)

    def test_manifest_and_zip_have_identical_bytes_and_reject_extras(self):
        data = {"README.txt": "测试\n".encode(), "samples/01 云海 #1.png": b"abc"}
        epoch = 1700000000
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
                archive(zip_path, data, epoch)
                check_archive(zip_path, data, epoch)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with self.assertRaises(FileExistsError):
                archive(first, data, epoch)
            with self.assertRaises(ValueError):
                check_archive(first, data, epoch+2)
            with zipfile.ZipFile(second, "a") as z:
                z.writestr("private.log", b"unused")
            with self.assertRaises(ValueError):
                check_archive(second, data, epoch)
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

    def test_export_requires_the_complete_reproduced_zip_and_a_regular_file(self):
        data = {"README.txt": b"commands", "docs/GUIDE.md": b"guide"}
        epoch = 1700000000
        with tempfile.TemporaryDirectory() as tmp:
            original = Path(tmp).resolve()/"original.zip"
            other = original.with_name("copy.zip")
            archive(original, data, epoch)
            raw = original.read_bytes()
            for change in (b"prefix"+raw, raw+b"suffix", raw[:10]+bytes([raw[10]^1])+raw[11:]):
                with self.subTest(size=len(change)):
                    other.write_bytes(change)
                    with zipfile.ZipFile(other) as z:
                        self.assertEqual({k: z.read(k) for k in z.namelist()}, data)
                    with self.assertRaises(ValueError):
                        check_archive(other, data, epoch)
            other.unlink()
            other.symlink_to(original)
            with self.assertRaises(ValueError):
                check_archive(other, data, epoch)
            self.assertEqual(original.read_bytes(), raw)

    def test_names_cannot_escape_or_conflict_on_windows(self):
        for name in ("../outside", "/absolute", "source/../../bad", "docs\\guide.md",
                     "x\nsecond", "x\rsecond", "source//README", "a/./b", "docs:alternate", "PRN", "x."):
            with self.subTest(name=name), self.assertRaises(ValueError):
                digest_set({name: b"data"})
        with self.assertRaises(ValueError):
            digest_set({"README.txt": b"1", "readme.txt": b"2"})
