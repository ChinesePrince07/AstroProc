#!/bin/sh
# One-click setup for Linux and macOS: installs uv (a small Python manager) if needed, downloads
# Python 3.13, gives every tool its own .venv, then starts AstroProc. Needs internet.
# Run it again any time: tools that are ready are skipped. Options go to _tools/setup_all.py (e.g. --rebuild).
cd "$(dirname "$0")" || exit 2
UVEXE=$(command -v uv 2>/dev/null)
[ -z "$UVEXE" ] && [ -x "$HOME/.local/bin/uv" ] && UVEXE="$HOME/.local/bin/uv"
[ -z "$UVEXE" ] && [ -x "$HOME/.cargo/bin/uv" ] && UVEXE="$HOME/.cargo/bin/uv"
if [ -z "$UVEXE" ]; then
  echo "Installing uv (https://docs.astral.sh/uv) ..."
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  elif command -v wget >/dev/null 2>&1; then
    wget -qO- https://astral.sh/uv/install.sh | sh
  else
    echo "Need curl or wget to download uv. Install one, or install uv yourself: https://docs.astral.sh/uv"
    exit 2
  fi
  [ -x "$HOME/.local/bin/uv" ] && UVEXE="$HOME/.local/bin/uv"
  [ -z "$UVEXE" ] && [ -x "$HOME/.cargo/bin/uv" ] && UVEXE="$HOME/.cargo/bin/uv"
fi
if [ -z "$UVEXE" ]; then
  echo "Could not install uv. Check your internet connection."
  exit 2
fi
UV="$UVEXE" exec "$UVEXE" run --python 3.13 --no-project _tools/setup_all.py "$@"
