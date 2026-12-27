"""Configuration and transaction writes must stay in the selected user's own tree."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

from gallery import catalog, modules, recovery, resume, settings, transactions, user_files


class ProfileFiles(TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.home = Path(area.name)
        self.roots = {key: self.home/key for key in ("CONFIG", "STATE", "DATA", "CACHE")}
        env = patch.dict(os.environ, {"HOME": str(self.home),
                                     **{"XDG_"+key+"_HOME": str(path) for key, path in self.roots.items()}})
        env.start()
        self.addCleanup(env.stop)
        self.record = recovery.Record("raster", "remove", "检查", "1", "")

    def test_invalid_xdg_roots_never_select_the_working_directory(self):
        for value in ("", "relative", "../other", "//unsafe", str(self.home)+"/../outside"):
            with self.subTest(value=value), patch.dict(os.environ, {"XDG_"+key+"_HOME": value for key in self.roots}):
                self.assertEqual(settings.config_path(), self.home/".config/sky-gallery/settings.json")
                state = self.home/".local/state/sky-gallery"
                self.assertEqual(recovery.Journal().path, state/"transaction.json")
                self.assertEqual(modules.Registry({}).journal_path, state/"transaction.json")
                self.assertEqual(resume.path(), state/"resume/browsing.json")
                self.assertEqual(catalog.data_path(), self.home/".local/share/sky-gallery/library.sqlite3")
                self.assertEqual(transactions.cache_dir(), self.home/".cache/sky-gallery/downloads")

    def test_never_follow_linked_profile_directories(self):
        for key, name in (("CONFIG", "settings.json"), ("STATE", "transaction.json"), ("CACHE", "downloads")):
            base = self.roots[key]
            other = self.home/("other-"+key)
            other.mkdir()
            base.mkdir()
            (base/"sky-gallery").symlink_to(other, target_is_directory=True)
            target = other/name
            with self.subTest(key=key):
                if key == "CACHE":
                    with self.assertRaisesRegex(transactions.Failure, "M-CACHE-ENTRY"):
                        transactions.cache_dir()
                    self.assertEqual(list(other.iterdir()), [])
                    continue
                target.write_bytes(b'{"mode":"tab"}')
                prior = target.stat()
                if key == "CONFIG":
                    self.assertEqual(settings.read(), {})
                    with self.assertRaises(OSError):
                        settings.write({"mode": "window"})
                else:
                    journal = recovery.Journal()
                    with self.assertRaises((OSError, transactions.Failure)):
                        journal.write(self.record)
                    with self.assertRaises((OSError, transactions.Failure)):
                        with journal.exclusive():
                            self.fail("locked a different directory")
                self.assertEqual(target.read_bytes(), b'{"mode":"tab"}')
                self.assertTrue(os.path.samestat(target.stat(), prior))
                self.assertEqual(list(other.iterdir()), [target])

    def test_named_pipe_cannot_stall_startup_or_be_replaced(self):
        path = settings.config_path()
        path.parent.mkdir(mode=0o700, parents=True)
        os.mkfifo(path, 0o600)
        result = subprocess.run([sys.executable, "-B", "-c",
                                 "from gallery import settings; assert settings.read() == {}"], timeout=5)
        self.assertEqual(result.returncode, 0)
        with self.assertRaises(OSError):
            settings.write({"mode": "tab"})
        self.assertTrue(path.is_fifo())

    def test_linked_settings_file_must_survive_failed_updates(self):
        for method in ("symlink_to", "hardlink_to"):
            with self.subTest(method=method), patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.home/method)}):
                path = settings.config_path()
                path.parent.mkdir(mode=0o700, parents=True)
                other = self.home/(method+".json")
                other.write_bytes(b'{"mode":"window"}')
                getattr(path, method)(other)
                self.assertEqual(settings.read(), {})
                with self.assertRaises(OSError):
                    settings.write({"mode": "tab"})
                self.assertTrue(path.samefile(other))
                self.assertEqual(other.read_bytes(), b'{"mode":"window"}')

    def test_journal_never_replaces_or_clears_a_new_record(self):
        for operation in ("finish", "progress"):
            with self.subTest(operation=operation):
                journal = recovery.Journal(self.home/operation/"transaction.json")
                with journal.exclusive():
                    journal.write(self.record)
                    foreign = self.home/"foreign"
                    foreign.write_bytes(b"new owner")
                    foreign.replace(journal.path)
                    with self.assertRaises((OSError, transactions.Failure)):
                        if operation == "finish":
                            journal.finish()
                        else:
                            journal.progress("卸载中")
                    self.assertEqual(journal.path.read_bytes(), b"new owner")

    def test_replacement_after_the_last_check_is_restored_not_discarded(self):
        for operation in ("progress", "finish"):
            with self.subTest(operation=operation):
                journal = recovery.Journal(self.home/operation/"transaction.json")
                with journal.exclusive():
                    journal.write(self.record)
                    swap = self.home/("replacement-"+operation)
                    swap.write_bytes(b"a different writer")
                    before = swap.stat()
                    actual = user_files.entry

                    def compete(folder, name):
                        result = actual(folder, name)
                        last = name == journal.path.name if operation == "finish" else name.startswith(".new-")
                        if last and swap.exists():
                            swap.replace(journal.path)
                        return result

                    with patch.object(user_files, "entry", compete), self.assertRaises(OSError):
                        if operation == "finish":
                            journal.finish()
                        else:
                            journal.progress("卸载中")
                    self.assertFalse(swap.exists())
                    self.assertEqual(journal.path.read_bytes(), b"a different writer")
                    self.assertTrue(os.path.samestat(journal.path.stat(), before))

    def test_replacing_the_lock_neither_admits_a_second_writer_nor_authorizes_the_first(self):
        journal = recovery.Journal()
        with journal.exclusive():
            journal.write(self.record)
            original = journal.path.read_bytes()
            lock = journal.path.with_name(".operation.lock")
            swap = self.home/"other-lock"
            swap.write_bytes(b"not a gallery lock")
            swap.replace(lock)
            with self.assertRaisesRegex(transactions.Failure, "M-LOCK"):
                with recovery.Journal().exclusive():
                    self.fail("second writer entered while the first held the directory")
            for operation in (journal.read, lambda: journal.progress("卸载中"), journal.finish):
                with self.assertRaises(OSError):
                    operation()
            self.assertEqual(journal.path.read_bytes(), original)
            self.assertEqual(lock.read_bytes(), b"not a gallery lock")

    def test_lock_link_is_a_state_error_without_a_private_path(self):
        journal = recovery.Journal()
        journal.path.parent.mkdir(mode=0o700, parents=True)
        link = journal.path.with_name(".operation.lock")
        link.symlink_to(self.home/"unrelated")
        with self.assertRaisesRegex(transactions.Failure, "M-STATE-ENTRY") as error:
            with journal.exclusive():
                self.fail("accepted a linked lock")
        self.assertNotIn(str(self.home), error.exception.public("raster", "检查"))
        self.assertTrue(link.is_symlink())
        self.assertFalse(link.exists())

    def test_parent_swap_does_not_redirect_preferences_or_recovery(self):
        path = settings.config_path()
        settings.write({"mode": "replace"})
        moved = self.home/"old-location"
        real_sync = os.fsync
        first = True

        def change(fd):
            nonlocal first
            real_sync(fd)
            if first:
                first = False
                path.parent.rename(moved)
                path.parent.mkdir(mode=0o700)
                path.write_bytes(b"unrelated content")

        with patch.object(os, "fsync", change), self.assertRaises(OSError):
            settings.write({"mode": "tab"})
        self.assertEqual(path.read_bytes(), b"unrelated content")
        self.assertEqual(list(moved.iterdir()), [moved/path.name])
        self.assertIn(b"replace", (moved/path.name).read_bytes())
        journal = recovery.Journal()
        with journal.exclusive():
            journal.path.parent.rename(self.home/"locked")
            journal.path.parent.mkdir(mode=0o700)
            with self.assertRaises((OSError, transactions.Failure)):
                journal.write(self.record)
            self.assertFalse(journal.path.exists())
