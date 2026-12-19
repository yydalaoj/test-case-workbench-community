#!/bin/sh
set -eu
ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
if [ ! -x "$ROOT_DIR/.venv/bin/python" ]; then
  python3 -m venv "$ROOT_DIR/.venv"
fi
"$ROOT_DIR/.venv/bin/python" -m pip install -r "$ROOT_DIR/backend/requirements-desktop.txt"
npm ci --prefix "$ROOT_DIR/frontend"
npm ci --prefix "$ROOT_DIR/mcp"
npm ci --prefix "$ROOT_DIR/desktop"
npm run build --prefix "$ROOT_DIR/frontend"
printf '%s\n' 'Desktop build environment is ready. Run: npm run make --prefix test-case-workbench/desktop'
