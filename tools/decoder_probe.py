"""Test-only occupant of the worker path in one transient service's private mount."""
import json
import os
from pathlib import Path
import resource
import socket
import subprocess
import sys


def main():
    if (Path(__file__) != Path("/app/worker.py") or Path.cwd() != Path("/tmp") or
            os.environ.get("HOME") != "/tmp" or len(sys.argv) != 2):
        raise SystemExit("private decoder only")
    request = json.loads(sys.argv[1])
    if request.get("kind") == "stall-test":
        # Exercise the real process watchdog with a harmless sleeping child.
        subprocess.run(["/usr/bin/sleep", "60"], check=True)
        return
    if request.get("kind") != "boundary-test":
        raise SystemExit("test request only")
    # The only socket target is the test process's live loopback listener.
    result = {"network": os.stat("/proc/self/ns/net").st_ino,
              "mount": os.stat("/proc/self/ns/mnt").st_ino,
              "pid": os.stat("/proc/self/ns/pid").st_ino,
              "scratch": str(Path.cwd()), "network_denied": False, "write_denied": False,
              "limits": [resource.getrlimit(limit)[0] for limit in
                         (resource.RLIMIT_AS, resource.RLIMIT_CPU, resource.RLIMIT_NOFILE,
                          resource.RLIMIT_FSIZE, resource.RLIMIT_CORE)]}
    with socket.socket() as conn:
        conn.settimeout(1)
        try:
            conn.connect(("127.0.0.1", request["port"]))
        except OSError:
            result["network_denied"] = True
    target = Path(request["target"])
    if (not target.is_absolute() or ".." in target.parts or target.parent.parent.name != "runs"
            or not target.parent.name.startswith("boundary-") or target.name != "decoder-must-not-create"):
        raise SystemExit("probe path")
    try:
        with target.open("xb") as out:
            out.write(b"unexpected")
    except OSError:
        result["write_denied"] = True
    result["private_scratch"] = not Path("/tmp/check").exists()
    Path("/tmp/check").write_bytes(b"scratch")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
