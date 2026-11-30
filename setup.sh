#!/usr/bin/env bash
# One-time setup. Fill in .env first (copy .env.example), then run:  ./setup.sh
# Installs dependencies, then checks every prerequisite end to end so problems
# show up here rather than in the middle of a demo.
set -euo pipefail
cd "$(dirname "$0")"

fail() { echo "  ✗ $1"; exit 1; }
get() { grep -E "^$1=" .env | head -1 | cut -d= -f2- | tr -d "\"'\r "; }

echo "==> Checking prerequisites"
command -v uv >/dev/null || fail "uv is not installed: https://docs.astral.sh/uv/"
[ -f .env ] || fail ".env not found: cp .env.example .env and fill it in"
for key in DAYTONA_API_KEY ANTHROPIC_API_KEY BOX_JWT_CONFIG BOX_FOLDER_ID; do
  [ -n "$(get "$key")" ] || fail "$key is empty in .env"
done
[ -f "$(get BOX_JWT_CONFIG)" ] || fail "Box JWT config not found at $(get BOX_JWT_CONFIG)"
BIN="$(get BOX_MOUNT_BINARY)"; BIN="${BIN:-vendor/box-mount}"
[ -f "$BIN" ] || fail "Box Mount binary not found at $BIN (private preview: see vendor/README.md)"
echo "  ✓ .env, JWT config and Box Mount binary present"

echo "==> Installing dependencies"
uv sync

echo "==> Checking Box access (JWT)"
uv run python - <<'PY'
import sys
from dotenv import load_dotenv; load_dotenv(".env", override=True)
from app import box_auth
box = box_auth.client()
me = box.users.get_user_me()
print(f"  ✓ JWT auth works, acting as service account: {me.login}")
try:
    folder = box.folders.get_folder_by_id(box_auth.folder_id())
    print(f"  ✓ demo folder visible: {folder.name}")
except Exception:
    print(f"  ✗ the service account can't see folder {box_auth.folder_id()}.")
    print(f"    In Box, share that folder with {me.login} as Editor, then rerun ./setup.sh")
    sys.exit(1)
PY

echo "==> Seeding the demo folder (Incoming/q3-sales.csv, empty Reviewed/)"
uv run python seed_box.py

echo
echo "Setup complete. Start the demo with:   ./start.sh"
