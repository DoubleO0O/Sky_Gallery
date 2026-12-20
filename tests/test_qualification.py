"""Re-run independent checks, then combine evidence from one candidate only."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from qualification import (CASES, COVERAGE, JOINT, PARTIAL, _read_group, combine, config, decode, retain_problems,
                               save_review, verify_group, verify_review)
    import qualification
    import record_catalogue
    import record_guide
    import record_lifecycle
    import record_migration
    import record_modules


REF = "a"*10+" / 0.1.0-26 / "+"b"*12+" / "+"c"*12


def rows(name):
    return {key: [REF, name+" 实测 · "+name+"-real-26a/events.json",
                  "未测" if name == "modules" and key in PARTIAL else "通过", "测试记录"]
            for key in COVERAGE[name]}


def request():
    return dict(schema=1, build="26", source="a"*40, proof="d"*64, inputs="26a",
                repositories="arch-live-25a", runs={"layout": ["26a"], "open": ["26b"]},
                inspected={"layout": "26a"}, sky_linux="unknown")


class RollbackCandidate(unittest.TestCase):
    class BrowserReviewReached(Exception):
        """Stop after the real candidate checks and before any desktop evidence."""

    @staticmethod
    def build(number):
        version = "0.1.0-"+number
        packages = {f"{name}-{version}-x86_64.pkg.tar.zst": sha256((name+version).encode()).hexdigest()
                    for name in record_lifecycle.NAMES}
        return dict(schema=1, candidate="candidate-"+number, source=number*20, version=version,
                    sources={"PKGBUILD": "a"*64}, epoch=1710000000, packages=packages)

    def guide(self, prior, lifecycle=True):
        plan = request() | dict(build="35", inspected={}, runs={"guide": ["35c"]},
                                exports={"current": ["candidate-review-35c", "1"*64],
                                         "prior": ["candidate-review-34c", "2"*64]})
        if lifecycle:
            plan["runs"]["lifecycle"] = ["34", "35a"]
        config(plan)

        def archive(root, number):
            build = self.build(number)
            return (build["candidate"], build["source"], build["version"], None, None, None), build["packages"]

        exports = [(self.build("35"), {"repair": []}, {}), (prior, {}, {})]
        with (patch.object(qualification, "_export", side_effect=lambda root, p, role: p["exports"][role]),
              patch.object(record_guide, "read_export", side_effect=exports),
              patch.object(record_guide, "verified_archives", side_effect=archive),
              patch.object(record_guide, "browsers", side_effect=self.BrowserReviewReached)):
            _read_group(Path("private"), plan, "guide", None)

    def test_export_identity_must_match_lifecycle_even_when_its_directory_name_matches(self):
        with self.assertRaises(self.BrowserReviewReached):
            self.guide(self.build("34"))
        with self.assertRaisesRegex(ValueError, "rollback"):
            self.guide(self.build("33"))

    def test_matching_release_still_requires_the_same_source_and_packages(self):
        for changed in ("source", "packages"):
            prior = self.build("34")
            if changed == "source":
                prior["source"] = "e"*40
            else:
                prior["packages"][next(iter(prior["packages"]))] = "f"*64
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "unverified prior"):
                self.guide(prior)

    def test_either_group_can_run_independently(self):
        with self.assertRaises(self.BrowserReviewReached):
            self.guide(self.build("33"), lifecycle=False)
        root = Path("private")
        plan = request() | dict(build="35", inspected={}, runs={"lifecycle": ["34", "35a"]})
        config(plan)
        with patch.object(record_lifecycle, "review", return_value={}) as review:
            _read_group(root, plan, "lifecycle", None)
            review.assert_called_once_with(root, "35", "34", "35a")


class Qualification(unittest.TestCase):
    def test_complete_polkit_session_can_be_repeated_independently(self):
        root = Path("private")
        plan = request() | {"runs": {"modules": ["26a", "26c"]}, "inspected": {}}
        config(plan)
        with patch.object(record_modules, "review", return_value={}) as review:
            _read_group(root, plan, "modules", None)
            review.assert_called_once_with(root, "26", "26a", "26c", desktop=True)
        for tags in (["26a", "../26c"], ["26a", "26c", "26d"], ["26a", "26a"]):
            with self.subTest(tags=tags), self.assertRaises(ValueError):
                config(plan | {"runs": {"modules": tags}})
        config(plan | {"runs": {"modules": ["26a"]}})
        with self.assertRaises(ValueError):
            config(plan | {"runs": {"transfer": ["26a", "26c"]}})

    def test_catalogue_must_receive_the_same_approved_input_as_the_installation(self):
        root, proof = Path("private"), Path("private/BUILD.json")
        plan = request() | {"runs": {"catalogue": ["26a"]}, "inspected": {}}
        config(plan)
        with patch.object(record_catalogue, "review", return_value={}) as review:
            _read_group(root, plan, "catalogue", proof)
            review.assert_called_once_with(root, "26", "26a", proof, plan["proof"])

    def test_all_cases_have_explicit_review_sources(self):
        counts = Counter(case for group in COVERAGE.values() for case in group)
        self.assertEqual(set(counts), set(CASES)-{"DEL-05", "DEL-06", "PKG-11", "DEL-02"})
        self.assertEqual({key for key in counts if counts[key] > 1}, set(JOINT))
        for key, groups in JOINT.items():
            self.assertEqual({g for g in COVERAGE if key in COVERAGE[g]}, set(groups))
        self.assertEqual(len(COVERAGE["formats"]), 94)
        self.assertEqual(len(JOINT), 9)

    def test_volume_requires_one_paired_run_and_all_three_checks(self):
        plan = request() | {"runs": {"volume": ["33a"]}, "inspected": {}}
        config(plan)
        verified = rows("volume")
        self.assertEqual(set(verified), {"U2-09", "U6-18", "U6-19"})
        verify_group("volume", verified, REF, False)
        for key in verified:
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_group("volume", {k: v for k, v in verified.items() if k != key}, REF, False)
        with self.assertRaises(ValueError):
            config(plan | {"runs": {"volume": ["33a", "33b"]}})

    def test_migration_needs_the_full_series_in_one_installed_run(self):
        plan = request() | {"build": "34", "runs": {"migration": ["34a"]}, "inspected": {}}
        config(plan)
        verified = rows("migration")
        self.assertEqual(set(verified), {"U6-20", "U6-21", "U6-22"})
        verify_group("migration", verified, REF, False)
        with patch.object(record_migration, "review", return_value=verified) as review:
            self.assertEqual(_read_group(Path("private"), plan, "migration", None), verified)
            review.assert_called_once_with(Path("private"), "34", "34a")
        for missing in verified:
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                verify_group("migration", {k: v for k, v in verified.items() if k != missing}, REF, False)
        for tags in ([], ["34a", "34b"], ["../34a"]):
            with self.subTest(tags=tags), self.assertRaises(ValueError):
                config(plan | {"runs": {"migration": tags}})

    def test_no_unrelated_build_missing_case_or_unverified_status(self):
        for problem in ("candidate", "removed", "added", "state", "wrong", "evidence"):
            data = rows("move_races")
            entry = next(iter(data.values()))
            if problem == "candidate":
                entry[0] = "mismatched"
            elif problem == "removed":
                data.pop("SAFE-31")
            elif problem == "added":
                data["DEL-06"] = entry
            elif problem == "state":
                entry[2] = "ready"
            elif problem == "wrong":
                entry[1] = "—"
            else:
                entry[1] = "no location"
            with self.subTest(problem=problem), self.assertRaises(ValueError):
                verify_group("move_races", data, REF, False)

    def test_missing_partner_cannot_inherit_a_pass(self):
        for key, (first, second) in JOINT.items():
            for one in (first, second):
                with self.subTest(key=key, only=one):
                    result = combine({one: rows(one)})
                    self.assertEqual(result[key][2], "未测")
                    self.assertIn(second if one == first else first, result[key][3])
            both = {name: rows(name) for name in (first, second)}
            complete = combine(both)
            self.assertEqual(complete[key][2], "通过")
            self.assertIn(first+"-real", str(complete[key]))
            self.assertIn(second+"-real", str(complete[key]))
            for status in ("失败", "阻塞"):
                for group in (first, second):
                    broken = deepcopy(both)
                    broken[group][key][2] = status
                    self.assertEqual(combine(broken)[key][2], status)

    def test_unreviewed_partial_and_delivery_cannot_masquerade_as_complete(self):
        module = rows("modules")
        other = rows("restarts")
        module["M4-15"][2] = "通过"
        with self.assertRaises(ValueError):
            verify_group("modules", module, REF, False)
        other["M4-16"][2] = "未测"
        self.assertEqual(combine({"modules": rows("modules"), "restarts": other})["M4-16"][2], "未测")
        with self.assertRaises(ValueError):
            verify_group("restarts", {k: v for k, v in other.items() if k != "PKG-05"}, REF, False)
        with self.assertRaises(ValueError):
            verify_group("other", {}, REF, False)

    def test_review_flags_are_tied_to_the_observed_group(self):
        camera = {"layout": ("U5-01", "U5-02", "U5-04", "U5-07"), "open": ("U5-06",)}
        for name, removed in camera.items():
            all_rows = rows(name)
            reduced = {k: v for k, v in all_rows.items() if k not in removed}
            verify_group(name, all_rows, REF, True)
            verify_group(name, reduced, REF, False)
            for data, reviewed in ((all_rows, False), (reduced, True)):
                with self.assertRaises(ValueError):
                    verify_group(name, data, REF, reviewed)
        with self.assertRaises(ValueError):
            verify_group("endurance", rows("endurance"), REF, False)

    def test_plan_is_bound_to_a_source_receipt_and_explicit_review(self):
        plan = request()
        config(plan)
        for edit in (
            {"source": "a"*10}, {"build": "026"}, {"inputs": "../elsewhere"}, {"proof": "a"*63},
            {"schema": True}, {"runs": {"open": ["26b"]}}, {"inspected": {"layout": "26b"}},
            {"runs": {"layout": ["26a"], "endurance": ["26a", "26a"]}},
            {"runs": {"layout": ["26a"], "devices": ["26a", "26b"]}},
            {"runs": {"layout": ["26a"], "restarts": ["boot1", "boot1", "boot3"]}},
            {"runs": {"layout": ["26a"], "lifecycle": ["26", "26a"]}},
            {"runs": {"layout": ["26a"], "rebuild": ["26a"]}},
            {"runs": {"layout": ["26a"], "unsupported": ["26a"]}},
            {"sky_linux": "passed"}, {"inspected": {"open": "26b", "transfer": "26a"}},
            {"repositories": "other/folder"}, {"results": {}},
        ):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                config(plan | edit)
        with self.assertRaises(ValueError):
            decode('{"schema":1,"runs":{"open":["a"],"open":["b"]}}')

    def test_no_cross_case_or_cross_group_row_injection(self):
        data = {"move_races": rows("move_races"), "save_races": rows("save_races")}
        data["save_races"]["SAFE-32"] = data["move_races"]["SAFE-32"]
        with self.assertRaises(ValueError):
            combine(data)
        other = rows("save_races")
        other["SAFE-27"][0] = "older"
        with self.assertRaises(ValueError):
            combine({"move_races": rows("move_races"), "save_races": other})

    def test_a_partial_rerun_does_not_erase_prior_failures_or_copy_previous_passes(self):
        earlier = rows("save_races")
        earlier["SAFE-26"][2] = "失败"
        earlier["SAFE-27"][2] = "阻塞"
        earlier["SAFE-28"][:3] = ["other", "other failure", "失败"]
        fresh = rows("move_races")
        combined = retain_problems(earlier, fresh, REF)
        self.assertEqual(set(combined), set(fresh) | {"SAFE-26", "SAFE-27"})
        self.assertEqual([combined[k][2] for k in ("SAFE-26", "SAFE-27")], ["失败", "阻塞"])
        combined = retain_problems(earlier, {"SAFE-26": [REF, "partial", "未测", ""]}, REF)
        self.assertEqual(combined["SAFE-26"], earlier["SAFE-26"])
        with self.assertRaises(ValueError):
            retain_problems(earlier, rows("save_races"), REF)

    def test_changed_missing_and_unexpected_private_receipts_are_rejected(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home/"evidence").mkdir()
            plan = request()
            build = dict(candidate=REF, source=plan["source"], version="0.1.0-26", packages={})
            groups = {name: rows(name) for name in plan["runs"]}
            data = (home, "26a", plan, build, groups, combine(groups))
            report = save_review(*data)
            self.assertFalse(report["approved"])
            self.assertEqual(verify_review(*data), report)
            with self.assertRaises(ValueError):
                save_review(*data)
            directory = home/"evidence/qualification-26a"
            for name in ("open", "results", "summary", "plan"):
                path = directory/(name+".json")
                correct = path.read_bytes()
                path.write_bytes(correct+b" ")
                with self.subTest(case=name), self.assertRaises(ValueError):
                    verify_review(*data)
                path.write_bytes(correct)
            (directory/"extra").write_bytes(b"unrequested")
            with self.assertRaises(ValueError):
                verify_review(*data)
            (directory/"extra").unlink()
            (directory/"layout.json").unlink()
            with self.assertRaises(ValueError):
                verify_review(*data)
