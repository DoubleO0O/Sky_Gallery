"""Read a public diagnostic back through a second client on the disposable seat."""
import json
import subprocess
from pathlib import Path

from bench_support import private_seat
from gtk_journey import check


def copy_diagnostic(case, dialog, expected):
    private_seat()
    check(dialog.is_active() and dialog.copy.get_visible() and dialog.copy.is_sensitive(),
          "copy action unavailable")
    check(json.loads(dialog.last_error) == expected, "diagnostic changed before copy")
    # Wayland validates the serial from an actual input event. Emitting a
    # synthetic GTK signal alone cannot establish a clipboard selection.
    check(dialog.copy.grab_focus(), "focus copy button")
    yield from case.wait(dialog.copy.has_focus, "copy focus")
    yield from case.key("space")
    yield from case.delay(.12)
    with subprocess.Popen(["wl-paste", "--no-newline", "--type", "text"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as reader:
        try:
            yield from case.wait(lambda: reader.poll() is not None, "clipboard reader", 6)
            check(reader.returncode == 0, f"clipboard unavailable (status {reader.returncode})")
            data = reader.stdout.read(4097)
        finally:
            if reader.poll() is None:
                reader.terminate()
    check(0 < len(data) <= 4096 and data.decode() == dialog.last_error, "clipboard mismatch")
    decoded = json.loads(data)
    check(set(decoded) == {"module", "stage", "code", "next", "details"}
          and decoded == expected and decoded["next"] and decoded["stage"] and decoded["code"]
          and not any(x in str(decoded) for x in
                      (str(Path.home()), "://", "/tmp/", "/run/", "127.0.0.1", "Authorization:")),
          "clipboard privacy or fields")
    return decoded
