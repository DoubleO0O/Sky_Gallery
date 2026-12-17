#!/usr/bin/env bash
# Run a single command under a private, headless Sway seat in the Arch test VM.
set -euo pipefail
[[ ${GALLERY_TEST_GUEST:-} == dedicated && $(uname -n) == gallery-lab && $UID == 1000 ]]
[[ $(systemd-detect-virt) = qemu && -r /etc/gallery-pacman.conf ]]
[[ -z ${WAYLAND_DISPLAY:-} && -z ${SWAYSOCK:-} && -n ${DBUS_SESSION_BUS_ADDRESS:-} ]]
[[ $# -gt 1 ]]
evidence=$(realpath -m "$1")
shift
[[ $evidence == "$HOME"/runs/* && ! -e $evidence ]]
mkdir -p -m700 "$evidence"
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d "/run/user/$UID/gallery-seat.XXXXXXXX")
export GSK_RENDERER=cairo GDK_BACKEND=wayland GTK_A11Y=none
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1
export XDG_CONFIG_HOME="$evidence/config" XDG_DATA_HOME="$evidence/data"
export XDG_CACHE_HOME="$evidence/cache" XDG_STATE_HOME="$evidence/state"
export GALLERY_RUN="$evidence"
mkdir -m700 "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" "$XDG_CACHE_HOME" "$XDG_STATE_HOME"
cat > "$evidence/sway.conf" <<'EOF'
output * mode 1920x1080
default_border none
xwayland disable
focus_follows_mouse no
seat * hide_cursor 850
EOF
backends=headless
if [[ ${3:-} == tools/pinch_journey.py ]]; then
    [[ $(cat /sys/class/tty/tty0/active) == tty8 && $(loginctl show-session self -p Active --value) == yes ]]
    [[ $(loginctl show-session self -p Remote --value) == no && $(loginctl show-session self -p TTY --value) == tty8 ]]
    backends=headless,libinput
fi
WLR_BACKENDS="$backends" sway -c "$evidence/sway.conf" > "$evidence/compositor.log" 2>&1 &
pid=$!
export SWAYSOCK="$XDG_RUNTIME_DIR/sway-ipc.$UID.$pid.sock"
cleanup() {
    if [[ -n ${keyboard:-} ]]; then
        kill "$keyboard" 2>/dev/null || true
        wait "$keyboard" 2>/dev/null || true
    fi
    swaymsg exit >/dev/null 2>&1 || kill "$pid" 2>/dev/null || true
    wait "$pid" || true
    rmdir "$XDG_RUNTIME_DIR" 2>/dev/null || true
}
trap cleanup EXIT
for _ in {1..150}; do
    [[ ! -S $SWAYSOCK ]] || break
    kill -0 "$pid" 2>/dev/null || { tail "$evidence/compositor.log"; exit 2; }
    sleep .1
done
mapfile -t sockets < <(find "$XDG_RUNTIME_DIR" -maxdepth 1 -type s -name 'wayland-*' -printf '%f\n')
[[ ${#sockets[@]} == 1 && -S $SWAYSOCK ]]
export WAYLAND_DISPLAY=${sockets[0]}
# A seat with zero input capabilities will not send wl_keyboard.enter.
# Keep one idle input device registered for the entire test, without typing.
wtype -s 86400000 &
keyboard=$!
for _ in {1..60}; do
    swaymsg -r -t get_inputs | jq -e 'any(.[]; .type == "keyboard")' >/dev/null && break
    sleep .1
done
swaymsg -r -t get_inputs | jq -e 'any(.[]; .type == "keyboard")' >/dev/null
dbus-update-activation-environment WAYLAND_DISPLAY SWAYSOCK XDG_RUNTIME_DIR GDK_BACKEND GSK_RENDERER \
    XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME XDG_STATE_HOME
swaymsg -r -t get_outputs > "$evidence/outputs.json"
jq -e 'any(.[]; .active and .rect.width == 1920 and .rect.height == 1080)' "$evidence/outputs.json"
pacman -Q gtk4 sway python-pillow bubblewrap > "$evidence/versions.txt"
id -u >> "$evidence/versions.txt"
"$@" 2>&1 | tee "$evidence/test.log"
