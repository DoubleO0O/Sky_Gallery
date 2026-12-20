"""Open one real 12 MP still in a fresh directory containing 10,000 distinct JPEGs."""
import argparse
import json
from pathlib import Path
import shutil
import time

from PIL import Image

from benchmark import observe, verify_inputs, elapsed
from bench_support import Process, private_seat


def run(args):
    root = private_seat()
    args.evidence.mkdir(mode=0o700)
    reference = verify_inputs(args.photos)[0]
    if args.installed:
        (args.evidence/"identity.json").write_text(json.dumps({
            "source": Path("/usr/share/doc/sky-gallery/SOURCE_COMMIT").read_text().strip(),
            "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
            "image": reference["sha256"], "utc_ns": time.time_ns()}))
    folder = root/"large"
    folder.mkdir(mode=0o700)
    selected = folder/reference["name"]
    shutil.copyfile(args.photos/reference["name"], selected)
    for i in range(1, 10000):
        sample = Image.new("RGB", (40, 30), (i % 251, i//251, (i*3) % 251))
        sample.save(folder/f"{i+10000} 小图.jpg", quality=92, comment=str(i))
    command = ["/usr/bin/sky-gallery" if args.installed else "target/debug/sky-gallery", str(selected)]
    with (args.evidence/"viewer.log").open("xb") as log:
        viewer = Process(command, log)
        try:
            result = observe(viewer, 0, reference, viewer.start)
            until = time.monotonic()+30
            while time.monotonic() < until:
                viewer.read()
                ended = [e for e in viewer.events if e["event"] == "scan_end"]
                if ended:
                    break
                time.sleep(.03)
            request = next(e for e in viewer.events if e["event"] == "request")
            begin = next(e for e in viewer.events if e["event"] == "scan_begin")
            end = next(e for e in viewer.events if e["event"] == "scan_end")
            if not (request["ns"] < begin["ns"] <= end["ns"] and end["count"] == 10000
                    and end["index"] == 0 and request["count"] == 1):
                raise AssertionError(viewer.events)
            result.update(count=end["count"], request_ms=elapsed(viewer.start, request["ns"]),
                          scan_start_ms=elapsed(viewer.start, begin["ns"]),
                          scan_end_ms=elapsed(viewer.start, end["ns"]))
            print(result)
            (args.evidence/"measurements.json").write_text(json.dumps(result, indent=2))
        finally:
            (args.evidence/"events.json").write_text(json.dumps(viewer.events))
            viewer.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--photos", type=Path, required=True)
    parser.add_argument("--installed", action="store_true")
    run(parser.parse_args())
