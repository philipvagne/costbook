#!/bin/sh
# Runs every check that CI runs (except Docker). Run before pushing:  ./scripts/check-all.sh
cd "$(dirname "$0")/.." || exit 1
PY=backend/.venv/Scripts/python
[ -x "$PY" ] || PY=backend/.venv/bin/python

echo "== Backend: lint and tests"
(cd backend && ../"$PY" -m ruff check . && ../"$PY" -m ruff format --check . && ../"$PY" -m pytest -q) || exit 1
echo "== Front end: lint, types, tests"
(cd frontend && npm run lint && npm run typecheck && npm test) || exit 1
echo "== Secrets scan"
git ls-files -z | xargs -0 backend/.venv/Scripts/detect-secrets-hook --baseline .secrets.baseline \
  --exclude-files 'package-lock\.json' || exit 1
echo "All checks passed."
