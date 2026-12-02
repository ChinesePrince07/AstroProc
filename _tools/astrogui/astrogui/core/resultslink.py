"""A `Results` link at the top of the AstroProc folder that opens `<library>/_processed`.

The photo library is a setting and can be anywhere, so the outputs may not sit next to the README.
AstroProc keeps one link beside it, named `Results`: a symbolic link on macOS/Linux, a directory
junction on Windows (no administrator rights needed; Explorer shows it as a folder). It points at the
`_processed` folder of the current library, and is made again when the library changes.

Only a link of ours is ever replaced: a real file or folder called `Results` is left alone. Never
raises: a failure returns a message (the link is a convenience).
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .paths import CREATE_NO_WINDOW, IS_WINDOWS

NAME = "Results"
TOOLS_NAME = "_tools"


def top_folder(tools_dir: Path | None) -> Path | None:
    """The AstroProc folder (where README.md is) for a tools folder named `_tools`; else None."""
    if tools_dir and tools_dir.name == TOOLS_NAME and tools_dir.parent.is_dir():
        return tools_dir.parent
    return None


def _is_link(p: Path) -> bool:
    if p.is_symlink():
        return True
    if IS_WINDOWS:
        try:
            return bool(os.lstat(p).st_file_attributes & 0x400)       # FILE_ATTRIBUTE_REPARSE_POINT
        except (OSError, AttributeError):
            return False
    return False


def _target(p: Path) -> str | None:
    try:
        return os.path.normcase(os.path.realpath(p))
    except OSError:
        return None


def _remove_link(p: Path) -> None:
    if p.is_symlink():
        p.unlink()
    else:
        os.rmdir(p)                  # a Windows junction: removes the link, never the folder it points at


def ensure(top: Path, processed: Path) -> str | None:
    """Make `top/Results` point at `processed`. Returns None when done, else why it was not."""
    link = top / NAME
    if not processed.is_dir():
        return None                  # nothing to point at yet: made after the first run
    try:
        if os.path.lexists(link):
            if not _is_link(link):
                return f"'{link}' is a real file or folder, so no Results link was made there"
            if _target(link) == os.path.normcase(os.path.realpath(processed)):
                return None
            _remove_link(link)
        if IS_WINDOWS:
            rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(link), str(processed)],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=CREATE_NO_WINDOW)
            return None if rc == 0 else "could not make the Results junction"
        os.symlink(processed, link, target_is_directory=True)
    except OSError as exc:
        return f"could not make the Results link: {exc}"
    return None
