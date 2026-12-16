"""One explicit Harbor follow request, in a disposable non-GTK process.

Subscribe to selected list items from a single authenticated application. Never
listen to keystrokes, change the selection, or forward filenames to the viewer.
"""
import hashlib
import os
from pathlib import Path
import select
import stat
import sys


HARBOR = "io.github.DoubleO0O.SkyHarbor"
EVENT = "object:state-changed:selected"
DBUS = "org.freedesktop.DBus"


def ensure(ok):
    if not ok:
        raise RuntimeError("unavailable")


def observe():
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, Gio, GLib

    salt = sys.stdin.buffer.read(32)
    ensure(len(salt) == 32)
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    system = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

    def call(bus, destination, path, interface, action, signature, param, reply):
        return bus.call_sync(destination, path, interface, action, GLib.Variant(signature, (param,)),
                             GLib.VariantType.new(reply), Gio.DBusCallFlags.NO_AUTO_START, 1000, None).unpack()[0]

    def query(action, name, result="(s)"):
        return call(session, DBUS, "/org/freedesktop/DBus", DBUS, action, "(s)", name, result)

    def login(pid):
        return call(system, "org.freedesktop.login1", "/org/freedesktop/login1",
                    "org.freedesktop.login1.Manager", "GetSessionByPID", "(u)", pid, "(o)")

    owner = query("GetNameOwner", HARBOR)
    ensure(owner.startswith(":") and query("GetConnectionUnixUser", owner, "(u)") == os.getuid())
    pid = query("GetConnectionUnixProcessID", owner, "(u)")
    handle = os.pidfd_open(pid)
    poll = select.poll()
    poll.register(handle, select.POLLIN)
    poll.register(0, select.POLLHUP)
    binary = Path("/usr/bin/sky-harbor")
    st = binary.stat()
    ensure(st.st_uid == 0 and stat.S_ISREG(st.st_mode) and st.st_mode & 0o022 == 0)
    ensure(binary.samefile(f"/proc/{pid}/exe") and login(os.getpid()) == login(pid))
    Atspi.set_timeout(350, 1400)
    Atspi.init()
    desktop = Atspi.get_desktop(0)
    app = None
    for i in range(min(256, desktop.get_child_count())):
        child = desktop.get_child_at_index(i)
        if child and child.get_process_id() == pid:
            app = child
            break
    ensure(app and app.get_name() == "sky-harbor")
    endpoint = app.app.bus_name
    ensure(endpoint.startswith(":") and not poll.poll(0) and query("GetNameOwner", HARBOR) == owner)

    loop = GLib.MainLoop()
    serial = 0

    def selected(event, *_):
        nonlocal serial
        try:
            node = event.source
            if (not event.detail1 or poll.poll(0) or node.app.bus_name != endpoint
                    or not node.path.startswith("/io/github/DoubleO0O/SkyHarbor/a11y/")
                    or node.get_role() != Atspi.Role.LIST_ITEM):
                return
            states = node.get_state_set()
            if not all(states.contains(state) for state in (Atspi.StateType.SELECTED,
                                                            Atspi.StateType.FOCUSED, Atspi.StateType.SHOWING)):
                return
            # Search rows expose both the filename and its exact original
            # directory. A bare name, including a duplicate in another folder,
            # is never sufficient to request a change of image.
            labels = []
            stack = [(node, 0)]
            visited = 0
            while stack and len(labels) < 2 and visited < 32:
                obj, depth = stack.pop()
                visited += 1
                if obj.get_role() == Atspi.Role.LABEL:
                    labels.append(obj.get_name())
                elif depth < 7:
                    for i in reversed(range(min(12, obj.get_child_count()))):
                        if child := obj.get_child_at_index(i):
                            stack.append((child, depth+1))
            if len(labels) != 2:
                return
            name, parent = labels
            if (not name or name in (".", "..") or "/" in name or not parent.startswith("/")
                    or ".." in Path(parent).parts or len(os.fsencode(parent))+len(os.fsencode(name)) > 4094):
                return
            serial += 1
            code = hashlib.blake2s(os.fsencode(Path(parent)/name), key=salt).hexdigest()
            print(serial, code, flush=True)
        except (OSError, ValueError, AttributeError, GLib.Error):
            loop.quit()

    listener = Atspi.EventListener.new(selected, None)
    ensure(listener.register_with_app(EVENT, None, app))

    def check_owner():
        if poll.poll(0):
            loop.quit()
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def changed(_bus, _sender, _path, _iface, _name, arguments):
        if arguments.unpack()[2] != owner:
            loop.quit()

    session.signal_subscribe(DBUS, DBUS, "NameOwnerChanged", "/org/freedesktop/DBus",
                             HARBOR, Gio.DBusSignalFlags.NONE, changed)
    ensure(not poll.poll(0) and query("GetNameOwner", HARBOR) == owner)
    GLib.timeout_add(400, check_owner)
    print("ready 1", flush=True)
    try:
        loop.run()
    finally:
        listener.deregister(EVENT)
        os.close(handle)


if __name__ == "__main__":
    try:
        observe()
    except Exception:
        # No peer names, label text or exception strings escape this helper.
        sys.exit(1)
