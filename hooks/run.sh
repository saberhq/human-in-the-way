#!/bin/sh
# Runs one hook event: run.sh <event>, with the event's JSON on standard input.
# It never fails a session: every path out of this script exits 0.

# Where the kit is not on, leave before Python starts. The project is taken as the hook takes it: an absolute
# CLAUDE_PROJECT_DIR. Python reads a records folder only when it is a real folder, so it would do nothing here either.
case ${CLAUDE_PROJECT_DIR:-} in
  /*) [ -d "$CLAUDE_PROJECT_DIR/.ledger" ] || exit 0 ;;
  *) exit 0 ;;
esac

case $0 in
  */*) dir=${0%/*} ;;
  *) dir=. ;;
esac
here=$(CDPATH= cd -- "$dir" 2>/dev/null && pwd -P) || exit 0
root=${here%/*}

# python3 from the absolute entries of PATH only: an empty entry or `.` would run a project's own.
py=
rest=${PATH:-}:
while [ -n "$rest" ]; do
  entry=${rest%%:*}
  rest=${rest#*:}
  case $entry in
    /*) if [ -f "$entry/python3" ] && [ -x "$entry/python3" ]; then py=$entry/python3; break; fi ;;
  esac
done
[ -n "$py" ] || exit 0
# On macOS, /usr/bin/python3 without the developer tools only opens an install dialog.
if [ "$py" = /usr/bin/python3 ] && [ "$(/usr/bin/uname -s 2>/dev/null)" = Darwin ]; then
  /usr/bin/xcode-select -p >/dev/null 2>&1 || exit 0
fi

# -I: ignore PYTHONPATH, the user's own packages and the current folder.
"$py" -I "$root/lib/hitw_main.py" hook "$@"
exit 0
