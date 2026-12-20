"""Generate original TIFF samples without consulting the application or its decoders."""
import struct


MAIN = bytes(range(48))
DETAIL = bytes((212, 188, 147, 120, 98, 76, 64, 59))
DOCUMENT = b"Adobe Photoshop Document Data Block\0"


def layers():
    # Big-endian TIFF ImageSourceData, one hidden grayscale layer with raw samples.
    record = struct.pack(">h4iHhI", 1, 0, 0, 2, 4, 1, 0, len(DETAIL)+2)
    record += b"8BIMnorm\xff\0\x02\0"+struct.pack(">III", 12, 0, 0)+b"\x03Ink"
    data = record+b"\0\0"+DETAIL
    return DOCUMENT+b"8BIMLayr"+struct.pack(">I", len(data))+data+b"\0"*(-len(data) % 4)


def tiff(tag=None, *, order=">"):
    """Two independent grayscale IFDs, or a main IFD with a layer block. No next-page link."""
    def pack(fmt, *values):
        return struct.pack(order+fmt, *values)

    def page(offset, width, height, pixels, extra=None):
        count = 9+int(extra is not None)
        start = offset+2+count*12+4
        entries = bytearray(pack("H", count))
        for key, value in ((256, width), (257, height), (258, 8), (259, 1), (262, 1),
                           (273, start), (277, 1), (278, height), (279, len(pixels))):
            entries += pack("HHI", key, 3, 1)+pack("H", value)+b"\0\0"
        if extra is not None:
            entries += pack("HHII", *extra, start+len(pixels))
        return bytes(entries)+b"\0"*4+pixels

    header = (b"II" if order == "<" else b"MM")+pack("HI", 42, 8)
    if tag == 330:
        # The value points to the other IFD, never to a thumbnail in a metadata blob.
        main = page(8, 8, 6, MAIN, (330, 4, 1))
        return header+main+page(8+len(main), 4, 2, DETAIL)
    if tag == 37724:
        block = layers()
        return header+page(8, 8, 6, MAIN, (37724, 7, len(block)))+block
    return header+page(8, 8, 6, MAIN)


def bigtiff(with_child):
    # Some decoders skip type 18 (IFD8) entirely, including its tag number.
    def page(offset, width, height, pixels, child=False):
        count = 9+int(child)
        start = offset+8+count*20+8
        entries = struct.pack("<Q", count)
        for key, value in ((256, width), (257, height), (258, 8), (259, 1), (262, 1),
                           (273, start), (277, 1), (278, height), (279, len(pixels))):
            entries += struct.pack("<HHQQ", key, 3, 1, value)
        if child:
            entries += struct.pack("<HHQQ", 330, 18, 1, start+len(pixels))
        return entries+b"\0"*8+pixels

    header = struct.pack("<2sHHHQ", b"II", 43, 8, 0, 16)
    main = page(16, 8, 6, MAIN, with_child)
    return header+main+(page(16+len(main), 4, 2, DETAIL) if with_child else b"")
