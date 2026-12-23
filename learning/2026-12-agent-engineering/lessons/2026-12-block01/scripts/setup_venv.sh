#!/bin/bash
# Make the lesson's Python 3.13 virtual environment and install the one package it needs.
# The environment is created in the lesson folder, next to scripts/, as .venv
# Usage: scripts/setup_venv.sh        (run it from any folder)
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
LESSON="$(dirname "$HERE")"
if ! command -v python3.13 >/dev/null 2>&1; then
  echo "setup_venv.sh: python3.13 is not on PATH. Install Python 3.13 and run this again." >&2
  exit 2
fi
ver="$(python3.13 --version 2>&1)"
case "$ver" in
  "Python 3.13."*) ;;
  *) echo "setup_venv.sh: python3.13 reports '$ver'; Python 3.13.x is required." >&2; exit 2 ;;
esac
python3.13 -m venv "$LESSON/.venv"
"$LESSON/.venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$HERE/requirements.txt"
echo "interpreter: $("$LESSON/.venv/bin/python" --version 2>&1)"
echo "anthropic:   $("$LESSON/.venv/bin/python" -c 'import anthropic; print(anthropic.__version__)')"
echo "virtual environment: $LESSON/.venv"
