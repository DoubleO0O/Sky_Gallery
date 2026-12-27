"""Keep Linux filename bytes intact. Escaped labels are never used for lookup."""
import os


# Quote literal backslashes too, so a literal "\xff" cannot impersonate byte FF.
# Show control and bidi override characters without changing a dialog's layout.
_ESCAPES = {i: f"\\x{i:02x}" for i in (*range(32), 127)}
_ESCAPES.update({9: r"\t", 10: r"\n", 13: r"\r", 92: r"\\"})
_ESCAPES.update({i: f"\\u{i:04x}" for i in (*range(128, 160), 0x61c, 0x200e, 0x200f,
                                            *range(0x2028, 0x202f), *range(0x2066, 0x206a))})
_ESCAPES.update({0xdc00+i: f"\\x{i:02x}" for i in range(128, 256)})


def display_name(path):
    return os.fsdecode(path).translate(_ESCAPES)


def copy_name(source):
    stem = source.stem
    if display_name(stem) != stem or len(os.fsencode(stem)) > 225:
        stem = "图片"
    return stem+" - 编辑.png"
