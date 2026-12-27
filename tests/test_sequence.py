from io import BytesIO
from struct import pack
import unittest

from gallery.codec_sequence import avif_repeats, total_plays


def box(kind, data, wide=False):
    if wide:
        return pack(">I4sQ", 1, kind, len(data) + 16) + data
    return pack(">I4s", 8 + len(data), kind) + data


def track(count, version=1):
    fmt = ">Q" if version else ">I"
    size = 8 if version else 4
    duration = (1 << (8 * size)) - 1 if count < 0 else 600 * (count+1)
    header = box(b"tkhd", bytes([version]) + bytes(11 + size*2) + pack(fmt, duration))
    entry = pack(">II", (version << 24) | int(count != 0), 1) + pack(fmt, 600) + bytes(size+4)
    return box(b"moov", box(b"trak", header + box(b"edts", box(b"elst", entry))), wide=True)


class Sequence(unittest.TestCase):
    def test_repetition_and_file_position(self):
        for version in (0, 1):
            for count in (-1, 0, 2, 9):
                src = BytesIO(box(b"ftyp", b"avis") + track(count, version) + box(b"mdat", b"pixels"))
                src.seek(9)
                self.assertEqual(avif_repeats(src), count)
                self.assertEqual(src.tell(), 9)

    def test_reject_out_of_bounds_boxes(self):
        for data in (track(2)[:-1], bytes(7), box(b"moov", pack(">I4s", 3, b"edts")),
                     box(b"free", b"") * 4097):
            with self.assertRaises(ValueError):
                avif_repeats(BytesIO(data))

    def test_counts_are_format_specific(self):
        for fmt in ("GIF", "PNG", "WEBP", "AVIF"):
            self.assertEqual(total_plays(fmt, None), 1)
            self.assertEqual(total_plays(fmt, -1 if fmt == "AVIF" else 0), 0)
            self.assertEqual(total_plays(fmt, 2), 3 if fmt in ("GIF", "AVIF") else 2)
        self.assertEqual(total_plays("AVIF", 0), 1)
