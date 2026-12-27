"""An installed contract is distinct from an integration with external services."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_catalogue import (CORE_DEPENDENCIES, MODULES, check_transitions, check_catalogues,
                                  expected_catalogue, dependency_pins, python_results)
    from record_modules import approved_input, original_packages, read
    from payloads import NAMES, regular_bytes


class FeatureResults(unittest.TestCase):
    name = "test_mixed_batch_checks_cached_and_streamed_packages_before_install"
    cache = f"{name} (test_pacman_cache.SystemCache.{name}) ... "
    other = "test_probe (test_catalogue.Install.test_probe) ... "
    summary = "\n----------------------------------------------------------------------\nRan 2 tests in 1.004s\n\nOK\n"

    def test_protocol_output_requires_a_separate_success_line(self):
        for status in ("ok", "SG-COMMIT\nok"):
            log = self.other+"ok\n"+self.cache+status+self.summary
            self.assertEqual(python_results(log), 2)

    def test_missing_duplicate_failed_or_unrelated_protocol_output_is_rejected(self):
        for trace in (self.cache+"SG-COMMIT", self.other+"ok", self.cache+"SG-COMMIT\nFAIL",
                      self.cache+"SG-COMMIT\n\nok", self.cache+"SG-COMMIT\nok\nok",
                      self.cache+"ok\n"+self.cache+"FAIL", self.other+"SG-COMMIT\nok",
                      self.cache+"ok"+self.summary):
            with self.subTest(trace=trace), self.assertRaises(ValueError):
                python_results(self.other+"ok\n"+trace+self.summary)


class CataloguePins(unittest.TestCase):
    def setUp(self):
        self.deps = [dict(name=name, version="1:2.0-1", sha256="a"*64, repo="extra", used_by=[role])
                     for role, names in (("core", CORE_DEPENDENCIES), ("extra", MODULES["extra"].packages))
                     for name in names]
        self.deps.append(dict(name="other", version="1-1", sha256="f"*64, repo="core", used_by=["build"]))

    def test_use_the_roles_in_the_approved_manifest(self):
        self.deps[-2]["used_by"].append("build")
        pins = dependency_pins(self.deps)
        self.assertEqual(set(pins), {*CORE_DEPENDENCIES, *MODULES["extra"].packages})
        self.assertTrue(all(v == ["1:2.0-1", "a"*64] for v in pins.values()))
        for wrong in (self.deps[1:], self.deps+self.deps[:1], self.deps+self.deps[-1:]):
            with self.assertRaises(ValueError):
                dependency_pins(wrong)
        for change in (dict(version=""), dict(sha256="b"*63), dict(used_by="core"),
                       dict(repo="unrelated"), dict(used_by=["extra"]), dict(used_by=["core", "core"])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                dependency_pins([self.deps[0] | change, *self.deps[1:]])

    def test_manifest_bytes_are_checked_before_using_any_dependency(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"BUILD.json"
            proof = dict(schema=1, source="a"*40, epoch=2, version="0.1.0-26", sources={"PKGBUILD": "c"*64},
                         packages={f"{key}-0.1.0-26-x86_64.pkg.tar.zst": "e"*64 for key in NAMES},
                         dependencies=self.deps)
            content = json.dumps(proof).encode()
            trusted = sha256(content).hexdigest()
            path.write_bytes(content)
            self.assertEqual(approved_input(path, trusted), proof)
            alias = path.with_name("other.json")
            alias.symlink_to(path)
            with self.assertRaises(ValueError):
                approved_input(alias, trusted)
            proof["dependencies"][0]["version"] = "999.0-1"
            path.write_text(json.dumps(proof))
            with self.assertRaises(ValueError):
                approved_input(path, trusted)
            del proof["packages"][next(iter(proof["packages"]))]
            path.write_text(json.dumps(proof))
            with self.assertRaises(ValueError):
                approved_input(path, sha256(path.read_bytes()).hexdigest())
            path.write_bytes(b'{"schema":1,'+content[1:])
            with self.assertRaises(ValueError):
                approved_input(path, sha256(path.read_bytes()).hexdigest())
            path.write_text('{"pins":{"gtk4":["1","a"],"gtk4":["2","b"]}}')
            with self.assertRaises(ValueError):
                read(path)

    def test_swapping_the_audit_cannot_hide_an_unapproved_optional_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packages = root/"artifacts/build-26"
            packages.mkdir(parents=True)
            suffix = "-0.1.0-26-x86_64.pkg.tar.zst"
            expected = {name+suffix: sha256(name.encode()).hexdigest() for name in NAMES}
            for name in NAMES:
                (packages/(name+suffix)).write_bytes(name.encode())
            ref = " / ".join(("a"*10, "0.1.0-26", expected["sky-gallery"+suffix][:12],
                              expected["sky-gallery-extra"+suffix][:12]))
            info = dict(schema=1, source="a"*40, epoch=1, version="0.1.0-26", sources={"PKGBUILD": "e"*64},
                        packages=expected, candidate=ref)
            proof = root/"BUILD.json"
            proof.write_text(json.dumps(info))
            pin = sha256(proof.read_bytes()).hexdigest()
            audit = root/"logs/pkg-audit-26.log"
            audit.parent.mkdir()
            original = json.dumps(dict(commit=info["source"], version=info["version"], packages=expected))
            audit.write_text(original)
            self.assertEqual(original_packages(root, "26", proof, pin)[0], info)
            altered = json.loads(original)
            video = "sky-gallery-video"+suffix
            (packages/video).write_bytes(b"other")
            altered["packages"][video] = sha256(b"other").hexdigest()
            audit.write_text(json.dumps(altered))

            def replace(path, *args):
                data = regular_bytes(path, *args)
                if path == audit:
                    audit.write_text(original)
                return data

            with patch("record_modules.regular_bytes", side_effect=replace), self.assertRaises(ValueError):
                original_packages(root, "26", proof, pin)
            self.assertEqual(audit.read_text(), original)


class InstalledCatalogue(unittest.TestCase):
    def test_deny_escalation_untyped_flags_and_private_data(self):
        raw = expected_catalogue("1-2", False)
        verified = expected_catalogue("1-2", True)
        check_catalogues([raw]*3, verified, "1-2")
        for key, bad in (("owns_first_login", True), ("read_only", 1), ("uri", "private"),
                         ("schema", True), ("install", False)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_catalogues([raw, raw | {key: bad}, raw], verified, "1-2")
        with self.assertRaises(ValueError):
            check_catalogues([raw]*2, verified, "1-2")
        for key, bad in (("state", "故障"), ("verified", False), ("package", "other"),
                         ("selected_formats", ["jpg"]), ("dependencies", []), ("version", "1-1")):
            wrong = copy.deepcopy(verified)
            wrong["modules"]["raster"][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_catalogues([raw]*3, wrong, "1-2")

    def test_real_order_and_one_inline_reminder_only(self):
        steps = []
        for sequence in (("skip", "offline", "online", "continue"),
                         ("offline", "offline", "online", "online", "offline", "online", "continue")):
            state = "initial"
            for event in sequence:
                from gallery.desktop_catalogue import transition
                change = transition(state, event)
                steps.append(dict(before=state, event=event, **change))
                state = change["state"]
        check_transitions(steps)
        for index, bad in ((0, dict(install=True)), (2, dict(hint="inline")),
                           (3, dict(offer_catalogue=False)), (4, dict(offer_catalogue=True)),
                           (6, dict(hint="none")), (8, dict(state="deferred")),
                           (9, dict(hint="inline")), (10, dict(owns_first_login=True))):
            with self.subTest(index=index), self.assertRaises(ValueError):
                check_transitions([*steps[:index], steps[index] | bad, *steps[index+1:]])
        with self.assertRaises(ValueError):
            check_transitions(steps[:-1])
