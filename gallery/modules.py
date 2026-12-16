"""Module state joins system inventory with per-user selection and operation logs."""
from pathlib import Path
import json
import os
import tempfile

from .engine import DecodeError, decode
from .formats import FORMATS, MODULES, Inventory, choices, identify, matches, plan_modules


class Registry:
    def __init__(self, prefs, inventory=None):
        self.prefs = prefs
        self.inventory = inventory or Inventory()
        self.problems = {}
        self.verified = {}
        self.running = None
        self.journal = Path(os.environ.get("XDG_STATE_HOME", Path.home()/".local/state")) / "sky-gallery/transaction.json"
        self.recovery = self.interrupted()

    @property
    def formats(self):
        fallback = choices(1) if self.inventory.available("raster") else set()
        values = self.prefs.get("formats", fallback)
        return {key for key in values if key in FORMATS}

    @property
    def features(self):
        return {key for key in self.prefs.get("features", ()) if key in MODULES and not MODULES[key].formats}

    @property
    def active_formats(self):
        return {k for k in self.formats if self.available(FORMATS[k].module)}

    def available(self, key):
        return self.inventory.available(key) and key not in self.problems

    def enabled(self, key):
        return self.available(key) and key in self.features

    def gate(self, path, info=None):
        candidates = matches(path)
        if not candidates:
            return "SG-MODULE"
        kinds = self.active_formats
        if info:
            fmt = identify(path, info)
            if fmt and fmt.key in kinds:
                return None
        elif any(f.key in kinds for f in candidates):
            return None
        return "SG-MODULE"

    def state(self, key):
        if key in self.problems or key in self.inventory.broken:
            return "故障"
        if not self.inventory.available(key):
            return "未安装"
        if key in plan_modules(self.formats, self.features)[0]:
            if not self.inventory.source and self.verified.get(key) != self.inventory.installed.get(key):
                return "验证中"
            return "启用"
        return "已安装停用"

    def accepted(self, key):
        if self.available(key):
            self.verified[key] = self.inventory.installed[key]
            self.problems.pop(key, None)

    def probe(self):
        old = self.inventory.installed.copy()
        self.inventory.probe()
        for key, version in old.items():
            if self.inventory.installed.get(key) != version:
                self.problems.pop(key, None)
                self.verified.pop(key, None)

    def verify(self, key):
        from .transactions import Failure
        if not self.inventory.available(key):
            raise Failure("M-LOADER")
        module = MODULES[key]
        if self.inventory.source:
            # Development images are generated from the same probe definitions.
            from tools.probes import payload
            with tempfile.TemporaryDirectory() as tmp:
                sample = Path(tmp) / ("probe." + module.probe)
                sample.write_bytes(payload(key))
                self.check_sample(key, sample)
        else:
            self.check_sample(key, self.inventory.directory / (key + "." + module.probe))

    @staticmethod
    def check_sample(key, path):
        from .transactions import Failure
        try:
            name = MODULES[key].probe
            frame = decode(path, kind="jpeg" if name == "jpg" else name, metadata=key == "metadata")
        except (DecodeError, OSError):
            raise Failure("M-LOADER") from None
        if (frame.width, frame.height) != (96, 64):
            raise Failure("M-LOADER")
        if key in ("raw", "hdr", "video"):
            if not any(frame.pixel(48, 32)[:3]):
                raise Failure("M-LOADER")
        elif any(abs(a - b) > 5 for a, b in zip(frame.pixel(48, 32)[:3], (41, 134, 211))):
            raise Failure("M-LOADER")
        if key == "modern" and frame.info["parts"] != 2:
            raise Failure("M-LOADER")
        if key == "metadata" and (not frame.info.get("extended")
                                  or frame.info.get("meta", {}).get("Make") != "Sky Lab"):
            raise Failure("M-LOADER")

    def interrupted(self):
        try:
            raw = json.loads(self.journal.read_text())
            if raw["module"] in MODULES and raw["action"] in ("install", "remove"):
                return raw
        except (KeyError, TypeError, OSError, ValueError):
            pass
        return None

    def record(self, key, action):
        self.journal.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.journal.parent, delete=False) as f:
            f.write(json.dumps({"module": key, "action": action}).encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name, self.journal)

    def finish(self):
        self.recovery = None
        self.journal.unlink(missing_ok=True)
