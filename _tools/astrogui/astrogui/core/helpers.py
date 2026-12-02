"""Small helpers shared across AstroProc's core: astrocore modules loaded from a tools folder,
stopping a child process, and reading a number that may be missing."""
from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path


class SourceModule:
    """One astrocore module loaded straight from a tools folder's source, cached until the file
    changes. AstroProc does not bundle astrocore; the modules loaded this way (gear, site, history)
    need only the standard library at their top level, so the tabs and the tools agree on the
    files' formats.

    `unavailable` is the exception raised when the module is missing or doesn't load; `since` is
    the astrocore version that brought it, named in the message."""

    def __init__(self, name: str, unavailable: type[Exception], since: str):
        self.name = name
        self.unavailable = unavailable
        self.since = since
        self.mod_name = f"astrogui_astrocore_{name}"
        self._loaded: tuple[str, object] | None = None

    def source(self, tools_dir: str | Path) -> Path:
        return Path(tools_dir) / "astrocore" / "astrocore" / f"{self.name}.py"

    def load(self, tools_dir: str | Path):
        src = self.source(tools_dir)
        if not src.is_file():
            raise self.unavailable(f"astrocore {self.since} or later is not in {tools_dir} (looked for {src})")
        key = f"{src}|{src.stat().st_mtime_ns}"
        if self._loaded and self._loaded[0] == key:
            return self._loaded[1]
        spec = importlib.util.spec_from_file_location(self.mod_name, src)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[self.mod_name] = mod      # dataclasses look the module up while it loads
        try:
            spec.loader.exec_module(mod)
        except Exception as e:                # noqa: BLE001 - any import problem means it can't be used
            sys.modules.pop(self.mod_name, None)
            raise self.unavailable(f"could not load {src}: {e}") from e
        self._loaded = (key, mod)
        return mod


def kill_if_running(proc) -> None:
    """Kill a child process that is still running (one that has just ended is left alone)."""
    if proc and proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass


def finite_float(v, default=None):
    """`v` as a float if it is a finite number, else `default`."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default
