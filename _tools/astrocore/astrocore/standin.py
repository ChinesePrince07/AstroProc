"""Stand-in programs for tests: a small Python script that a tool can start as if it were a real
program (ASTAP, say), on Linux, macOS and Windows alike.

On Linux and macOS the script itself is the program (a #! line and the executable bit). Windows
can't start a script that way, so there the script is saved as <name>.py beside a <name>.cmd that
runs it with this Python; the .cmd is what the tool is pointed at. subprocess starts a .cmd
through cmd.exe, which passes on the arguments and the exit code.
"""
from __future__ import annotations

import os
import stat
import sys
from pathlib import Path


def make_program(path: str | Path, code: str, python: str | None = None) -> str:
    """Write a stand-in program at `path` (no extension needed) running the Python `code`.
    Returns the path to start it by: `path` itself, or `path`.cmd on Windows."""
    path = Path(path)
    py = python or sys.executable
    if code.startswith("#!"):                        # the caller's own #! line (kept elsewhere)
        code = code.split("\n", 1)[1] if "\n" in code else ""
    if os.name == "nt":
        script = path.with_suffix(".py")
        script.write_text(code, encoding="utf-8")
        cmd = path.with_suffix(".cmd")
        cmd.write_text(f'@"{py}" "{script}" %*\r\n@exit /b %ERRORLEVEL%\r\n', encoding="utf-8")
        return str(cmd)
    path.write_text(f"#!{py}\n{code}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(path)
