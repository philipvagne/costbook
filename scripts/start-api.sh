#!/bin/sh
# Starts the Python API for development (restarts by itself when you edit code).
# Run from Git Bash:  ./scripts/start-api.sh
cd "$(dirname "$0")/../backend" || exit 1

PY=.venv/Scripts/python
[ -x "$PY" ] || PY=.venv/bin/python
if [ ! -x "$PY" ]; then
  echo "No virtual environment found. Create it once with:"
  echo "  cd backend && py -3.15 -m venv .venv && .venv/Scripts/python -m pip install -r requirements-dev.txt"
  exit 1
fi
if [ ! -f ../.env ]; then
  echo "No .env file. Copy .env.example to .env and set the database password in it."
  exit 1
fi

# Check the database first, so a stopped database gives a clear message instead of a long error.
"$PY" -c "
from sqlalchemy import text
from app.db import engine
try:
    with engine.connect() as c:
        c.execute(text('SELECT 1'))
except Exception as e:
    print('Cannot reach the database:', type(e).__name__)
    print('See \"If the database is not running\" in README.md.')
    raise SystemExit(1)
" || exit 1

"$PY" -m alembic upgrade head || exit 1
exec "$PY" -m uvicorn app.main:app --reload --port 8000
