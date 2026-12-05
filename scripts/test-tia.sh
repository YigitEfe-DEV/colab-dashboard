#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

export PYTHONDONTWRITEBYTECODE=1

if [[ -x "${REPO_ROOT}/e2e/.venv/bin/python" ]]; then
  exec "${REPO_ROOT}/e2e/.venv/bin/python" -B "${SCRIPT_DIR}/tia.py" "$@"
fi

exec python3 -B "${SCRIPT_DIR}/tia.py" "$@"
