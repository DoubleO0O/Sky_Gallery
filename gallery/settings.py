"""Small, private per-user preferences. Never restore paths without consent."""
import json
import os
from pathlib import Path
import tempfile
import threading
from copy import deepcopy
from .layout import clamp_layout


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
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home()/".config")) / "sky-gallery" / "settings.json"


def read():
    try:
        with config_path().open("rb") as f:
            prefs = json.loads(f.read(131073))
        return clamp_layout(prefs)
    except (ValueError, OSError, RecursionError):
        return {}


def write(prefs):
    path = config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(json.dumps(prefs, ensure_ascii=True).encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)
