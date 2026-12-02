"""The current (or chosen) job: stages, progress, review checkpoint, log."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextOption
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy, QTextEdit,
                               QVBoxLayout, QWidget)

from ..core.jobs import EXIT_TEXT, STATUS_PAUSED, STATUS_RUNNING, WARN_ITEM, EventTracker, Job
from .common import (BUG_REPORT_TIP, STATUS_TEXT, ChipStrip, ElidedLabel, FlowLayout, WrapLabel, open_path,
                     scaled_font, show_in_folder, status_html, set_applies)

CHIP = {"pending": ("#3a4150", "#aab3bf"), "running": ("#2f6fd0", "#ffffff"), "done": ("#2e7d55", "#ffffff"),
        "skipped": ("#2a2f38", "#6b7380"), "failed": ("#a33a3a", "#ffffff")}
LOG_MAX_LINES = 20000
IDLE_TITLE = "No run yet"
IDLE_HINT = "Pick a tool and press Run now: its stages, progress and log show here (earlier runs: Queue tab)."

WARN_COLOUR = "#f0b429"
WARN_PREFIX = re.compile(r"^WARNING:?\s*")
WARN_BULLET = "\u2022 "                 # the bullet and its space: the width the wrapped lines are indented by
ITEM_BULLET = "\u25e6 "                 # a warning's items, one level in under it


def _breakable(text: str) -> str:
    """Escaped for the rich-text banner, with a line break allowed after every slash. Without it a long
    path with no spaces is one unbreakable word, and sets the banner's (and so the window's) minimum width."""
    return html.escape(text).replace("\\", "\\\u200b").replace("/", "/\u200b")


def result_folder(j: Job | None) -> str | None:
    """The folder a run wrote (what "Show results" opens), or None when it has written nothing yet."""
    if not j:
        return None
    for out in reversed(list(j.sessions.values())):
        if out and Path(out).exists():
            return out
    for p in reversed(j.outputs):
        q = Path(p)
        if q.exists():
            return str(q if q.is_dir() else q.parent)
    return None


class ProgressPanel(QWidget):
    continue_requested = Signal(object, object)     # Job, review (True/False/None = as the tool says)
    cancel_requested = Signal()
    show_results = Signal(str)                       # folder
    report_requested = Signal(object)                # Job: make its bug-report bundle
    idle_changed = Signal(bool)                      # True: no run shown, the panel is one line

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job: Job | None = None
        self.tracker = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)

        top = FlowLayout()
        # Nothing here may set the window's minimum width: a long title, message or path, or many stage
        # chips, once pushed the whole window wider after a run (the window-size bugs came back). Long text is
        # shortened with "…" (full text in the tooltip), the chips scroll, and the row of buttons wraps
        # under the title when there is no room beside it.
        self.title = ElidedLabel(IDLE_TITLE, min_width=60, hint_cap=520)
        f = self.title.font()
        f.setBold(True)
        self.title.setFont(f)
        top.addWidget(self.title, 1)
        self.status = QLabel()
        self.status.setMinimumWidth(0)
        top.addWidget(self.status)
        self.status_more = ElidedLabel(min_width=0, hint_cap=300)
        self.status_more.setObjectName("muted")
        top.addWidget(self.status_more)
        self.results_btn = QPushButton("Show results")
        self.results_btn.clicked.connect(self._show_results)
        self.log_btn = QPushButton("Open log file")
        self.log_btn.clicked.connect(lambda: self.job and self.job.log_path and open_path(self.job.log_path, self))
        self.report_btn = QPushButton("Bug report")
        self.report_btn.setToolTip(BUG_REPORT_TIP)
        self.report_btn.clicked.connect(lambda: self.job and self.report_requested.emit(self.job))
        self.cancel_btn = QPushButton("Cancel run")
        self.cancel_btn.clicked.connect(self.cancel_requested.emit)
        for b in (self.results_btn, self.log_btn, self.report_btn, self.cancel_btn):
            top.addWidget(b)
        lay.addLayout(top)

        self.chip_strip = ChipStrip()
        self.chips_row = self.chip_strip.row
        lay.addWidget(self.chip_strip)
        self._chips: dict[str, QLabel] = {}

        pr = QHBoxLayout()
        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        pr.addWidget(self.bar, 1)
        self.msg = ElidedLabel(min_width=120, hint_cap=420)
        pr.addWidget(self.msg)
        lay.addLayout(pr)
        self.session_lab = ElidedLabel()
        self.session_lab.setObjectName("muted")
        lay.addWidget(self.session_lab)

        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bl = QVBoxLayout(self.banner)
        self.banner_lab = WrapLabel()
        self.banner_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bl.addWidget(self.banner_lab)
        bb = FlowLayout()
        self.review_open = QPushButton("Open review folder")
        self.review_open.clicked.connect(self._open_review)
        self.review_show = QPushButton("Look at it in Results")
        self.review_show.clicked.connect(self._show_results)
        bb.addWidget(self.review_open)
        bb.addWidget(self.review_show)
        bb.addStretch(1)
        self.cont_nopause = QPushButton("Continue to the end")
        self.cont_nopause.setToolTip("Continue and don't pause at later review points")
        self.cont_nopause.clicked.connect(lambda: self.job and self.continue_requested.emit(self.job, False))
        self.cont = QPushButton("Continue")
        self.cont.setObjectName("primary")
        self.cont.clicked.connect(lambda: self.job and self.continue_requested.emit(self.job, None))
        bb.addWidget(self.cont_nopause)
        bb.addWidget(self.cont)
        bl.addLayout(bb)
        lay.addWidget(self.banner)
        self.banner.hide()

        # A rich-text box, not a plain-text one: a warning is a bullet with a hanging indent and a little space
        # around it, and a plain-text box ignores both. Lines wrap at the window's edge (anywhere inside a long
        # path with no spaces), so nothing needs the horizontal scroll bar.
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.document().setMaximumBlockCount(LOG_MAX_LINES)
        self.log.setFont(scaled_font(mono=True, rel=0.9))
        self.log.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.log.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        lay.addWidget(self.log, 1)
        self.idle_hint = ElidedLabel(IDLE_HINT, min_width=40)      # one line, so the idle panel stays one line
        self.idle_hint.setObjectName("muted")
        lay.addWidget(self.idle_hint)
        self._busy_parts = (self.chip_strip, self.bar, self.msg, self.session_lab, self.log, self.results_btn,
                            self.log_btn, self.report_btn)
        self._refresh_buttons()
        self._set_idle(True)

    # ---------------------------------------------------------------- idle (no run shown)

    def is_idle(self) -> bool:
        return self.job is None

    def _set_idle(self, idle: bool) -> None:
        """With no run to show, the panel is one line and a hint, not an empty progress bar and log box that
        took 40 % of the window."""
        for w in self._busy_parts:
            w.setVisible(not idle)
        self.idle_hint.setVisible(idle)
        if idle:
            self.title.setText(IDLE_TITLE)
            self.status.setText("")
            self.status_more.setText("")
            self.banner.hide()
        self.setSizePolicy(QSizePolicy.Policy.Preferred,
                           QSizePolicy.Policy.Maximum if idle else QSizePolicy.Policy.Expanding)
        self.updateGeometry()
        self.idle_changed.emit(idle)

    # ---------------------------------------------------------------- showing a job
    def show_job(self, job: Job, tracker=None, stages: list[str] | None = None) -> None:
        """Show a job: live (tracker given) or from its log file."""
        was_idle = self.job is None
        self.job = job
        self.tracker = tracker
        if was_idle:
            self._set_idle(False)
        self.title.setText(job.describe())
        self._build_chips(tracker.stages if tracker else (stages or []))
        self.log.clear()
        # A live job is reloaded from its log file too: clearing without it left a running job's log blank
        # whenever the job was shown again (clicked in the Queue tab), with only new lines appearing.
        if job.log_path and Path(job.log_path).exists():
            self._load_log(Path(job.log_path))
        self.update_job()

    def _load_log(self, path: Path) -> None:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_MAX_LINES:]
        except OSError:
            return
        # The log file keeps the tools' events as raw "@ {json}" lines and nothing else of them, so their
        # readable lines (stages, warnings and their items, the pause) are made again here, by a tracker of
        # its own: the job's counts and state are left alone.
        scratch = EventTracker(Job(tool=self.job.tool, command=self.job.command), [], [])
        for ln in lines:
            if ln.startswith("@ "):
                try:
                    ev = json.loads(ln[2:])
                except ValueError:
                    continue
                if not isinstance(ev, dict) or "event" not in ev:
                    continue
                try:
                    text = scratch.handle(ev)
                except Exception:   # noqa: BLE001  (an odd event must not stop the log from showing)
                    continue
                if text:
                    self.append(text, ev.get("event") == "error")
                continue
            self.append(ln[2:] if ln.startswith("! ") else ln, ln.startswith("! "))

    def _build_chips(self, stages: list[str]) -> None:
        while self.chips_row.count():
            it = self.chips_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self._chips = {}
        for s in stages:
            lab = QLabel(s)
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lab.setMinimumWidth(80)
            self.chips_row.addWidget(lab)
            self._chips[s] = lab
        self.chips_row.addStretch(1)
        self.chip_strip.reserve(self.fontMetrics().height() + 6)     # the chip's text plus its 2 px padding
        self._paint_chips()

    def _paint_chips(self) -> None:
        states = self.tracker.stage_state if self.tracker else {}
        for s, lab in self._chips.items():
            st = states.get(s, "done" if self.job and self.job.status == "done" else "pending")
            if self.job and self.job.status == "failed" and st == "running":
                st = "failed"
            bg, fg = CHIP.get(st, CHIP["pending"])
            lab.setStyleSheet(f"background:{bg}; color:{fg}; border-radius:9px; padding:2px 10px;")
            lab.setToolTip(st)

    def update_job(self) -> None:
        job = self.job
        if not job:
            return
        txt = status_html(job.status)
        if job.warnings:
            txt += f"  <span style='color:#f0b429'>{job.warnings} warning{'s' if job.warnings != 1 else ''}</span>"
        self.status.setText(txt)
        more = ""
        if job.exit_code not in (None, 0, 3) and job.status != "cancelled":
            more = f"(exit {job.exit_code}: {EXIT_TEXT.get(job.exit_code, 'error')})"
        self.status_more.setText(more)
        t = self.tracker
        if t and job.status == STATUS_RUNNING:
            frac = t.fraction
            if frac is None:
                self.bar.setRange(0, 0)          # busy
            else:
                self.bar.setRange(0, 1000)
                self.bar.setValue(int(frac * 1000))
                self.bar.setFormat(f"{t.stage or ''}  {t.done}/{t.total}")
            self.msg.setText(t.message[:120])
            self.session_lab.setText(t.session or "")
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(1000 if job.status in ("done", "paused", "resumed") else 0)
            self.bar.setFormat(STATUS_TEXT.get(job.status, job.status))
            self.msg.setText(job.error[:200] if job.error else "")
            self.session_lab.setText("  ".join(f"{k} → {v}" for k, v in list(job.sessions.items())[:3]))
        self._paint_chips()
        if job.status == STATUS_PAUSED:
            nxt = job.resume_from or "?"
            self.banner_lab.setText(
                f"<b>Paused for review.</b> {_breakable(job.review_message)}<br><br>"
                f"Check the files, edit <i>manifest.csv</i> / <i>calibration_plan.csv</i> etc. if needed, then "
                f"<b>Continue</b> (runs from <b>{_breakable(nxt)}</b>"
                f"{', pausing again at the next review point' if job.resume_review else ''}).")
            self.cont_nopause.setVisible(job.resume_review)
            self.banner.show()
        else:
            self.banner.hide()
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        j = self.job
        self.cancel_btn.setVisible(bool(j and j.status == STATUS_RUNNING))
        for b, ok, why in ((self.results_btn, bool(j and self._result_folder()), "This run has written no results yet."),
                           (self.log_btn, bool(j and j.log_path), "This run has no log yet."),
                           (self.report_btn, bool(j and j.log_path), "This run has no log yet.")):
            set_applies(b, True)
            if not ok:
                set_applies(b, False, why)

    def append(self, text: str, err: bool = False) -> None:
        """Add lines to the log. A warning is a bullet in the warning colour, on a line of its own with a
        hanging indent and a little space above and below, so one warning is easy to tell from the next; its
        items (lines starting WARN_ITEM) are sub-bullets under it, one level in. The log file keeps the tools'
        own lines and events as they are."""
        lines = text.split("\n")
        bar = self.log.verticalScrollBar()
        at_end = bar.value() >= bar.maximum() - 4
        for i, ln in enumerate(lines):
            nxt_item = i + 1 < len(lines) and lines[i + 1].startswith(WARN_ITEM)
            self._append_line(ln, err, nxt_item)
        if at_end:
            self.log.moveCursor(QTextCursor.MoveOperation.End)
            bar.setValue(bar.maximum())

    def _append_line(self, text: str, err: bool, items_follow: bool) -> None:
        block = QTextBlockFormat()
        chars = QTextCharFormat()
        fm = self.log.fontMetrics()
        if text.startswith(WARN_ITEM):
            outer = fm.horizontalAdvance(WARN_BULLET)
            inner = fm.horizontalAdvance(ITEM_BULLET)
            block.setLeftMargin(outer + inner)
            block.setTextIndent(-inner)
            block.setBottomMargin(0 if items_follow else 3)
            chars.setForeground(QColor(WARN_COLOUR))
            parts = [(ITEM_BULLET, True), (text[len(WARN_ITEM):], False)]
        elif text.startswith("WARNING"):
            em = fm.horizontalAdvance(WARN_BULLET)
            block.setLeftMargin(em)
            block.setTextIndent(-em)
            block.setTopMargin(3)
            block.setBottomMargin(0 if items_follow else 3)
            chars.setForeground(QColor(WARN_COLOUR))
            parts = [(WARN_BULLET, True), (WARN_PREFIX.sub("", text), False)]
        else:
            if err or text.startswith("ERROR"):
                chars.setForeground(QColor("#ff8a80"))
            elif text.startswith(("PAUSED", "Run finished", "Finished:")):
                chars.setForeground(QColor("#7cc4ff"))
                chars.setFontWeight(QFont.Weight.Bold)
            elif text.startswith(("###", "==")):
                chars.setForeground(QColor("#c5cee0"))
                chars.setFontWeight(QFont.Weight.Bold)
            elif text.startswith("> "):
                chars.setForeground(QColor("#8f9bb3"))
            parts = [(text, False)]
        doc = self.log.document()
        cur = QTextCursor(doc)
        cur.movePosition(QTextCursor.MoveOperation.End)
        if doc.isEmpty():
            cur.setBlockFormat(block)
        else:
            cur.insertBlock(block)          # exactly this block format: a new line never inherits the last one's
        for piece, bold in parts:
            fmt = QTextCharFormat(chars)
            if bold:
                fmt.setFontWeight(QFont.Weight.Bold)
            cur.insertText(piece, fmt)

    # ---------------------------------------------------------------- actions
    def _result_folder(self) -> str | None:
        return result_folder(self.job)

    def _show_results(self) -> None:
        f = self._result_folder()
        if f:
            self.show_results.emit(f)

    def _open_review(self) -> None:
        f = self._result_folder()
        if f:
            show_in_folder(f, self)
