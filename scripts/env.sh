# Sourced by the other scripts: finds rustup's cargo without touching shell profile files, goes to the repo root.
export PATH="$HOME/.cargo/bin:$PATH"
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
