import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from gallery import exchange
from gallery.engine import Frame, identity
from gallery.model import View


class FileExchange(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.files = []
        for index in range(20):
            p = self.root / f"卷 {index % 2}" / f"-图#{index} '%.jpg"
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(bytes([index]))
            self.files.append(p)

    def test_uri_scope_order_and_anchor(self):
        body = ("# desktop\r\n" + "\r\n".join(p.as_uri() for p in self.files) + "\r\n").encode()
        self.assertEqual(exchange.parse_list(body), self.files)
        self.assertEqual(exchange.parse_list(b"copy\n" + body, copied=True), self.files)
        selection = exchange.prepare(self.files, self.files[6])
        self.assertEqual(selection.index, 6)
        self.assertEqual(selection.files, self.files)
        first = selection.view()
        self.assertNotEqual(first.session, selection.view().session)
        self.assertEqual(first.current, self.files[6])
        self.assertTrue(first.step(1))
        self.assertEqual(first.current, self.files[7])
        self.assertTrue(first.step(-1))
        self.assertFalse(first.step(-7))
        self.assertEqual(first.current, self.files[6])

    def test_refuse_ambiguous_and_remote_lists_without_partial_import(self):
        one = self.files[0].as_uri().encode() + b"\n"
        for tail in (b"https://example.invalid/x.png", b"file://other/x.png", b"file:///tmp/a%00.png",
                     b"file:///tmp/%2E%2E/a.png", b"file:///tmp/%2fa.png", b"file:///bad%xx.png",
                     b"file:relative", b"file:////remote/image.jpg", b"file:///tmp/a.png?x",
                     b"file:///tmp/unescaped#x.jpg", b"file:///bad%f0.png", b"/tmp/a.png", b"\xff"):
            with self.subTest(tail=tail), self.assertRaises(exchange.ListError):
                exchange.parse_list(one + tail)
        with self.assertRaises(exchange.ListError):
            exchange.parse_list(b"move\n" + one, copied=True)
        with self.assertRaises(exchange.ListError):
            exchange.parse_list(one*(exchange.MAX_FILES+1))
        with self.assertRaises(exchange.ListError):
            exchange.parse_list(b"#"*(exchange.MAX_BYTES+1))

    def test_drop_skips_video_and_preserves_unique_images(self):
        path = self.files[0]
        selected = exchange.prepare([path, path, self.root/"video.mp4", self.files[1]])
        self.assertEqual(selected.files, self.files[:2])
        self.assertEqual(selected.skipped, 2)
        with self.assertRaises(exchange.ListError):
            exchange.prepare([self.root/"video.mp4"])
        with self.assertRaises(exchange.ListError):
            exchange.prepare([Path("relative.jpg")])

    def test_changed_missing_and_aliases_are_not_authorized(self):
        file = self.files[4]
        imported = exchange.prepare(self.files)
        old = imported.stamps[file]
        self.assertTrue(exchange.same_file(file, old))
        other = file.with_suffix(".new")
        other.write_bytes(file.read_bytes())
        os.replace(other, file)
        self.assertFalse(exchange.same_file(file, old))
        file.unlink()
        self.assertFalse(exchange.same_file(file, old))
        file.symlink_to(self.files[2])
        with self.assertRaises(exchange.ListError):
            exchange.prepare([file])
        pipe = self.root/"pipe.png"
        os.mkfifo(pipe)
        with self.assertRaises(exchange.ListError):
            exchange.prepare([pipe])

    def test_sort_in_worker_preserves_ties_and_unknown_dates(self):
        imported = exchange.prepare(self.files[:4], self.files[2])
        values = ["", "2023:01:01 01:30:00", "2026:06:01 10:00:00", "2023:01:01 01:30:00"]

        def decode(path, **kw):
            meta = {"DateTimeOriginal": values[self.files.index(path)]}
            return Frame(1, 1, b"xxxx", {"meta": meta}, identity(path.stat()))

        with patch.object(exchange, "decode", side_effect=decode):
            ordered = exchange.by_capture(imported, {"jpeg"}, threading.Event())
        self.assertEqual(ordered.files, [self.files[i] for i in (2, 1, 3, 0)])
        self.assertEqual(ordered.index, 0)
        self.assertEqual(ordered.undated, 1)
        self.assertEqual(imported.files, self.files[:4])
        self.assertEqual(ordered.stamps, imported.stamps)

    def test_selection_receipt_is_bound_to_view_and_scope(self):
        view = exchange.prepare(self.files).view()
        watch = exchange.FollowScope(view)
        ident = watch.identifier(self.files[7])
        self.assertEqual(watch.receive(view, 7, ident), 7)
        self.assertIsNone(watch.receive(view, 7, ident))
        self.assertIsNone(watch.receive(view, 5, ident))
        self.assertIsNone(watch.receive(view, 8, watch.identifier(self.root/"else.jpg")))
        self.assertIsNone(watch.receive(View(self.files), 9, ident))
        view.revision += 1
        self.assertIsNone(watch.receive(view, 10, ident))
        self.assertNotEqual(watch.identifier(self.files[0]), exchange.FollowScope(view).identifier(self.files[0]))
