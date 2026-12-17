"""Byte filenames, their escaped display forms and ordinary names are separate files."""
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from gallery import resume
from gallery.catalog import Catalog, CatalogError, local_path
from gallery.edit_ui import trash_current
from gallery.engine import decode, identity
from gallery.filenames import copy_name, display_name
from gallery.instance import operands, request, valid
from gallery.loader import scan_directory
from gallery.model import View
from gallery.storage import Destination, export


class LocalNames(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name).resolve()
        self.root = self.base/os.fsdecode(b"album-\xfe")
        self.root.mkdir()
        self.files = [self.root/name for name in (
            os.fsdecode(b"02-\xff.png"), r"02-\xff.png", "02-�.png", "03-\n\t山谷.png", "04-\u202e.png")]
        for n, path in enumerate(self.files):
            Image.new("RGB", (17, 12), (10+n, 42, 216)).save(path)

    def test_labels_are_distinct_and_never_change_the_file_operands(self):
        labels = list(map(lambda p: display_name(p.name), self.files))
        self.assertEqual(labels, [r"02-\xff.png", r"02-\\xff.png", "02-�.png",
                                  r"03-\n\t山谷.png", r"04-\u202e.png"])
        self.assertEqual(display_name("🌅 一家人 👨‍👩‍👧.png"), "🌅 一家人 👨‍👩‍👧.png")
        self.assertEqual(display_name("a\u0090b"), r"a\u0090b")
        self.assertEqual(copy_name(self.files[0]), "图片 - 编辑.png")
        self.assertEqual(copy_name(Path("照片.png")), "照片 - 编辑.png")
        self.assertEqual(copy_name(Path("图"*83+".png")), "图片 - 编辑.png")
        files, index = scan_directory(self.files[0], {"png"})
        self.assertCountEqual(files, self.files)
        self.assertEqual(files[index], self.files[0])
        self.assertEqual([decode(p).pixel(5, 4)[0] for p in self.files], list(range(10, 15)))

    def test_only_the_confirmed_source_is_exported(self):
        before = [hashlib.sha256(p.read_bytes()).digest() for p in self.files]
        source = self.files[0]
        output = self.root/copy_name(source)
        export(source, output, decode(source), destination=Destination(self.root))
        self.assertEqual(decode(output).pixel(0, 0), (10, 42, 216, 255))
        self.assertEqual([hashlib.sha256(p.read_bytes()).digest() for p in self.files], before)

    def test_changing_selection_during_confirmation_cannot_move_either_file(self):
        prompts = []
        view = View(self.files)
        frame = decode(view.current)
        view.stamps[view.current] = ",".join(map(str, frame.identity))
        win = Mock(view=view, canvas=SimpleNamespace(frame=frame), pending=False)
        win.app.writing = set()
        win.app.get_windows.return_value = []
        win.editor.ready.return_value = True
        with patch("gallery.edit_ui.confirm", side_effect=lambda *args, **kw: prompts.append(args)):
            trash_current(win)
        self.assertIn(r"02-\xff.png", prompts[0][2])
        self.assertTrue(view.step(1))
        prompts[0][4]()
        win.app.io.submit.assert_not_called()
        self.assertTrue(all(p.is_file() for p in self.files))

    def test_catalogue_scans_reuses_and_marks_the_correct_original(self):
        c = Catalog(self.base/"state"/"catalog.db")
        self.assertEqual(c.scan(self.root, {"png"}).indexed, len(self.files))
        self.assertEqual(c.roots()[0]["path"], str(self.root))
        items = {photo.path: photo for photo in c.query()}
        self.assertEqual(set(items), set(self.files))
        for path in self.files:
            self.assertEqual(c.find(path, identity(path.stat())).id, items[path].id)
            listed, = c.query(name=display_name(path.name))
            self.assertEqual(listed.id, items[path].id)
        c.mark(items[self.files[0]].id, favorite=True)
        self.assertEqual(c.scan(self.root, {"png"}).reused, len(self.files))
        self.assertEqual([x.path for x in c.query(favorite=True)], self.files[:1])
        self.assertEqual(c.probe()[0]["state"], "ready")
        for bad in (b"plain-utf8", b"bad\0path", "", 3):
            with self.assertRaises(CatalogError):
                local_path(bad)

    def test_consent_snapshot_round_trips_exact_filenames_without_utf8_aliases(self):
        view = View(self.files, index=1)
        win = SimpleNamespace(view=view, tabs=[view], saving=False, pending=False, editor=SimpleNamespace(busy=False))
        with patch.dict(os.environ, XDG_STATE_HOME=str(self.base/"state")):
            resume.save(resume.freeze([win]))
            self.assertIn(r"\udcff", resume.path().read_text())
            (tabs, active), = resume.restore()
            self.assertEqual(tabs[active].files, self.files)
            self.assertEqual(tabs[active].index, 1)
            self.assertFalse(tabs[active].blocked)
        for bad in ("/tmp/\udcc3\udca9.png", "/tmp/\ud834.png"):
            with self.assertRaises(resume.Error):
                resume.local(bad)

    def test_same_login_handoff_round_trips_raw_bytes_and_checks_scope(self):
        paths = list(map(str, self.files))
        method, params = request(paths)
        self.assertEqual((method, params.get_type_string()), ("OpenBytes", "(ay)"))
        self.assertEqual(operands(method, params), self.files)
        self.assertEqual(request(["/tmp/山谷.png"])[0], "Open")
        self.assertFalse(valid(["/tmp/\0file.png"]))
        for invalid in ("../x", "//server/test", "/a/../b.png", "", "/"+"x"*4096):
            self.assertIsNone(operands(*request([paths[0], invalid])))
