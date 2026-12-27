#!/usr/bin/env bash
# Only for the disposable Sky Gallery VM. The temporary signer stays on tmpfs.
set -euo pipefail
[[ ${GALLERY_TEST_GUEST:-} == dedicated && $(uname -n) == gallery-lab && $UID == 1000 ]]
[[ $(systemd-detect-virt) = qemu && $(findmnt -no FSTYPE /dev/shm) == tmpfs ]]
[[ -r /etc/gallery-pacman.conf && ! -e /var/lib/pacman/db.lck ]]
build=$(realpath -e "${1:?path to signed test inputs}")
[[ $build == "$HOME"/builds/build-* ]]
cd "$build"
sha256sum -c packages.sha256
export GNUPGHOME=/dev/shm/sky-gallery-temporary-signing
if [[ ! -d $GNUPGHOME ]]; then
    mkdir -m 700 "$GNUPGHOME"
    gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key \
        'Sky Gallery Local Test (Disposable) <lab@localhost.invalid>' ed25519 sign 2d
fi
[[ $(stat -c '%u:%a' "$GNUPGHOME") == "$UID:700" ]]
fp=$(gpg --batch --with-colons --list-secret-keys | awk -F: '/^fpr:/{print $10;exit}')
[[ $fp =~ ^[0-9A-F]{40}$ ]]
if ! sudo -n pacman-key --list-keys "$fp" >/dev/null 2>&1; then
    gpg --export "$fp" | sudo -n pacman-key --add -
    sudo -n pacman-key --lsign-key "$fp"
fi
repo="$HOME/gallery-repos/$(basename "$build")"
mkdir -p "$HOME/gallery-repos"
mkdir "$repo"
cp -- *.pkg.tar.zst "$repo"
cd "$repo"
for pkg in *.pkg.tar.zst; do
    gpg --batch --detach-sign --local-user "$fp" "$pkg"
    gpgv --keyring /etc/pacman.d/gnupg/pubring.gpg "$pkg.sig" "$pkg"
done
repo-add --include-sigs -s -k "$fp" gallery-lab.db.tar.gz ./*.pkg.tar.zst
ln -sfn "$repo" "$HOME/gallery-repos/current"
if ! systemctl is-active --quiet gallery-test-repo.service; then
    sudo -n systemd-run --unit=gallery-test-repo --collect --uid=gallery \
        --property=NoNewPrivileges=yes --property=PrivateTmp=yes \
        /usr/bin/python3 -IB -m http.server 18463 --bind 127.0.0.1 --directory "$HOME/gallery-repos"
fi
for _ in {1..20}; do
    if curl -fsSI http://127.0.0.1:18463/current/gallery-lab.db >/dev/null 2>&1; then break; fi
    sleep .25
done
cd "$HOME"
if [[ ! -e gallery-repos/original.conf ]]; then
    cp /etc/pacman.conf gallery-repos/original.conf
fi
cat /etc/gallery-pacman.conf > gallery-repos/test.conf
cat >> gallery-repos/test.conf <<'EOF'

[gallery-lab]
SigLevel = Required TrustedOnly
Server = http://127.0.0.1:18463/current
EOF
sudo -n install -m644 gallery-repos/test.conf /etc/pacman.conf
sudo -n env https_proxy="${https_proxy:-}" no_proxy=127.0.0.1,localhost \
    pacman --noconfirm --noprogressbar -Syu sky-gallery
pacman -Sl gallery-lab
pacman -Qkk sky-gallery
