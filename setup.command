#!/bin/sh
# Double-click this in Finder (macOS): it runs setup.sh in a Terminal window.
cd "$(dirname "$0")" || exit 2
./setup.sh "$@"
status=$?
[ $status -ne 0 ] && { echo; echo "Press Return to close."; read -r _; }
exit $status
