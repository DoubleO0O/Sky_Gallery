#!/usr/bin/env bash
# Isolate tiny and read-only targets in the service's own mount namespace.
set -euo pipefail
[[ ${GALLERY_TEST_GUEST:-} == dedicated && $(uname -n) == gallery-lab && $UID == 1000 ]]
[[ $(systemd-detect-virt) = qemu && -r /etc/gallery-pacman.conf ]]
cd "$(dirname "$0")/.."
[[ $PWD == "$HOME"/dev/* && -x target/debug/sky-gallery ]]
sudo -n systemd-run --quiet --wait --pipe --collect --uid=gallery \
    --property="WorkingDirectory=$PWD" --property=NoNewPrivileges=yes \
    --property="TemporaryFileSystem=/tmp:rw,size=256K,uid=1000,gid=1000,mode=0700" \
    --property="TemporaryFileSystem=/mnt:ro,size=256K,mode=0755" \
    /usr/bin/python3 -B - <<'PY'
from pathlib import Path
import hashlib
import os
import tempfile
import shutil
import json
from PIL import Image

from gallery.engine import decode
from gallery.storage import export, SaveError, checked_trash

assert os.getuid() == 1000
assert shutil.disk_usage("/tmp").total <= 256*1024
assert os.statvfs("/mnt").f_flag & os.ST_RDONLY
with tempfile.TemporaryDirectory(dir=Path.cwd()) as name:
    root = Path(name)
    os.environ["XDG_DATA_HOME"] = str(root / "data")
    source = root / "不可丢失.png"
    Image.effect_noise((1200, 1000), 93).convert("RGB").save(source)
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    frame = decode(source, kind="png")
    for dest, expected in [(Path("/mnt/result.png"), "WRITE-READONLY"),
                           (Path("/tmp/result.png"), "WRITE-SPACE")]:
        try:
            export(source, dest, frame)
        except SaveError as error:
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            assert digest == original and not dest.exists()
            print(json.dumps(dict(case=expected, code=error.code, source_unchanged=True,
                                  sha256=digest)), flush=True)
            assert error.code == expected
        else:
            raise AssertionError("unexpected export")
    assert not list(Path("/tmp").glob(".sky-gallery-*"))
    checked_trash(source, frame.identity)
    saved = root / "data/Trash/files" / source.name
    assert not source.exists() and hashlib.sha256(saved.read_bytes()).hexdigest() == original
    assert (root / "data/Trash/info" / (source.name+".trashinfo")).is_file()
    print(json.dumps(dict(case="trash", recoverable=True, sha256=original)), flush=True)
PY
