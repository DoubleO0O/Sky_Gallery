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


def note(text):
    return Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=64)


def confirm(parent, title, text, yes, callback, *, destructive=False, cancel=None):
    dialog = Gtk.Window(title=title, modal=True, transient_for=parent, default_width=420)
    area = box(True, 12, 20)
    dialog.set_child(area)
    heading = note(title)
    heading.add_css_class("title-3")
    area.append(heading)
    details = note(text)
    scroll = Gtk.ScrolledWindow(child=details, propagate_natural_height=True, max_content_height=350)
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    area.append(scroll)
    row = box()
    row.set_halign(Gtk.Align.END)
    area.append(row)
    stop = Gtk.Button(label="返回")
    stop.connect("clicked", lambda _: dialog.close())
    row.append(stop)
    accept = Gtk.Button(label=yes)
    accept.add_css_class("destructive-action" if destructive else "suggested-action")

    def proceed(*_):
        dialog.destroy()
        callback()

    accept.connect("clicked", proceed)
    if cancel:
        dialog.connect("close-request", lambda *_: (cancel(), False)[1])
    row.append(accept)
    dialog.present()
    stop.grab_focus()
    return dialog
