#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

PY_CMD=""
for candidate in "./venv/bin/python" "./.venv/bin/python" "$(command -v python3 || true)" "$(command -v python || true)"; do
  if [ -n "$candidate" ] && [ -x "$candidate" ]; then
    if "$candidate" -c "import uvicorn, fastapi, xlrd, docx, openpyxl" >/dev/null 2>&1; then
      PY_CMD="$candidate"
      break
    fi
  fi
done

if [ -z "$PY_CMD" ]; then
  PY_CMD="$(command -v python3 || command -v python)"
  if [ -z "$PY_CMD" ]; then
    echo "[ERROR] Python 3 not found. Please install Python 3.10+ first."
    exit 1
  fi
  echo "[SwimMatric] Installing Python dependencies..."
  "$PY_CMD" -m pip install -r requirements.txt
fi

exec "$PY_CMD" run.py "$@"
