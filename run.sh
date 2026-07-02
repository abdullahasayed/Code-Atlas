#!/usr/bin/env bash
# CodeAtlas — one-command run.
# Creates a virtualenv on first launch, installs pinned deps, starts the
# server (API + built frontend), and opens your browser. No API keys needed:
# the bundled sample ships with a full curated explanation cache, and an
# offline structural explainer covers everything else.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${CODEATLAS_PORT:-4870}"
PY="${PYTHON:-python3}"

if ! command -v "$PY" >/dev/null 2>&1; then
  echo "error: python3 not found. Install Python 3.10+ from https://python.org and re-run." >&2
  exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "error: Python 3.10+ required (found $("$PY" --version))." >&2
  exit 1
fi

if [ ! -d .venv ]; then
  echo "▸ creating virtualenv (first run only)…"
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

STAMP=.venv/.deps-installed
if [ ! -f "$STAMP" ] || [ backend/requirements.txt -nt "$STAMP" ]; then
  echo "▸ installing dependencies…"
  pip install --quiet --upgrade pip
  pip install --quiet -r backend/requirements.txt
  touch "$STAMP"
fi

if [ ! -f frontend/dist/index.html ]; then
  echo "note: frontend/dist missing — building it requires Node (npm install && npm run build in frontend/)." >&2
  echo "      The repository normally ships with a pre-built dist/." >&2
fi

echo "▸ CodeAtlas starting on http://localhost:$PORT"
( sleep 2.5
  if command -v open >/dev/null 2>&1; then open "http://localhost:$PORT"
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "http://localhost:$PORT"
  fi ) &

cd backend
exec python -m uvicorn codeatlas.main:app --host 127.0.0.1 --port "$PORT"
