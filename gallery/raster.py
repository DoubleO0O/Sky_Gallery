"""Limited signature hints for browsing. A decoder still has to validate the file."""
FAMILIES = {
    "JPEG": ("jpeg",), "PNG": ("png", "apng"), "BMP": ("bmp",), "GIF": ("gif",),
    "WEBP": ("webp", "webp-motion"), "ICO": ("ico",), "TIFF": ("tiff", "tiff-pages"),
}
BROWSE = frozenset(key for variants in FAMILIES.values() for key in variants)
# Keep AVIF outside the suffix correction policy. Only its still and animated
# readers share a setting boundary, never the other bitmap signatures.
SHARED = {name: pair for name, pair in FAMILIES.items() if len(pair) == 2}
SHARED["AVIF"] = ("avif", "avif-motion")
DISABLED = {"SG-DISABLED-"+key.upper(): key for pair in SHARED.values() for key in pair}


def signature(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "GIF"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "WEBP"
    if data.startswith((b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")):
        return "TIFF"
    if data.startswith(b"BM"):
        return "BMP"
    if data.startswith(b"\x00\x00\x01\x00"):
        return "ICO"
    return None


def variant(fmt, count):
    return FAMILIES[fmt][-1 if count > 1 else 0]


def browse_options(kind, enabled):
    if kind in SHARED["AVIF"] and enabled is not None:
        return {"accepted": tuple(key for key in SHARED["AVIF"] if key in enabled)}
    if kind not in BROWSE or enabled is None:
        return {}
    # Loader options also form a cache key. Keep the selection immutable.
    return {"accepted": tuple(sorted(BROWSE.intersection(enabled)))}
