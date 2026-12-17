"""Bind a transfer to a living connection and an OS login, never to a PID alone."""
from contextlib import contextmanager
import os
import select

from gi.repository import Gio, GLib


DBUS = "org.freedesktop.DBus"
DAEMON = "/org/freedesktop/DBus"
NO_START = Gio.DBusCallFlags.NO_AUTO_START
ERRORS = (GLib.Error, OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError)


def query(bus, action, name, result="(s)"):
    return bus.call_sync(DBUS, DAEMON, DBUS, action, GLib.Variant("(s)", (name,)),
                         GLib.VariantType.new(result), NO_START, 1200, None).unpack()[0]


def login(pid):
    system = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    return system.call_sync("org.freedesktop.login1", "/org/freedesktop/login1",
                            "org.freedesktop.login1.Manager", "GetSessionByPID",
                            GLib.Variant("(u)", (pid,)), GLib.VariantType.new("(o)"),
                            NO_START, 1200, None).unpack()[0]


def credentials(bus, owner):
    reply, descriptors = bus.call_with_unix_fd_list_sync(
        DBUS, DAEMON, DBUS, "GetConnectionCredentials", GLib.Variant("(s)", (owner,)),
        GLib.VariantType.new("(a{sv})"), NO_START, 1200, None, None)
    fields = reply.unpack()[0]
    index = fields.get("ProcessFD")
    # The bus obtained this handle at connect time. Reopening the numeric
    # PID after a disconnect could identify an unrelated, later process.
    if (fields.get("UnixUserID") != os.getuid() or not descriptors or type(index) is not int
            or not 0 <= index < descriptors.get_length() or not fields.get("ProcessID")):
        raise ValueError("unverified peer")
    return fields["ProcessID"], descriptors.get(index)


def current(bus, name, owner, poll):
    return query(bus, "GetNameOwner", name) == owner and not poll.poll(0)


@contextmanager
def pinned(bus, name):
    owner = query(bus, "GetNameOwner", name)
    if not Gio.dbus_is_unique_name(owner):
        raise ValueError("missing owner")
    pid, fd = credentials(bus, owner)
    try:
        poll = select.poll()
        poll.register(fd, select.POLLIN)
        if poll.poll(0) or login(os.getpid()) != login(pid) or not current(bus, name, owner, poll):
            raise ValueError("inactive or foreign login")
        yield owner, pid, poll
    finally:
        os.close(fd)
