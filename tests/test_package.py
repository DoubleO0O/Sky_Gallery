"""Package payloads must not claim unmanaged caches from a previous installation."""
import io
import re
import shlex
import tarfile
import unittest
from pathlib import Path

from tools.package_check import audit, expected


class Packaging(unittest.TestCase):
    def test_duplicate_directories_after_an_end_marker_are_still_rejected(self):
        archive = io.BytesIO()
        for _ in range(2):
            with tarfile.open(fileobj=archive, mode="w") as out:
                entry = tarfile.TarInfo("usr")
                entry.type, entry.mode = tarfile.DIRTYPE, 0o755
                out.addfile(entry)
        archive.seek(0)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit(archive, "", "0.1.0-26", "a"*40)

    def test_clean_build_declares_test_only_tools_without_adding_them_to_core(self):
        recipe = (Path(__file__).resolve().parents[1]/"packaging/arch/PKGBUILD.in").read_text()

        def packages(field):
            match = re.search(r"^"+field+r"=\(([^)]*)\)$", recipe, re.M)
            self.assertIsNotNone(match, field)
            return set(shlex.split(match[1]))

        required = {"acl", "fontconfig", "libarchive", "sqlite"}
        self.assertTrue(required <= packages("checkdepends"))
        self.assertTrue(required.isdisjoint(packages("depends")))

    def test_helper_is_isolated_and_writes_no_bytecode(self):
        helper = Path(__file__).resolve().parents[1]/"packaging/arch/package-helper"
        self.assertEqual(helper.read_bytes().splitlines()[0], b"#!/usr/bin/python3 -IB")
        self.assertFalse(any(".pyc" in name for name in expected("", "1"*40, "0.1-1")))

    def test_reject_unlisted_files_links_and_cache(self):
        for name, kind in [("usr/lib/sky-gallery/gallery/__pycache__", tarfile.DIRTYPE),
                           ("usr/lib/sky-gallery/gallery/app.py", tarfile.SYMTYPE),
                           ("etc/pacman.conf", tarfile.REGTYPE),
                           ("usr/lib/sky-gallery/../unlisted", tarfile.REGTYPE)]:
            with self.subTest(name=name):
                buf = io.BytesIO()
                entry = tarfile.TarInfo(name)
                entry.type = kind
                with tarfile.open(mode="w", fileobj=buf) as output:
                    if kind == tarfile.REGTYPE:
                        entry.size = 1
                    output.addfile(entry, io.BytesIO(b"x"))
                buf.seek(0)
                with self.assertRaisesRegex(ValueError, "Unexpected"):
                    audit(buf, "", "0.1-1", "1"*40)

    def test_every_declared_dependency_matches_the_catalogue(self):
        from gallery.formats import CORE_DEPENDENCIES, MODULES
        from tools.package_check import verify_metadata

        version = "0.1.0-55"
        for key in ("", *MODULES):
            package = MODULES[key].package if key else "sky-gallery"
            deps = (["sky-gallery="+version, *MODULES[key].packages] if key else list(CORE_DEPENDENCIES))
            identity = ["pkgname = "+package, "pkgver = "+version, "arch = x86_64"]
            declared = ["depend = "+d for d in deps]
            optional = [] if key else ["optdepend = polkit: 授权", "optdepend = sky-gallery-raster: 图片"]
            valid = identity + declared + optional
            with self.subTest(package=package):
                verify_metadata(valid, key, version)
                verify_metadata(list(reversed(valid)), key, version)
                for change in (identity + declared[1:] + optional, valid + ["depend = other"],
                               valid + [declared[-1]], valid + ["pkgname = other"],
                               valid + ["optdepend = other: 说明"], valid + ["arch = any"]):
                    with self.assertRaises(ValueError):
                        verify_metadata(change, key, version)
                wrong = [v.replace("sky-gallery="+version, "sky-gallery=0.1.0-54") for v in valid]
                with self.assertRaises(ValueError):
                    verify_metadata(wrong if key else valid[:-1], key, version)

    def test_nested_dependency_sets_count_once(self):
        from gallery.formats import MODULES, plan_modules
        mods, dependencies = plan_modules({"png", "jpeg", "avif"}, {"editor"})
        self.assertEqual(mods, ["editor", "modern", "raster"])
        self.assertEqual(dependencies, sorted(set().union(*(MODULES[key].packages for key in mods))))
        self.assertEqual(dependencies.count("libwebp"), 1)

    def test_real_archive_check_rejects_module_missing_runtime_deps(self):
        from tools.package_check import LIB
        buf = io.BytesIO()
        fields = b"pkgname = sky-gallery-raster\npkgver = 0.1.0-5\narch = x86_64\ndepend = sky-gallery=0.1.0-5\n"
        manifest = b'{"module":"raster", "version":"0.1.0-5", "abi":1}'
        with tarfile.open(mode="w", fileobj=buf) as output:
            for name, data in ((".PKGINFO", fields), (".BUILDINFO", b"x"), (".MTREE", b"x"),
                               (LIB+"modules/raster.png", b"x"), (LIB+"modules/raster.json", manifest)):
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                output.addfile(entry, io.BytesIO(data))
        buf.seek(0)
        with self.assertRaisesRegex(ValueError, "dependencies"):
            audit(buf, "raster", "0.1.0-5", "1"*40)
