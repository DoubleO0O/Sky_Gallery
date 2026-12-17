"""One cancellable high-resolution viewport per canvas."""
from .engine import ERRORS
from .gtk import GLib, pixbuf
from .regions import visible_region


class Tiles:
    def __init__(self, canvas):
        self.canvas = canvas
        self.win = getattr(canvas.parent, "host", canvas.parent)
        self.timer = 0
        self.request = None
        self.frame = self.bitmap = None

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.request is not None:
            self.win.loader.stop(self)
            self.request = None

    def clear(self):
        self.stop()
        if self.frame:
            self.frame = self.bitmap = None
            self.canvas.queue_draw()

    def update(self):
        canvas = self.canvas
        overview = canvas.frame
        if not self.win.alive or not overview or not overview.info.get("tiled"):
            return
        region = visible_region(canvas.logical_size(), (overview.width, overview.height),
                                (canvas.get_width(), canvas.get_height()), canvas.geometry())
        if region is None:
            self.clear()
            return
        if self.request == region:
            return
        self.stop()
        if self.frame and tuple(self.frame.info["region"]) == region:
            return
        self.request = region
        self.timer = GLib.timeout_add(85, self.load, overview, region)

    def load(self, overview, region):
        self.timer = 0
        view = self.canvas.parent.view
        win = self.win
        if not win.alive or self.canvas.frame is not overview or not view:
            return GLib.SOURCE_REMOVE
        source, part = view.current, view.part
        options = win.decode_options(source)
        options.update(color=view.convert_color, metadata=False, region=region)

        def ready(frame, error, _hit):
            if (not win.alive or self.canvas.frame is not overview or self.request != region
                    or self.canvas.parent.view is not view or (view.current, view.part) != (source, part)):
                return
            self.request = None
            if frame and (frame.identity != overview.identity
                          or frame.info.get("display_size") != overview.info["display_size"]
                          or frame.info["part"] != part):
                error = "SG-CHANGED"
            if error:
                self.clear()
                win.notify_user("已保留大图概览 · " + ERRORS.get(error, "无法载入局部细节"))
                return
            self.frame, self.bitmap = frame, pixbuf(frame)
            self.canvas.queue_draw()
            if self.canvas.pointer:
                win.pixel(*self.canvas.pointer, self.canvas)

        win.loader.load(self, source, ready, part, **options)
        return GLib.SOURCE_REMOVE

    def pixel(self, x, y):
        if self.frame:
            left, top, w, h, step = self.frame.info["region"]
            if step == 1 and left <= x < left+w and top <= y < top+h:
                return self.frame.pixel(x-left, y-top)
        return None
