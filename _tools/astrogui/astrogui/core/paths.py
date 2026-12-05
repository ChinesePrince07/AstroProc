"""Where things live: the app's own data folder, the tools folder, the photo library."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

IS_WINDOWS = os.name == "nt"
# Windows: start console programs without flashing a console window
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def translocated(executable: str | None = None) -> bool:
    """True when macOS runs the app from a random read-only copy (App Translocation): a downloaded app that still
    carries the quarantine mark. It then can't see the _tools folder beside it."""
    return "/AppTranslocation/" in (executable if executable is not None else sys.executable)


def _data_base() -> Path:
    """The per-user data folder's location (not created): %APPDATA%\\AstroProc on Windows."""
    for var in ("ASTROPROC_HOME", "ASTROGUI_HOME"):     # ASTROGUI_HOME: the old name, still honoured
        override = os.environ.get(var)
        if override:
            return Path(override)
    if IS_WINDOWS and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "AstroProc"
    return Path.home() / ".config" / "AstroProc"


def _old_data_base() -> Path:
    """Where the app (then called AstroGUI) kept its data before the rename."""
    if IS_WINDOWS and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "AstroGUI"
    return Path.home() / ".config" / "AstroGUI"


def migrate_old_data(new: Path, old: Path) -> bool:
    """Copy the old AstroGUI data folder to the new AstroProc one the first time.

    Only when the new folder does not exist yet; the old folder is left untouched, and nothing
    in the new folder is ever overwritten. Returns True if something was copied."""
    try:
        if new.exists() or not old.is_dir() or old.resolve() == new.resolve():
            return False
        shutil.copytree(old, new)
        return True
    except OSError:
        return False        # start fresh rather than fail to start


def app_dir() -> Path:
    """Per-user data folder: %APPDATA%\\AstroProc (Windows) or ~/.config/AstroProc.

    The first time, the old AstroGUI folder (settings, profiles, run logs) is copied over."""
    base = _data_base()
    if not any(os.environ.get(v) for v in ("ASTROPROC_HOME", "ASTROGUI_HOME")):
        migrate_old_data(base, _old_data_base())
    base.mkdir(parents=True, exist_ok=True)
    return base


def sub_dir(name: str) -> Path:
    p = app_dir() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def frozen_tool_dirs(executable: Path) -> list[Path]:
    """Where the tools folder may be, for a built AstroProc at `executable`.

    Setup puts it at the top of the AstroProc folder, beside `_tools` (AstroProc.exe on Windows,
    AstroProc on Linux, AstroProc.app on macOS, where the program is inside the bundle). A copy made
    by hand into `_tools`, `_tools\\astrogui` or its `dist` works too."""
    exe = Path(executable).resolve()
    here = exe.parent
    out: list[Path] = []
    for parent in exe.parents:          # inside AstroProc.app/Contents/MacOS: the folder holding the .app
        if parent.suffix.lower() == ".app":
            out.append(parent.parent / "_tools")
            break
    out += [here / "_tools", here, here.parent, here.parent.parent]
    return out


def _candidate_tool_dirs() -> list[Path]:
    if is_frozen():
        return frozen_tool_dirs(Path(sys.executable))
    here = Path(__file__).resolve()
    # _tools\astrogui\astrogui\core\paths.py
    return [here.parents[3], here.parents[2]]


def default_tools_dir() -> Path:
    from .discovery import find_tool_folders
    cands = _candidate_tool_dirs()
    for c in cands:
        try:
            if find_tool_folders(c):
                return c
        except OSError:
            continue
    override = os.environ.get("ASTROPROC_TOOLS")
    if override and Path(override).is_dir():
        return Path(override)
    return cands[0]


def processed_dir(library: Path) -> Path:
    return library / "_processed"
