#!/bin/sh
# Runs every tool's tests (astrocore, deepskyproc, cometproc, astroplan, planetproc, solarproc, lunarproc, eclipseproc, astrogui) with each tool's own Python.
# Options are passed through, e.g.  ./run_all_tests.sh --quick   or   --install-pytest
cd "$(dirname "$0")" || exit 2
if command -v python3 >/dev/null 2>&1; then
  exec python3 run_all_tests.py "$@"
else
  exec python run_all_tests.py "$@"
fi
