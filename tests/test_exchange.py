from concurrent.futures import Future
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from gallery import exchange, harbor_observer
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

    def test_harbor_labels_are_matched_forward_without_interpreting_escape_text_as_a_path(self):
        # Each right hand side is what the Harbor search row shows, not a URI.
        names = [("picked\n.png", r"picked\n.png"), (r"picked\n.png", r"picked\\n.png"),
                 (os.fsdecode(b"picked\xff.png"), r"picked\xFF.png"),
                 (r"picked\xFF.png", r"picked\\xFF.png"), ("picked�.png", "picked�.png"),
                 ("a\u202e\u200b\ufeff.png", r"a\u{202E}\u{200B}\u{FEFF}.png"),
                 ("a\t\r\x01\x7f\x85.png", r"a\t\r\u{1}\u{7F}\u{85}.png"),
                 ("👩‍💻.png", "👩‍💻.png")]
        folders = [("dir\n", r"dir\n"), (r"dir\n", r"dir\\n"), (os.fsdecode(b"dir\xfe"), r"dir\xFE")]
        paths, labels = [], []
        for folder, shown in folders:
            parent = self.root / folder
            parent.mkdir()
            for name, label in names:
                path = parent / name
                path.write_bytes(bytes([len(paths)]))
                paths.append(path)
                labels.append((str(self.root / shown), label))
        view = exchange.prepare(paths).view()
        scope = exchange.FollowScope(view)
        self.assertEqual(len(scope.positions), len(paths))
        for i, (parent, label) in enumerate(labels):
            code = harbor_observer.selection_code(scope.salt, parent, label)
            index = scope.receive(view, i+1, code)
            self.assertEqual(index, i)
            self.assertEqual(view.files[index].read_bytes(), bytes([i]))
        # A selected name outside the explicit allowlist must not resolve to
        # its literal escape twin inside it, even with no collision in the list.
        literal = exchange.prepare([paths[1]]).view()
        single = exchange.FollowScope(literal)
        self.assertIsNone(single.receive(literal, 1, harbor_observer.selection_code(single.salt, *labels[0])))

    def test_harbor_receipts_reject_noncanonical_labels_and_do_not_collapse_folders(self):
        for parent, name in (("", "a"), ("//tmp", "a"), ("/a/../b", "file"), ("/tmp/.", "a"),
                             ("/tmp/", "photo"), ("/tmp", ""), ("/tmp", "a/b"), ("/tmp", ".."),
                             ("/tmp", "a\0b"), ("/tmp", "a\nb"), ("/tmp", "x"*2048)):
            with self.subTest(parent=parent, name=name), self.assertRaises(ValueError):
                harbor_observer.selection_code(b"x"*32, parent, name)
        self.assertNotEqual(harbor_observer.selection_code(b"x"*32, "/a", "bc"),
                            harbor_observer.selection_code(b"x"*32, "/ab", "c"))

    def test_local_clipboard_preserves_escaped_linux_bytes_without_permitting_malformed_uris(self):
        invalid = self.root / os.fsdecode(b"photo-\xff\xf0.png")
        literal = self.root / r"photo-\xFF\xF0.png"
        replacement = self.root / "photo-��.png"
        paths = [invalid, literal, replacement]
        for i, path in enumerate(paths):
            path.write_bytes(bytes([i]))
        uris = b"\r\n".join(p.as_uri().encode() for p in paths)
        for copied in (True, False):
            data = (b"copy\n" if copied else b"") + uris
            parsed = exchange.parse_list(data, copied=copied, local_bytes=True)
            self.assertEqual(exchange.prepare(parsed).files, paths)
            self.assertEqual([p.read_bytes() for p in parsed], [b"\0", b"\1", b"\2"])
        for bad in (b"%", b"%1", b"%FG", b"%2fescape", b"%00", b"%2e%2e/new", b"\xff", b"raw\nname"):
            with self.subTest(bad=bad), self.assertRaises(exchange.ListError):
                exchange.parse_list(uris + b"\nfile:///tmp/" + bad + b".png", local_bytes=True)

    def test_follow_ignores_duplicate_entries_and_cancelled_preparation(self):
        view = exchange.prepare(self.files).view()
        view.files.append(view.files[0])
        scope = exchange.FollowScope(view)
        self.assertIsNone(scope.receive(view, 1, scope.identifier(view.files[0])))
        self.assertEqual(scope.receive(view, 2, scope.identifier(view.files[1])), 1)
        stop = threading.Event()
        stop.set()
        with self.assertRaises(exchange.ListError):
            exchange.FollowScope(view, cancel=stop)

    def test_only_an_unchanged_confirmed_tab_can_attach_the_observer(self):
        from gallery.desktop import Desktop

        self.enterContext(patch("gallery.desktop.GLib.idle_add", side_effect=lambda f, *args: f(*args)))
        consent = self.enterContext(patch("gallery.desktop.confirm"))
        for action in ("changed-before", "changed-after", "edited", "stop", "another-tab", "ready"):
            with self.subTest(action=action):
                view = exchange.prepare(self.files).view()
                win = Mock(view=view, load_number=3, alive=True, saving=False)
                win.editor.busy = False
                result = Future()
                win.app.io.submit.return_value = result
                desktop = Desktop(win)
                desktop.attach = Mock()
                desktop.toggle_follow()
                if action == "changed-before":
                    view.revision += 1
                consent.call_args.args[-1]()
                if action == "changed-before":
                    win.app.io.submit.assert_not_called()
                    continue
                win.app.io.submit.assert_called_once()
                work, cancel, progress = win.app.io.submit.call_args.args
                scope = work(cancel, progress)
                if action == "stop":
                    desktop.toggle_follow()
                    self.assertTrue(cancel.is_set())
                elif action == "changed-after":
                    view.revision += 1
                elif action == "another-tab":
                    win.view = exchange.prepare(self.files).view()
                elif action == "edited":
                    view.edit(object())
                result.set_result(scope)
                if action == "ready":
                    desktop.attach.assert_called_once_with(view, scope)
                else:
                    desktop.attach.assert_not_called()
