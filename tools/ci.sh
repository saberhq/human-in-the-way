#!/bin/sh
# Runs every check of the kit, each step named, and exits 1 when any step failed.
# Usage: sh tools/ci.sh   (from any folder; it works in the repository's root)
# Reads the repository; writes only Python's caches. Set PYTHON to choose the Python (default: python3).

here=$(CDPATH= cd -- "$(dirname -- "$0")" 2>/dev/null && pwd -P) || exit 2
cd "${here%/*}" || exit 2

py=${PYTHON:-python3}
failed=""
PAGE_TEST=tests/page/check.mjs

step() {
  name=$1
  shift
  echo "== $name"
  if "$@"; then
    echo "-- $name: ok"
  else
    echo "-- $name: FAILED"
    failed="$failed $name"
  fi
}

skip() {
  echo "== $1"
  echo "-- $1: skipped: $2"
}

step suite "$py" -I -m unittest discover -s tests -t .
step secrets "$py" -I tools/scan_secrets.py
step secrets-history "$py" -I tools/scan_secrets.py --history
step personal "$py" -I tools/scan_personal.py
step personal-history "$py" -I tools/scan_personal.py --history
step branding "$py" -I tools/check_branding.py

if command -v claude >/dev/null 2>&1; then
  step validate claude plugin validate . --strict --profile directory
else
  skip validate "claude is not installed"
fi

if [ ! -f "$PAGE_TEST" ]; then
  skip page "$PAGE_TEST does not exist yet"
elif command -v node >/dev/null 2>&1; then
  step page node "$PAGE_TEST"
else
  skip page "node is not installed"
fi

if [ -n "$failed" ]; then
  echo "failed:$failed"
  exit 1
fi
echo "every step that ran passed"
