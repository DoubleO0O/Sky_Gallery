#!/usr/bin/env bash
# Start one real KMS login on the Gallery test guest, with an isolated profile.
set -euo pipefail
[[ ${GALLERY_TEST_GUEST:-} == dedicated && $(uname -n) == gallery-lab && $UID == 1000 ]]
[[ $(systemd-detect-virt) = qemu && -f /etc/gallery-pacman.conf && -e /dev/dri/card0 ]]
[[ $(cat /sys/class/tty/tty0/active) == tty8 && $(loginctl show-session self -p Active --value) == yes ]]
[[ $(loginctl show-session self -p Remote --value) == no && $(loginctl show-session self -p TTY --value) == tty8 ]]
[[ -z ${WAYLAND_DISPLAY:-} && -z ${SWAYSOCK:-} && -n ${DBUS_SESSION_BUS_ADDRESS:-} ]]
[[ $# -ge 2 && $1 =~ ^[a-z0-9-]+$ && $2 =~ ^[a-z0-9-]+$ ]]
export GALLERY_RUN="$HOME/runs/$1"
[[ ! -e $GALLERY_RUN && $(realpath -m "$GALLERY_RUN") == "$GALLERY_RUN" ]]
umask 077
mkdir -m700 "$GALLERY_RUN"
profile="$HOME/runs/$2/profile"
if [[ $1 == "$2" ]]; then
    mkdir -m700 "$profile"
else
    [[ -d $profile && $(realpath -e "$profile") == "$profile" && $(stat -c '%u:%a' "$profile") == "$UID:700" ]]
fi
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d "/run/user/$UID/gallery-kms.XXXXXXXX")
export GSK_RENDERER=cairo GDK_BACKEND=wayland GTK_A11Y=atspi LIBGL_ALWAYS_SOFTWARE=1
export XDG_CONFIG_HOME="$profile/config" XDG_DATA_HOME="$profile/data"
export XDG_CACHE_HOME="$profile/cache" XDG_STATE_HOME="$profile/state" XDG_SESSION_TYPE=wayland
export XDG_CURRENT_DESKTOP=SkyMirror XDG_SESSION_DESKTOP=sky-mirror
mkdir -p -m700 "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" "$XDG_CACHE_HOME" "$XDG_STATE_HOME"
pacman -Q gtk4 sky-gallery sky-harbor sky-mirror at-spi2-core libinput systemd > "$GALLERY_RUN/versions.txt"
loginctl show-session self -p Active -p Remote -p TTY -p User -p Seat -p Id > "$GALLERY_RUN/seat.txt"
grep -Fx 'Exec=/usr/bin/sky-mirror --session' /usr/share/wayland-sessions/sky-mirror.desktop
shift 2
if [[ ${1:-} == probe ]]; then
    set +e
    timeout --preserve-status --signal=TERM 7s /usr/bin/sky-mirror --session > "$GALLERY_RUN/mirror.log" 2>&1
    rc=$?
    set -e
    tail -25 "$GALLERY_RUN/mirror.log"
    exit "$rc"
fi
python3 -B tools/kms_journey.py "$@" 2>&1 | tee "$GALLERY_RUN/test.log"
