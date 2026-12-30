#!/usr/bin/env bash
# Opens the demo window (software renderer). With --probe <folder> it drives itself and saves PNGs.
set -euo pipefail
source "$(dirname "$0")/env.sh"
exec cargo run --release -p acetrainer-app --bin demo -- "$@"
