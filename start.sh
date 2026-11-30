#!/usr/bin/env bash
# Start the demo at http://127.0.0.1:8000 (override with PORT=...). Ctrl-C stops it.
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || { echo "Run ./setup.sh first."; exit 1; }
PORT="${PORT:-8000}"
echo "Box Mount + Daytona agent: http://127.0.0.1:$PORT"
exec uv run uvicorn app.main:app --port "$PORT"
