"""Verify the installed read-only commands against pacman and a disposable user's preferences."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp


def check(value, why):
    if not value:
        raise AssertionError(why)


def command(*args, payload=b"", expect=0):
    p = sp.run(["/usr/bin/sky-gallery", *args], input=payload, capture_output=True, timeout=135)
    check(p.returncode == expect and not p.stderr and len(p.stdout) < 32768, "command exit or diagnostics")
    data = json.loads(p.stdout)
    check(data["schema"] == 1 and bool(data.get("error")) == bool(expect), "command envelope")
    check(b"/" not in p.stdout and b"private" not in p.stdout, "private data in response")
    return data


def pacman(*args):
    return sp.check_output(["/usr/bin/pacman", *args], env={"LC_ALL": "C", "PATH": "/usr/bin"}, timeout=20)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def main(out):
    check(os.getuid() == 1000 and os.getenv("GALLERY_TEST_GUEST") == "dedicated"
          and os.uname().nodename == "gallery-lab" and (Path("/etc/gallery-pacman.conf")).is_file()
          and not Path("/var/lib/pacman/db.lck").exists() and not os.getenv("WAYLAND_DISPLAY")
          and not os.getenv("DISPLAY") and out.resolve().parent == Path.home()/"runs", "dedicated seat")
    out.mkdir(mode=0o700)
    for key in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME"):
        os.environ[key] = str(out/key)
    prefs = out/"XDG_CONFIG_HOME"/"sky-gallery"/"settings.json"
    prefs.parent.mkdir(parents=True, mode=0o700)
    prefs.write_text(json.dumps({"features": ["editor", "library"], "formats": ["png", "qoi", "pdf"],
                                 "private": "private-test-content"}))
    prefs.chmod(0o600)
    original = digest(prefs.read_bytes())
    source = Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip()
    before = pacman("-Q")
    db = dict(line.split(" ", 1) for line in before.decode().splitlines())
    trace = Path("/var/log/pacman.log")
    log = digest(trace.read_bytes())
    version = db["sky-gallery"]
    inventory = {k: v for k, v in db.items() if k.startswith("sky-gallery-")}
    check(len(inventory) == 12 and set(inventory.values()) == {version}, "all modules installed together")
    observations = [command("--catalogue-v1") for _ in range(3)]
    ordinary = observations[0]
    check(all(row == ordinary for row in observations) and ordinary["read_only"]
          and ordinary["owns_first_login"] is False and ordinary["core"]["version"] == version, "catalogue")
    checked = command("--catalogue-v1", "--verify")
    check(len(ordinary["modules"]) == 12 and set(ordinary["modules"]) == set(checked["modules"]), "modules")
    for key, module in ordinary["modules"].items():
        verified = checked["modules"][key]
        selected = key in ("raster", "extra", "pages", "editor", "library")
        check(inventory[module["package"]] == module["version"] == version and not module["verified"]
              and module["selected"] is selected and module["state"] == ("待验证" if selected else "已安装停用")
              and verified == module | {"verified": True, "state": "启用" if selected else "已安装停用"},
              "sample verification "+key)
    changes = []
    for sequence in (("skip", "offline", "online", "continue"),
                     ("offline", "offline", "online", "online", "offline", "online", "continue")):
        state = "initial"
        for event in sequence:
            row = command("--welcome-v1", state, event)
            check(not row["install"] and not row["owns_first_login"]
                  and row["offer_catalogue"] == (event == "continue"), "consent")
            changes.append(dict(before=state, event=event, **row))
            state = row["state"]
    check([i for i, step in enumerate(changes) if step["hint"] == "inline"] == [6], "repeated reminder")

    deps = ordinary["core"]["dependencies"]+ordinary["modules"]["extra"]["dependencies"]
    args = ["-Sp", "--noconfirm", "--print-format", "%n|%v|%r|%h", "--"]
    rows = [s.split("|") for s in pacman(*args, "sky-gallery", "sky-gallery-extra", *deps).decode().splitlines()]
    pins = {k: [v, sha] for k, v, _, sha in rows}
    check(all(k in db and db[k] == v for k, v, _, _ in rows), "installed dependencies")
    batch = dict(schema=1, core=version, repository="gallery-lab", packages=pins)
    result = command("--check-batch-v1", "extra", payload=json.dumps(batch).encode())
    check(result["packages"] == ["sky-gallery-extra"] and result["install"] is False, "ready batch")
    refusals = []
    for payload in (batch | {"repository": "different"}, batch | {"core": "0.1-0"},
                    batch | {"packages": pins | {"sky-gallery-extra": [version, "0"*64]}},
                    batch | {"packages": pins | {"gtk4": ["1-1", "0"*64]}},
                    batch | {"packages": {k: v for k, v in pins.items() if k != "python-pillow"}},
                    batch | {"action": "install"}):
        refusals.append(command("--check-batch-v1", "extra", payload=json.dumps(payload).encode(), expect=1))
    for payload in (b'{"schema":1,"schema":1}', b"0"*65537):
        refusals.append(command("--check-batch-v1", "extra", payload=payload, expect=1))
    for args in (("--catalogue-v1", "--install"), ("--welcome-v1", "initial", "execute"),
                 ("--check-batch-v1", "--other")):
        refusals.append(command(*args, expect=1))
    check([r["error"] for r in refusals] == ["M-CHANGED", "M-CONFLICT", "M-CHANGED",
          "M-CONFLICT", "M-CONFLICT"]+["M-INPUT"]*6, "unexpected refusal")
    check(before == pacman("-Q") and digest(trace.read_bytes()) == log and digest(prefs.read_bytes()) == original
          and [p for p in out.rglob("*") if p.is_file()] == [prefs], "command changed local state")
    report = dict(source=source, version=version, user=os.getuid(), catalogue=observations, checked=checked,
                  transitions=changes, batch=result, pins=pins, refusals=refusals, packages=digest(before),
                  log=log, prefs=original, unchanged=True, scope="installed-contract-only")
    (out/"results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(version, "12 package probes, 3 reads, 11 transitions, 11 refusals, no writes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    main(parser.parse_args().out)
