"""Check setup: run _tools/doctor.py (the setup check) and read its answers.

The checks live in the tools folder, not in AstroProc, so they update with the tools. AstroProc starts
doctor.py with a Python it already has (a tool's .venv) and reads one JSON object per line.
"""
from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path

from .discovery import child_env, split_command, system_python, venv_python
from .helpers import kill_if_running
from .paths import CREATE_NO_WINDOW

SCRIPT = "doctor.py"
STATUS_TEXT = {"ok": "OK", "warn": "Warning", "fail": "Problem", "skip": "Not checked"}


class DoctorUnavailable(Exception):
    pass


def host_python(tools_dir: Path) -> list[str]:
    """A Python to run doctor.py with (it needs only the standard library): AstroProc's own .venv,
    else any tool's, else the system's."""
    if tools_dir.is_dir():
        folders = sorted((d for d in tools_dir.iterdir() if d.is_dir()),
                         key=lambda d: (d.name != "astrogui", d.name))
        for folder in folders:
            vp = venv_python(folder)
            if vp.exists():
                return [str(vp)]
    py = system_python()
    if py:
        return py
    raise DoctorUnavailable("No Python was found to run the check with. Run setup in the AstroProc folder "
                            "(the one holding _tools).")


def command(tools_dir: Path, library: str, overrides: dict[str, str] | None = None,
            online: bool = True, python: list[str] | None = None) -> list[str]:
    script = Path(tools_dir) / SCRIPT
    if not script.is_file():
        raise DoctorUnavailable(f"This tools folder has no {SCRIPT} ({tools_dir}): update _tools "
                                f"(git pull).")
    argv = list(python or host_python(Path(tools_dir))) + [str(script), "--json", "--tools", str(tools_dir),
                                                           "--root", library]
    for name, cmd in sorted((overrides or {}).items()):
        if cmd.strip() and split_command(cmd):
            argv += ["--python", f"{name}={cmd.strip()}"]
    if not online:
        argv.append("--offline")
    return argv


def report_text(checks: list[dict], summary: str, version: str = "") -> str:
    """The results as plain text, for the clipboard (a bug report)."""
    lines = [f"AstroProc {version} setup check".replace("  ", " "), summary]
    group = None
    for c in checks:
        if c.get("group") != group:
            group = c.get("group")
            lines += ["", str(group)]
        lines.append(f"  [{STATUS_TEXT.get(c.get('status'), c.get('status'))}] {c.get('name')}: {c.get('detail')}")
        if c.get("fix") and c.get("status") in ("warn", "fail"):
            lines.append(f"      Fix: {c['fix']}")
    return "\n".join(lines) + "\n"


class DoctorRun:
    """One run of the check, on a thread. `on_event(dict)` gets each JSON line; `on_done(error)` once,
    with "" when the check ran to its end (problems found are not an error)."""

    def __init__(self, argv: list[str], cwd: Path, on_event, on_done):
        self.argv, self.cwd = argv, cwd
        self.on_event, self.on_done = on_event, on_done
        self.proc: subprocess.Popen | None = None
        self.cancelled = False
        self.thread = threading.Thread(target=self._work, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def cancel(self) -> None:
        self.cancelled = True
        kill_if_running(self.proc)

    def _work(self) -> None:
        finished = False
        noise: list[str] = []
        try:
            self.proc = subprocess.Popen(self.argv, cwd=str(self.cwd), stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         env=child_env(), creationflags=CREATE_NO_WINDOW)
            if self.cancelled:
                self.cancel()
            for raw in self.proc.stdout:
                line = raw.decode("utf-8", "replace").strip()
                try:
                    ev = json.loads(line)
                except ValueError:
                    noise.append(line)
                    continue
                if isinstance(ev, dict) and "event" in ev and not self.cancelled:
                    finished = finished or ev["event"] == "done"
                    self.on_event(ev)
            self.proc.wait()
            self.proc.stdout.close()
        except OSError as e:
            noise.append(str(e))
        if self.cancelled:
            return
        error = ""
        if not finished:
            tail = next((n for n in reversed(noise) if n), "no output")
            error = f"The check stopped before it finished: {tail}"
        self.on_done(error)
