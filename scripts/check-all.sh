#!/bin/sh
# Runs every check that CI runs (except Docker). Run before pushing:  ./scripts/check-all.sh
# Nothing here may wait for keyboard input: CI=true makes tools run in non-interactive mode,
# stdin is closed for every step, and each slow step has a time limit (so a hang becomes a
# clear "timed out" failure instead of an endless wait).
# A test run must also not be hollow: it fails if any test was skipped or if none passed.
cd "$(dirname "$0")/.." || exit 1
export CI=true
PY=backend/.venv/Scripts/python
[ -x "$PY" ] || PY=backend/.venv/bin/python
SECRETS_HOOK=backend/.venv/Scripts/detect-secrets-hook
[ -x "$SECRETS_HOOK" ] || SECRETS_HOOK=backend/.venv/bin/detect-secrets-hook
LOG=$(mktemp)
TMPDIR_CHECK=$(mktemp -d)
trap 'rm -rf "$LOG" "$TMPDIR_CHECK"' EXIT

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

# count <word>: the number in front of <word> (e.g. "3 skipped") in the last test output, or 0.
# (The last match: vitest prints a "Test Files" line and then a "Tests" line.)
count() {
  grep -Eo "[0-9]+ $1" "$LOG" | tail -1 | grep -Eo '[0-9]+' || echo 0
}

# run_tests <label> <seconds> <command...>: run a test command, show its output, then require
# at least one passed test and no skipped tests.
run_tests() {
  label=$1
  limit=$2
  shift 2
  run "$limit" "$@" > "$LOG" 2>&1
  status=$?
  cat "$LOG"
  [ "$status" -eq 0 ] || return 1
  passed=$(count passed)
  skipped=$(count skipped)
  echo "Tests ($label): $passed passed, $skipped skipped"
  if [ "$skipped" -gt 0 ]; then
    echo "FAILED: $skipped test(s) were skipped. Skipped tests prove nothing."
    return 1
  fi
  if [ "$passed" -eq 0 ]; then
    echo "FAILED: no tests passed. An empty test run proves nothing."
    return 1
  fi
}

echo "== Backend: lint and tests"
(
  cd backend || exit 1
  run 60 ../"$PY" -m ruff check . &&
    run 60 ../"$PY" -m ruff format --check . &&
    run_tests backend 180 ../"$PY" -m pytest -q
    # (pytest includes test_models_and_migrations_agree, which is "alembic check" on a fresh
    # test database, so a model/migration mismatch fails here.)
) || exit 1

echo "== Front end: lint, types, tests"
(
  cd frontend || exit 1
  run 120 npm run lint &&
    run 120 npm run typecheck &&
    run_tests frontend 180 npm test && # "npm test" is "vitest run": runs once and exits
    run 120 npm run build &&
    # The TypeScript types for the API must match the committed OpenAPI file (CI checks this
    # too). They are generated into a temporary folder and compared, so nothing is overwritten.
    run 120 npx openapi-typescript src/api/openapi.json -o "$TMPDIR_CHECK/schema.d.ts" &&
    {
      cmp -s "$TMPDIR_CHECK/schema.d.ts" src/api/schema.d.ts ||
        {
          echo "FAILED: src/api/schema.d.ts is out of date. Run: npm run gen:api"
          false
        }
    }
) || exit 1

echo "== Secrets scan"
# (This step reads the file list from a pipe, so it calls timeout directly, not run.)
git ls-files -z | timeout 60 xargs -0 "$SECRETS_HOOK" \
  --baseline .secrets.baseline --exclude-files 'package-lock\.json' || exit 1

echo "All checks passed."
