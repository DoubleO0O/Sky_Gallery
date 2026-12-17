"""A saved photo session is private data, never a command or an automatic startup action."""
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from gallery import resume
from gallery.exchange import stamp
from gallery.model import View


class Resume(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root/"state"
        env = patch.dict(os.environ, XDG_STATE_HOME=str(self.state))
        env.start()
        self.addCleanup(env.stop)
        self.photo = self.root/"中文 #1.png"
        self.other = self.root/"second.jpg"
        self.photo.write_bytes(b"test photo")
        self.other.write_bytes(b"second")
        self.first = View([self.photo, self.other], index=1, zoom=2, dx=7, dy=-11, lock=True)
        self.second = View([self.other, self.photo], index=1, part=1, paused=True)
        self.win = SimpleNamespace(tabs=[self.first, self.second], view=self.second,
                                   saving=False, pending=False, editor=SimpleNamespace(busy=False))

    def save(self):
        frozen = resume.freeze([self.win])
        resume.save(frozen)
        return resume.path()

    def test_multi_tab_round_trip_never_records_drafts_or_peer_connections(self):
        self.first.session = "private-connection"
        self.assertFalse(self.state.exists())
        target = self.save()
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertEqual(target.parent.stat().st_mode & 0o777, 0o700)
        self.assertNotIn(self.first.session, target.read_text())
        (tabs, active), = resume.restore()
        self.assertEqual((len(tabs), active, tabs[1].part), (2, 1, 1))
        self.assertEqual(tabs[0].files, self.first.files)
        self.assertEqual((tabs[0].zoom, tabs[0].dx, tabs[0].dy, tabs[0].lock), (2, 7, -11, True))
        self.assertEqual(tabs[0].current, self.other)
        self.assertEqual(tabs[0].session, "")
        self.assertFalse(tabs[0].blocked or tabs[1].blocked)
        self.assertTrue(tabs[1].paused)
        self.first.edits.append("draft")
        with self.assertRaises(resume.Error):
            resume.freeze([self.win])
        resume.forget()
        self.assertFalse(target.exists())
        self.assertTrue(self.photo.exists())

    def test_same_name_replacement_and_missing_volume_never_become_new_sources(self):
        self.save()
        copy = self.root/"copy"
        copy.write_bytes(self.photo.read_bytes())
        copy.replace(self.photo)
        self.other.unlink()
        (tabs, _), = resume.restore()
        for tab in tabs:
            self.assertEqual(tab.blocked, {self.photo: "SG-CHANGED", self.other: "SG-OFFLINE"})
        self.assertNotEqual(tabs[0].stamps[self.photo], stamp(self.photo))

    def test_unknown_values_and_executable_input_rejected_before_checking_files(self):
        target = self.save()
        data = json.loads(target.read_text())
        for field, value in (("command", "skip"), ("schema", True), ("schema", 2), ("windows", [])):
            target.write_text(json.dumps(data | {field: value}))
            with self.subTest(field=field), patch.object(resume, "fingerprint") as check:
                with self.assertRaises(resume.Error):
                    resume.restore()
                check.assert_not_called()
        tab = data["windows"][0]["tabs"][0]
        for field, value in (("index", -1), ("index", True), ("part", 999999), ("zoom", float("nan")),
                             ("dx", 1e20), ("lock", "true"), ("key", "exec")):
            changed = json.loads(json.dumps(data))
            changed["windows"][0]["tabs"][0] = tab | {field: value}
            target.write_text(json.dumps(changed))
            with self.subTest(field=field), self.assertRaises(resume.Error):
                resume.restore()

    def test_no_symlink_following_or_public_state_and_no_replaced_record(self):
        target = self.save()
        prior = target.read_bytes()
        target.chmod(0o644)
        with self.assertRaises(resume.Error):
            resume.restore()
        target.unlink()
        target.symlink_to(self.photo)
        for operation in (self.save, resume.restore, resume.forget):
            with self.subTest(action=operation), self.assertRaises(resume.Error):
                operation()
        self.assertEqual(self.photo.read_bytes(), b"test photo")
        target.unlink()
        target.write_bytes(prior)
        target.chmod(0o600)
        self.first.stamps[self.photo] = stamp(self.photo)
        self.photo.write_bytes(b"external rewrite")
        with self.assertRaises(resume.Error):
            self.save()
        self.assertEqual(target.read_bytes(), prior)

    def test_path_traversal_or_oversized_file_fails_closed(self):
        target = self.save()
        text = target.read_text()
        for value in ("/tmp/../entry.jpg", "https://example.invalid/img.jpg", "//share/picture.jpg",
                      "/tmp/command.sh"):
            target.write_text(text.replace(str(self.photo), value))
            with self.subTest(value=value), self.assertRaises(resume.Error):
                resume.restore()
        target.write_bytes(b"0"*(resume.MAX_BYTES+1))
        with self.assertRaises(resume.Error):
            resume.restore()

    def test_duplicate_keys_or_inconsistent_shared_file_fail_before_lookup(self):
        target = self.save()
        encoded = target.read_text()
        altered = json.loads(encoded)
        altered["windows"][0]["tabs"][1]["files"][0][2] = "0"*64
        for body in (encoded.replace('"schema":1', '"schema":1,"schema":1'), json.dumps(altered)):
            target.write_text(body)
            with self.subTest(size=len(body)), patch.object(resume, "fingerprint") as check:
                with self.assertRaises(resume.Error):
                    resume.restore()
                check.assert_not_called()

    def test_linked_ancestor_must_not_create_directories_or_read_a_record(self):
        actual = self.root/"external"
        actual.mkdir()
        self.state.symlink_to(actual, target_is_directory=True)
        for operation in (self.save, resume.restore, resume.forget):
            with self.subTest(operation=operation), self.assertRaises(resume.Error):
                operation()
        self.assertEqual(list(actual.iterdir()), [])

    def test_partial_write_preserves_the_old_record(self):
        target = self.save()
        prior = target.read_bytes()
        self.first.zoom = 3
        with patch.object(resume.os, "fsync", side_effect=OSError), self.assertRaises(resume.Error):
            self.save()
        self.assertEqual(list(target.parent.iterdir()), [target])
        self.assertEqual(target.read_bytes(), prior)
        self.assertEqual(resume.restore()[0][0][0].zoom, 2)
