"""Exact gray values, transparency, export warnings and source preservation."""
from pathlib import Path
import struct
import tempfile
from unittest import TestCase
import zipfile
import zlib

from PIL import Image, PngImagePlugin, TiffImagePlugin

from gallery.edits import Edit, apply_edits, loss_notes
from gallery.engine import DecodeError, decode
from gallery.inspection import field_groups
from gallery.storage import SaveError, export


# Adjacent inputs with the same high byte distinguish alpha before and after conversion.
VALUES = (0, 1, 255, 256, 257, 1024, 8192, 16384, 32768, 49344, 65000, 65534, 65535)


def chunk(name, body):
    return (struct.pack(">I", len(body))+name+body+struct.pack(">I", zlib.crc32(name+body)))


def png(channels, key=False):
    mode = {1: 0, 2: 4, 3: 2, 4: 6}[channels]
    info = struct.pack(">IIBBBBB", len(VALUES), 1, 16, mode, 0, 0, 0)
    samples = b"\0"+b"".join(struct.pack(">H", value)*channels for value in VALUES)
    trns = chunk(b"tRNS", b"\1\0"*channels) if key else b""
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR", info)+trns
            +chunk(b"IDAT", zlib.compress(samples))+chunk(b"IEND", b""))


class Precision(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def check_pixels(self, frame, *, alpha=False, key=False):
        expected = [(n >> 8,)*3+(n >> 8 if alpha else 0 if key and n == 256 else 255,) for n in VALUES]
        self.assertEqual([frame.pixel(i, 0) for i in range(len(VALUES))], expected)
        self.assertEqual(frame.info["source_bits"], 16)
        self.assertEqual(frame.info["transparent"], alpha or key)

    def test_png_gray_truecolor_and_alpha(self):
        for channels in (1, 2, 3, 4):
            for key in ((False, True) if channels in (1, 3) else (False,)):
                with self.subTest(channels=channels, key=key):
                    path = self.root/(str(channels)+str(key)+".png")
                    path.write_bytes(png(channels, key))
                    frame = decode(path, kind="png")
                    self.check_pixels(frame, alpha=channels in (2, 4), key=key)
                    self.assertNotIn("preview", frame.info)
                    self.assertIn("16 位", str(list(field_groups(frame))))
                    self.assertIn("8 位", "".join(loss_notes(frame, "png")))

    def test_little_and_big_endian_tiff_agree_with_region_and_thumbnail(self):
        for mode, order, name in (("I;16", "<", "little.tif"), ("I;16B", ">", "big.tif")):
            with self.subTest(mode=mode):
                raw = struct.pack(order+str(len(VALUES))+"H", *VALUES)
                path = self.root/name
                Image.frombytes(mode, (len(VALUES), 1), raw).save(path)
                frame = decode(path, kind="tiff")
                self.check_pixels(frame)
                self.assertEqual(decode(path, kind="tiff", region=(0, 0, len(VALUES), 1, 1)).rgba, frame.rgba)
                self.assertEqual(decode(path, kind="tiff", edge=144).rgba, frame.rgba)

    def test_rotated_gray_tiff_and_all_256_display_levels(self):
        raw = struct.pack("<256H", *(i*256+17 for i in range(256)))
        path = self.root/"oriented.tiff"
        tags = TiffImagePlugin.ImageFileDirectory_v2()
        tags[274] = 6
        Image.frombytes("I;16", (32, 8), raw).save(path, tiffinfo=tags)
        frame = decode(path, kind="tiff")
        self.assertEqual((frame.width, frame.height), (8, 32))
        self.assertEqual(frame.info["orientation"], 6)
        for i in range(256):
            self.assertEqual(frame.pixel(7-i//32, i % 32), (i, i, i, 255))

    def test_unsupported_tiff_ranges_do_not_clamp_away_information(self):
        for mode in ("F", "I"):
            with self.subTest(mode=mode):
                path = self.root/(mode+".tif")
                Image.new(mode, (32, 16), 65537).save(path)
                before = path.read_bytes()
                with self.assertRaises(DecodeError) as error:
                    decode(path, kind="tiff")
                self.assertEqual(str(error.exception), "SG-DEPTH")
                self.assertEqual(path.read_bytes(), before)

    def test_edit_copy_keeps_displayed_pixels_but_never_replaces_16_bit_source(self):
        source = self.root/"gray.png"
        source.write_bytes(png(1))
        before = source.read_bytes()
        frame = apply_edits(decode(source, kind="png"), [Edit("rotate", (90,))])
        with self.assertRaises(SaveError) as err:
            export(source, source, frame, replace_source=True)
        self.assertEqual(err.exception.code, "WRITE-DEPTH")
        copy = self.root/"copy.png"
        export(source, copy, frame)
        result = decode(copy, kind="png")
        self.assertEqual(result.rgba, frame.rgba)
        self.assertEqual([result.pixel(0, i)[0] for i in range(len(VALUES))], [v >> 8 for v in VALUES])
        self.assertEqual(source.read_bytes(), before)

    def test_16_bit_grayscale_inside_a_read_only_archive(self):
        source = self.root/"collection.cbz"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("gray.png", png(1, key=True))
        self.check_pixels(decode(source, kind="cbz"), key=True)

    def test_export_without_extended_metadata_still_discloses_dropped_descriptions(self):
        note = PngImagePlugin.PngInfo()
        note.add_text("Description", "test-private-text")
        tiff = TiffImagePlugin.ImageFileDirectory_v2()
        tiff[270] = "test-private-text"
        for kind, params in (("png", dict(pnginfo=note)), ("tiff", dict(tiffinfo=tiff)),
                             ("jpeg", dict(comment=b"test-private-text"))):
            with self.subTest(kind=kind):
                path = self.root/("test."+kind)
                Image.new("RGB", (32, 32), "red").save(path, **params)
                self.assertIn(b"test-private-text", path.read_bytes())
                frame = decode(path, kind=kind, metadata=False)
                self.assertNotIn("test-private-text", str(frame.info))
                self.assertIn("元数据", "".join(loss_notes(frame, "png")))
