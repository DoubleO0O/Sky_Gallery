"""An ordinary TIFF page count does not include SubIFDs or Photoshop layers."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from PIL import Image

from gallery.edit_ui import ExportDialog
from gallery.edits import Edit, apply_edits
from gallery.engine import decode
from gallery.storage import SaveError, export, overwrite_issue
from tools.tiff_fixtures import DETAIL, DOCUMENT, MAIN, bigtiff, tiff


class CompoundTIFF(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def check_source(self, path, tag, order):
        raw = path.read_bytes()
        with Image.open(BytesIO(raw)) as main:
            self.assertEqual((main.n_frames, main.size, main.tobytes()), (1, (8, 6), MAIN))
            if tag == 330:
                value = main.tag_v2[tag]
                position = value[0] if isinstance(value, tuple) else value
                # Repoint only the header of an in-memory copy to the independent child IFD.
                child = raw[:4]+struct.pack(order+"I", position)+raw[8:]
                with Image.open(BytesIO(child)) as sub:
                    self.assertEqual((sub.size, sub.tobytes()), ((4, 2), DETAIL))
            else:
                block = main.tag_v2[tag]
                self.assertTrue(block.startswith(DOCUMENT+b"8BIMLayr"))
                start = len(DOCUMENT)+12
                size, count, top, left, bottom, right, channels, channel, length = struct.unpack_from(
                    ">Ih4iHhI", block, start-4)
                self.assertEqual((count, top, left, bottom, right, channels, channel), (1, 0, 0, 2, 4, 1, 0))
                self.assertEqual(block[start+size-length:start+size], b"\0\0"+DETAIL)

    def test_embedded_images_survive_save_as_and_cannot_be_overwritten(self):
        for tag, order, suffix in ((330, "<", "tif"), (330, ">", "tiff"), (37724, ">", "tif")):
            with self.subTest(tag=tag, order=order):
                path = self.root/f"原件-{tag}.{suffix}"
                raw = tiff(tag, order=order)
                path.write_bytes(raw)
                self.check_source(path, tag, order)
                frame = decode(path, kind="tiff", metadata=False)
                self.assertEqual((frame.info["parts"], frame.info["source_bits"]), (1, 8))
                draft = apply_edits(frame, [Edit("rotate", (90,))])
                with self.assertRaises(SaveError) as refused:
                    export(path, path, draft, replace_source=True)
                self.assertEqual(refused.exception.code, "WRITE-TIFF-COMPOUND")
                self.assertEqual(overwrite_issue(path, draft), refused.exception.code)
                self.assertFalse(list(self.root.glob("*.part")))
                dialog = SimpleNamespace(source=path, frame=draft, formats=["tiff"], fmt=Mock(),
                                         name=Mock(), quality=Mock(), notes=Mock(), error=Mock())
                dialog.fmt.get_selected.return_value = 0
                dialog.name.get_text.return_value = "副本.tiff"
                ExportDialog.changed(dialog)
                warning = dialog.notes.set_text.call_args.args[0]
                for word in ("TIFF", "子图", "图层", "不能覆盖", "元数据"):
                    self.assertIn(word, warning)
                copy = path.with_name("副本-"+path.name)
                export(path, copy, draft)
                self.assertEqual(decode(copy).rgba, draft.rgba)
                self.assertEqual(path.read_bytes(), raw)
                self.check_source(path, tag, order)

    def test_plain_tiff_still_allows_confirmed_overwrite(self):
        path = self.root/"普通.tiff"
        path.write_bytes(tiff())
        draft = apply_edits(decode(path), [Edit("rotate", (90,))])
        self.assertIsNone(overwrite_issue(path, draft))
        export(path, path, draft, replace_source=True)
        saved = decode(path)
        self.assertEqual((saved.width, saved.height, saved.rgba), (6, 8, draft.rgba))

    def test_bigtiff_ifd8_and_thumbnail_are_not_overwrite_permissions(self):
        path = self.root/"子图.tif"
        raw = bigtiff(True)
        position, = struct.unpack_from("<Q", raw, 16+8+9*20+12)
        with Image.open(BytesIO(raw[:8]+struct.pack("<Q", position)+raw[16:])) as sub:
            self.assertEqual((sub.size, sub.tobytes()), ((4, 2), DETAIL))
        path.write_bytes(raw)
        frame = decode(path)
        self.assertEqual(frame.info["parts"], 1)
        self.assertEqual(overwrite_issue(path, frame), "WRITE-TIFF-COMPOUND")
        path.write_bytes(bigtiff(False))
        self.assertIsNone(overwrite_issue(path, decode(path)))
        thumb = decode(path, edge=4)
        self.assertNotIn("tiff_single", thumb.info)
        self.assertIsNotNone(overwrite_issue(path, thumb))

    def test_no_implicit_permission_for_an_old_or_untyped_result(self):
        path = self.root/"未核实.tiff"
        path.write_bytes(tiff())
        frame = decode(path)
        info = dict(frame.info)
        info.pop("tiff_single", None)
        for fields in (info, dict(info, tiff_single=1)):
            with self.subTest(single=fields.get("tiff_single")):
                self.assertEqual(overwrite_issue(path, replace(frame, info=fields)), "WRITE-TIFF-COMPOUND")
