"""Read AVIF repetition metadata without decoding every frame a second time.

Pillow reports timestamps but not the ISO BMFF track edit list. Track duration
and edit length share the movie timebase. The reader only visits the three
necessary container levels and never loads a media payload into memory.
"""
from struct import unpack


def _boxes(stream, start, end, budget):
    at = start
    while at < end:
        budget[0] -= 1
        if budget[0] < 0 or at + 8 > end:
            raise ValueError("invalid box count or header")
        stream.seek(at)
        size, kind = unpack(">I4s", stream.read(8))
        header = 8
        if size == 1:
            if at + 16 > end:
                raise ValueError("short large box")
            size, = unpack(">Q", stream.read(8))
            header = 16
        elif size == 0:
            size = end - at
        if size < header or at + size > end:
            raise ValueError("box outside container")
        yield kind, at + header, at + size
        at += size


def _field(stream, pos, end, size):
    if pos + size > end:
        raise ValueError("short field")
    stream.seek(pos)
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("short file")
    return int.from_bytes(data, "big")


def _track(stream, start, end, budget):
    length = segment = flags = None
    for kind, data, stop in _boxes(stream, start, end, budget):
        if kind == b"tkhd":
            version = _field(stream, data, stop, 1)
            if version not in (0, 1):
                return None
            size = 8 if version else 4
            length = _field(stream, data + 12 + 2*size, stop, size)
            if length == (1 << (size*8)) - 1:
                length = -1
        elif kind == b"edts":
            for name, edit, limit in _boxes(stream, data, stop, budget):
                if name != b"elst":
                    continue
                version = _field(stream, edit, limit, 1)
                flags = _field(stream, edit + 1, limit, 3)
                if version not in (0, 1) or _field(stream, edit + 4, limit, 4) != 1:
                    return None
                segment = _field(stream, edit + 8, limit, 8 if version else 4)
    if length is None or not segment:
        return None
    if not flags & 1:
        return 0
    if length == -1:
        return -1
    return max(0, (length - 1) // segment)


def avif_repeats(stream):
    """Return additional plays, -1 for infinite, or None when unspecified."""
    initial = stream.tell()
    budget = [4096]
    try:
        for kind, start, end in _boxes(stream, 0, stream.seek(0, 2), budget):
            if kind != b"moov":
                continue
            for child, data, stop in _boxes(stream, start, end, budget):
                if child == b"trak":
                    result = _track(stream, data, stop, budget)
                    if result is not None:
                        return result
        return None
    finally:
        stream.seek(initial)


def total_plays(fmt, loop):
    """PNG/WebP store play counts, GIF and AVIF store additional plays."""
    if loop is None:
        return 1
    if fmt == "AVIF":
        return 0 if loop == -1 else loop + 1
    if loop == 0:
        return 0
    return loop + 1 if fmt == "GIF" else loop
