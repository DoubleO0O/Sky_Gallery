"""Keep peer versions, execution evidence and original package identities together."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import record_peers as peers
    from record_peers import client_inputs, verify_receipts, version_rows


class DesktopPair(unittest.TestCase):
    def setUp(self):
        self.current = "0.1.0-26"
        self.stamp = dict(version=self.current, source="a"*40)
        self.versions = {"sky-gallery": self.current}
        for _, name, v, _ in client_inputs(self.current):
            self.versions[name] = v
        self.assertEqual(self.versions["sky-harbor"], "0.1.1.r13.gee1a0edd86a6-1")
        self.hashes = {key: str(n)*64 for n, key in enumerate(self.versions, 1)}
        self.events = [dict(ns=123), dict(ns=456)]
        self.data = dict(versions=self.versions, binaries=self.hashes, owners={k:k for k in self.versions},
                         source=self.stamp["source"], harbor="ee1a0edd86a61985f6957e4d9afa824fd4339a8e",
                         boot="11ed6834-2ba1-43a3-8c88-10aa385110d0")
        self.before = dict(ns=111, **deepcopy(self.data))
        self.after = dict(ns=487, **deepcopy(self.data))

    def test_earlier_peer_is_reserved_for_its_original_trials(self):
        self.assertEqual([client_inputs("0.1.0-"+n)[0][0] for n in ("11", "17", "24", "25", "26")],
                         ["01", "02", "03", "03", "05"])
        for version in ("", "0.1.0-25.1", "picture-25", "0.1.0-025", "1.0.0-25"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                client_inputs(version)

    def test_duplicate_wrong_and_missing_versions_rejected(self):
        rows = [name+" "+version for name, version in self.versions.items()]
        self.assertEqual(version_rows(rows+["gtk4 1:4.24.2-1"], self.current), self.versions)
        for changed in (rows[:2], rows+[rows[1]], rows+[rows[2]+"-next"], [*rows[:1], "sky-harbor old", rows[2]],
                        [rows[0], "sky-harbor 0.1.1.r12.gd1238e4135cd-1", rows[2]],
                        [*rows[1:], "sky-gallery 0.1.0-25"]):
            with self.assertRaises(ValueError):
                version_rows(changed, self.current)

    def test_new_peer_cannot_take_the_legacy_path_without_binary_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"versions.txt").write_text("".join(f"{k} {v}\n" for k, v in self.versions.items()))
            packages = client_inputs(self.current)
            metadata = [None, self.stamp["source"], self.current, "", root, "-test"]
            with (patch.object(peers, "digest", side_effect=[p[-1] for p in packages]),
                  patch.object(peers, "verified_build", return_value=metadata),
                  patch.object(peers, "binary_digest", return_value="e"*64) as binaries,
                  self.assertRaises(FileNotFoundError)):
                peers.check_clients(root, root, self.stamp, self.events, root/"versions.txt")
            self.assertEqual(binaries.call_count, 3)

    def test_untimed_or_changed_binaries_cannot_certify_a_session(self):
        def check(a, b):
            verify_receipts(a, b, self.stamp, self.events, self.versions, self.hashes)

        check(self.before, self.after)
        for view, update in (
            ("before", {"ns": 123}), ("after", {"ns": 456}), ("after", {"boot": "0"*36}),
            ("before", {"source": "b"*40}), ("after", {"harbor": "c"*40}),
            ("before", {"owners": self.data["owners"] | {"sky-mirror": "sky-harbor"}}),
            ("after", {"binaries": self.hashes | {"sky-gallery": "d"*64}}),
            ("before", {"versions": self.versions | {"sky-harbor": "old"}}),
        ):
            with self.subTest(update=update), self.assertRaises(ValueError):
                check(self.before | (update if view == "before" else {}),
                      self.after | (update if view == "after" else {}))
        for key in ("owners", "binaries", "versions"):
            wrong = self.data[key] | {"sky-harbor": "bad"}
            with self.assertRaises(ValueError):
                check(self.before | {key: wrong}, self.after | {key: wrong})
