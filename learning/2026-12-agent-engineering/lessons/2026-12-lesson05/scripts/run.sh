#!/bin/bash
# Run one lesson 5 script with the Python 3.13 virtual environment of the Block 1 lesson.
# Usage: scripts/run.sh <script.py> [arguments]        (from any folder)
# Do the Block 1 setup first (section 3, part A, steps 1 to 4 of the Block 1 handbook): it makes the
# environment in the Block 1 lesson folder, and you set ANTHROPIC_API_KEY. Set PY to use another
# Python 3.13 interpreter that has the anthropic package. agent_tires.py and tools_loop.py make paid requests.
# The tire scripts start the calculation with the Python in TIRE_VENV; when it is not set, the Block 1
# environment is used for that too.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)" || exit 1
[ $# -ge 1 ] || { echo "usage: run.sh <script.py> [arguments]" >&2; exit 2; }
name="$1"; shift
case "$name" in
  */*|.*|"") echo "run.sh: give a script name from scripts/, with no folder" >&2; exit 2 ;;
  *.py) ;;
  *) echo "run.sh: $name is not a .py file" >&2; exit 2 ;;
esac
[ -f "$HERE/$name" ] || { echo "run.sh: no script named $name in $HERE" >&2; exit 2; }
BLOCK1="$HERE/../../2026-12-block01"
PY="${PY:-$BLOCK1/.venv/bin/python}"
[ -x "$PY" ] || { echo "run.sh: no interpreter at $PY. Do the Block 1 setup first (section 3, part A, steps 1 to 4 of the Block 1 handbook), or set PY to a Python 3.13 interpreter that has the anthropic package." >&2; exit 2; }
ver="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)"
[ "$ver" = "3.13" ] || { echo "run.sh: $PY is Python ${ver:-of unknown version}, not 3.13. This lesson runs on Python 3.13 only." >&2; exit 2; }
if [ -z "${TIRE_VENV:-}" ]; then TIRE_VENV="$(cd "$BLOCK1" && pwd)/.venv"; export TIRE_VENV; fi
exec "$PY" "$HERE/$name" "$@"
