"""Jobs (one run of one tool), their command lines, and what their events mean."""
from __future__ import annotations

import datetime as dt
import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .discovery import Tool, split_command, system_python, venv_python

STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_PAUSED = "paused"           # stopped at a review point (exit 3)
STATUS_RESUMED = "resumed"         # paused, and a continuation was queued
STATUS_NOTHING = "nothing"         # exit 1
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"
FINISHED = {STATUS_DONE, STATUS_PAUSED, STATUS_RESUMED, STATUS_NOTHING, STATUS_FAILED, STATUS_CANCELLED}

EXIT_TEXT = {0: "ok", 1: "nothing to process", 2: "bad arguments or settings", 3: "paused for review",
             4: "a stage failed"}

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp")


def now_iso() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


@dataclass
class Job:
    tool: str
    command: str = "run"                  # run | <stage> | setup
    root: str = ""
    start_stage: str | None = None        # run --from
    review: bool = False                  # run --review
    overwrite: bool = False
    workers: int | None = None
    gear_setup: str = ""                  # --gear-setup (AstroProc's Gear tab); "" or "auto" = match each capture
    gear_confirmed: bool = False          # --gear-confirmed: carry on when the gear check disagrees
    site_name: str = ""                   # --site-name (AstroProc's Site tab); "" or "auto" = the locked site, else automatic
    options: dict = field(default_factory=dict)   # flag -> True | "value" | ["v1", "v2"]
    extra: str = ""                       # extra arguments, typed by hand
    profile: str = ""                     # settings profile name (for display)
    config: dict | None = None            # the settings to pass (written to config.json at start)
    title: str = ""
    id: str = field(default_factory=lambda: dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4])
    status: str = STATUS_QUEUED
    exit_code: int | None = None
    created: str = field(default_factory=now_iso)
    started: str | None = None
    finished: str | None = None
    log_path: str | None = None
    config_path: str | None = None
    argv: list[str] = field(default_factory=list)  # the command actually run (filled at start)
    review_message: str = ""
    continues: str = ""                   # the id of the paused run this one continues
    resume_from: str | None = None
    resume_review: bool = False
    resume_gear_confirmed: bool = False
    error: str = ""
    sessions: dict = field(default_factory=dict)   # session name -> output folder
    outputs: list = field(default_factory=list)    # paths reported by the tool
    images: list = field(default_factory=list)     # finished image files reported by the tool
    warnings: int = 0
    parent: str | None = None              # the paused job this one continues
    title_of_command: str = ""             # e.g. "Plan a night" for an extra command

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Job":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})

    def describe(self, long: bool = False) -> str:
        """The run's name in the window: the tool's title (TOOL_TITLES, else its folder name), what it does
        when that isn't a plain run, where a continued run starts, and the folder. Long: the full folder and
        whether it pauses for review, for a tooltip."""
        if self.title:
            return self.title
        name = TOOL_TITLES.get(self.tool) or self.tool
        if self.command == "setup":
            return f"{name}: set up environment"
        head = name if self.command == "run" else f"{name}: {self.title_of_command or self.command}"
        if self.command == "run" and self.start_stage:
            head += f", from {self.start_stage}"
        if long:
            bits = [head, f"({self.tool})" if name != self.tool else ""]
            if self.command == "run":
                bits.append("pausing at review points" if self.review else "")
            if self.root:
                bits.append(f"in {self.root}")
            return " ".join(b for b in bits if b)
        target = Path(self.root).name if self.root else ""
        return head + (f" · {target}" if target else "")

    # what a run is, as opposed to what happened when it ran: Run again copies these (it dropped the gear setup,
    # the site and an extra command's title, so a run that failed was run again with other gear)
    RESULT_FIELDS = ("id", "status", "exit_code", "created", "started", "finished", "log_path", "config_path",
                     "argv", "review_message", "continues", "resume_from", "resume_review", "resume_gear_confirmed",
                     "error", "sessions", "outputs", "images", "warnings", "parent")

    def again(self) -> "Job":
        """The same run again, as a new queued job: every choice it was made with, nothing of how it went."""
        d = {k: v for k, v in self.to_dict().items() if k not in self.RESULT_FIELDS}
        return Job.from_dict(json.loads(json.dumps(d)))          # a deep copy: options and config are its own

    def continuation(self) -> "Job":
        """The job that continues this one after a review."""
        nxt = Job(tool=self.tool, command="run", root=self.root, start_stage=self.resume_from, continues=self.id,
                  review=self.resume_review, overwrite=self.overwrite, workers=self.workers,
                  gear_setup=self.gear_setup, site_name=self.site_name, gear_confirmed=self.gear_confirmed or self.resume_gear_confirmed,
                  options=dict(self.options), extra=self.extra, profile=self.profile,
                  config=self.config, parent=self.id)
        return nxt


# --------------------------------------------------------------------------- command lines
def option_args(tool: Tool, command: str, options: dict) -> list[str]:
    args: list[str] = []
    for flag, val in options.items():
        if not tool.supports(command, flag):
            continue
        if val is True:
            args.append(flag)
        elif val in (None, False, "", []):
            continue
        elif isinstance(val, list):
            for v in val:
                if str(v).strip():
                    args += [flag, str(v).strip()]
        else:
            args += [flag, str(val)]
    return args


def build_args(job: Job, tool: Tool, config_path: str | None = None) -> list[str]:
    """The tool's arguments for this job (everything after `python -m <tool>`)."""
    cmd = job.command
    args = [cmd]
    if job.root and tool.supports(cmd, "--root"):
        args += ["--root", job.root]
    if cmd == "run":
        if job.start_stage and tool.supports(cmd, "--from"):
            args += ["--from", job.start_stage]
        if job.review and tool.supports(cmd, "--review"):
            args.append("--review")
    if config_path and tool.supports(cmd, "--config"):
        args += ["--config", config_path]
    if job.workers and tool.supports(cmd, "--workers"):
        args += ["--workers", str(int(job.workers))]
    if job.overwrite and tool.supports(cmd, "--overwrite"):
        args.append("--overwrite")
    if tool.supports(cmd, "--gear-setup"):
        args += ["--gear-setup", job.gear_setup or "auto"]
    if job.site_name and job.site_name != "auto" and tool.supports(cmd, "--site-name"):
        args += ["--site-name", job.site_name]
    if job.gear_confirmed and tool.supports(cmd, "--gear-confirmed"):
        args.append("--gear-confirmed")
    args += option_args(tool, cmd, job.options)
    if job.extra.strip():
        args += split_command(job.extra)
    if tool.supports(cmd, "--json"):
        args.append("--json")
    return args


def setup_steps(tool: Tool) -> list[list[str]]:
    """Create the tool's .venv and install its requirements."""
    vp = venv_python(tool.folder)
    steps: list[list[str]] = []
    if not vp.exists():
        py = system_python()
        if not py:
            raise RuntimeError("No Python 3 found. Install Python 3.13 (64-bit) from python.org first.")
        steps.append(py + ["-m", "venv", ".venv"])
    steps.append([str(vp), "-m", "pip", "install", "--upgrade", "pip"])
    if (tool.folder / "requirements.txt").exists():
        steps.append([str(vp), "-m", "pip", "install", "-r", "requirements.txt"])
    return steps


def quote_cmd(argv: list[str]) -> str:
    def q(a: str) -> str:
        return f'"{a}"' if (not a or any(c in a for c in ' \t&()[]{}^=;!\'+,`~')) else a
    return " ".join(q(a) for a in argv)


# A tool's title by folder name ("planetproc" -> "Planetary processing"), filled in by the window when it finds
# the tools, so a run is named the way the tool list names it.
TOOL_TITLES: dict[str, str] = {}


# --------------------------------------------------------------------------- events
_FROM = re.compile(r"--from\s+(\"[^\"]+\"|\S+)")
_RESUME = re.compile(r"[;,.]?\s*(?:then\s+)?(?:resume|continue)\s+with:\s*", re.IGNORECASE)
_TOKEN = re.compile(r'"[^"]*"|\S+')
SWITCHES = {"--review", "--gear-confirmed", "--overwrite", "--json", "--offline"}


def _command_end(text: str) -> int:
    """Where the command line at the start of `text` ends: the tool's name and command, then its flags and their values (a
    flag's value may be quoted); a bare "--", a word after a value or a switch, or the end stops it."""
    pos, prev = 0, None
    for i, m in enumerate(_TOKEN.finditer(text)):
        tok = m.group(0)
        if i <= 1 or (tok.startswith("--") and tok != "--") or (
                prev is not None and prev.startswith("--") and prev not in SWITCHES and not tok.startswith("--")):
            pos, prev = m.end(), tok if i > 1 else None
            continue
        break
    return pos


def review_text(message: str) -> str:
    """A review_needed message for the window: without its command line ("then resume with: deepskyproc run
    --root ... --from calibrate", a gear check's "continue with: … --gear-confirmed"), which the window's Continue
    does instead, keeping what the tool says after it (deepskyproc's calibration check), with a capital."""
    t = (message or "").strip()
    m = _RESUME.search(t)
    if m:
        head, rest = t[:m.start()].rstrip(), t[m.end():]
        tail = rest[_command_end(rest):].strip().lstrip("-").strip()
        if head.lower().endswith("anyway"):               # a gear check: "to use this gear anyway, continue with: …"
            head += ", press Continue"
        t = head.rstrip(";,: ")
        if tail:
            t = (t + ("" if t[-1:] in ".!?" else ".") + " " if t else "") + tail[:1].upper() + tail[1:]
    t = t.replace("another --gear-setup", "another gear setup").strip().rstrip(";,: ")
    if t and t[-1] not in ".!?)":
        t += "."
    return t[:1].upper() + t[1:]


def parse_resume(message: str, stage: str | None, stages: list[str], review_points: list[str]):
    """(next stage, keep pausing) from a review_needed message such as
    '..., then resume with: deepskyproc run --root "X" --from calibrate --review'."""
    m = _FROM.search(message or "")
    nxt = m.group(1).strip('"') if m else None
    if nxt is None and stage in stages:
        i = stages.index(stage)
        nxt = stages[i + 1] if i + 1 < len(stages) else None
    if m:
        review = "--review" in message[m.end():] or "--review" in message
    else:
        review = bool(nxt and any(stages.index(r) >= stages.index(nxt) for r in review_points
                                  if r in stages and nxt in stages and r != stages[-1]))
    return nxt, review


def _paths_in(obj) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        if ("/" in obj or "\\" in obj) and len(obj) < 1000:
            out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out += _paths_in(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out += _paths_in(v)
    return out


# A warning's items follow it in the log, one line each, starting with this. The progress panel shows
# them as sub-bullets under the warning.
WARN_ITEM = "WARNING:  - "


class EventTracker:
    """Follows one job's events: stages, progress, sessions, review, outputs. Qt-free."""

    def __init__(self, job: Job, stages: list[str], review_points: list[str]):
        self.job = job
        self.stages = list(stages)
        self.review_points = list(review_points)
        self.stage_state: dict[str, str] = {s: "pending" for s in self.stages}   # pending|running|done|skipped
        self.stage: str | None = None
        self.session: str | None = None
        self.done = 0
        self.total: int | None = None
        self.message = ""
        self.review = False
        if job.command == "run" and job.start_stage in self.stages:
            for s in self.stages[:self.stages.index(job.start_stage)]:
                self.stage_state[s] = "skipped"
        elif job.command in self.stages:
            for s in self.stages:
                self.stage_state[s] = "skipped" if s != job.command else "pending"

    def _add_outputs(self, outputs):
        for p in _paths_in(outputs):
            if p not in self.job.outputs:
                self.job.outputs.append(p)
            if p.lower().endswith(IMAGE_EXT) and p not in self.job.images:
                self.job.images.append(p)

    def handle(self, ev: dict) -> str | None:
        """Update from one event; returns a line for the log (or None)."""
        kind = ev.get("event", "")
        if ev.get("session"):
            self.session = ev["session"]
        if kind == "run_start":
            if ev.get("stages"):
                for s in ev["stages"]:
                    if s not in self.stage_state:
                        self.stages.append(s)
                        self.stage_state[s] = "pending"
                for s in self.stages:
                    if s not in ev["stages"] and self.stage_state.get(s) == "pending":
                        self.stage_state[s] = "skipped"
            n = len(ev.get("sessions") or [])
            return f"Run started: {' -> '.join(ev.get('stages') or [])}" + (f"  ({n} sessions)" if n else "")
        if kind == "session_start":
            name = ev.get("session") or ev.get("source") or "?"
            if ev.get("out"):
                self.job.sessions[name] = ev["out"]
            # a new session goes through the stages again
            for s in self.stages:
                if self.stage_state.get(s) == "done":
                    self.stage_state[s] = "pending"
            return f"### {name}" + (f"  ->  {ev['out']}" if ev.get("out") else "")
        if kind == "session_done":
            st = ev.get("status", "")
            return f"    {ev.get('session') or self.session or ''}: {st}"
        if kind == "stage_start":
            self.stage = ev.get("stage")
            if self.stage:
                self.stage_state[self.stage] = "running"
                if self.stage not in self.stages:
                    self.stages.append(self.stage)
            self.done, self.total = 0, ev.get("total")
            self.message = ""
            return f"== {self.stage}" + (f" ({self.total})" if self.total else "")
        if kind == "progress":
            self.done = ev.get("done") or 0
            self.total = ev.get("total")
            self.message = ev.get("message") or ""
            return None
        if kind == "message":
            lvl = ev.get("level", "info")
            if lvl == "warning":
                self.job.warnings += 1
                items = ev.get("items") if isinstance(ev.get("items"), list) else []
                return "\n".join([f"WARNING: {ev.get('message', '')}"] + [f"{WARN_ITEM}{i}" for i in items])
            return ev.get("message", "")
        if kind == "stage_done":
            st = ev.get("stage") or self.stage
            if st:
                self.stage_state[st] = "done"
            self._add_outputs(ev.get("outputs"))
            self.done = self.total or self.done
            return f"   {st} done"
        if kind == "review_needed":
            self.review = True
            msg = ev.get("message", "")
            self.job.review_message = msg
            nxt, rv = parse_resume(msg, ev.get("stage") or self.stage, self.stages, self.review_points)
            self.job.resume_from, self.job.resume_review = nxt, rv
            self.job.resume_gear_confirmed = "--gear-confirmed" in msg
            self._add_outputs(ev.get("outputs"))
            return f"PAUSED FOR REVIEW: {msg}"
        if kind == "run_done":
            self._add_outputs(ev.get("outputs"))
            return f"Run finished: {ev.get('status', '')}"
        if kind == "error":
            self.job.error = ev.get("message", "")
            return f"ERROR{' in ' + ev['stage'] if ev.get('stage') else ''}: {ev.get('message', '')}"
        # unknown or tool-specific events (planetproc's capture_done ...)
        if kind in ("capture_done", "done"):
            self._add_outputs({k: v for k, v in ev.items() if k not in ("event", "tool", "time")})
            return f"   {kind}: {ev.get('status') or ''} {ev.get('output') or ''}".rstrip()
        return None

    @property
    def fraction(self) -> float | None:
        if self.total:
            return max(0.0, min(1.0, self.done / self.total))
        return None


def status_for_exit(code: int | None, cancelled: bool) -> str:
    if cancelled:
        return STATUS_CANCELLED
    return {0: STATUS_DONE, 1: STATUS_NOTHING, 3: STATUS_PAUSED}.get(code, STATUS_FAILED)


def write_config(job: Job, folder: Path) -> str | None:
    if not job.config:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / "config.json"
    p.write_text(json.dumps(job.config, indent=2) + "\n", encoding="utf-8")
    return str(p)


