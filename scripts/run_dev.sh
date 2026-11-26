#!/usr/bin/env bash
# Start the backend (port 8000) and frontend (port 5173) together for local development.
#
#   ./scripts/run_dev.sh          # uses your .env and frontend/.env
#   ./scripts/run_dev.sh --demo   # no Google account or trained model needed:
#                                 # mock Gmail inbox, keyword model, demo sign-in button
#
# Stop both with Ctrl+C.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-}"
if [[ -z "$PYTHON" ]]; then
  if [[ -x .venv/bin/python ]]; then PYTHON=.venv/bin/python; else PYTHON=python3; fi
fi

if [[ "${1:-}" == "--demo" ]]; then
  echo "Demo mode: mock Gmail, keyword model, DEV_LOGIN=true (local only)."
  export GMAIL_MODE=mock MODEL_MODE=mock DEV_LOGIN=true
  export DATABASE_URL="${DATABASE_URL:-sqlite:///./demo.db}"
  export SESSION_SECRET="${SESSION_SECRET:-$("$PYTHON" -c 'import secrets; print(secrets.token_urlsafe(32))')}"
  export VITE_USE_MOCK=false VITE_API_BASE_URL=http://localhost:8000
elif [[ ! -f .env ]]; then
  echo "No .env found. Copy .env.example to .env first, or run with --demo." >&2
  exit 1
fi

if [[ ! -d frontend/node_modules ]]; then
  (cd frontend && npm install)
fi

cleanup() { kill 0 2>/dev/null || true; }
trap cleanup EXIT INT TERM

"$PYTHON" -m uvicorn backend.main:app --reload --port 8000 &
(cd frontend && npm run dev -- --port 5173) &

echo
echo "Backend:  http://localhost:8000   (API docs: http://localhost:8000/docs)"
echo "Frontend: http://localhost:5173"
wait
