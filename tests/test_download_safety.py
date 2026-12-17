"""User data, staging costs and recovery of a signed download."""
from dataclasses import replace
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from gallery import transactions as tx
from test_transactions import server


class DownloadSafety(unittest.TestCase):
    data = bytes(range(255))*1024

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "downloads"
        self.cache.mkdir(mode=0o700)
        self.digest = hashlib.sha256(self.data).hexdigest()
        self.pkg = tx.Package("sky-gallery-extra", "1", "sample.pkg.tar.zst", "https://example.org/test",
                              self.digest, "", len(self.data), 32768)
        self.plan = tx.Plan("extra", "install", (self.pkg,))
        self.original = self.root / "unrelated"
        self.original.write_bytes(b"protected user content")

    def test_no_writes_through_links(self):
        for suffix in (".part", ".etag"):
            for kind in ("symlink", "hardlink"):
                with self.subTest(suffix=suffix, kind=kind), server(self.data) as (url, _):
                    entry = self.cache / (self.digest+suffix)
                    (entry.symlink_to if kind == "symlink" else entry.hardlink_to)(self.original)
                    try:
                        with self.assertRaisesRegex(tx.Failure, "M-CACHE-ENTRY"):
                            tx.retrieve(replace(self.pkg, url=url), self.cache, tx.Control(), lambda *_: None)
                    finally:
                        entry.unlink(missing_ok=True)
                        self.assertEqual(self.original.read_bytes(), b"protected user content")

    def test_untrusted_cache_output_cannot_satisfy_the_plan(self):
        self.original.write_bytes(self.data)
        (self.cache/self.digest).symlink_to(self.original)
        with self.assertRaisesRegex(tx.Failure, "M-CACHE-ENTRY"):
            tx.retrieve(self.pkg, self.cache, tx.Control(), lambda *_: None)

    def test_parent_swap_during_connect_does_not_redirect_downloads(self):
        other = self.root/"other"
        other.mkdir(mode=0o700)
        external = other/self.digest
        external.write_bytes(b"unrelated private data")
        old = external.stat()
        moved = self.root/"original-cache"

        def redirect(stage, *_):
            if stage == "下载中" and not moved.exists():
                self.cache.rename(moved)
                self.cache.symlink_to(other, target_is_directory=True)

        with server(self.data) as (url, _), self.assertRaisesRegex(tx.Failure, "M-CACHE-ENTRY"):
            tx.retrieve(replace(self.pkg, url=url), self.cache, tx.Control(), redirect)
        self.assertTrue(moved.is_dir())
        self.assertEqual(set(other.iterdir()), {external})
        self.assertTrue(os.path.samestat(external.stat(), old))
        self.assertEqual(external.read_bytes(), b"unrelated private data")

    def test_cache_files_replaced_while_waiting_for_response_are_preserved(self):
        for suffix in (".part", ".etag"):
            with self.subTest(suffix=suffix), server(self.data) as (url, _):
                directory = self.root/("before"+suffix)
                directory.mkdir(mode=0o700)
                name = directory/(self.digest+suffix)
                name.write_bytes(b"old cache")
                new = self.root/("independent"+suffix)
                new.write_bytes(b"user content")
                before = new.stat()

                def replace_stale(stage, *_):
                    if stage == "下载中" and new.exists():
                        new.replace(name)

                with self.assertRaisesRegex(tx.Failure, "M-CACHE-ENTRY"):
                    tx.retrieve(replace(self.pkg, url=url), directory, tx.Control(), replace_stale)
                self.assertFalse(new.exists())
                self.assertTrue(os.path.samestat(name.stat(), before))
                self.assertEqual(name.read_bytes(), b"user content")

    def test_publishing_cache_files_cannot_overwrite_or_remove_a_late_occupant(self):
        for suffix in ("", ".etag", ".part"):
            with self.subTest(suffix=suffix), server(self.data) as (url, _):
                directory = self.root/("after"+suffix)
                directory.mkdir(mode=0o700)
                name = directory/(self.digest+suffix)
                incoming = self.root/("replaced"+suffix)
                contents = self.data if suffix == ".part" else b"different owner"
                incoming.write_bytes(contents)
                before = incoming.stat()

                def compete(stage, *_):
                    if stage == "校验中" and incoming.exists():
                        incoming.replace(name)

                with self.assertRaisesRegex(tx.Failure, "M-CACHE-ENTRY"):
                    tx.retrieve(replace(self.pkg, url=url), directory, tx.Control(), compete)
                self.assertFalse(incoming.exists())
                self.assertTrue(os.path.samestat(name.stat(), before))
                self.assertEqual(name.read_bytes(), contents)

    def test_cache_hit_changes_download_not_signed_staging_cost(self):
        output = self.cache / self.digest
        output.write_bytes(b"x"*len(self.data))
        self.assertEqual(self.plan.with_cache(self.cache).download, len(self.data))
        output.write_bytes(self.data)
        cached = self.plan.with_cache(self.cache)
        self.assertEqual(cached.download, 0)
        self.assertEqual(cached.staging, len(self.data))
        self.assertEqual(cached.fingerprint, self.plan.fingerprint)
        self.assertEqual(cached.installed, self.pkg.installed_size)
        self.assertEqual(cached.with_cache(self.cache), cached)
        output.unlink()
        self.assertEqual(cached.with_cache(self.cache).download, len(self.data))

    def test_system_cache_is_never_charged_as_a_network_download(self):
        local = replace(self.pkg, url="file:///var/cache/pacman/pkg/"+self.pkg.filename)
        plan = tx.Plan("extra", "install", (local,))
        self.assertEqual(plan.download, 0)
        self.assertEqual(plan.staging, self.pkg.size)

    def test_same_volume_uses_combined_bytes_and_reports_shortfall(self):
        with patch("shutil.disk_usage") as usage:
            usage.return_value.free = 100
            with self.assertRaisesRegex(tx.Failure, "M-SPACE") as ctx:
                tx.require_space(((self.root, 70, "M-CACHE"), (self.cache, 80, "M-SPACE")))
            self.assertEqual(ctx.exception.details, {"free": 100, "required": 150, "short": 50})
            with self.assertRaisesRegex(tx.Failure, "M-CACHE") as ctx:
                tx.require_space(((self.root, 101, "M-CACHE"), (self.cache, 0, "M-SPACE")))
            self.assertEqual(ctx.exception.details["short"], 1)

    def test_cache_changed_after_review_does_not_contact_mirror(self):
        with server(self.data) as (url, requests), patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.root)}):
            package = replace(self.pkg, url=url)
            path = tx.cache_dir()/self.digest
            path.write_bytes(self.data)
            plan = tx.Plan("extra", "install", (package,)).with_cache(path.parent)
            path.unlink()
            with self.assertRaisesRegex(tx.Failure, "M-CHANGED"):
                tx.transact(plan, tx.Control(), lambda *_: None, helper=["/usr/bin/false"])
            self.assertEqual(requests, [])

    def test_file_and_lock_are_bound_through_authorization(self):
        for phase in ("lock", "prompt", "verified"):
            with self.subTest(phase=phase), patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.root/phase)}):
                directory = tx.cache_dir()
                package = directory/self.digest
                package.write_bytes(self.data)
                plan = self.plan.with_cache(directory)
                target = directory/".lock" if phase == "lock" else package
                replacement = self.root/("other-"+phase)
                replacement.write_bytes(b"confidential replacement")
                original = replacement.stat()
                started, sent = self.root/("started-"+phase), self.root/("sent-"+phase)
                control = tx.Control()

                def replace_after_check(stage, *_):
                    changed = stage == ("校验中" if phase == "verified" else "等待授权")
                    if control.committed and changed:
                        replacement.replace(target)

                program = """
import pathlib, sys
pathlib.Path(sys.argv[1]).touch()
sys.stdin.buffer.readline()
print("SG-VERIFY", flush=True)
data = sys.stdin.buffer.read()
pathlib.Path(sys.argv[2]).write_bytes(data)
if data:
    print("SG-COMMIT", flush=True)
    print("OK")
"""
                helper = [sys.executable, "-IB", "-c", program, started, sent]
                with self.assertRaisesRegex(tx.Failure, "M-CACHE-ENTRY"):
                    tx.transact(plan, control, replace_after_check, helper)
                self.assertEqual(started.exists(), phase == "verified")
                if started.exists():
                    self.assertEqual(sent.read_bytes(), b"")
                self.assertTrue(os.path.samestat(original, target.stat()))
                self.assertEqual(target.read_bytes(), b"confidential replacement")

    def test_regular_late_occupant_is_not_destroyed_by_final_cache_exchange(self):
        from gallery import atomic
        output = self.cache/self.digest
        output.write_bytes(b"stale")
        occupant = self.root/"interloper"
        occupant.write_bytes(b"unrelated late writer")
        original = occupant.stat()
        move = atomic.rename

        def arrive(folder, source, target, **kwargs):
            if target == self.digest and occupant.exists():
                occupant.replace(output)
            move(folder, source, target, **kwargs)

        with server(self.data) as (url, _), patch.object(atomic, "rename", arrive):
            with self.assertRaisesRegex(tx.Failure, "M-CACHE-ENTRY"):
                tx.retrieve(replace(self.pkg, url=url), self.cache, tx.Control(), lambda *_: None)
        self.assertFalse(occupant.exists())
        self.assertTrue(os.path.samestat(original, output.stat()))
        self.assertEqual(output.read_bytes(), b"unrelated late writer")
        self.assertEqual((self.cache/(self.digest+".part")).read_bytes(), self.data)
