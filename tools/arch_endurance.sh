#!/usr/bin/env bash
# Foreground qualification on a dedicated Arch guest. Each run owns a new directory.
set -euo pipefail
umask 077
[[ ${GALLERY_TEST_GUEST:-} == dedicated && $(uname -n) == gallery-lab && $UID == 1000 ]]
[[ $# == 3 && $1 =~ ^soak-full-[a-z0-9-]+$ && $2 =~ ^[0-9a-f]{40}$ && $3 =~ ^[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$ ]]
[[ $(systemd-detect-virt) == qemu && $(nproc) == 4 && $(cat /sys/class/tty/tty0/active) == tty1 ]]
[[ ! -e /var/lib/pacman/db.lck && -f /etc/gallery-pacman.conf && ! -e $HOME/runs/$1 ]]
[[ $(cat /usr/share/doc/sky-gallery/SOURCE_COMMIT) == "$2" && $(pacman -Q sky-gallery) == "sky-gallery $3" ]]
[[ $(df -BM --output=avail / | tail -1 | tr -dc '0-9') -ge 2048 ]]
[[ -z ${DISPLAY:-} && -z ${WAYLAND_DISPLAY:-} && -z ${SWAYSOCK:-} ]]
if pgrep -x 'sway|pacman|cargo|makepkg|sky-gallery|sky-harbor|sky-mirror' >/dev/null; then exit 1; fi
cd "$(dirname "$0")/.."
export LC_ALL=C.UTF-8 PYTHONDONTWRITEBYTECODE=1
run=$HOME/runs/$1
set -C
log=$HOME/$1.log
exec > "$log" 2>&1
trap 'rc=$?; date -u; printf "qualification-exit=%d\n" "$rc"' EXIT
date -u
printf 'driver=%s\n' "$$"
cat /proc/sys/kernel/random/boot_id
sha256sum tools/{arch_session.sh,arch_endurance.sh,endurance.py,endurance_report.py,bench_support.py}
mapfile -t names < <(pacman -Qq | grep -E '^sky-gallery(-[a-z]+)?$')
[[ ${#names[@]} == 13 ]]
pacman -Qkk "${names[@]}"
dbus-run-session -- bash tools/arch_session.sh "$run" python3 -B tools/endurance.py "$run/journey" \
    --photos "$HOME/fixtures/photos01" --large "$HOME/fixtures/large01"
python3 -B tools/endurance_report.py "$run/journey" > "$run/journey/report.json"
pacman -Qkk "${names[@]}"
cat "$run/journey/report.json"
