"""Read a private read-only SFTP mount, lose it during a request, and reconnect."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import signal
import socket
import subprocess as sp
import threading
import time

from gtk_journey import Journey, check, digest


def mounted(path):
    return any(row.split()[4] == str(path) and " - fuse.sshfs " in row
               for row in Path("/proc/self/mountinfo").read_text().splitlines())


@contextmanager
def remote(source, mount):
    check(not mounted(mount) and not os.path.ismount(mount) and not list(mount.iterdir()), "occupied mount")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(6)
        options = (f"directport={listener.getsockname()[1]},ro,dir_cache=no,direct_io,"
                   "attr_timeout=0,entry_timeout=0,negative_timeout=0")
        with sp.Popen(["sshfs", "-f", "-o", options, "127.0.0.1:"+str(source), mount],
                      stdin=sp.DEVNULL, stdout=sp.DEVNULL) as client:
            try:
                channel, address = listener.accept()
                listener.close()
                check(address[0] == "127.0.0.1", "unexpected SSHFS client")
                with channel, sp.Popen(["/usr/lib/ssh/sftp-server", "-R", "-d", source],
                                       stdin=channel, stdout=channel) as server:
                    try:
                        for _ in range(100):
                            if mounted(mount):
                                break
                            check(client.poll() is None and server.poll() is None, "SFTP handshake")
                            time.sleep(.05)
                        check(mounted(mount) and os.statvfs(mount).f_flag & os.ST_RDONLY, "read-only SSHFS")
                        yield channel, server, client
                    finally:
                        if server.poll() is None:
                            server.send_signal(signal.SIGCONT)
                        if mounted(mount):
                            sp.run(["fusermount3", "-uz", mount], check=True, timeout=8)
                        if server.poll() is None:
                            server.terminate()
                            server.wait(timeout=6)
            finally:
                if client.poll() is None:
                    client.terminate()
                    client.wait(timeout=8)
        check(not mounted(mount) and not list(mount.iterdir()), "stale local content")


class Network(Journey):
    def frame(self, name, file, index):
        win = self.win
        yield from self.wait(lambda: win.view.current == file and not win.pending and win.canvas.frame,
                             name, 9)
        color = tuple(win.canvas.frame.pixel(480, 320))
        check(color == tuple(self.refs[index]["rgba"]), "unexpected color")
        self.record(name, rgba=color, request=win.load_number, current=file.name)
        yield from self.capture(name+"-visible")

    def exercise(self):
        from gallery.app import Window

        devices = json.loads(sp.check_output(["ip", "-j", "link"], text=True, timeout=5))
        check(self.wayland and os.getuid() == 1000 and len(devices) == 1 and devices[0]["ifname"] == "lo"
              and "UP" in devices[0]["flags"] and self.folder.is_relative_to(Path.home()/"runs")
              and self.folder.parent == Path(os.environ["GALLERY_RUN"]), "private network required")
        yield from self.wait(lambda: isinstance(self.app.get_active_window(), Window), "window")
        self.win = win = self.app.get_active_window()
        yield from self.wait(lambda: win.is_active() and win.canvas.frame and not win.pending, "first image")
        source, mount = self.folder/"shared", self.folder/"network"
        source.mkdir()
        mount.mkdir()
        for i, filename in enumerate(("外部青色.png", "中断后续读.png")):
            (source/filename).write_bytes(self.paths[1-i].read_bytes())
        a, b = mount/"外部青色.png", mount/"中断后续读.png"
        snapshot = [digest(source/p.name) for p in (a, b)]
        versions = sp.check_output(["pacman", "-Q", "sshfs", "fuse3", "openssh"], text=True).splitlines()
        self.record("setup", versions=versions, interfaces=["lo"], hashes=snapshot, readonly=True)
        with remote(source, mount) as (channel, server, client):
            check(digest(a) == snapshot[0], "remote file bytes")
            win.accept([a], exact=True)
            yield from self.frame("remote", a, 1)
            check(not win.view.edits, "unexpected draft")
            pulses = []
            stop = threading.Event()

            def pulse():
                pulses.append(time.monotonic())
                return not stop.is_set()

            def disconnect():
                channel.shutdown(socket.SHUT_RDWR)
                server.send_signal(signal.SIGCONT)
                server.terminate()
                stop.set()

            server.send_signal(signal.SIGSTOP)
            yield from self.wait(lambda: "T" in Path(f"/proc/{server.pid}/status").read_text().split("State:")[1]
                                 .splitlines()[0], "paused read-only service", 4)
            self.GLib.timeout_add(40, pulse)
            started = time.monotonic()
            timer = threading.Timer(1.35, disconnect)
            timer.start()
            try:
                win.accept([b, self.paths[1]], exact=True)
                returned = time.monotonic()-started
                yield from self.wait(lambda: stop.is_set() and not win.pending and win.prompt.get_visible(),
                                     "disconnected input", 10)
            finally:
                timer.join(timeout=4)
            failed = time.monotonic()
            message = win.explanation.get_text()
            check(stop.is_set() and server.wait(timeout=5) is not None and not win.canvas.frame
                  and "SG-IO" in message and "离线" in message, "missing offline information "+message)
            early = [t-started for t in pulses if t-started < 1.3]
            times = [0, *early, 1.3]
            gap = max(y-x for x, y in zip(times, times[1:]))
            self.record("interrupted", code="SG-IO", elapsed=failed-started, returned=returned,
                        pulses=early, max_gap=gap, server_exited=server.poll() is not None,
                        client_exited=client.poll() is not None, stale=False)
            yield from self.capture("disconnected")
            check(len(early) >= 15 and gap < .35 and returned < .35 and failed-started < 5,
                  "unresponsive while a read is blocked")
            yield from self.key("Right")
            yield from self.frame("local", self.paths[1], 1)
        with remote(source, mount):
            check(digest(b) == snapshot[1], "recovered network bytes")
            win.accept([b], exact=True)
            yield from self.frame("reconnected", b, 0)
            win.accept(self.paths, exact=True)
            yield from self.wait(lambda: not win.pending and win.canvas.frame, "local viewer")
        check(not list(mount.iterdir()) and snapshot == [digest(source/p.name) for p in (a, b)]
              and all(digest(p) == r["sha256"] for p, r in zip(self.paths, self.refs)), "changed files")
        self.record("preserved", hashes=[digest(p) for p in self.paths], shared=snapshot, unmounted=True)
        self.finished = True
        win.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    Network(args.evidence, args.installed).run()
