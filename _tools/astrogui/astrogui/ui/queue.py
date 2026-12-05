"""The run queue: jobs run one at a time, in order."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ..core.discovery import Tool
from ..core.jobs import (FINISHED, SETUP_ALL, STATUS_CANCELLED, STATUS_PAUSED, STATUS_QUEUED, STATUS_RESUMED, Job,
                         setup_all_tool)
from ..core.runner import JobProcess
from ..core.state import QueueStore


class _Bridge(QObject):
    """Carries callbacks from the job's reader threads into the GUI thread."""
    event = Signal(str, object)
    text = Signal(str, str, bool, int)       # job id, line, is_error, the log file's line count with it
    done = Signal(str)


class QueueController(QObject):
    changed = Signal()
    job_started = Signal(object)            # Job
    job_event = Signal(object, object)      # Job, event dict
    job_text = Signal(object, str, bool, int)    # Job, line, is_error, the log file's line count with it
    job_finished = Signal(object)           # Job
    queue_state = Signal(bool)              # running the queue?

    def __init__(self, parent=None):
        super().__init__(parent)
        self.store = QueueStore()
        self.jobs: list[Job] = self.store.load()
        self.tools: dict[str, Tool] = {}
        self.current: JobProcess | None = None
        self.auto = False                    # keep starting queued jobs
        self._one_shot: str | None = None    # id of a job started with "Run now" while the queue is stopped
        self._bridge = _Bridge()
        self._bridge.event.connect(self._on_event)
        self._bridge.text.connect(self._on_text)
        self._bridge.done.connect(self._on_done)

    # ---------------------------------------------------------------- queries
    def set_tools(self, tools: dict[str, Tool]) -> None:
        self.tools = tools

    def job(self, job_id: str) -> Job | None:
        return next((j for j in self.jobs if j.id == job_id), None)

    @property
    def running_job(self) -> Job | None:
        return self.current.job if self.current and self.current.running else None

    def queued(self) -> list[Job]:
        return [j for j in self.jobs if j.status == STATUS_QUEUED]

    # ---------------------------------------------------------------- changes
    def _save(self):
        self.store.save(self.jobs)
        self.changed.emit()

    def add(self, job: Job, front: bool = False, start: bool = False) -> None:
        if front:
            # in front of the other queued jobs (after finished ones and the running one)
            idx = next((i for i, j in enumerate(self.jobs) if j.status == STATUS_QUEUED), len(self.jobs))
            self.jobs.insert(idx, job)
        else:
            self.jobs.append(job)
        if start and not self.auto:
            self._one_shot = job.id
        self._save()
        self._maybe_next()

    def start_queue(self) -> None:
        self.auto = True
        self.queue_state.emit(True)
        self._maybe_next()

    def stop_queue(self) -> None:
        """Stop after the current job (the running job carries on)."""
        self.auto = False
        self.queue_state.emit(False)

    def cancel_current(self) -> None:
        if self.current and self.current.running:
            self.current.cancel()

    def remove(self, job: Job) -> None:
        if self.running_job is job:
            return
        self.jobs = [j for j in self.jobs if j is not job]
        self._save()

    def move(self, job: Job, delta: int) -> None:
        if job.status != STATUS_QUEUED:
            return
        i = self.jobs.index(job)
        k = i + delta
        while 0 <= k < len(self.jobs) and self.jobs[k].status != STATUS_QUEUED:
            k += delta
        if 0 <= k < len(self.jobs):
            self.jobs[i], self.jobs[k] = self.jobs[k], self.jobs[i]
            self._save()

    def clear_finished(self) -> None:
        """Take finished runs off the list, except a run paused for review (it is waiting for Continue) and the
        earlier parts of the runs that stay."""
        keep = {j.id for j in self.jobs if j.status not in FINISHED or j.status == STATUS_PAUSED}
        by_id = {j.id: j for j in self.jobs}
        for jid in list(keep):
            part = by_id.get(by_id[jid].continues)
            while part is not None and part.id not in keep:
                keep.add(part.id)
                part = by_id.get(part.continues)
        self.jobs = [j for j in self.jobs if j.id in keep]
        self._save()

    def retry(self, job: Job, start: bool = True) -> Job:
        new = job.again()             # every choice: gear setup, site, extra command's title (they were dropped)
        self.add(new, front=True, start=start)
        return new

    def continue_job(self, job: Job, review: bool | None = None, start: bool = True) -> Job | None:
        """Queue the continuation of a job that paused for review."""
        if job.status != STATUS_PAUSED or not job.resume_from:
            return None
        nxt = job.continuation()
        if review is not None:
            nxt.review = review
        job.status = STATUS_RESUMED
        self.add(nxt, front=True, start=start)
        return nxt

    # ---------------------------------------------------------------- running
    def _maybe_next(self) -> None:
        if self.current and self.current.running:
            return
        nxt = None
        if self._one_shot:
            nxt = self.job(self._one_shot)
            self._one_shot = None
            if nxt and nxt.status != STATUS_QUEUED:
                nxt = None
        if nxt is None and self.auto:
            q = self.queued()
            nxt = q[0] if q else None
            if nxt is None:
                self.auto = False
                self.queue_state.emit(False)
        if nxt is not None:
            self._start(nxt)

    def _start(self, job: Job) -> None:
        tool = setup_all_tool(Path(job.root)) if job.command == SETUP_ALL else self.tools.get(job.tool)
        if tool is None or (job.command not in ("setup", SETUP_ALL) and not tool.ok):
            job.status = "failed"
            job.error = (f"{job.tool} isn't available" if tool is None else (tool.error or "tool not usable"))
            self._save()
            self.job_finished.emit(job)
            self._maybe_next()
            return
        jid = job.id
        b = self._bridge
        self.current = JobProcess(job, tool,
                                  on_event=lambda ev: b.event.emit(jid, ev),
                                  on_line=lambda s, err, n: b.text.emit(jid, s, err, n),
                                  on_done=lambda j: b.done.emit(jid))
        self.current.start()
        self._save()
        self.job_started.emit(job)

    def tracker(self):
        return self.current.tracker if self.current else None

    def _on_event(self, job_id: str, ev: dict) -> None:
        j = self.job(job_id)
        if j:
            self.job_event.emit(j, ev)

    def _on_text(self, job_id: str, text: str, err: bool, n: int = 0) -> None:
        j = self.job(job_id)
        if j:
            self.job_text.emit(j, text, err, n)

    def _on_done(self, job_id: str) -> None:
        j = self.job(job_id)
        self._save()
        if j:
            self.job_finished.emit(j)
        self._maybe_next()

    def shutdown(self) -> None:
        if self.current and self.current.running:
            self.current.cancel()
            self.current.wait(10)
            self.current.job.status = STATUS_CANCELLED
        self.store.save(self.jobs)
