"""Prioritise the visible image. Retain at most one pending request per owner."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import threading
import time

from gi.repository import GLib
from .engine import decode, DecodeError, identity


class Cache:
    def __init__(self, limit=192 * 1024 * 1024):
        self.limit = limit
        self.bytes = 0
        self.items = OrderedDict()
        self.lock = threading.Lock()
        self.generation = 0
        self.last_use = time.monotonic()

    def clear(self, idle_seconds=0):
        with self.lock:
            if idle_seconds and (not self.items or time.monotonic()-self.last_use < idle_seconds):
                return
            self.generation += 1
            self.items.clear()
            self.bytes = 0

    def put(self, key, frame, generation):
        size = len(frame.rgba)
        if size > self.limit:
            return
        with self.lock:
            if generation != self.generation:
                return
            self.last_use = time.monotonic()
            if old := self.items.pop(key, None):
                self.bytes -= len(old.rgba)
            self.items[key] = frame
            self.bytes += size
            while self.bytes > self.limit:
                self.bytes -= len(self.items.popitem(last=False)[1].rgba)

    def get(self, key):
        with self.lock:
            if key in self.items:
                self.last_use = time.monotonic()
                self.items.move_to_end(key)
                return self.items[key]
        return None


class Loader:
    def __init__(self, cache, threads=2):
        self.cache = cache
        self.pool = ThreadPoolExecutor(max_workers=threads, thread_name_prefix="gallery")
        self.requests = {}
        self.closed = False

    def stop(self, owner):
        previous = self.requests.pop(owner, None)
        if previous:
            previous[0].set()
            previous[1].cancel()

    def close(self):
        self.closed = True
        for owner in list(self.requests):
            self.stop(owner)
        self.pool.shutdown(wait=False, cancel_futures=True)

    def load(self, owner, path, callback=None, part=0, edge=0, **options):
        if self.closed:
            return
        self.stop(owner)
        cancel = threading.Event()
        generation = self.cache.generation

        def work():
            try:
                before = identity(os.stat(path))
                key = (os.fspath(path), before, part, edge, tuple(sorted(options.items())))
                if cancel.is_set():
                    return
                frame = self.cache.get(key)
                hit = frame is not None
                if frame is None:
                    following = []
                    frame = decode(path, part=part, edge=edge, cancel=cancel,
                                   following=following if not edge else None, **options)
                    if not cancel.is_set() and before == frame.identity:
                        for other in following:
                            self.cache.put((key[0], before, other.info["part"], *key[3:]), other, generation)
                        self.cache.put(key, frame, generation)
                result = (frame, None, hit)
            except (DecodeError, OSError) as err:
                result = (None, str(err) if isinstance(err, DecodeError) else "SG-IO", False)
            if not cancel.is_set():
                GLib.idle_add(deliver, result)

        def deliver(result):
            if not self.closed and self.requests.get(owner, (None,))[0] is cancel:
                del self.requests[owner]
                if callback:
                    callback(*result)
            return GLib.SOURCE_REMOVE

        self.requests[owner] = cancel, self.pool.submit(work)


def scan_directory(current: Path, extensions):
    selected = current
    files = []
    with os.scandir(current.parent) as listing:
        for f in listing:
            path = Path(f.path)
            if (path.suffix.lower().lstrip(".") in extensions and not f.name.startswith(".")
                    and f.is_file(follow_symlinks=False)):
                files.append(path)
    if selected not in files:
        files.append(selected)
    files.sort(key=lambda p: (p.name.casefold(), p.name))
    return files, files.index(selected)
