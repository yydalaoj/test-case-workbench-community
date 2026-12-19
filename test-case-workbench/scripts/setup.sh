#!/bin/sh
set -eu
ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
python3 -m venv "$ROOT_DIR/.venv"
"$ROOT_DIR/.venv/bin/python" -m pip install -r "$ROOT_DIR/backend/requirements.txt"
npm ci --prefix "$ROOT_DIR/frontend"
npm ci --prefix "$ROOT_DIR/mcp"
npm run build --prefix "$ROOT_DIR/frontend"
