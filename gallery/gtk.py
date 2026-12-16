"""GTK imports shared by the desktop modules."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_foreign("cairo")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango


def button(icon, text, callback):
    control = Gtk.Button.new_from_icon_name(icon)
    control.add_css_class("flat")
    control.set_tooltip_text(text)
    control.update_property([Gtk.AccessibleProperty.LABEL], [text])
    control.connect("clicked", lambda _: callback())
    return control


def label(text="", **kw):
    control = Gtk.Label(label=text, **kw)
    control.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
    return control


def box(vertical=False, spacing=6, margin=0):
    control = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                      spacing=spacing)
    for side in ("top", "bottom", "start", "end"):
        getattr(control, "set_margin_" + side)(margin)
    return control


def pixbuf(frame):
    return GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(frame.rgba), GdkPixbuf.Colorspace.RGB, True, 8,
        frame.width, frame.height, frame.width * 4)
