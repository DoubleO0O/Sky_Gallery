"""Reject incomplete candidate metadata and mixed software repository snapshots."""
import hashlib
import io
from pathlib import Path
import re
import shlex
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from delivery_inputs import (dependency_lock, package_controls, read_fields, repository_records,
                                 stamp_mode, verify_source_set)


class DeliveryInputs(unittest.TestCase):
    def test_only_approved_controls_reach_the_decoder(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"pkg.tar.zst"
            path.write_bytes(b"replacement")
            with patch("delivery_inputs.decompress") as decoder, self.assertRaises(ValueError):
                package_controls(path, "sky-gallery", "0.1.0-26", "a"*64, 1,
                                 hashlib.sha256(b"approved").hexdigest())
            decoder.assert_not_called()

    def test_frozen_database_digest_follows_the_parsed_bytes(self):
        opened = tarfile.open
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = ("%NAME%\nitem\n\n%VERSION%\n1-1\n\n%SHA256SUM%\n"+"a"*64+"\n\n%LICENSE%\nMIT\n").encode()
            core = root/"core.db"
            with opened(core, "w:gz") as archive:
                entry = tarfile.TarInfo("item-1-1/desc")
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
            with opened(root/"extra.db", "w:gz"):
                pass
            expected = {r: hashlib.sha256((root/(r+".db")).read_bytes()).hexdigest() for r in ("core", "extra")}

            def swap(*args, **kwargs):
                core.write_bytes(b"changed")
                return opened(*args, **kwargs)

            with patch.object(tarfile, "open", side_effect=swap):
                records, digests = repository_records(root, {"item"})
            self.assertEqual(records["item"]["licenses"], ["MIT"])
            self.assertEqual(digests, expected)
            self.assertEqual(core.read_bytes(), b"changed")

    def test_user_build_commands_reproduce_the_recorded_source_and_release(self):
        root = Path(__file__).resolve().parents[1]
        lock = (root/"docs/DEPENDENCY_LOCK.md").read_text(encoding="utf-8")
        (commit, version), = re.findall(r"源码 `([a-f0-9]{40})`，Arch x86_64 版本 `([0-9.]+-\d+)`", lock)
        for page in ("README.md", "docs/HANDOFF.md"):
            with self.subTest(page=page):
                body = (root/page).read_text(encoding="utf-8")
                self.assertEqual(re.findall(r"^source_id=([^\n]+)$", body, re.M), [commit])
                command, = re.findall(r"^bash packaging/arch/source\.sh .+$", body, re.M)
                args = shlex.split(command)
                self.assertEqual(args[3:], ["$source_id", version.rsplit("-", 1)[1]])
                self.assertIn(f'cd "{args[2]}"', body)

    def test_handoff_archive_digest_and_review_command_match_the_locked_build(self):
        docs = Path(__file__).resolve().parents[1]/"docs"
        lock = (docs/"DEPENDENCY_LOCK.md").read_text(encoding="utf-8")
        handoff = (docs/"HANDOFF.md").read_text(encoding="utf-8")
        (version, release), = re.findall(r"Arch x86_64 版本 `([0-9.]+)-(\d+)`", lock)
        archive = re.escape(f"sky-gallery-{version}.tar.gz")
        digest, = re.findall(rf"^\| {archive} \| `([a-f0-9]{{64}})` \|$", lock, re.M)
        self.assertEqual(re.findall(r"源包 SHA-256 为 `([a-f0-9]{64})`", handoff), [digest])
        review, = re.findall(r"`(python3 -IB tools/delivery_inputs\.py [^`\n]+)`", handoff)
        self.assertEqual(shlex.split(review)[3:6], ["$LAB", release, "$source_id"])

    def test_dependency_must_match_the_actual_installed_version(self):
        row = dict(name="test-lib", version="2:1.2-3", licenses=["MIT"], sha256="b"*64, repo="extra")
        roles = {"test-lib": {"raster", "core"}}
        records = {"test-lib": row}
        installed = ["test-lib-2:1.2-3-x86_64"]
        lock = dependency_lock(roles, installed, records)
        self.assertEqual(lock, [row | dict(used_by=["core", "raster"])])
        for field, value in (("licenses", []), ("version", "1.2-3"), ("sha256", "bad"),
                             ("repo", "unseen"), ("name", "other")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                dependency_lock(roles, installed, {"test-lib": row | {field: value}})
        for items in ([], ["test-lib-2:1.2-3-other"], installed*2):
            with self.subTest(items=items), self.assertRaises(ValueError):
                dependency_lock(roles, items, records)

    def test_archive_control_fields_preserve_repeated_keys(self):
        data = b"# generated\npkgver = 1-1\ndepend = a\ndepend = b\n"
        self.assertEqual(read_fields(data), {"pkgver": ["1-1"], "depend": ["a", "b"]})
        for line in (b"unknown", b"depend = ", b" = value"):
            with self.subTest(line=line), self.assertRaises(ValueError):
                read_fields(data+line)

    def test_stamp_mode_is_explicit_and_the_identity_must_match(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for mode, duplicates, want in ((0o664, 1, "regular"), (0o775, 1, "--legacy-executable-stamp"),
                                          (0o777, 1, None), (0o664, 2, None), (0o775, 0, None)):
                with tarfile.open(root/"sky-gallery-1.2.3.tar.gz", "w:gz") as out:
                    stamp = tarfile.TarInfo("sky-gallery-1.2.3/SOURCE_COMMIT")
                    stamp.mode, stamp.size = mode, 41
                    for _ in range(duplicates):
                        out.addfile(stamp, io.BytesIO(b"a"*40+b"\n"))
                if want:
                    self.assertEqual(stamp_mode(root, "a"*40, "1.2.3-1"), want)
                else:
                    with self.assertRaises(ValueError):
                        stamp_mode(root, "a"*40, "1.2.3-1")
                with self.assertRaises(ValueError):
                    stamp_mode(root, "b"*40, "1.2.3-1")

    def test_reject_extra_input_and_cross_build_archive(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            files = {"SOURCE_COMMIT": b"c"*40+b"\n", "SOURCE_DATE_EPOCH": b"123\n",
                     "PKGBUILD": b"recipe\n", "sky-gallery-1.2.3.tar.gz": b"archive\n"}
            for k, v in files.items():
                (root/k).write_bytes(v)
            manifest = "".join(f"{hashlib.sha256(v).hexdigest()}  {k}\n" for k, v in files.items())
            path = root/"SHA256SUMS"
            path.write_text(manifest)
            verify_source_set(root, "c"*40, "1.2.3-5", 123)
            for entry in ("../secret", ".sig", "SOURCE_COMMIT"):
                path.write_text(manifest+"0"*64+"  "+entry+"\n")
                with self.subTest(entry=entry), self.assertRaises(ValueError):
                    verify_source_set(root, "c"*40, "1.2.3-5", 123)
            path.write_text(manifest)
            for commit, epoch in (("d"*40, 123), ("c"*40, 456)):
                with self.assertRaises(ValueError):
                    verify_source_set(root, commit, "1.2.3-5", epoch)
            (root/"PKGBUILD").write_text("other\n")
            with self.assertRaises(ValueError):
                verify_source_set(root, "c"*40, "1.2.3-5", 123)
