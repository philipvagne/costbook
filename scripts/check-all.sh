#!/bin/sh
# Runs every check that CI runs (except Docker). Run before pushing:  ./scripts/check-all.sh
# Nothing here may wait for keyboard input: CI=true makes tools run in non-interactive mode,
# stdin is closed for every step, and each slow step has a time limit (so a hang becomes a
# clear "timed out" failure instead of an endless wait).
cd "$(dirname "$0")/.." || exit 1
export CI=true
PY=backend/.venv/Scripts/python
[ -x "$PY" ] || PY=backend/.venv/bin/python

# run <seconds> <command...>: run a command with a time limit and no stdin.
run() {
  limit=$1
  shift
  timeout "$limit" "$@" < /dev/null
  status=$?
  if [ "$status" -eq 124 ]; then
    echo "TIMED OUT after ${limit}s: $*"
  fi
  return "$status"
}

echo "== Backend: lint and tests"
(
  cd backend || exit 1
  run 60 ../"$PY" -m ruff check . &&
    run 60 ../"$PY" -m ruff format --check . &&
    run 180 ../"$PY" -m pytest -q
) || exit 1

echo "== Front end: lint, types, tests"
(
  cd frontend || exit 1
  run 120 npm run lint &&
    run 120 npm run typecheck &&
    run 180 npm test # "npm test" is "vitest run": runs once and exits, never watch mode
) || exit 1

echo "== Secrets scan"
# (This step reads the file list from a pipe, so it calls timeout directly, not run.)
git ls-files -z | timeout 60 xargs -0 backend/.venv/Scripts/detect-secrets-hook \
  --baseline .secrets.baseline --exclude-files 'package-lock\.json' || exit 1

echo "All checks passed."
