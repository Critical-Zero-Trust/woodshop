#!/bin/bash
# Run one lesson script and save its output as numbered evidence, from any folder.
# Usage: scripts/run.sh <file.py> <label>     e.g. scripts/run.sh first_call.py first-call
# Uses the Python 3.13 virtual environment made by scripts/setup_venv.sh (../.venv); set PY to use another
# Python 3.13 interpreter. The output is saved in evidence/ next to this script.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)" || exit 1
cd "$HERE" || exit 1
[ $# -eq 2 ] || { echo "usage: run.sh <file.py> <label>" >&2; exit 2; }
[ -f "$1" ] || { echo "run.sh: no script named $1 in $HERE" >&2; exit 2; }
case "$2" in
  ""|*[!A-Za-z0-9._-]*) echo "run.sh: the label may hold only letters, digits, dot, underscore and hyphen" >&2; exit 2 ;;
esac
PY="${PY:-$HERE/../.venv/bin/python}"
[ -x "$PY" ] || { echo "run.sh: no interpreter at $PY. Run scripts/setup_venv.sh first, or set PY to a Python 3.13 interpreter." >&2; exit 2; }
ver="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)"
[ "$ver" = "3.13" ] || { echo "run.sh: $PY is Python ${ver:-of unknown version}, not 3.13. This lesson runs on Python 3.13 only; run scripts/setup_venv.sh." >&2; exit 2; }
mkdir -p evidence
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
last="$(ls evidence | sed -n 's/^\([0-9][0-9]\)-.*/\1/p' | sort | tail -1)"
out="$(printf 'evidence/%02d-%s.txt' $((10#${last:-0} + 1)) "$2")"
"$PY" "$1" >"$tmp" 2>&1
rc=$?
{
  echo "# $(date '+%Y-%m-%d %H:%M %Z')  $1"
  cat "$tmp"
  echo "exit $rc"
} | sed "s|$HOME|~|g" | tee "$out"
echo "saved: scripts/$out"
exit $rc
