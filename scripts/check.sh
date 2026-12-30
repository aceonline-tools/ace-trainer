#!/usr/bin/env bash
# rustfmt check, clippy with warnings denied, tests.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cargo fmt --all --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
