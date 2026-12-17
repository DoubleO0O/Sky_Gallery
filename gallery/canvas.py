"""GTK drawing area with anchored zoom and independent view transforms."""
import math
import cairo
from .gtk import Gdk, Gtk, pixbuf, on
from .tiles import Tiles


class Canvas(Gtk.DrawingArea):
    def __init__(self, parent):
        super().__init__(hexpand=True, vexpand=True, focusable=True)
        self.parent = parent
        self.update_property([Gtk.AccessibleProperty.LABEL], ["图片画布"])
        self.set_draw_func(self.draw)
        on(self, "resize", self.resized)
        self.frame = self.bitmap = None
        self.tiles = Tiles(self)
        self.pointer = None
        self.temporary = None
        self.pan = (0, 0)
        self.background = "checker"
        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        on(scroll, "scroll", self.scroll)
        self.add_controller(scroll)
        drag = Gtk.GestureDrag.new()
        on(drag, "drag-begin", self.begin_drag)
        on(drag, "drag-update", self.move_drag)
        on(drag, "drag-end", self.end_drag)
        self.edit_drag = False
        self.add_controller(drag)
        motion = Gtk.EventControllerMotion.new()
        on(motion, "motion", self.motion)
        on(motion, "leave", self.leave)
        self.add_controller(motion)
        pinch = Gtk.GestureZoom.new()
        on(pinch, "begin", self.begin_zoom)
        on(pinch, "scale-changed", self.pinch)
        self.add_controller(pinch)
        click = Gtk.GestureClick.new()
        click.set_button(2)
        on(click, "pressed", self.middle_pressed)
        on(click, "released", lambda *_: self.magnify(False))
        on(click, "cancel", lambda *_: self.magnify(False))
        self.add_controller(click)
        inspect = Gtk.GestureClick.new()
        inspect.set_button(1)
        on(inspect, "pressed", self.inspect_pixel)
        self.add_controller(inspect)

    def inspect_pixel(self, _gesture, _count, x, y):
        self.grab_focus()
        if self.frame:
            self.parent.pixel(x, y)

    def display(self, frame):
        self.tiles.clear()
        if self.temporary and frame is not self.frame:
            original, original.zoom, original.dx, original.dy = self.temporary
            self.temporary = None
        self.frame = frame
        self.bitmap = pixbuf(frame) if frame else None
        self.tiles.update()
        self.queue_draw()

    def resized(self, *_):
        if self.frame:
            self.tiles.update()
            self.parent.update_status()

    def detach(self):
        # Native drawing areas can outlive their window. No frame or back
        # reference should survive a confirmed close.
        self.tiles.clear()
        self.tiles = self.parent = self.frame = self.bitmap = self.temporary = None

    def scale(self):
        if not self.frame:
            return 1
        w, h = self.logical_size()
        return self.parent.view.zoom or min(max(1, self.get_width())/w, max(1, self.get_height())/h, 1)

    def logical_size(self):
        return self.frame.info.get("display_size", (self.frame.width, self.frame.height))

    def geometry(self):
        scale = self.scale()
        view = self.parent.view
        w, h = self.logical_size()
        return ((self.get_width()-w*scale)/2+view.dx, (self.get_height()-h*scale)/2+view.dy, scale)

    def draw(self, _area, ctx, _width, _height):
        if not self.bitmap:
            return
        x, y, scale = self.geometry()
        w, h = self.logical_size()
        ctx.save()
        ctx.translate(round(x), round(y))
        ctx.rectangle(0, 0, w*scale, h*scale)
        ctx.clip()
        if self.frame.info.get("alpha"):
            if self.background == "checker":
                for i in range(2):
                    ctx.set_source_rgb(*((0.54 - i*0.12,) * 3))
                    left, top, right, bottom = ctx.clip_extents()
                    for row in range(math.floor(top/12), math.ceil(bottom/12)):
                        for col in range(math.floor(left/12), math.ceil(right/12)):
                            if (row+col) % 2 == i:
                                ctx.rectangle(col*12, row*12, 12, 12)
                    ctx.fill()
            else:
                ctx.set_source_rgb(*((1 if self.background == "white" else 0,) * 3))
                ctx.paint()
        ctx.scale(scale, scale)
        tile = self.tiles.frame
        ctx.save()
        if tile:
            # Exclude the high-resolution rectangle. Painting a translucent
            # tile over its preview would apply alpha twice.
            left, top, width, height, step = tile.info["region"]
            ctx.rectangle(0, 0, w, h)
            ctx.rectangle(left, top, width, height)
            ctx.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
            ctx.clip()
        ctx.scale(w/self.frame.width, h/self.frame.height)
        Gdk.cairo_set_source_pixbuf(ctx, self.bitmap, 0, 0)
        ctx.get_source().set_filter(cairo.FILTER_NEAREST if scale >= 1 else cairo.FILTER_BILINEAR)
        ctx.paint()
        if hasattr(self.parent, "editor"):
            self.parent.editor.preview(ctx, scale)
        ctx.restore()
        if tile:
            ctx.rectangle(left, top, width, height)
            ctx.clip()
            ctx.translate(left, top)
            ctx.scale(width/tile.width, height/tile.height)
            Gdk.cairo_set_source_pixbuf(ctx, self.tiles.bitmap, 0, 0)
            ctx.get_source().set_filter(cairo.FILTER_NEAREST if scale*step >= 1 else cairo.FILTER_BILINEAR)
            ctx.paint()
        ctx.restore()
        if hasattr(self.parent, "painted"):
            self.parent.painted(self.frame)

    def set_zoom(self, target, pointer=None):
        if not self.frame:
            return
        view = self.parent.view
        if target == 0:
            view.fit()
        else:
            target = min(64, max(0.01, target))
            x, y = pointer or (self.get_width()/2, self.get_height()/2)
            ratio = target/self.scale()
            view.dx = (view.dx - x + self.get_width()/2)*ratio + x - self.get_width()/2
            view.dy = (view.dy - y + self.get_height()/2)*ratio + y - self.get_height()/2
            view.zoom = target
        self.changed()

    def changed(self):
        self.tiles.update()
        self.queue_draw()
        self.parent.update_status()

    def scroll(self, _c, _dx, dy):
        if dy and self.frame:
            if self.parent.settings.get("wheel") == "navigate":
                self.parent.navigate(1 if dy > 0 else -1)
            else:
                self.set_zoom(self.scale() * pow(1.2, max(-4, min(4, -dy))), self.pointer)
        return True

    def begin_drag(self, _g, x, y):
        self.grab_focus()
        if self.frame:
            self.start_xy = (x, y)
            self.edit_drag = hasattr(self.parent, "editor") and self.parent.editor.drag_start(x, y)
            self.pan = self.parent.view.dx, self.parent.view.dy

    def move_drag(self, _g, dx, dy):
        if self.edit_drag:
            self.parent.editor.drag_to(self.start_xy[0]+dx, self.start_xy[1]+dy)
            return
        if self.frame:
            view = self.parent.view
            # Fit is a request to centre both panes independently. Once the
            # image moves, preserve the displayed scale and share that pan.
            if not view.zoom and (dx or dy):
                view.zoom = self.scale()
            view.dx = self.pan[0] + dx
            view.dy = self.pan[1] + dy
            self.changed()

    def end_drag(self, _g, dx, dy):
        if self.edit_drag:
            self.edit_drag = False
            self.parent.editor.drag_to(self.start_xy[0]+dx, self.start_xy[1]+dy)
            self.parent.editor.drag_end()

    def motion(self, _c, x, y):
        self.pointer = (x, y)
        if self.frame:
            self.parent.pixel(x, y)

    def leave(self, _c):
        self.pointer = None

    def begin_zoom(self, *_):
        self.initial = self.scale()

    def pinch(self, gesture, factor):
        ok, x, y = gesture.get_bounding_box_center()
        self.set_zoom(self.initial*factor, (x, y) if ok else None)

    def middle_pressed(self, _gesture, _count, x, y):
        # A pointer grab can send leave before pressed. The gesture retains
        # the exact position even if the hover controller has lost it.
        self.magnify(True, (x, y))

    def magnify(self, enabled, point=None):
        if not self.frame:
            return
        view = self.parent.view
        if enabled and self.temporary is None:
            self.temporary = (view, view.zoom, view.dx, view.dy)
            self.set_zoom(max(1, self.scale()*2), point if point is not None else self.pointer)
        elif not enabled and self.temporary:
            original, original.zoom, original.dx, original.dy = self.temporary
            self.temporary = None
            self.changed()
