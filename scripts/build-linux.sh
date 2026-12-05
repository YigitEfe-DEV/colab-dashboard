#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UI_DIR="$ROOT_DIR/ui"
TAURI_DIR="$ROOT_DIR/src-tauri"

info()  { printf "\033[1;34m[build-linux]\033[0m %s\n" "$*"; }
ok()    { printf "\033[1;32m[ok]\033[0m          %s\n" "$*"; }
fail()  { printf "\033[1;31m[error]\033[0m       %s\n" "$*" >&2; exit 1; }

if command -v bun >/dev/null 2>&1; then
  RUNNER="bunx"
  PM="bun"
elif command -v npx >/dev/null 2>&1; then
  RUNNER="npx --yes"
  PM="npm"
else
  fail "Neither bun nor npm/npx was found. Run scripts/setup.sh first."
fi

info "Building frontend (ui/dist) with $PM..."
cd "$UI_DIR"
if [[ "$PM" == "bun" ]]; then
  bun install --frozen-lockfile 2>/dev/null || bun install
  bun run build
else
  npm ci 2>/dev/null || npm install
  npm run build
fi

info "Bundling Linux packages (.AppImage / .deb) via @tauri-apps/cli..."
cd "$ROOT_DIR"
# shellcheck disable=SC2086
$RUNNER @tauri-apps/cli@2 build --bundles appimage,deb

BUNDLE_DIR="$TAURI_DIR/target/release/bundle"
ok "Linux bundles created under: $BUNDLE_DIR"
if [[ -d "$BUNDLE_DIR" ]]; then
  find "$BUNDLE_DIR" -maxdepth 2 -type f \( -name "*.AppImage" -o -name "*.deb" \) -print || true
fi
