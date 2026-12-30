#!/usr/bin/env bash
# Windows x64 from macOS. See docs/rust/windows-build.md.
#   scripts/windows.sh          type-check only (msvc target, needs nothing but rustup)
#   scripts/windows.sh build    linked demo.exe (windows-gnu target). Needs Zig and cargo-zigbuild, user-level.
set -euo pipefail
source "$(dirname "$0")/env.sh"
if [ "${1:-}" = build ]; then
  zig_dir=$(ls -d "$HOME"/.local/zig/zig-*/ 2>/dev/null | tail -1 || true)
  if [ -z "$zig_dir" ] || ! command -v cargo-zigbuild >/dev/null; then
    echo "scripts/windows.sh build needs Zig and cargo-zigbuild (both user-level)." >&2
    echo "  1. cargo install cargo-zigbuild" >&2
    echo "  2. Download Zig 0.17.1 for your Mac from https://ziglang.org/download/ and unpack it to ~/.local/zig/" >&2
    echo "     (so that ~/.local/zig/zig-<name>/zig exists). Details and checksum: docs/rust/windows-build.md" >&2
    exit 1
  fi
  export PATH="$zig_dir:$PATH"
  cargo zigbuild --release -p acetrainer-app --bin demo --target x86_64-pc-windows-gnu
  ls -l target/x86_64-pc-windows-gnu/release/demo.exe
else
  cargo check --workspace --all-targets --target x86_64-pc-windows-msvc
fi
