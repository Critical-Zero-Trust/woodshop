#!/bin/bash
# Run the lesson 4 script agent_loop.py with the Python 3.13 virtual environment of the Block 1 lesson.
# Usage: scripts/run.sh        (from any folder)
# Do the Block 1 setup first (section 3, part A, steps 1 to 4 of the Block 1 handbook): it makes the
# environment in the Block 1 lesson folder and you set ANTHROPIC_API_KEY. Set PY to use another
# Python 3.13 interpreter that has the anthropic package. The script makes paid requests.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)" || exit 1
[ $# -eq 0 ] || { echo "usage: run.sh   (no arguments)" >&2; exit 2; }
PY="${PY:-$HERE/../../2026-12-block01/.venv/bin/python}"
[ -x "$PY" ] || { echo "run.sh: no interpreter at $PY. Do the Block 1 setup first (section 3, part A, steps 1 to 4 of the Block 1 handbook), or set PY to a Python 3.13 interpreter that has the anthropic package." >&2; exit 2; }
ver="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)"
[ "$ver" = "3.13" ] || { echo "run.sh: $PY is Python ${ver:-of unknown version}, not 3.13. This lesson runs on Python 3.13 only." >&2; exit 2; }
exec "$PY" "$HERE/agent_loop.py"
