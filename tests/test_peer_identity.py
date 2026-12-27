"""Keep peer versions, execution evidence and original package identities together."""
from copy import deepcopy
import hashlib
import io
from pathlib import Path
import sys
import tarfile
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
        self.assertEqual(self.versions["sky-harbor"], "0.1.1.r14.gbf1d6e3e5441-1")
        self.hashes = {key: str(n)*64 for n, key in enumerate(self.versions, 1)}
        self.events = [dict(ns=123), dict(ns=456)]
        self.data = dict(versions=self.versions, binaries=self.hashes, owners={k:k for k in self.versions},
                         source=self.stamp["source"], harbor="bf1d6e3e5441571e6247322247965cd38528bdd3",
                         boot="11ed6834-2ba1-43a3-8c88-10aa385110d0")
        self.before = dict(ns=111, **deepcopy(self.data))
        self.after = dict(ns=487, **deepcopy(self.data))

    def test_earlier_peer_is_reserved_for_its_original_trials(self):
        self.assertEqual([client_inputs("0.1.0-"+n)[0][0] for n in ("11", "17", "24", "25", "26")],
                         ["01", "02", "03", "03", "06"])
        for version in ("", "0.1.0-25.1", "picture-25", "0.1.0-025", "1.0.0-25"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                client_inputs(version)

    def test_only_reviewed_viewers_can_select_peer_installers(self):
        for build in range(26, 35):
            self.assertEqual(client_inputs("0.1.0-"+str(build)), client_inputs(self.current))
        for version in ("0.1.0-36", "0.1.0-999", "0.1.0-2６", "0.1.0-26\n"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                client_inputs(version)

    def test_grid_trial_is_bound_to_its_own_harbor_build(self):
        viewer = "0.1.0-35"
        grid, mirror = client_inputs(viewer)
        self.assertEqual(grid[:3], ("07", "sky-harbor", "0.1.1.r33.g8841f392ad50-1"))
        self.assertEqual(mirror, client_inputs(self.current)[1])
        self.assertNotEqual(grid[3], client_inputs(self.current)[0][3])
        stamp = self.stamp | {"version": viewer}
        versions = self.versions | {"sky-gallery": viewer, "sky-harbor": grid[2]}
        receipt = self.data | {"versions": versions, "harbor": "8841f392ad50b9c54d5c41c2e985795d1cd02d1e"}

        def verify(record):
            verify_receipts(dict(record, ns=111), dict(record, ns=487), stamp, self.events,
                            record["versions"], self.hashes)

        verify(receipt)
        for changed in ({"harbor": self.data["harbor"]},
                        {"versions": self.versions | {"sky-gallery": viewer}},
                        {"binaries": self.hashes | {"sky-harbor": "0"*64}}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                verify(receipt | changed)

    def test_matching_receipts_must_still_belong_to_the_approved_pair(self):
        for change in ({"sky-gallery": "0.1.0-34"}, {"sky-mirror": "old"},
                       {"sky-harbor": "0.1.1.r33.g8841f392ad50-1"}):
            versions = self.versions | change
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_receipts(self.before | {"versions": versions}, self.after | {"versions": versions},
                                self.stamp, self.events, versions, self.hashes)

    def test_all_zero_boot_id_cannot_bind_two_receipts(self):
        empty = {"boot": "00000000-0000-0000-0000-000000000000"}
        with self.assertRaises(ValueError):
            verify_receipts(self.before | empty, self.after | empty, self.stamp, self.events,
                            self.versions, self.hashes)

    def test_duplicate_wrong_and_missing_versions_rejected(self):
        rows = [name+" "+version for name, version in self.versions.items()]
        self.assertEqual(version_rows(rows+["gtk4 1:4.24.2-1"], self.current), self.versions)
        for changed in (rows[:2], rows+[rows[1]], rows+[rows[2]+"-next"], [*rows[:1], "sky-harbor old", rows[2]],
                        [rows[0], "sky-harbor 0.1.1.r12.gd1238e4135cd-1", rows[2]],
                        [rows[0], "sky-harbor 0.1.1.r13.gee1a0edd86a6-1", rows[2]],
                        [*rows[1:], "sky-gallery 0.1.0-25"]):
            with self.assertRaises(ValueError):
                version_rows(changed, self.current)

    def test_new_peer_cannot_take_the_legacy_path_without_binary_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"versions.txt").write_text("".join(f"{k} {v}\n" for k, v in self.versions.items()))
            metadata = [None, self.stamp["source"], self.current, "", root, "-test"]
            audit = {"sky-gallery-test": "c"*64}
            with (patch.object(peers, "verified_archives", return_value=(metadata, audit)),
                  patch.object(peers, "binary_digest", return_value="e"*64) as binaries,
                  self.assertRaises(FileNotFoundError)):
                peers.check_clients(root, root, self.stamp, self.events, root/"versions.txt")
            self.assertEqual(binaries.call_count, 3)
            expected = {name: sha for _, name, _, sha in client_inputs(self.current)}
            expected["sky-gallery"] = audit["sky-gallery-test"]
            self.assertEqual({call.args[1]: call.args[2] for call in binaries.call_args_list}, expected)

    def test_untimed_or_changed_binaries_cannot_certify_a_session(self):
        def check(a, b):
            verify_receipts(a, b, self.stamp, self.events, self.versions, self.hashes)

        check(self.before, self.after)
        for view, update in (
            ("before", {"ns": 123}), ("after", {"ns": 456}), ("after", {"boot": "0"*36}),
            ("before", {"source": "b"*40}), ("after", {"harbor": "c"*40}),
            ("before", {"harbor": "ee1a0edd86a61985f6957e4d9afa824fd4339a8e"}),
            ("before", {"ns": True}), ("after", {"ns": float("inf")}),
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


class PackageRead(unittest.TestCase):
    @staticmethod
    def small_archive(body):
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as archive:
            item = tarfile.TarInfo("usr/bin/sky-harbor")
            item.mode, item.size = 0o755, len(body)
            archive.addfile(item, io.BytesIO(body))
        return raw.getvalue()

    def test_decoder_receives_only_the_bytes_that_were_approved(self):
        original = self.small_archive(b"approved")
        replacement = self.small_archive(b"different")
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp)/"package"
            package.write_bytes(original)
            approved = hashlib.sha256(original).hexdigest()

            def decode(argv, **options):
                package.write_bytes(replacement)
                return options["input"] if "input" in options else Path(argv[-1]).read_bytes()

            with patch.object(peers.sp, "check_output", side_effect=decode) as decoder:
                self.assertEqual(peers.binary_digest(package, "sky-harbor", approved),
                                 hashlib.sha256(b"approved").hexdigest())
                with self.assertRaises(ValueError):
                    peers.binary_digest(package, "sky-harbor", approved)
                decoder.assert_called_once()
