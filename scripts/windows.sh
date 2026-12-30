#!/usr/bin/env bash
# Windows x64 from macOS. See docs/rust/windows-build.md.
#   scripts/windows.sh          type-check only (msvc target, needs nothing but rustup)
#   scripts/windows.sh build    ON HOLD until the owner agrees to Zig (see the doc). Linked demo.exe (windows-gnu target, needs zig and cargo-zigbuild, user-level)
set -euo pipefail
source "$(dirname "$0")/env.sh"
if [ "${1:-}" = build ]; then
  export PATH="$(ls -d "$HOME"/.local/zig/zig-*/ | tail -1):$PATH"
  cargo zigbuild --release -p acetrainer-app --bin demo --target x86_64-pc-windows-gnu
  ls -l target/x86_64-pc-windows-gnu/release/demo.exe
else
  cargo check --workspace --all-targets --target x86_64-pc-windows-msvc
fi
