#!/usr/bin/env bash
# Isolate tiny and read-only targets in the service's own mount namespace.
set -euo pipefail
[[ ${GALLERY_TEST_GUEST:-} == dedicated && $(uname -n) == gallery-lab && $UID == 1000 ]]
[[ $(systemd-detect-virt) = qemu && -r /etc/gallery-pacman.conf ]]
cd "$(dirname "$0")/.."
[[ $PWD == "$HOME"/dev/* && -x target/debug/sky-gallery ]]
[[ $# == 1 || ( $# == 2 && $2 == --installed ) ]]
[[ $1 =~ ^[a-z0-9-]+$ && ! -e $HOME/runs/$1 && ! -L $HOME/runs/$1 ]]
[[ ! -e /var/lib/pacman/db.lck ]]
sudo -n systemd-run --quiet --wait --pipe --collect --uid=gallery \
    --property="WorkingDirectory=$PWD" --property=NoNewPrivileges=yes \
    --property="TemporaryFileSystem=/tmp:rw,size=256K,uid=1000,gid=1000,mode=0700" \
    --property="TemporaryFileSystem=/mnt:ro,size=256K,mode=0755" \
    /usr/bin/python3 -IB "$PWD/tools/write_cases.py" "$HOME/runs/$1" --outer-mount "$(stat -Lc '%i' /proc/self/ns/mnt)" "${@:2}"
