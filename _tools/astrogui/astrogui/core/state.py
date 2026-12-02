"""AstroProc's own settings and its run queue/history, as JSON in %APPDATA%\\AstroProc."""
from __future__ import annotations

import json
from pathlib import Path

from .jobs import FINISHED, STATUS_QUEUED, STATUS_RUNNING, Job
from .paths import app_dir

HISTORY_KEEP = 300


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)


class AppSettings:
    """library, tools_dir, python overrides per tool, last-used run options per tool, window state."""

    def __init__(self, path: Path | None = None):
        self.path = path or (app_dir() / "settings.json")
        self.data: dict = _read(self.path, {})

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value) -> None:
        self.data[key] = value

    def tool_state(self, tool: str) -> dict:
        return self.data.setdefault("tools", {}).setdefault(tool, {})

    def save(self) -> None:
        try:
            _write(self.path, self.data)
        except (OSError, TypeError, ValueError):
            pass


class QueueStore:
    def __init__(self, path: Path | None = None):
        self.path = path or (app_dir() / "queue.json")

    def load(self) -> list[Job]:
        jobs = []
        for d in _read(self.path, []):
            try:
                j = Job.from_dict(d)
            except TypeError:
                continue
            if j.status == STATUS_RUNNING:         # AstroProc was closed while it ran
                j.status = "cancelled"
                j.error = j.error or "AstroProc was closed while this was running"
            jobs.append(j)
        return jobs

    def save(self, jobs: list[Job]) -> None:
        active = [j for j in jobs if j.status not in FINISHED]
        done = [j for j in jobs if j.status in FINISHED][-HISTORY_KEEP:]
        keep = {id(j) for j in active + done}
        try:
            _write(self.path, [j.to_dict() for j in jobs if id(j) in keep])
        except OSError:
            pass


__all__ = ["AppSettings", "QueueStore", "STATUS_QUEUED"]
