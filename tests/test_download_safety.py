"""User data, staging costs and recovery of a signed download."""
from dataclasses import replace
import hashlib
import os
from pathlib import Path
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
