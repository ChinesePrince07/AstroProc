"""Queue tab: jobs waiting, running and done; start/stop the queue, reorder, continue, retry."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QPushButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core.jobs import FINISHED, STATUS_PAUSED, STATUS_QUEUED, STATUS_RUNNING, Job
from . import look
from .common import (BUG_REPORT_TIP, MUTED, STATUS_COLOUR, STATUS_TEXT, EmptyOverlay, FlowLayout, adjustable_columns, muted,
                     open_path, set_applies)
from .queue import QueueController


def _when(iso: str | None) -> str:
    """A run's time as the window shows times: 2026-01-10 00:26 (the seconds made Finished too wide to read)."""
    return (iso or "").replace("T", " ")[:16]


class QueuePanel(QWidget):
    job_selected = Signal(object)        # Job
    report_requested = Signal(object)    # Job

    def __init__(self, queue: QueueController, parent=None):
        super().__init__(parent)
        self.queue = queue
        lay = QVBoxLayout(self)
        top = FlowLayout()
        self.start_btn = QPushButton("Start queue")
        self.start_btn.setObjectName("primary")
        self.start_btn.setToolTip("Run the queued jobs one after another. A job that pauses for review stays "
                                  "paused (Continue it later) and the queue moves on.")
        self.start_btn.clicked.connect(self._toggle)
        top.addWidget(self.start_btn)
        self.now_btn = QPushButton("Run selected next")
        self.now_btn.setToolTip("Start the selected queued run as soon as the current one ends, ahead of the others")
        self.now_btn.clicked.connect(self._run_now)
        self.cont_btn = QPushButton("Continue")
        self.cont_btn.setToolTip("Continue a job that paused for review")
        self.cont_btn.clicked.connect(self._continue)
        self.retry_btn = QPushButton("Run again")
        self.retry_btn.setToolTip("Queue the selected run again, with the same folder and settings")
        self.retry_btn.clicked.connect(self._retry)
        self.up_btn = QPushButton()
        look.decorate(self.up_btn, "up", glyph="▲")
        self.up_btn.setToolTip("Move the selected run up the queue")
        self.up_btn.setFixedWidth(34)
        self.up_btn.clicked.connect(lambda: self._move(-1))
        self.down_btn = QPushButton()
        look.decorate(self.down_btn, "down", glyph="▼")
        self.down_btn.setToolTip("Move the selected run down the queue")
        self.down_btn.setFixedWidth(34)
        self.down_btn.clicked.connect(lambda: self._move(1))
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.setToolTip("Take the selected run off the list (its results and log stay on disk)")
        self.remove_btn.clicked.connect(self._remove)
        self.log_btn = QPushButton("Log")
        self.log_btn.setToolTip("Open the selected run's log file")
        self.log_btn.clicked.connect(self._log)
        self.report_btn = QPushButton("Bug report")
        self.report_btn.setToolTip(BUG_REPORT_TIP)
        self.report_btn.clicked.connect(self._report)
        self.clear_btn = QPushButton("Clear finished")
        self.clear_btn.setToolTip("Take the finished runs off the list. A run paused for review stays, so you can "
                                  "still Continue it.")
        self.clear_btn.clicked.connect(queue.clear_finished)
        for b in (self.now_btn, self.cont_btn, self.retry_btn, self.up_btn, self.down_btn, self.remove_btn,
                  self.log_btn, self.report_btn):
            top.addWidget(b)
        top.addStretch(1)
        top.addWidget(self.clear_btn)
        lay.addLayout(top)
        self.hint = muted("Add runs from the Run tab with <b>Add to queue</b>. Runs go one at a time.")
        lay.addWidget(self.hint)

        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(True)       # a continued run's earlier part folds under it
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["Job", "Status", "Settings", "Started", "Finished"])
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setAlternatingRowColors(True)
        self.columns = adjustable_columns(self.tree, "queue", [400, 170, 160, 150, None])   # fits "Paused for review"
        self.tree.itemSelectionChanged.connect(self._selected)
        self.tree.itemDoubleClicked.connect(lambda *_: self._selected())
        lay.addWidget(self.tree, 1)
        self.empty = EmptyOverlay(self.tree)

        queue.changed.connect(self.refresh)
        queue.job_started.connect(lambda j: self.refresh())
        queue.job_finished.connect(lambda j: self.refresh())
        queue.queue_state.connect(self._queue_state)
        self.refresh()
        self._queue_state(queue.auto)

    # ---------------------------------------------------------------- list
    def refresh(self) -> None:
        sel = self.current()
        sel_id = sel.id if sel else None
        self.tree.blockSignals(True)
        self.tree.clear()
        # One row per run: a run that paused and was continued shows as its newest part, with the earlier
        # parts folded under it (they were separate rows, so one run looked like two or three).
        jobs = self.queue.jobs
        by_id = {j.id: j for j in jobs}
        continued_by = {j.continues: j for j in jobs if j.continues and j.continues in by_id}
        heads = [j for j in jobs if j.id not in continued_by]
        # newest first among finished; running and queued on top
        active = [j for j in heads if j.status not in FINISHED]
        done = [j for j in heads if j.status in FINISHED][::-1]
        for j in active + done:
            it = self._row(j, sel_id)
            self.tree.addTopLevelItem(it)
            for part in self._job_parts(j, by_id):
                it.addChild(self._row(part, sel_id))
            n_parts = sum(1 for _ in self._job_parts(j, by_id))
            if n_parts:
                it.setToolTip(0, self._job_tip(j) + f"\n\nContinued after a review: its earlier "
                              f"part{'s are' if n_parts > 1 else ' is'} folded under it.")
        self.tree.blockSignals(False)
        self.empty.set_text("" if self.queue.jobs else
                            "Nothing queued yet. In the Run tab, pick a tool and press Add to queue; "
                            "runs then go one at a time.")
        n = len(self.queue.queued())
        self.hint.setText(f"{n} queued. Runs go one at a time; a run that pauses for review waits for you "
                          f"to <b>Continue</b> it while the queue moves on." if n else
                          "Add runs from the Run tab with <b>Add to queue</b>. Runs go one at a time.")
        self._buttons()

    def _row(self, j: Job, sel_id: str | None) -> QTreeWidgetItem:
        it = QTreeWidgetItem([j.describe(), STATUS_TEXT.get(j.status, j.status), j.profile or "",
                              _when(j.started), _when(j.finished)])
        it.setData(0, Qt.ItemDataRole.UserRole, j.id)
        it.setForeground(1, QColor(STATUS_COLOUR.get(j.status, MUTED)))
        ic = look.status_icon(j.status)
        if ic is not None:
            it.setIcon(1, ic)
        tip = self._job_tip(j)
        it.setToolTip(0, tip)
        it.setToolTip(1, tip)
        if j.id == sel_id:
            it.setSelected(True)
        return it

    @staticmethod
    def _job_tip(j: Job) -> str:
        tip = j.describe(long=True)
        if j.error or j.review_message:
            tip += "\n\n" + (j.error or j.review_message)
        if j.argv:
            tip += "\n\n" + " ".join(j.argv)
        return tip

    @staticmethod
    def _job_parts(j: Job, by_id: dict):
        part = by_id.get(j.continues)
        while part is not None:
            yield part
            part = by_id.get(part.continues)

    def current(self) -> Job | None:
        items = self.tree.selectedItems()
        if not items:
            return None
        return self.queue.job(items[0].data(0, Qt.ItemDataRole.UserRole))

    def _buttons(self) -> None:
        j = self.current()
        st = j.status if j else None
        pick = "Select a run in the list first."
        queued = "Only for a run that is still queued."
        logged = "This run has no log yet." if j else pick
        for b, ok, why in (
                (self.now_btn, st == STATUS_QUEUED, queued if j else pick),
                (self.cont_btn, st == STATUS_PAUSED and bool(j and j.resume_from),
                 "Only for a run that paused for review." if j else pick),
                (self.retry_btn, bool(j) and st in FINISHED, "Only for a run that has finished." if j else pick),
                (self.up_btn, st == STATUS_QUEUED, queued if j else pick),
                (self.down_btn, st == STATUS_QUEUED, queued if j else pick),
                (self.remove_btn, bool(j) and st != STATUS_RUNNING,
                 "Cancel the run before removing it." if j else pick),
                (self.log_btn, bool(j and j.log_path), logged),
                (self.report_btn, bool(j and j.log_path), logged)):
            set_applies(b, True)
            if not ok:
                set_applies(b, False, why)

    def _selected(self) -> None:
        self._buttons()
        j = self.current()
        if j:
            self.job_selected.emit(j)

    def _queue_state(self, running: bool) -> None:
        self.start_btn.setText("Stop queue after this run" if running else "Start queue")

    # ---------------------------------------------------------------- actions
    def _toggle(self) -> None:
        if self.queue.auto:
            self.queue.stop_queue()
        else:
            self.queue.start_queue()

    def _run_now(self) -> None:
        j = self.current()
        if j and j.status == STATUS_QUEUED:
            self.queue.jobs.remove(j)
            self.queue.add(j, front=True, start=True)

    def _continue(self) -> None:
        j = self.current()
        if j:
            self.queue.continue_job(j, start=True)

    def _retry(self) -> None:
        j = self.current()
        if j:
            self.queue.retry(j, start=False)

    def _move(self, d: int) -> None:
        j = self.current()
        if j:
            self.queue.move(j, d)

    def _remove(self) -> None:
        j = self.current()
        if j:
            self.queue.remove(j)

    def _report(self) -> None:
        j = self.current()
        if j:
            self.report_requested.emit(j)

    def _log(self) -> None:
        j = self.current()
        if j and j.log_path:
            open_path(j.log_path, self)
