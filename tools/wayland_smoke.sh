#!/usr/bin/env bash
# Run only in the dedicated unprivileged Arch guest.
set -euo pipefail
: "${GALLERY_TEST_HOME:?set a new evidence directory}"
: "${GALLERY_TEST_IMAGES:?set the dedicated directory from tools/samples.py}"
if [[ $EUID == 0 || ${WAYLAND_DISPLAY:-} != "" || ${SWAYSOCK:-} != "" ]]; then
    echo "A separate non-root session is required" >&2
    exit 2
fi
mkdir -m 700 "$GALLERY_TEST_HOME"
export XDG_CONFIG_HOME=$GALLERY_TEST_HOME/config XDG_CACHE_HOME=$GALLERY_TEST_HOME/cache
export XDG_DATA_HOME=$GALLERY_TEST_HOME/data XDG_STATE_HOME=$GALLERY_TEST_HOME/state
mkdir -m 700 "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1
export GSK_RENDERER=cairo GDK_BACKEND=wayland GTK_A11Y=none
export LANG=C.UTF-8 LC_ALL=C.UTF-8
cd "$GALLERY_TEST_HOME"
cat > sway.conf <<'EOF'
output * mode 1920x1080
default_border none
xwayland disable
focus_follows_mouse no
seat * hide_cursor 1000
EOF
sway -c "$PWD/sway.conf" >sway.log 2>&1 &
compositor=$!
trap 'kill "$compositor" 2>/dev/null || true' EXIT
for _ in {1..100}; do
    if [[ -S "$XDG_RUNTIME_DIR/sway-ipc.$UID.$compositor.sock" ]]; then break; fi
    if ! kill -0 "$compositor" 2>/dev/null; then tail -30 sway.log; exit 3; fi
    sleep .4
done
export SWAYSOCK="$XDG_RUNTIME_DIR/sway-ipc.$UID.$compositor.sock"
export WAYLAND_DISPLAY=$(swaymsg -t get_version >/dev/null && find "$XDG_RUNTIME_DIR" -maxdepth 1 -type s -name 'wayland-*' -printf '%f\n' | head -1)
swaymsg -r -t get_outputs > outputs.json
dbus-update-activation-environment WAYLAND_DISPLAY SWAYSOCK XDG_RUNTIME_DIR GDK_BACKEND GSK_RENDERER
jq -e 'any(.[]; .active and .rect.width == 1920 and .rect.height == 1080)' outputs.json
pacman -Q sky-gallery gtk4 sway python-pillow > versions.txt
id -u >>versions.txt
gio launch /usr/share/applications/io.github.DoubleO0O.SkyGallery.desktop "$GALLERY_TEST_IMAGES/"*.png >gio.log 2>&1
cat > verify.py <<'PY'
from PIL import Image
import subprocess as sp
import time
import json
import sys
from pathlib import Path


def focused(node):
    if node.get("focused") and node.get("app_id"):
        return node
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        result = focused(child)
        if result:
            return result

def check(seq, color, tag, key):
    if key:
        # Wait for Sway to announce the new virtual keyboard before pressing.
        # Otherwise the client's first event can be a lone release.
        sp.run(["wtype", "-s", "180", "-P", key, "-s", "50", "-p", key, "-s", "180"], check=True)
    begin = time.monotonic()
    import os
    deadline = begin + int(os.environ.get("GALLERY_CHECK_TIMEOUT", "30"))
    while time.monotonic() < deadline:
        node = focused(json.loads(sp.check_output(["swaymsg", "-r", "-t", "get_tree"])))
        if node and (node["name"] or "").startswith(seq):
            sp.run(["grim", "-t", "ppm", "-g", "800,400 320x300", "center.ppm"], check=True)
            with Image.open("center.ppm") as im:
                got = im.getpixel((160, 150))
                if color:
                    ok = color == got
                else:
                    colors = im.getcolors(100000)
                    ok = (sum(n for n, p in colors if min(p) > 200) > 140
                          and sum(n for n, (r,g,b) in colors if b > 230 and 95 < r < 175 and g > r) > 600)
            if ok:
                sp.run(["grim", "-l", "1", tag+".png"], check=True)
                print(json.dumps(dict(tag=tag, app=node.get("app_id"), focused=node["focused"],
                                      rgb=got, key=key, elapsed=time.monotonic()-begin)), flush=True)
                return
        time.sleep(.35)
    sp.run(["grim", "-l", "1", tag+"-failed.png"])
    sys.exit("No expected visible pixels in " + tag)


check("01", (255,226,159), "01-first", "")
check("02", (232,249,221), "02-next", "Right")
check("03", None, "03-error", "Right")
check("02", (232,249,221), "04-recover", "Left")
sp.run(["wtype", "-s", "180", "-M", "ctrl", "-k", "w", "-m", "ctrl", "-s", "180"], check=True)
for _ in range(30):
    node = focused(json.loads(sp.check_output(["swaymsg", "-r", "-t", "get_tree"])))
    if not node or node.get("app_id") != "io.github.DoubleO0O.SkyGallery":
        break
    time.sleep(.1)
else:
    sys.exit("Gallery did not close")
PY
python3 verify.py | tee events.jsonl
swaymsg exit >/dev/null 2>&1 || true
wait "$compositor" || true
trap - EXIT
