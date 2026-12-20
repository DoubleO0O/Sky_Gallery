"""Small, private per-user preferences. Never restore paths without consent."""
import json
import threading
from copy import deepcopy
from . import user_files
from .layout import clamp_layout

MAX_SIZE = 128 * 1024


class Preferences:
    """Serialize preference commits and discard any superseded queued writes."""
    def __init__(self):
        self.lock = threading.Lock()
        self.generation = 0

    def snapshot(self, prefs):
        self.generation += 1
        version, values = self.generation, deepcopy(prefs)

        def save():
            with self.lock:
                if self.generation == version:
                    write(values)
        return save


def config_path():
    return user_files.home("CONFIG")/"sky-gallery/settings.json"


def read():
    try:
        data, _ = user_files.read(config_path(), MAX_SIZE)
        return clamp_layout(json.loads(data)) if len(data) <= MAX_SIZE else {}
    except (ValueError, OSError, RecursionError):
        return {}


def write(prefs):
    data = json.dumps(prefs, ensure_ascii=True).encode()
    if len(data) > MAX_SIZE:
        raise OSError("Settings too large")
    user_files.write(config_path(), data)
