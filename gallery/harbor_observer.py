"""One explicit Harbor follow request, in a disposable non-GTK process.

Subscribe to selected search rows from a single authenticated application. Never
listen to keystrokes, change the selection, or forward filenames to the viewer.
"""
import hashlib
import os
from pathlib import Path
import re
import select
import stat
import sys


HARBOR = "io.github.DoubleO0O.SkyHarbor"
EVENT = "object:state-changed:selected"
DBUS = "org.freedesktop.DBus"

# Harbor search rows use human-readable labels, including for their parent
# directory. Only project known file names into that representation. Never
# parse an accessible label as a path or try the unescaped path as a fallback.
_HIDDEN = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200b\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff]")
_DISPLAY = {i: f"\\u{{{i:X}}}" for i in (*range(32), *range(127, 160), 0x61c, 0x200b, 0x200e,
                                           0x200f, *range(0x2028, 0x202f), *range(0x2066, 0x206a), 0xfeff)}
_DISPLAY.update({9: r"\t", 10: r"\n", 13: r"\r", 92: r"\\"})
_DISPLAY.update({0xdc00+i: f"\\x{i:02X}" for i in range(128, 256)})


def harbor_label(value):
    return os.fsdecode(value).translate(_DISPLAY)


def selection_code(salt, parent, name):
    # The longest per-byte expansion is a six-character escape for an ASCII
    # control. Bound both incoming labels before constructing the receipt.
    if (not isinstance(name, str) or not isinstance(parent, str)
            or not name or name in (".", "..") or "/" in name or not parent.startswith("/")
            or len(name) > 255*6 or len(parent) > 4095*6
            or _HIDDEN.search(name) or _HIDDEN.search(parent)
            or (parent != "/" and any(p in ("", ".", "..") for p in parent.split("/")[1:]))):
        raise ValueError("invalid search row")
    return hashlib.blake2s(parent.encode("utf-8")+b"\0"+name.encode("utf-8"), key=salt).hexdigest()


def ensure(ok):
    if not ok:
        raise RuntimeError("unavailable")


def row_code(node, atspi, salt):
    """Read only the selected search row inside the already pinned application."""
    role = node.get_role()
    endpoint = node.app.bus_name
    if role == atspi.Role.TABLE_CELL:
        # Harbor uses a one-column GtkGridView for its newer list layout.
        grid = node.get_parent()
        if not grid or grid.app.bus_name != endpoint or grid.get_role() != atspi.Role.TABLE:
            return None
    elif role != atspi.Role.LIST_ITEM:
        return None
    states = node.get_state_set()
    required = (atspi.StateType.SELECTED, atspi.StateType.FOCUSED, atspi.StateType.SHOWING)
    if not all(states.contains(state) for state in required):
        return None
    # A filename alone can refer to a different result in another folder.
    labels = []
    stack = [(node, 0)]
    visited = 0
    while stack and visited < 32:
        obj, depth = stack.pop()
        visited += 1
        if obj.app.bus_name != endpoint:
            return None
        if obj.get_role() == atspi.Role.LABEL:
            labels.append(obj.get_name())
            if len(labels) == 2:
                name, parent = labels
                try:
                    return selection_code(salt, parent, name)
                except ValueError:
                    return None
        elif depth < 7:
            for i in reversed(range(min(12, obj.get_child_count()))):
                if child := obj.get_child_at_index(i):
                    stack.append((child, depth+1))
    return None


def observe():
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, Gio, GLib
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from session_bus import credentials, login, query

    salt = sys.stdin.buffer.read(32)
    ensure(len(salt) == 32)
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    owner = query(session, "GetNameOwner", HARBOR)
    ensure(Gio.dbus_is_unique_name(owner))
    pid, handle = credentials(session, owner)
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
    ensure(endpoint.startswith(":") and not poll.poll(0) and query(session, "GetNameOwner", HARBOR) == owner)

    loop = GLib.MainLoop()
    serial = 0

    def selected(event, *_):
        nonlocal serial
        try:
            node = event.source
            if (not event.detail1 or poll.poll(0) or node.app.bus_name != endpoint
                    or not node.path.startswith("/io/github/DoubleO0O/SkyHarbor/a11y/")):
                return
            code = row_code(node, Atspi, salt)
            if code is None:
                return
            serial += 1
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
    ensure(not poll.poll(0) and query(session, "GetNameOwner", HARBOR) == owner)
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
