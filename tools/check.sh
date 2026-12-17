#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cargo fmt --check
check_features() {
    cargo clippy --workspace --all-targets --locked "$@" -- -D warnings
    cargo test --workspace --locked "$@"
    cargo build --workspace --locked "$@"
}
check_features --no-default-features
check_features --all-features
check_features
python3 tools/acceptance.py --check
python3 -m unittest discover -s tests -v
if [ -n "${GALLERY_ISOLATED_DISPLAY:-}" ]; then
    : "${GALLERY_EVIDENCE:?Specify a private evidence directory}"
    dbus-run-session -- python3 tools/gui_smoke.py "${CARGO_TARGET_DIR:-target}/debug/sky-gallery" "$GALLERY_EVIDENCE"
fi
