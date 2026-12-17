"""Optional, same-login desktop handoff. Ordinary local opening works without a bus."""
import hashlib
import os
from pathlib import Path

from . import session_bus as session
from .gtk import Gio, GLib


INTERFACE = "io.github.DoubleO0O.SkyGallery.Open1"
PATH = "/io/github/DoubleO0O/SkyGallery/Open1"
XML = f"""<node><interface name="{INTERFACE}">
<method name="Open"><arg type="as" direction="in"/><arg type="b" direction="out"/></method>
<method name="OpenBytes"><arg type="ay" direction="in"/><arg type="b" direction="out"/></method>
</interface></node>"""


def valid(paths):
    return (len(paths) <= 20_000 and sum(len(os.fsencode(p))+1 for p in paths) <= 4*1024*1024
            and all(p.startswith("/") and not p.startswith("//") and "\0" not in p and len(os.fsencode(p)) <= 4095
                    and ".." not in Path(p).parts for p in paths))


def request(paths):
    # Keep Open compatible with UTF-8 callers. Only a byte-oriented filename
    # needs the NUL-separated alternative on the same authenticated connection.
    try:
        for path in paths:
            path.encode("utf-8")
    except UnicodeEncodeError:
        data = b"\0".join(map(os.fsencode, paths))
        raw = GLib.Variant.new_from_bytes(GLib.VariantType.new("ay"), GLib.Bytes.new(data), True)
        return "OpenBytes", GLib.Variant.new_tuple(raw)
    return "Open", GLib.Variant("(as)", (paths,))


def operands(method, params):
    if method == "OpenBytes":
        data = params.get_child_value(0).get_data_as_bytes().get_data()
        if not data or len(data) >= 4*1024*1024 or data.count(b"\0") >= 20_000:
            return None
        paths = [os.fsdecode(p) for p in data.split(b"\0")]
    elif method == "Open" and params.get_child_value(0).n_children() <= 20_000:
        paths = params.unpack()[0]
    else:
        return None
    if valid(paths):
        return [Path(p) for p in paths]
    return None


class Instance:
    """A separate bus name per login. Both ends check the *actual* unique sender."""
    def __init__(self, app):
        self.app = app
        self.bus = None
        self.registration = 0
        self.pending = 0
        self.primary = False
        self.name = None

    def route(self, files):
        self.app.hold()

        def ready(future):
            try:
                if not future.result():
                    self.app.open_paths(files)
            finally:
                self.app.release()
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
            self.registration = self.bus.register_object(PATH, info, self.receive, None, None)
        except session.ERRORS:
            self.app.release()
            self.app.open_paths(files)
            return
        work = self.app.io.submit(self.forward, [str(p) for p in files])
        work.add_done_callback(lambda f: GLib.idle_add(ready, f))

    def forward(self, paths):
        try:
            scope = session.login(os.getpid())
            self.name = INTERFACE+".s"+hashlib.sha256(scope.encode("ascii")).hexdigest()[:32]
            # DO_NOT_QUEUE. Losing a race must never silently take over a later session.
            role = self.bus.call_sync(session.DBUS, session.DAEMON, session.DBUS, "RequestName",
                                      GLib.Variant("(su)", (self.name, 4)), GLib.VariantType.new("(u)"),
                                      session.NO_START, 1200, None).unpack()[0]
            self.primary = role == 1
            if role != 3 or not valid(paths):
                return False
            with session.pinned(self.bus, self.name) as (owner, _, _poll):
                method, params = request(paths)
                return self.bus.call_sync(owner, PATH, INTERFACE, method, params,
                                          GLib.VariantType.new("(b)"), session.NO_START, 5000, None).unpack()[0]
        except session.ERRORS:
            return False

    def receive(self, bus, sender, _path, _iface, method, params, invocation):
        if (not self.primary or method not in ("Open", "OpenBytes") or self.pending >= 8 or not Gio.dbus_is_unique_name(sender)
                or params.get_size() > 5*1024*1024):
            invocation.return_value(GLib.Variant("(b)", (False,)))
            return

        def verify():
            try:
                with session.pinned(bus, sender):
                    return operands(method, params)
            except session.ERRORS:
                pass
            return None

        def received(future):
            self.pending -= 1
            try:
                paths = future.result()
                if paths is not None:
                    self.app.open_paths(paths)
                invocation.return_value(GLib.Variant("(b)", (paths is not None,)))
            finally:
                self.app.release()
        self.pending += 1
        self.app.hold()
        self.app.io.submit(verify).add_done_callback(lambda f: GLib.idle_add(received, f))

    def close(self):
        if self.registration:
            self.bus.unregister_object(self.registration)
        if self.primary:
            self.primary = False
            self.bus.call(session.DBUS, session.DAEMON, session.DBUS, "ReleaseName",
                          GLib.Variant("(s)", (self.name,)), GLib.VariantType.new("(u)"),
                          session.NO_START, 1200, None, None)
