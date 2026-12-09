"""Run one job as child processes (no Qt): reads JSON events from stdout, text from stderr.

Callbacks are called from worker threads; the Qt layer turns them into signals.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import threading

from .discovery import Tool, child_env
from .jobs import (SETUP_ALL, STATUS_FAILED, STATUS_NOTHING, STATUS_RUNNING, EventTracker, Job, build_args, now_iso,
                   quote_cmd, setup_all_steps, setup_steps, status_for_exit, write_config)
from .paths import CREATE_NO_WINDOW, IS_WINDOWS, sub_dir


def _count_lines(path) -> int:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


class JobProcess:
    """on_event(dict), on_text(str, is_error), on_done(job) are called from background threads.
    on_line(str, is_error, n), when given, is called instead of on_text: n is how many lines the log file
    holds once this line is written, so a window that has just read the file can skip a line it already has."""

    def __init__(self, job: Job, tool: Tool, on_event=None, on_text=None, on_done=None, on_line=None):
        self.job = job
        self.tool = tool
        self.on_event = on_event or (lambda ev: None)
        self.on_text = on_text or (lambda s, err: None)
        self.on_line = on_line
        self._lines = 0                      # lines in the log file so far
        self.on_done = on_done or (lambda job: None)
        self.tracker = EventTracker(job, tool.stages, tool.review_points)
        self.proc: subprocess.Popen | None = None
        self.cancelled = False
        self._thread: threading.Thread | None = None
        self._finished = False
        self._log = None
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- public
    def start(self) -> None:
        self._thread = threading.Thread(target=self._main, name=f"job-{self.job.id}", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self.cancelled = True
        p = self.proc
        if p and p.poll() is None:
            try:
                if IS_WINDOWS:
                    # the tool's worker processes go too
                    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                                   creationflags=CREATE_NO_WINDOW, timeout=30)
                else:
                    os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            except (OSError, subprocess.SubprocessError):
                try:
                    p.kill()
                except OSError:
                    pass

    def wait(self, timeout: float | None = None) -> bool:
        if self._thread:
            self._thread.join(timeout)
            return not self._thread.is_alive()
        return True

    @property
    def running(self) -> bool:
        """True from start() until the job has finished (set before on_done is called)."""
        return bool(self._thread) and not self._finished

    # ---------------------------------------------------------------- internals
    def _write_log(self, text: str) -> int:
        """Write a line to the log file; the file's line count after it."""
        with self._lock:
            if self._log:
                self._log.write(text + "\n")
                self._log.flush()
                self._lines += text.count("\n") + 1
            return self._lines

    def _show(self, text: str, err: bool, n: int) -> None:
        if self.on_line is not None:
            self._safe(self.on_line, text, err, n)
        else:
            self._safe(self.on_text, text, err)

    def _safe(self, fn, *args) -> None:
        """A problem in the GUI's display code must never stop a processing run."""
        try:
            fn(*args)
        except Exception as e:   # noqa: BLE001
            self._write_log(f"! (AstroProc display error: {type(e).__name__}: {e})")

    def _text(self, text: str, err: bool) -> None:
        self._show(text, err, self._write_log(("! " if err else "") + text))

    def _main(self) -> None:
        job = self.job
        run_dir = sub_dir("runs") / job.id
        run_dir.mkdir(parents=True, exist_ok=True)
        job.log_path = str(run_dir / "log.txt")
        job.status = STATUS_RUNNING
        job.started = now_iso()
        code: int | None = None
        try:
            self._lines = _count_lines(job.log_path)
            self._log = open(job.log_path, "a", encoding="utf-8")
            if job.command == SETUP_ALL:
                steps = setup_all_steps(self.tool.folder)
            elif job.command == "setup":
                steps = setup_steps(self.tool)
            else:
                job.config_path = write_config(job, run_dir)
                steps = [self.tool.argv(build_args(job, self.tool, job.config_path))]
            job.argv = steps[-1]
            (run_dir / "job.json").write_text(json.dumps(job.to_dict(), indent=2), encoding="utf-8")
            for argv in steps:
                if self.cancelled:
                    break
                self._text(f"> {quote_cmd(argv)}", False)
                code = self._run_one(argv)
                if code != 0:
                    break
        except Exception as e:   # noqa: BLE001 - report anything to the GUI
            job.error = f"{type(e).__name__}: {e}"
            self._text(job.error, True)
            code = -1
        job.exit_code = code
        job.status = status_for_exit(code, self.cancelled)
        if job.command in ("setup", SETUP_ALL) and job.status == STATUS_NOTHING:
            job.status = STATUS_FAILED     # setup's exit 1 is a failure (a tool didn't finish), not "nothing to do"
        if job.status == "failed" and not job.error and code not in (None, -1):
            job.error = f"exit code {code}"
        job.finished = now_iso()
        self._text(f"Finished: {job.status} (exit {code})", job.status == "failed")
        try:
            (run_dir / "job.json").write_text(json.dumps(job.to_dict(), indent=2), encoding="utf-8")
        except OSError:
            pass
        with self._lock:
            if self._log:
                self._log.close()
                self._log = None
        self._finished = True
        self._safe(self.on_done, job)

    def _run_one(self, argv: list[str]) -> int:
        kw = dict(cwd=str(self.tool.folder), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                  stderr=subprocess.PIPE, env={**child_env(), **(self.job.env or {})}, bufsize=0)
        if IS_WINDOWS:
            kw["creationflags"] = CREATE_NO_WINDOW
        else:
            kw["start_new_session"] = True
        self.proc = subprocess.Popen(argv, **kw)
        t_err = threading.Thread(target=self._read_err, args=(self.proc.stderr,), daemon=True)
        t_err.start()
        for raw in iter(self.proc.stdout.readline, b""):
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if not line.strip():
                continue
            ev = None
            if line.lstrip().startswith("{"):
                try:
                    ev = json.loads(line)
                except ValueError:
                    ev = None
            if isinstance(ev, dict) and "event" in ev:
                n = self._write_log("@ " + line)
                try:
                    text = self.tracker.handle(ev)
                except Exception as e:   # noqa: BLE001
                    text = f"(AstroProc couldn't read this event: {type(e).__name__}: {e})"
                self._safe(self.on_event, ev)
                if text:
                    self._show(text, ev.get("event") == "error", n)
            else:
                self._text(line, False)
        code = self.proc.wait()
        t_err.join(5)
        return code

    def _read_err(self, stream) -> None:
        for raw in iter(stream.readline, b""):
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if line.strip():
                self._text(line, True)

