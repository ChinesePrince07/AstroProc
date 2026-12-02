"""Progress and result reporting, shared by every stage.

Two modes:
  * human (default): readable lines on stderr
  * json (--json):   one JSON object per line on stdout, for a GUI wrapper

Every JSON event has "event", "tool", "time", plus "session" inside a session
and "stage" inside a stage.
Event types:
  run_start      {"stages": [...], "root": str, "out": str, "sessions": [...]}
  session_start  {"session": str, "source": str, "out": str, "date": str}   (tool-specific)
  session_done   {"session": str, "status": str, "out": str}               (tool-specific)
  stage_start    {"stage": str, "total": int|null}
  progress       {"stage": str, "done": int, "total": int, "message": str}
  message        {"level": "info"|"warning", "message": str, "items": [str] (optional, warnings)}
  stage_done     {"stage": str, "summary": {...}, "outputs": {...}}
  review_needed  {"stage": str, "message": str, "outputs": {...}}
  run_done       {"status": "ok"|"paused"|"error", "outputs": {...}}
  error          {"message": str, "stage": str|null}
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time


def clean(o):
    """Strict JSON: NaN and infinities become null (recursively); numpy scalars become Python numbers."""
    import math
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if hasattr(o, "item") and not isinstance(o, (str, bytes)):
        try:
            o = o.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(o, float) and not math.isfinite(o):
        return None
    return o


def write_json(path, obj, indent: int = 2) -> None:
    from pathlib import Path
    Path(path).write_text(json.dumps(clean(obj), indent=indent, default=str), encoding="utf-8")


class Reporter:
    """The event reporter. This class is the frame tools' (deepskyproc, cometproc, eclipseproc,
    astroplan); astrocore.lucky.events.Reporter, the lucky-imaging tools', is a subclass that keeps
    that family's own fields and console lines. quiet: report nothing at all (worker processes)."""

    def __init__(self, tool: str, json_mode: bool = False, stream_human=None, stream_json=None,
                 quiet: bool = False):
        self.tool = tool
        self.json_mode = json_mode
        self.quiet = quiet
        self.human = stream_human or sys.stderr
        self.out = stream_json or sys.stdout
        self.stage: str | None = None
        self.session: str | None = None
        self._last_progress = 0.0

    # -- low level -----------------------------------------------------------
    def _line(self, rec: dict) -> str:
        """One event as its JSON line."""
        return json.dumps(clean(rec), default=str)

    def emit(self, event: str, **fields) -> None:
        if not self.json_mode or self.quiet:
            return
        rec = {"event": event, "tool": self.tool,
               "time": dt.datetime.now().isoformat(timespec="seconds")}
        if self.session and "session" not in fields:
            rec["session"] = self.session
        if self.stage and "stage" not in fields:
            rec["stage"] = self.stage
        rec.update(fields)
        self.out.write(self._line(rec) + "\n")
        self.out.flush()

    def say(self, text: str = "") -> None:
        if not self.json_mode and not self.quiet:
            print(text, file=self.human, flush=True)

    # -- convenience ---------------------------------------------------------
    def run_start(self, stages, root, out, sessions=()):
        self.emit("run_start", stages=list(stages), root=str(root), out=str(out), sessions=list(sessions))
        self.say(f"Running: {' -> '.join(stages)}")

    def session_start(self, name: str, source, out, date: str):
        self.session = name
        self.emit("session_start", source=str(source), out=str(out), date=date)
        self.say(f"\n### {name} ({date})\n    source: {source}\n    output: {out}")

    def session_done(self, status: str, out):
        self.emit("session_done", status=status, out=str(out))
        self.session = None

    def stage_start(self, stage: str, total: int | None = None, text: str | None = None):
        self.stage = stage
        self.emit("stage_start", stage=stage, total=total)
        self.say(f"\n== {stage} ==" + (f"  {text}" if text else ""))

    def _progress_due(self, done: int, total, every_s: float) -> bool:
        """At most one progress event a second (every_s), and always the last one."""
        now = time.monotonic()
        if total and done < total and now - self._last_progress < every_s:
            return False
        self._last_progress = now
        return True

    def progress(self, done: int, total: int, message: str = "", every_s: float = 1.0):
        if not self._progress_due(done, total, every_s):
            return
        self.emit("progress", done=done, total=total, message=message)
        self.say(f"  {message + ' ' if message else ''}{done}/{total}")

    def info(self, text: str):
        self.emit("message", level="info", message=text)
        self.say(text)

    def warning(self, text: str, items=None):
        """A warning. `items`, when given, are its separate points (settings, frames, servers ...): the
        event carries them as a list, so AstroProc shows each on a line of its own under the warning."""
        items = [str(i) for i in items or ()]
        self.emit("message", level="warning", message=text, **({"items": items} if items else {}))
        self.say(f"WARNING: {text}" + "".join(f"\n  - {i}" for i in items))

    def stage_done(self, summary: dict | None = None, outputs: dict | None = None):
        self.emit("stage_done", summary=summary or {}, outputs=outputs or {})
        self.stage = None

    def review_needed(self, message: str, outputs: dict | None = None):
        self.emit("review_needed", message=message, outputs=outputs or {})
        self.say(f"\nPAUSED FOR REVIEW: {message}")

    def run_done(self, status: str, outputs: dict | None = None):
        self.emit("run_done", status=status, outputs=outputs or {})

    def error(self, text: str):
        self.emit("error", message=text, stage=self.stage)
        if not self.quiet:
            print(f"ERROR: {text}", file=self.human, flush=True)
