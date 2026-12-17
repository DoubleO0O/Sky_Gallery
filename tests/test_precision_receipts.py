"""Independent controls for screen alignment, both file byte orders and export quality."""
from hashlib import sha256
from pathlib import Path
import struct
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

from PIL import Image, PngImagePlugin

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]/"tools"), *sys.path]):
    from record_precision import LABEL, check_copy, check_ramp, digest, screen


class PrecisionReceipts(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.raw = [i*256+d for i in range(256) for d in (0, 255)]
        self.ramp = Image.frombytes("L", (512, 256), bytes(i//2 for i in range(512))*256)

    def test_one_displaced_screen_row_is_not_a_continuous_image(self):
        path = self.folder/"shot.png"
        image = Image.new("RGB", (720, 640), "blue")
        image.paste(self.ramp, (34, 50))
        image.save(path)
        screen(path, image.size)
        image.transpose(Image.Transpose.ROTATE_270).save(path)
        screen(path, image.size[::-1], rotated=True)
        image.paste(self.ramp.crop((0, 0, 512, 1)), (35, 77))
        image.save(path)
        with self.assertRaises(ValueError):
            screen(path, image.size)

    def test_both_bytes_of_each_source_sample_are_required(self):
        path = self.folder/"ramp.tif"
        for index, mode, order in ((1, "I;16", "<"), (2, "I;16B", ">")):
            def save(values):
                Image.frombytes(mode, (512, 256), struct.pack(order+"512H", *values)*256).save(path)
            save(self.raw)
            check_ramp(path, index)
            with self.assertRaises(ValueError):
                check_ramp(path, 3-index)
            save([1, *self.raw[1:]])
            with self.assertRaises(ValueError):
                check_ramp(path, index)

    def test_protect_original_and_recompute_copy_pixels(self):
        path = self.folder/"rotated.png"
        source = self.folder/"original.png"
        Image.frombytes("I;16", (512, 256), struct.pack("<512H", *self.raw)*256).save(source)
        image = self.ramp.transpose(Image.Transpose.ROTATE_270).convert("RGBA")
        image.save(path)
        entry = dict(source=digest(source), output=digest(path), overwrite=False,
                     notes="原图为 16 位，仅另存 8 位，不能覆盖，不会复制文字说明等元数据",
                     pixels=sha256(image.tobytes()).hexdigest())
        check_copy(path, entry, source, True)
        for changes in (dict(overwrite=True), dict(notes="文字说明等元数据"), dict(notes="16 位 8 位 不能覆盖")):
            with self.assertRaises(ValueError):
                check_copy(path, entry | changes, source, True)
        image.putpixel((5, 400), (199, 199, 199, 255))
        image.save(path)
        entry.update(output=digest(path), pixels=sha256(image.tobytes()).hexdigest())
        with self.assertRaises(ValueError):
            check_copy(path, entry, source, True)

    def test_stray_bytes_do_not_count_as_a_text_tag(self):
        source, path = self.folder/"label.png", self.folder/"copy.png"
        meta = PngImagePlugin.PngInfo()
        meta.add_text("Description", LABEL.decode())
        image = Image.new("RGBA", (128, 80), (153, 31, 92, 255))
        image.save(source, pnginfo=meta)
        image.save(path)
        entry = dict(source=digest(source), output=digest(path), overwrite=True, notes="元数据及文字说明",
                     pixels=sha256(image.tobytes()).hexdigest())
        check_copy(path, entry, source, False)
        source.write_bytes(path.read_bytes()+LABEL)
        with self.assertRaises(ValueError):
            check_copy(path, entry | dict(source=digest(source)), source, False)
