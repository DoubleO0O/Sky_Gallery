"""Negative controls for the independent JPEG and TIFF receipt reader."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    import journey_receipts
    import record_compounds as reader
    from tiff_fixtures import DETAIL, MAIN, bigtiff, tiff


def png(image):
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


class CompoundReceipts(TestCase):
    def test_missing_and_mixed_installation_rejected_before_reading_any_journey(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp).resolve()
            with self.assertRaisesRegex(ValueError, "missing installed"):
                journey_receipts.receipts(folder, {}, (), (), ())
            # Exercise only the identity comparison in memory. No installed
            # receipt, package or desktop evidence is ever written by this test.
            with patch.object(Path, "is_file", return_value=True), patch.object(
                    journey_receipts, "regular_bytes", return_value=b'{"source":"different","version":"other"}'):
                with self.assertRaisesRegex(ValueError, "different installed"):
                    journey_receipts.receipts(folder, {"source": "expected", "version": "candidate"}, (), (), ())

    def test_event_order_duplicate_screens_and_boolean_exit_code(self):
        for order, shots in ((reader.JPEG_ORDER, reader.JPEG_SHOTS), (reader.TIFF_ORDER, reader.TIFF_SHOTS)):
            events = [{"event": name} for name in order]
            for row in events:
                if row["event"] in shots:
                    row["screenshot"] = sha256(row["event"].encode()).hexdigest()
            events[-1]["status"] = 0
            journey_receipts.ordered(events, order, shots)
            for change in (events[:-1], [*events[:1], events[2], events[1], *events[3:]],
                           [*events[:-1], dict(event="finished", status=False)]):
                with self.assertRaises(ValueError):
                    journey_receipts.ordered(change, order, shots)
            events[order.index(shots[1])]["screenshot"] = events[order.index(shots[0])]["screenshot"]
            with self.assertRaisesRegex(ValueError, "reused"):
                journey_receipts.ordered(events, order, shots)

    def test_xmp_length_and_both_payloads_are_bound_before_decoding(self):
        plain, clip = b"\xff\xd8primary\xff\xd9", b"shared video bytes"

        def photo(offset):
            payload = (b'http://ns.adobe.com/xap/1.0/\0<x:xmpmeta xmlns:x="adobe:ns:meta/">'
                       b'<r:RDF xmlns:r="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                       b'<r:Description xmlns:c="http://ns.google.com/photos/1.0/camera/" c:MicroVideo="1" '
                       b'c:MicroVideoVersion="1" c:MicroVideoOffset="'+str(offset).encode()+b'"/></r:RDF></x:xmpmeta>')
            return plain[:2]+b"\xff\xe1"+struct.pack(">H", len(payload)+2)+payload+plain[2:]+clip

        original = photo(len(clip))
        with patch.object(reader, "frames", return_value="decoded") as decode:
            self.assertEqual(reader.motion_photo(plain, clip, original), "decoded")
            for altered in (photo(len(clip)-1), original.replace(b"primary", b"PRIMARY"),
                            original.replace(b"shared", b"edited"), original+b"trailer",
                            original.replace(b"photos/1.0", b"photos/2.0")):
                with self.assertRaises(ValueError):
                    reader.motion_photo(plain, clip, altered)
            decode.assert_called_once_with(clip)

    def test_decoder_limits_and_five_distinct_frames(self):
        # A structural stub probes the preflight and the decoded-byte contract
        # without making FFmpeg a dependency of the package's unit tests.
        def box(name, data=b""):
            return struct.pack(">I", 8+len(data))+name+data

        dimensions = struct.pack(">HH", 96, 64)
        track = b"trakmp4v"+bytes(24)+dimensions+b"stsz"+bytes(8)+struct.pack(">I", 5)
        clip = box(b"ftyp")+box(b"moov", track)+box(b"free")+box(b"mdat", b"x")
        stride = 96*64*3
        pixels = b"".join(bytes([value])*stride for value in range(5))
        with patch.object(reader.subprocess, "run") as run:
            for invalid in (clip+bytes(65536), clip[:-1], clip.replace(b"mdat", b"junk"),
                            clip.replace(dimensions, struct.pack(">HH", 64, 96))):
                with self.assertRaises(ValueError):
                    reader.frames(invalid)
            run.assert_not_called()
            run.return_value = SimpleNamespace(returncode=0, stdout=pixels)
            self.assertEqual(reader.frames(clip), sha256(pixels).hexdigest())
            args, options = run.call_args.args[0], run.call_args.kwargs
            self.assertEqual(args[args.index("-protocol_whitelist")+1], "pipe")
            self.assertEqual(args[args.index("-frames:v")+1], "6")
            self.assertEqual((options["input"], args[-1]), (clip, "pipe:1"))
            self.assertLessEqual(options["timeout"], 15)
            for status, raw in ((1, pixels), (0, pixels[:-stride]), (0, pixels+bytes(stride)),
                                (0, pixels[:-stride]+bytes(stride))):
                run.return_value = SimpleNamespace(returncode=status, stdout=raw)
                with self.assertRaises(ValueError):
                    reader.frames(clip)

    def test_tiff_sources_require_the_right_attachment_and_orientation(self):
        self.assertIsNone(reader.tiff_detail(tiff(), "plain"))
        cases = (("subifd-ii", tiff(330, order="<")), ("subifd-mm", tiff(330)),
                 ("layers", tiff(37724)), ("ifd8", bigtiff(True)))
        for index, (case, raw) in enumerate(cases):
            with self.subTest(case=case):
                self.assertEqual(reader.tiff_detail(raw, case), sha256(DETAIL).hexdigest())
                for changed in (raw.replace(DETAIL, bytes(8)), raw.replace(MAIN, MAIN[::-1]),
                                cases[index-1][1], raw+b"extra", tiff()):
                    with self.assertRaises(ValueError):
                        reader.tiff_detail(changed, case)

    def test_one_wrong_pixel_or_undisclosed_payload_invalidates_the_copy(self):
        original = Image.frombytes("L", (8, 6), MAIN).convert("RGBA")
        rotated = original.transpose(Image.Transpose.ROTATE_270)
        altered = rotated.copy()
        altered.putpixel((4, 3), (12, 53, 127, 255))
        self.assertEqual(reader.check_copy(png(rotated), rotated)["pixels"], sha256(rotated.tobytes()).hexdigest())
        for output in (png(original), png(altered), png(original.transpose(Image.Transpose.ROTATE_90)),
                       png(rotated)+b"extra", png(rotated)+png(rotated)):
            with self.assertRaises(ValueError):
                reader.check_copy(output, rotated)

    def test_forged_overwrite_status_and_stale_digest_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            rotated = Image.frombytes("L", (8, 6), MAIN).transpose(Image.Transpose.ROTATE_270).convert("RGBA")
            raw = tiff(330, order="<")
            name = reader.TIFFS["subifd-ii"]
            (folder/name).write_bytes(raw)
            (folder/"单张.tiff").write_bytes(tiff())
            for stem in ("单张", "小端子图"):
                (folder/(stem+"-静态副本.png")).write_bytes(png(rotated))
            output = reader.check_copy(png(rotated), rotated)
            control = reader.tiff_record("plain", tiff(), output)
            saved = reader.tiff_record("subifd-ii", raw, output)
            for fields in (dict(overwrite=True), dict(overwrite=0), dict(notes=reader.METADATA),
                           dict(blocked=None), dict(after="0"*64), dict(child_after=None)):
                with self.assertRaisesRegex(ValueError, "wrong TIFF protection"):
                    reader.check_tiffs(folder, {control["event"]: control, saved["event"]: saved | fields})

    def test_control_and_protected_dialog_are_not_interchangeable(self):
        shot = Image.new("RGB", (1920, 1080), (35, 36, 38))
        for i in range(64):
            shot.putpixel((i, 10), (i, i, i))
        shot.paste((40, 85, 119), (730, 350, 1190, 372))
        locked = png(shot)
        shot.paste((174, 21, 28), (750, 650, 850, 680))
        plain = png(shot)
        reader.screen(plain, "save-plain")
        reader.screen(locked, "save-layers")
        for raw, label in ((locked, "save-plain"), (plain, "save-layers"), (locked, "03-copy")):
            with self.assertRaises(ValueError):
                reader.screen(raw, label)
