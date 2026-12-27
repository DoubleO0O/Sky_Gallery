"""A decodable JPEG can also be the container for a video or another image."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from PIL import Image

from gallery.edits import Edit, apply_edits
from gallery.edit_ui import ExportDialog
from gallery.engine import decode
from gallery.storage import SaveError, export, overwrite_issue


def jpeg(progressive=False, size=(81, 49)):
    buf = BytesIO()
    image = Image.new("RGB", size, (20, 120, 175))
    image.paste((255, 50, 6), (0, 0, 8, 9))
    image.save(buf, "JPEG", progressive=progressive)
    return buf.getvalue()


def app1(payload):
    return b"\xff\xe1"+struct.pack(">H", len(payload)+2)+payload


def thumbnail():
    # TIFF IFD0 points to IFD1, which holds JPEGInterchangeFormat and its size.
    small = jpeg(size=(16, 12))
    fields = struct.pack("<HHIIHHII", 513, 4, 1, 44, 514, 4, 1, len(small))
    return app1(b"Exif\0\0II*\0"+struct.pack("<IHIH", 8, 0, 14, 2)+fields+b"\0"*4+small)


class CompoundJPEG(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name)/"动态照片.jpg"

    def protected(self, data, *, metadata=False):
        self.source.write_bytes(data)
        image = decode(self.source, kind="jpeg", metadata=metadata)
        self.assertEqual((image.width, image.height, image.info["parts"]), (81, 49, 1))
        draft = apply_edits(image, [Edit("rotate", (90,))])
        with self.assertRaises(SaveError) as err:
            export(self.source, self.source, draft, replace_source=True)
        self.assertEqual(err.exception.code, "WRITE-COMPOUND")
        self.assertEqual(overwrite_issue(self.source, draft), "WRITE-COMPOUND")
        self.assertEqual(self.source.read_bytes(), data)
        self.assertFalse(list(self.source.parent.glob("*.part")))
        return draft

    def test_motion_photo_is_viewable_and_can_be_saved_as_a_still_copy(self):
        # MP4 box header and sample bytes. Recognition must not require a video decoder.
        trailer = b"\0\0\0\x14ftypisom\0\0\0\0isom\0\0\0\x0cmdat1234"
        xmp = app1(b'http://ns.adobe.com/xap/1.0/\0<x:xmpmeta xmlns:x="adobe:ns:meta/">'
                   b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                   b'<rdf:Description xmlns:GCamera="http://ns.google.com/photos/1.0/camera/" '
                   b'GCamera:MicroVideo="1" GCamera:MicroVideoOffset="32"/></rdf:RDF></x:xmpmeta>')
        photo = jpeg()
        data = photo[:2]+xmp+photo[2:]+trailer
        for extended in (False, True):
            with self.subTest(metadata=extended):
                draft = self.protected(data, metadata=extended)
                dialog = SimpleNamespace(source=self.source, frame=draft, formats=["png"], fmt=Mock(),
                                         name=Mock(), quality=Mock(), notes=Mock(), error=Mock())
                dialog.fmt.get_selected.return_value = 0
                dialog.name.get_text.return_value = "副本.png"
                ExportDialog.changed(dialog)
                warning = dialog.notes.set_text.call_args.args[0]
                for word in ("视频", "不能覆盖", "元数据"):
                    self.assertIn(word, warning)
                copy = self.source.with_name(f"导出-{extended}.png")
                export(self.source, copy, draft)
                self.assertEqual(decode(copy).rgba, draft.rgba)
                self.assertEqual(self.source.read_bytes(), data)

    def test_no_guessing_from_last_two_bytes_or_one_block_of_padding(self):
        for tail in (jpeg(), b"unknown\xff\xd9", b"\0"*300_000+b"\x01"):
            with self.subTest(length=len(tail)):
                self.protected(jpeg(progressive=True)+tail)

    def test_marker_straddling_a_scan_read_is_not_lost(self):
        data = jpeg()
        sos = data.index(b"\xff\xda")+2
        start = sos+int.from_bytes(data[sos:sos+2], "big")
        # JPEG permits fill FF bytes immediately before the EOI marker.
        fill = b"\xff"*(start+128*1024-1-(len(data)-2))
        data = data[:-2]+fill+data[-2:]
        self.source.write_bytes(data)
        self.assertIsNone(overwrite_issue(self.source, decode(self.source)))
        self.protected(data+b"second payload\xff\xd9")

    def test_thumbnails_and_fast_previews_do_not_scan_or_authorize_overwrite(self):
        self.source.write_bytes(jpeg(size=(2048, 96)))
        for options in (dict(edge=80), dict(quick=True)):
            with self.subTest(options=options):
                image = decode(self.source, kind="jpeg", **options)
                self.assertNotIn("jpeg_single", image.info)
                self.assertIsNotNone(overwrite_issue(self.source, image))

    def test_plain_and_progressive_with_embedded_thumbnail_and_padding_are_replaceable(self):
        for progressive in (False, True):
            with self.subTest(progressive=progressive):
                photo = jpeg(progressive)
                self.source.write_bytes(photo[:2]+thumbnail()+photo[2:]+b"\0\xff"*20)
                draft = apply_edits(decode(self.source, kind="jpeg"), [Edit("rotate", (90,))])
                self.assertIsNone(overwrite_issue(self.source, draft))
                export(self.source, self.source, draft, replace_source=True)
                saved = decode(self.source)
                self.assertEqual((saved.width, saved.height), (49, 81))

    def test_missing_or_invalid_worker_result_does_not_authorize_replacement(self):
        self.source.write_bytes(jpeg())
        image = decode(self.source)
        info = dict(image.info)
        info.pop("jpeg_single", None)
        for fields in (info, dict(info, jpeg_single=1)):
            with self.subTest(fields=fields), self.assertRaises(SaveError):
                export(self.source, self.source, replace(image, info=fields), replace_source=True)
