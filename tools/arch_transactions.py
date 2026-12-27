"""Run only on the disposable Arch seat. This tests the real helper using sudo.

A separate graphical run is required to assess polkit and the application UI.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

if __name__ != "__main__":
    raise RuntimeError("Use as an isolated integration command")

if (os.uname().nodename != "gallery-lab" or os.getuid() != 1000 or
        os.getenv("GALLERY_TEST_GUEST") != "dedicated" or not Path("/etc/gallery-pacman.conf").is_file()):
    sys.exit("Not the dedicated test seat")
sys.path.insert(0, "/usr/lib/sky-gallery")
os.environ["SKY_GALLERY_ENGINE"] = "/usr/bin/sky-gallery"
from gallery.formats import MODULES
from gallery.modules import Registry
from gallery.transactions import Failure, resolve, transact, Control

parser = argparse.ArgumentParser()
parser.add_argument("action", choices=("install", "remove", "verify", "plan"))
parser.add_argument("modules", nargs="+", choices=tuple(MODULES))
args = parser.parse_args()
failed = []
for key in args.modules:
    events = []
    info = {"id": key, "action": args.action, "uid": os.getuid(), "events": events}
    try:
        def progress(stage, n, speed):
            if not events or events[-1] != stage:
                events.append(stage)

        inv = Registry({})
        if args.action != "verify":
            plan = resolve(key, "install" if args.action == "plan" else args.action)
            info.update(download=plan.download, installed=plan.installed,
                        versions={p.name: p.version for p in plan.packages})
            if args.action != "plan":
                transact(plan, Control(), progress, helper=["/usr/bin/sudo", "-n",
                                                           "/usr/lib/sky-gallery/package-helper"])
                inv.probe()
        if args.action in ("install", "verify"):
            inv.verify(key)
            result = subprocess.run(["pacman", "-Qkk", MODULES[key].package], capture_output=True)
            if result.returncode:
                raise Failure("M-LOADER")
            info["real_sample"] = True
        if args.action == "remove" and inv.inventory.available(key):
            raise Failure("M-CHANGED")
        if key != "raster" and inv.inventory.available("raster"):
            inv.verify("raster")
            info["sibling_ok"] = True
        info["ok"] = True
    except Failure as error:
        failed.append(key)
        info.update(ok=False, code=error.code, details=error.details)
    except Exception as error:
        failed.append(key)
        info.update(ok=False, error=type(error).__name__)
    print(json.dumps(info, ensure_ascii=False), flush=True)

if failed:
    sys.exit("Failed: " + ", ".join(failed))
