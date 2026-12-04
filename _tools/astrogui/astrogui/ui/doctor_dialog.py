"""Check setup: the setup check's results in a window, with the fix for each problem."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QPlainTextEdit, QProgressBar, QPushButton, QSplitter,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from .. import __version__
from ..core.doctor import STATUS_TEXT, DoctorRun, DoctorUnavailable, command, report_text
from .common import STATUS_COLOUR, WrapLabel, adjustable_columns, fit_to_screen, flow_row, muted

CHECK_ROLE = Qt.ItemDataRole.UserRole
# a check's result in the status colours (UI style guide: Meaning): OK green, warning amber, problem red
COLOURS = {"ok": STATUS_COLOUR["done"], "warn": STATUS_COLOUR["paused"], "fail": STATUS_COLOUR["failed"],
           "skip": STATUS_COLOUR["queued"]}


class _Bridge(QObject):
    event = Signal(int, object)          # run number, event
    done = Signal(int, str)


class DoctorDialog(QDialog):
    """Runs the check when opened (and on Check again). `context()` gives (tools folder, library,
    Python overrides) as they are now."""

    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Check setup")
        self.context = context
        self.checks: list[dict] = []
        self.summary_text = ""
        self.running = False
        self.run: DoctorRun | None = None
        self._number = 0                      # answers from an earlier run are ignored
        self._groups: dict[str, QTreeWidgetItem] = {}
        self._picked = False                  # the user chose a row: don't move the selection any more

        lay = QVBoxLayout(self)
        lay.addWidget(muted("Checks what a run depends on: each tool's environment, ASTAP, disk space, the gear "
                            "and site files, and the online services. Nothing is changed or installed."))
        self.status = WrapLabel("")
        lay.addWidget(self.status)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setTextVisible(False)
        lay.addWidget(self.busy)

        split = QSplitter(Qt.Orientation.Vertical)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["Check", "Result", "Details"])
        self.columns = adjustable_columns(self.tree, "doctor", [260, 100, None])
        self.tree.currentItemChanged.connect(self._show_check)
        self.tree.itemClicked.connect(lambda *_: setattr(self, "_picked", True))
        split.addWidget(self.tree)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("Pick a check to read it in full, with how to fix it.")
        split.addWidget(self.detail)
        split.setSizes([360, 140])
        split.setChildrenCollapsible(False)
        lay.addWidget(split, 1)

        self.online = QCheckBox("Check online services")
        self.online.setChecked(True)
        self.again = QPushButton("Check again")
        self.again.clicked.connect(self.start)
        self.copy = QPushButton("Copy report")
        self.copy.setToolTip("The results as text, for a bug report. It holds folder paths, but never your site.")
        self.copy.clicked.connect(self._copy)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        for b in (self.again, self.copy, close):
            b.setAutoDefault(False)
        lay.addLayout(flow_row(self.online, self.again, self.copy, close))

        self._bridge = _Bridge()
        self._bridge.event.connect(self._event)
        self._bridge.done.connect(self._done)
        # its own size first: a dialog with a parent starts at about 100 x 30, which fit_to_screen kept, so
        # Check setup opened 200 px wide (the smallest its contents allow)
        self.resize(900, 640)
        fit_to_screen(self, 900, 640)

    # ---------------------------------------------------------------- running
    def start(self) -> None:
        self.stop()
        self._number += 1
        number = self._number
        self.checks, self.summary_text, self._groups, self._picked = [], "", {}, False
        self.tree.clear()
        self.detail.clear()
        tools_dir, library, overrides = self.context()
        try:
            argv = command(Path(tools_dir), library, overrides, online=self.online.isChecked())
        except (DoctorUnavailable, OSError) as e:
            self._finished(str(e))
            return
        self._set_running(True)
        self.status.setText("Checking…")
        self.run = DoctorRun(argv, Path(tools_dir),
                             on_event=lambda ev: self._bridge.event.emit(number, ev),
                             on_done=lambda err: self._bridge.done.emit(number, err))
        self.run.start()

    def stop(self) -> None:
        if self.run is not None:
            self.run.cancel()
            self.run = None
        self._number += 1
        self._set_running(False)

    def _set_running(self, running: bool) -> None:
        self.running = running
        self.busy.setVisible(running)
        self.again.setEnabled(not running)
        self.online.setEnabled(not running)
        self.copy.setEnabled(not running and bool(self.checks))

    def _event(self, number: int, ev: dict) -> None:
        if number != self._number:
            return
        kind = ev.get("event")
        if kind == "group":
            extra = " (this can take a minute)" if ev.get("group") == "Online services" else ""
            self.status.setText(f"Checking: {ev.get('group')}{extra}…")
        elif kind == "check":
            self._add(ev)
        elif kind == "done":
            self.summary_text = str(ev.get("summary") or "")

    def _add(self, c: dict) -> None:
        self.checks.append(c)
        group = str(c.get("group") or "")
        top = self._groups.get(group)
        if top is None:
            top = QTreeWidgetItem([group, "", ""])
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
            self._groups[group] = top
        status = str(c.get("status") or "")
        item = QTreeWidgetItem([str(c.get("name") or ""), STATUS_TEXT.get(status, status),
                                str(c.get("detail") or "")])
        item.setForeground(1, QColor(COLOURS.get(status, STATUS_COLOUR["queued"])))
        item.setToolTip(2, str(c.get("detail") or ""))
        item.setData(0, CHECK_ROLE, c)
        top.addChild(item)

    def _show_check(self, item, _prev=None) -> None:
        c = item.data(0, CHECK_ROLE) if item is not None else None
        if not c:
            self.detail.clear()
            return
        text = f"{c.get('name')}: {STATUS_TEXT.get(c.get('status'), c.get('status'))}\n\n{c.get('detail')}"
        if c.get("fix") and c.get("status") in ("warn", "fail", "skip"):
            text += f"\n\nHow to fix it: {c['fix']}"
        self.detail.setPlainText(text)

    def _done(self, number: int, error: str) -> None:
        if number == self._number:
            self.run = None
            self._finished(error)

    def _finished(self, error: str) -> None:
        self._set_running(False)
        if error:
            self.status.setText(error)
            return
        self.status.setText(self.summary_text)
        if not self._picked:
            self._select_first_problem()

    def _select_first_problem(self) -> None:
        items = [top.child(i) for top in self._groups.values() for i in range(top.childCount())]
        for want in ("fail", "warn"):
            for it in items:
                if it.data(0, CHECK_ROLE).get("status") == want:
                    self.tree.setCurrentItem(it)
                    self.tree.scrollToItem(it)
                    return

    def report(self) -> str:
        return report_text(self.checks, self.summary_text, __version__)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.report())
        self.status.setText(f"{self.summary_text} Report copied to the clipboard.")

    def done(self, result: int) -> None:           # Close, Esc and the window's X all end here
        self.stop()
        super().done(result)
