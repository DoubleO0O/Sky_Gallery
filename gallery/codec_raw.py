"""Minimal typed binding to LibRaw's stable public C functions inside the worker."""
import ctypes as C
from io import BytesIO

from PIL import Image


class RawError(Exception):
    pass


class Processed(C.Structure):
    _fields_ = [("type", C.c_int), ("height", C.c_ushort), ("width", C.c_ushort),
                ("colors", C.c_ushort), ("bits", C.c_ushort), ("size", C.c_uint),
                ("data", C.c_ubyte*1)]


def raw_image(preview):
    library = C.CDLL("libraw.so")
    ptr = C.c_void_p

    def api(name, result, *types):
        func = getattr(library, "libraw_" + name)
        func.restype = result
        func.argtypes = list(types)
        return func

    def checked(result, code="SG-DECODE"):
        if result:
            raise RawError(code)

    ctx = api("init", ptr, C.c_uint)(0)
    if not ctx:
        raise RawError("SG-LIMIT")
    memory = None
    try:
        checked(api("open_file", C.c_int, ptr, C.c_char_p)(ctx, b"/proc/self/fd/0"))
        sensor = [api("get_raw_" + k, C.c_int, ptr)(ctx) for k in ("width", "height")]
        if min(sensor) <= 0 or sensor[0]*sensor[1] > 160_000_000:
            raise RawError("SG-LIMIT")
        if preview:
            checked(api("unpack_thumb", C.c_int, ptr)(ctx), "SG-PREVIEW")
            command = "dcraw_make_mem_thumb"
        else:
            if sensor[0]*sensor[1] > 42_000_000:
                raise RawError("SG-LIMIT")
            api("set_output_bps", None, ptr, C.c_int)(ctx, 8)
            api("set_output_color", None, ptr, C.c_int)(ctx, 1)
            checked(api("unpack", C.c_int, ptr)(ctx))
            checked(api("dcraw_process", C.c_int, ptr)(ctx))
            command = "dcraw_make_mem_image"
        error = C.c_int()
        memory = api(command, C.POINTER(Processed), ptr, C.POINTER(C.c_int))(ctx, C.byref(error))
        if error.value or not memory:
            raise RawError("SG-PREVIEW" if preview else "SG-DECODE")
        image = memory.contents
        if not 0 < image.size <= 160_000_000:
            raise RawError("SG-LIMIT")
        data = C.string_at(C.addressof(image) + Processed.data.offset, image.size)
        if image.type == 1 and preview:
            with Image.open(BytesIO(data), formats=("JPEG",)) as thumb:
                result = thumb.convert("RGB")
        elif (image.type == 2 and image.bits == 8 and image.colors in (1, 3) and
              image.size == image.width*image.height*image.colors):
            result = Image.frombytes("RGB" if image.colors == 3 else "L", (image.width, image.height), data)
        else:
            raise RawError("SG-PREVIEW" if preview else "SG-DECODE")
        return result, sensor
    finally:
        if memory:
            api("dcraw_clear_mem", None, C.POINTER(Processed))(memory)
        api("close", None, ptr)(ctx)
