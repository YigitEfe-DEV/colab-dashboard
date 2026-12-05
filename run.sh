#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_PATH="$ROOT_DIR/src-tauri/target/release/colab-dashboard"
UI_DIST="$ROOT_DIR/ui/dist"

export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$HOME/.bun/bin:$PATH"

REBUILD=false
for arg in "$@"; do
  if [[ "$arg" == "--rebuild" ]]; then
    REBUILD=true
  fi
done

if [[ "$REBUILD" == "true" || ! -x "$BIN_PATH" || ! -d "$UI_DIST" ]]; then
  echo "[run] Building Colab Dashboard via scripts/setup.sh..."
  "$ROOT_DIR/scripts/setup.sh"
fi

echo "[run] Launching Colab Dashboard..."
exec "$BIN_PATH"
