"""Validated layout preferences. Do not trust values from an older settings file."""
TOOLBAR = ("open", "previous", "next", "out", "in", "fit", "rotate", "full", "edit", "info",
           "favorite", "trash")
CHOICES = {"mode": ("replace", "window", "tab"), "wheel": ("zoom", "navigate"),
           "theme": ("dark", "light"), "density": ("normal", "compact"),
           "background": ("checker", "white", "black")}
NUMBERS = {"side_width": (235, 720), "library_width": (238, 650), "strip_height": (65, 360),
           "slide_seconds": (1, 300), "window_width": (360, 8192), "window_height": (260, 8192)}
FLAGS = ("status", "information", "thumbnails", "library_visible", "animate", "histogram", "videos")


def normalize_order(values):
    order = []
    for name in values if isinstance(values, (tuple, list)) else []:
        if name in TOOLBAR and name not in order:
            order.append(name)
    return order + [name for name in TOOLBAR if name not in order]


def visible_tools(order, width, compact):
    reserved = 275 if width >= 600 else 175
    return order[:max(1, (width-reserved)//(40 if compact else 48))]


def clamp_layout(raw):
    if not isinstance(raw, dict):
        return {}
    prefs = dict(raw)
    for key, values in CHOICES.items():
        if prefs.get(key) not in values:
            prefs.pop(key, None)
    for key, (low, high) in NUMBERS.items():
        value = prefs.get(key)
        if type(value) is not int or not low <= value <= high:
            prefs.pop(key, None)
    for key in FLAGS:
        if type(prefs.get(key)) is not bool:
            prefs.pop(key, None)
    if "toolbar" in prefs:
        prefs["toolbar"] = normalize_order(prefs["toolbar"])

    def names(items):
        return [n for n in items if isinstance(n, str)] if isinstance(items, list) else []
    for key in ("formats", "features"):
        if key in prefs:
            prefs[key] = names(prefs[key])
    if "previous_formats" in prefs:
        saved = prefs["previous_formats"]
        prefs["previous_formats"] = {k: names(v) for k, v in saved.items()} if isinstance(saved, dict) else {}
    return prefs
