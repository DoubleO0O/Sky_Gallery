"""The private case index must point at the primary records of this replay."""
import hashlib
from html.parser import HTMLParser
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import evidence_index
    from evidence_index import create, locations, page, receipt_links
    from qualification import encoded, save_review


def row(path, status="通过"):
    return ["build", "实际 · 细节 · "+path, status, "复测"]


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs)["href"])


class PrivateIndex(unittest.TestCase):
    def test_full_run_links_the_actions_host_and_idle_package_checks_from_one_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            full = "evidence/soak-full-trial/"
            journey = full+"journey/"
            host = "evidence/soak-host-trial/"
            video = [journey+n for n in ("resources.jsonl", "packages-before.json", "packages-after.json")]
            performance = [journey+n for n in ("report.json", "resources.jsonl", "activity.jsonl",
                                                "inputs.json", "events.json")]
            performance += [full+"test.log", "logs/soak-full-trial.log", host+"host.json",
                            host+"host.csv", host+"guest.txt", host+"guest-after.txt"]
            for name in set(video+performance):
                target = root/name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b'{"seat":"trial"}' if name == host+"host.json" else name.encode())
            rows = {"M2-14": row("soak-full-trial/journey/resources.jsonl"),
                    "PERF-08": row("soak-full-trial/journey/report.json")}

            def links(tag="trial"):
                return receipt_links(root, {"endurance": rows}, rows, endurance_tag=tag)

            refs, pins = links()
            for key, expected in (("M2-14", video), ("PERF-08", performance)):
                self.assertEqual(refs[key], [("endurance", name, "") for name in expected])
            self.assertEqual(pins, {name: hashlib.sha256((root/name).read_bytes()).hexdigest()
                                    for name in set(video+performance)})
            for tag in ("other", "../trial", None):
                with self.subTest(tag=tag), self.assertRaises(ValueError):
                    links(tag)
            rows["M2-14"], rows["PERF-08"] = rows["PERF-08"], rows["M2-14"]
            with self.assertRaisesRegex(ValueError, "endurance"):
                links()
            rows["M2-14"], rows["PERF-08"] = rows["PERF-08"], rows["M2-14"]
            (root/host/"guest-after.txt").unlink()
            with self.assertRaises(FileNotFoundError):
                links()
            # The oldest single-boot measurements predate the paired inspections.
            (root/host/"host.json").write_bytes(b'{"pid":123}')
            self.assertNotIn(host+"guest-after.txt", links()[1])
            (root/journey/"activity.jsonl").unlink()
            with self.assertRaises(FileNotFoundError):
                links()

    def test_restart_and_migration_directory_references(self):
        self.assertEqual(locations("M2-12", row("one、two、three")),
                         [(f"evidence/{name}/journey/events.json", "") for name in ("one", "two", "three")])
        self.assertEqual(locations("U6-20", row("migration-real-test/finish-same、finish-reboot")),
                         [("evidence/migration-real-test/"+step+"/receipt.json", "")
                          for step in ("finish-same", "finish-reboot")])
        self.assertEqual(locations("U6-21", row("migration-real-test/nested")),
                         [("evidence/migration-real-test/nested/receipt.json", "")])
        self.assertEqual(locations("U6-18", row("save/events.json、restore/events.json")),
                         [("evidence/save/events.json", ""), ("evidence/restore/events.json", "")])
        self.assertEqual(locations("PKG-12", row("logs/features.log")), [("logs/features.log", "")])

    def test_keep_both_joint_groups_and_the_matrix_key_and_edge_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root/"evidence"/"trial"
            folder.mkdir(parents=True)
            for name in ("prerequisite", "final", "edges", "results"):
                (folder/(name+".json")).write_bytes(b'{"F3-07-1": {}}')
            groups = {"edit": {"U8-02": row("trial/prerequisite.json")},
                      "edits": {"U8-02": row("trial/final.json")},
                      "formats": {"F3-07-1-V": row("trial/results.json#F3-07-1、trial/edges.json")}}
            rows = {**groups["edits"], **groups["formats"]}
            refs, pins = receipt_links(root, groups, rows)
            self.assertEqual(refs["U8-02"], [("edit", "evidence/trial/prerequisite.json", ""),
                                              ("edits", "evidence/trial/final.json", "")])
            self.assertEqual(refs["F3-07-1-V"], [("formats", "evidence/trial/results.json", "F3-07-1"),
                                                  ("formats", "evidence/trial/edges.json", "")])
            self.assertEqual(len(pins), 4)
            self.assertEqual(pins["evidence/trial/results.json"], hashlib.sha256(b'{"F3-07-1": {}}').hexdigest())
            (folder/"results.json").write_bytes(b'{"F3-07-2": {}}')
            with self.assertRaisesRegex(ValueError, "matrix"):
                receipt_links(root, groups, rows)
            (folder/"results.json").write_bytes(b'{"F3-07-1": {}}')
            (folder/"prerequisite.json").unlink()
            with self.assertRaises(FileNotFoundError):
                receipt_links(root, groups, rows)

    def test_no_external_or_ambiguous_locations(self):
        for name in ("../escape.json", "/tmp/x.log", "file:///outside.log", "https://t.test/r.json",
                     "x/../../r.json", "one//r.json", "dir/r.json#other", "one/r.html", "a/r.json、",
                     "test/r.json?query", r"dir\r.json", "one/r.json、one/r.json"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                locations("U8-02", row(name))
        with self.assertRaises(ValueError):
            locations("F3-07-1-V", row("test/results.json#F3-07-2"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root/"evidence").mkdir()
            (root/"evidence"/"redirect").symlink_to(root, target_is_directory=True)
            (root/"outside.log").write_bytes(b"unrelated")
            with self.assertRaises(ValueError):
                receipt_links(root, {}, {"DEL-02": row("redirect/outside.log")})

    def test_manual_and_unmeasured_cases_cannot_inherit_a_link_or_a_pass(self):
        rows = {"I2-01": row("trial/events.json", "阻塞")}
        ledger = rows | {"I2-02": ["earlier", "old", "通过", "old receipt"],
                         "DEL-05": ["build", "review <tag>", "通过", "manual"]}
        path = "evidence/trial/events.json"
        content = page("trial", "a"*64, ledger, "build", {"I2-01": [("trip", path, "")]}, {path: "b"*64})
        parser = Links()
        parser.feed(content)
        self.assertEqual(parser.links.count(path), 1)
        self.assertNotIn("old receipt", content)
        self.assertIn("review &lt;tag&gt;", content)
        self.assertIn("本批无通过证据", content)
        self.assertNotIn("<script", content)
        self.assertIn("default-src 'none'", content)

    def test_replay_is_pinned_and_cannot_overwrite_an_earlier_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            receipt = root/"evidence"/"inputs"/"BUILD.json"
            receipt.parent.mkdir(parents=True)
            build = dict(candidate="build", source="1"*40, version="0.1.0-34", packages={})
            receipt.write_bytes(encoded(build))
            plan = dict(proof=hashlib.sha256(receipt.read_bytes()).hexdigest())
            rows = {"DEL-02": row("inputs/BUILD.json")}
            review = save_review(root, "trial", plan, build, {}, rows)
            pin = review["plan_sha256"]
            with patch.object(evidence_index, "evaluate", return_value=(build, {}, rows)) as replay, \
                    patch.object(evidence_index, "read_results", return_value=rows):
                with self.assertRaises(ValueError):
                    create(root, "trial", "0"*64)
                replay.assert_not_called()
                summary = create(root, "trial", pin)
                self.assertEqual(summary[:2], (1, 1))
                self.assertEqual(create(root, "trial", pin, verify=True), summary)
                with self.assertRaises(FileExistsError):
                    create(root, "trial", pin)
                receipt.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "changed"):
                    create(root, "trial", pin, verify=True)
                existing = (root/"index-trial.html").read_bytes()
                self.assertEqual(hashlib.sha256(existing).hexdigest(), summary[2])
