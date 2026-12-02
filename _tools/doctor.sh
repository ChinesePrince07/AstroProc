#!/bin/sh
# Setup check: looks at what the tools depend on and names the fix for each problem.
# Options are passed through, e.g.  ./doctor.sh --offline
cd "$(dirname "$0")" || exit 2
for py in astrogui/.venv/bin/python */.venv/bin/python; do
  [ -x "$py" ] && exec "$py" doctor.py "$@"
done
if command -v python3 >/dev/null 2>&1; then
  exec python3 doctor.py "$@"
fi
echo "No Python found. Run setup (setup.sh or setup.command) in the AstroProc folder first."
exit 2
