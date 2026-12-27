#!/usr/bin/env bash
# Package a named commit. Refuse to reuse a directory containing old inputs.
set -euo pipefail
cd "$(dirname "$0")/../.."
rev=$(git rev-parse --verify "${2:-HEAD}^{commit}")
release=${3:-1}
mode=${4:-regular}
[[ $# -le 4 && $release =~ ^[1-9][0-9]*$ && ( $mode == regular || $mode == --legacy-executable-stamp ) ]]
out=$(realpath -m "${1:?new output directory required}")
mkdir -m 700 "$out"
version=$(git show "$rev:Cargo.toml" | awk -F'"' '/^version =/{print $2;exit}')
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
export SOURCE_DATE_EPOCH=$(git show -s --format=%ct "$rev")
name=sky-gallery-$version
printf '%s\n' "$rev" > "$out/SOURCE_COMMIT"
# A disk-backed stamp can inherit executable bits on shared filesystems. Supply
# the regular stamp as content so the archive never depends on the output mount.
stamp=(--add-virtual-file="$name/SOURCE_COMMIT:$rev"$'\n')
if [[ $mode == --legacy-executable-stamp ]]; then
    # For exact re-creation of older archives only. This is a new output file.
    chmod u+x "$out/SOURCE_COMMIT"
    stamp=(--add-file="$out/SOURCE_COMMIT")
fi
git -c tar.umask=0002 archive --format=tar --prefix="$name/" "${stamp[@]}" "$rev" |
    gzip -n > "$out/$name.tar.gz"
if [[ $mode == --legacy-executable-stamp ]]; then
    chmod u-x "$out/SOURCE_COMMIT"
fi
cd "$out"
tar tzf "$name.tar.gz" | grep -Fx "$name/SOURCE_COMMIT"
hash=$(sha256sum "$name.tar.gz" | cut -d' ' -f1)
tar -xOzf "$name.tar.gz" "$name/packaging/arch/PKGBUILD.in" |
    sed "s/@HASH@/$hash/;s/@VERSION@/$version/;s/@RELEASE@/$release/" > PKGBUILD
printf '%s\n' "$SOURCE_DATE_EPOCH" > SOURCE_DATE_EPOCH
sha256sum PKGBUILD "$name.tar.gz" SOURCE_COMMIT SOURCE_DATE_EPOCH > SHA256SUMS
cat SHA256SUMS
