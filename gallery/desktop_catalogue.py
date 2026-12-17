"""Read-only, versioned desktop integration. The caller owns first-login state."""
import json
from pathlib import Path
import re
import subprocess
import sys

from . import settings
from .formats import CORE_DEPENDENCIES, MODULES, Inventory, file_stamp, plan_modules
from .modules import Registry
from .transactions import Failure, invoke, require_module


def require(ok, code="M-INPUT"):
    if not ok:
        raise Failure(code)


def describe(reg, version):
    selected = set(plan_modules(reg.formats, reg.features)[0])
    entries = {}
    for key, module in MODULES.items():
        installed = reg.inventory.installed.get(key)
        entries[key] = {
            "package": module.package, "title": module.title, "dependencies": list(module.packages),
            "version": installed, "formats": [f.key for f in module.formats],
            "selected": key in selected,
            "selected_formats": sorted(f.key for f in module.formats if f.key in reg.formats),
            "verified": bool(reg.available(key) and installed and installed == reg.verified.get(key)),
            "state": reg.state(key),
        }
    return {"schema": 1, "core": {"package": "sky-gallery", "version": version,
            "dependencies": list(CORE_DEPENDENCIES)}, "modules": entries,
            "owns_first_login": False, "read_only": True}


def catalogue(verify):
    inv = Inventory()
    require(inv.managed, "M-DEPEND")
    core = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT")
    before = file_stamp(core), file_stamp(settings.config_path())
    version = inv.system_probe()
    require(before[0] and version, "M-DEPEND")
    reg = Registry(settings.read(), inv)
    if verify:
        for key in MODULES:
            if reg.available(key):
                try:
                    reg.verify(key)
                    reg.accepted(key)
                except Failure:
                    reg.problems[key] = "M-LOADER"
    fresh = Inventory()
    require(fresh.system_probe() == version and inv.installed == fresh.installed
            and inv.broken == fresh.broken and inv.stamps == fresh.stamps
            and before == (file_stamp(core), file_stamp(settings.config_path())), "M-CHANGED")
    return describe(reg, version)


def transition(state, event):
    """Pure transition. Keep the returned state per account in the calling service."""
    require(state in ("initial", "deferred", "hinted", "skipped", "continued")
            and event in ("skip", "continue", "offline", "online"))
    hint = "none"
    if event == "skip":
        state = "skipped"
    elif event == "continue":
        state = "continued"
    elif event == "offline" and state == "initial":
        state = "deferred"
    elif event == "online" and state == "deferred":
        state, hint = "hinted", "inline"
    return {"schema": 1, "state": state, "hint": hint, "offer_catalogue": event == "continue",
            "install": False, "owns_first_login": False}


def check_batch(batch, key, rows, installed):
    """Compare a caller-authenticated release matrix with pacman's *print-only* plan.

    This cannot authenticate a distribution, authorize changes or start an install.
    Existing direct dependencies must already match their pinned versions. Every
    package pacman proposes adding must be from the single pinned repository.
    """
    module = require_module(key, "install")
    require(isinstance(batch, dict) and set(batch) == {"schema", "repository", "core", "packages"}
            and type(batch["schema"]) is int and batch["schema"] == 1)
    repo, version, pins = batch["repository"], batch["core"], batch["packages"]
    require(isinstance(repo, str) and re.fullmatch("[a-zA-Z0-9_][a-zA-Z0-9_-]{0,79}", repo)
            and isinstance(version, str) and isinstance(pins, dict) and 1 <= len(pins) <= 256)
    for name, entry in pins.items():
        require(isinstance(name, str) and re.fullmatch("[a-zA-Z0-9_+][a-zA-Z0-9@._+-]{0,119}", name)
                and isinstance(entry, list) and len(entry) == 2 and all(isinstance(s, str) for s in entry)
                and re.fullmatch("[a-zA-Z0-9._+:-]{1,100}", entry[0])
                and re.fullmatch("[0-9a-f]{64}", entry[1]))
    require(version == installed.get("sky-gallery"), "M-CONFLICT")
    planned = set()
    for row in rows:
        require(len(row) == 4, "M-CHANGED")
        name, actual, origin, digest = row
        require(name not in planned and repo == origin and pins.get(name) == [actual, digest], "M-CHANGED")
        require(name not in installed or installed[name] == actual, "M-CONFLICT")
        planned.add(name)
    for name in ("sky-gallery", module.package):
        require(name in planned and pins[name][0] == version, "M-CONFLICT")
    for name in (*CORE_DEPENDENCIES, *module.packages):
        require(name in pins and (name in planned or installed.get(name) == pins[name][0]), "M-CONFLICT")
    return {"schema": 1, "repository": repo, "core": version, "module": key,
            "packages": sorted(planned - {"sky-gallery"}), "install": False}


def unique(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs))
    return value


def plan(key):
    module = require_module(key, "install")
    data = sys.stdin.buffer.read(65537)
    require(len(data) <= 65536)
    batch = json.loads(data, object_pairs_hook=unique)
    lock = Path("/var/lib/pacman/db.lck")
    require(not lock.exists(), "M-LOCK")
    inventory = ["/usr/bin/pacman", "-Q"]
    snapshot = invoke(inventory)
    args = ["/usr/bin/pacman", "-Sp", "--noconfirm", "--print-format", "%n|%v|%r|%h", "--",
            "sky-gallery", module.package]
    output = invoke(args)
    require(snapshot == invoke(inventory) and output == invoke(args) and not lock.exists(), "M-CHANGED")
    installed = dict(s.split(" ", 1) for s in snapshot.splitlines() if " " in s)
    return check_batch(batch, key, [line.split("|") for line in output.splitlines()], installed)


def request(args):
    if args in (["--catalogue-v1"], ["--catalogue-v1", "--verify"]):
        return catalogue(len(args) == 2)
    if len(args) == 3 and args[0] == "--welcome-v1":
        return transition(args[1], args[2])
    if len(args) == 2 and args[0] == "--check-batch-v1":
        return plan(args[1])
    raise Failure("M-INPUT")


def main(args):
    try:
        result = request(args)
    except Failure as exc:
        result = {"schema": 1, "error": exc.code}
    except (ValueError, UnicodeError, RecursionError):
        result = {"schema": 1, "error": "M-INPUT"}
    except (OSError, subprocess.SubprocessError):
        result = {"schema": 1, "error": "M-UNKNOWN"}
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return int("error" in result)
