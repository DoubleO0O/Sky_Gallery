"""The path in use belongs to the editing tab, independent of foreground focus."""
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase

from gallery.edit_ui import Editor, ExportDialog, protected
from gallery.model import View


class DraftGuards(TestCase):
    def setUp(self):
        self.a, self.b = Path("a.png"), Path("b.png")
        self.owner, self.visible = View([self.a]), View([self.b])
        self.window = SimpleNamespace(tabs=[self.owner, self.visible], view=self.visible,
                                      saving=False, pending=False, editor=SimpleNamespace(rendering=None))
        self.app = SimpleNamespace(writing=set(), get_windows=lambda: [self.window, object()])
        self.window.app = self.app

    def test_a_first_edit_protects_its_owner_after_an_external_open(self):
        self.window.editor.rendering = self.owner
        self.assertTrue(protected(self.app, {self.a}))
        self.assertFalse(protected(self.app, {self.b}))
        self.assertTrue(protected(self.app, {self.a, self.b}, except_view=self.visible))
        self.assertFalse(protected(self.app, {self.a}, except_view=self.owner))
        self.window.editor.rendering = None
        self.assertFalse(protected(self.app, {self.a}))
        self.owner.edit(object())
        self.assertTrue(protected(self.app, {self.a}))
        self.assertFalse(protected(self.app, {self.b}))

    def test_background_copy_reserves_only_its_source(self):
        self.app.writing.add(self.a)
        self.window.saving = True
        self.assertTrue(protected(self.app, {self.a}, except_view=self.owner))
        self.assertFalse(protected(self.app, {self.b}))
        self.assertFalse(protected(self.app, set()))

    def test_editor_requires_the_actual_draft_on_the_canvas(self):
        log = []
        self.window.show_current = lambda: log.append("reload")
        self.window.notify_user = log.append
        self.visible.stamps[self.b] = "1,2,3,4,5"
        self.window.canvas = SimpleNamespace(frame=SimpleNamespace(info={}, identity=(1, 2, 3, 4, 5)))
        editor = SimpleNamespace(host=self.window, busy=False)
        self.visible.edit(object())
        self.visible.preview = SimpleNamespace(info={}, identity=(1, 2, 3, 4, 5))
        self.assertFalse(Editor.ready(editor))
        self.assertEqual(log[0], "reload")
        self.assertIn("草稿", log[1])
        self.window.canvas.frame = self.visible.preview
        self.assertTrue(Editor.ready(editor))

    def test_stale_canvas_is_never_an_edit_or_delete_target(self):
        log = []
        self.window.show_current = lambda: log.append("reload")
        self.window.notify_user = log.append
        self.window.canvas = SimpleNamespace(frame=SimpleNamespace(info={}, identity=(1, 2, 3, 4, 5)))
        editor = SimpleNamespace(host=self.window, busy=False)
        for stamp in (None, "1,2,3,4,6"):
            self.visible.stamps[self.b] = stamp
            self.assertFalse(Editor.ready(editor))
            self.assertEqual(log[-2], "reload")
            self.assertIn("不一致", log[-1])

    def test_open_dialog_cannot_write_a_detached_or_outdated_frame(self):
        for problem in ("closed", "changed", "new-edit", "concurrent-copy"):
            with self.subTest(problem=problem):
                view = View([self.a])
                self.window.tabs = [view]
                log = []
                dialog = SimpleNamespace(host=self.window, view=view, source=self.a, frame=object(),
                                         busy=False, recover=False, error=SimpleNamespace(set_text=log.append))
                if problem == "closed":
                    self.window.tabs.clear()
                elif problem == "changed":
                    view.files = [self.b]
                elif problem == "new-edit":
                    view.edit(object())
                    view.preview = object()
                else:
                    self.app.writing.add(self.a)
                ExportDialog.write(dialog, self.b, False)
                self.assertEqual(len(log), 1)
                self.assertIn("其他窗口" if problem == "concurrent-copy" else "已变化", log[0])
                self.assertFalse(dialog.busy or self.window.saving)
