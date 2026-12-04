"""Optics history (astrocore.history): each gear setup's sessions across nights, as a chart.

Opened from the Results tab. Reads the library's _processed\\_calibration\\optics_history.csv
(deepskyproc and cometproc write it); changes nothing.
"""
from __future__ import annotations

import datetime as dt
import html
import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QLabel, QPushButton, QSplitter,
                               QTableWidget, QTableWidgetItem, QToolTip, QVBoxLayout, QWidget)

from ..core import historylib
from ..core.helpers import finite_float
from . import look
from ..core.jobs import TOOL_TITLES
from .common import (CHART, CHART_SERIES, STATUS_COLOUR, SURFACE, FlowLayout, WrapLabel, muted, open_path, set_applies,
                     show_in_folder)

TOOL_COLOURS = {"deepskyproc": CHART_SERIES[0], "cometproc": CHART_SERIES[1]}
AXIS, GRID, TEXT, BASE = CHART["axis"], CHART["grid"], CHART["text"], CHART["reference"]


def _series_colour(tool: str) -> str:
    """A tool's colour in the chart: its own, else the next series colour (UI style guide: Charts)."""
    if tool not in TOOL_COLOURS:
        TOOL_COLOURS[tool] = CHART_SERIES[len(TOOL_COLOURS) % len(CHART_SERIES)]
    return TOOL_COLOURS[tool]
TABLE_COLS = [("Night", "night"), ("Target", "target"), ("Group", "group"), ("Tool", "tool"), ("Frames", "frames"),
              ("Star size (px)", "fwhm_px"), ('Star size (")', "fwhm_arcsec"), ("Elongation", "elongation"),
              ("Stars", "stars"), ("Sky", "sky"), ("Altitude (°)", "altitude_deg"), ("Moon lit", "moon_illumination"),
              ("Moon alt (°)", "moon_altitude_deg"), ("Run", "run")]


def _num(v) -> float:
    return finite_float(v, float("nan"))


def _date(night: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(night)[:10])
    except ValueError:
        return None


def fmt(col: str, v) -> str:
    if col in ("night", "target", "group", "tool", "run"):
        return str(v or "")
    x = _num(v)
    if not math.isfinite(x):
        return "–"
    if col == "moon_illumination":
        return f"{x:.0%}"
    if col in ("frames", "stars", "altitude_deg", "moon_altitude_deg"):
        return f"{x:.0f}"
    if col == "sky":
        return f"{x:.4f}"
    return f"{x:.2f}"


class Chart(QWidget):
    """Values against the night's date: points coloured by tool, joined in time order, the earlier
    sessions' median as a dashed line (the level the newest are compared with)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 220)
        self.setMouseTracking(True)
        self.pts: list[tuple[str, float, dict]] = []
        self.unit, self.title, self.base = "", "", float("nan")
        self._xy: list[tuple[QPointF, int]] = []

    def set_points(self, pts, title: str, unit: str, base: float = float("nan")) -> None:
        self.pts, self.title, self.unit, self.base = list(pts), title, unit, base
        self.update()

    def _x_of(self):
        ds = [_date(n) for n, _v, _r in self.pts]
        if all(d is not None for d in ds) and ds:
            o = [d.toordinal() for d in ds]
            return [float(x) for x in o]
        return [float(i) for i in range(len(self.pts))]

    def paintEvent(self, _ev) -> None:  # noqa: N802 (Qt name)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fm = p.fontMetrics()
        left, right, top, bottom = fm.horizontalAdvance("00000.00") + 12, 16, fm.height() + 10, fm.height() * 2 + 12
        area = QRectF(left, top, max(10, self.width() - left - right), max(10, self.height() - top - bottom))
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(0, 2, self.width(), fm.height() + 4), Qt.AlignmentFlag.AlignHCenter, self.title)
        self._xy = []
        if not self.pts:
            p.setPen(QColor(AXIS))
            p.drawText(area, Qt.AlignmentFlag.AlignCenter, "No nights with this value yet")
            return
        xs = self._x_of()
        vs = [v for _n, v, _r in self.pts]
        lo, hi = min(vs + ([self.base] if math.isfinite(self.base) else [])), max(vs + ([self.base] if math.isfinite(self.base) else []))
        pad = (hi - lo) * 0.12 or abs(hi) * 0.1 or 1.0
        lo, hi = lo - pad, hi + pad
        x0, x1 = min(xs), max(xs)
        if x1 == x0:
            x0, x1 = x0 - 1, x1 + 1
        xpad = (x1 - x0) * 0.04                 # the first and last points clear of the frame
        x0, x1 = x0 - xpad, x1 + xpad

        def X(x):
            return area.left() + (x - x0) / (x1 - x0) * area.width()

        def Y(v):
            return area.bottom() - (v - lo) / (hi - lo) * area.height()
        # grid and y labels
        for i in range(5):
            v = lo + (hi - lo) * i / 4
            y = Y(v)
            p.setPen(QPen(QColor(GRID), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QColor(AXIS))
            p.drawText(QRectF(0, y - fm.height() / 2, left - 6, fm.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{v:.3g}{self.unit}")
        p.setPen(QPen(QColor(AXIS), 1))
        p.drawRect(area)
        # x labels: first, last, and a few between (dates)
        n = len(self.pts)
        idx = sorted({0, n - 1, *[round(k * (n - 1) / 4) for k in range(1, 4)]}) if n > 1 else [0]
        last_right = -1e9
        for i in idx:
            label = self.pts[i][0]
            w = fm.horizontalAdvance(label)
            x = X(xs[i])
            lx = min(max(x - w / 2, area.left()), area.right() - w)
            if lx > last_right + 6:
                p.drawText(QPointF(lx, area.bottom() + fm.height() + 2), label)
                last_right = lx + w
        # the earlier sessions' level
        if math.isfinite(self.base):
            pen = QPen(QColor(BASE), 1.5, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(area.left(), Y(self.base)), QPointF(area.right(), Y(self.base)))
        # the line and the points
        order = sorted(range(n), key=lambda i: xs[i])
        path = QPainterPath(QPointF(X(xs[order[0]]), Y(vs[order[0]])))
        for i in order[1:]:
            path.lineTo(QPointF(X(xs[i]), Y(vs[i])))
        p.setPen(QPen(QColor(AXIS), 1))
        p.drawPath(path)
        for i in range(n):
            c = QColor(_series_colour(str(self.pts[i][2].get("tool"))))
            pt = QPointF(X(xs[i]), Y(vs[i]))
            p.setPen(QPen(c.darker(150), 1))
            p.setBrush(c)
            p.drawEllipse(pt, 4.5, 4.5)
            self._xy.append((pt, i))
        # legend
        x = area.left()
        y = self.height() - 4
        tools = list(dict.fromkeys(str(r.get("tool")) for _n, _v, r in self.pts))
        for t in tools:
            c = QColor(_series_colour(t))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawEllipse(QPointF(x + 5, y - fm.ascent() / 2 + 1), 4, 4)
            p.setPen(QColor(TEXT))
            name = TOOL_TITLES.get(t, t)            # the legend names the tool as the tool list does
            p.drawText(QPointF(x + 13, y), name)
            x += 13 + fm.horizontalAdvance(name) + 16
        if math.isfinite(self.base):
            p.setPen(QPen(QColor(BASE), 1.5, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(x, y - fm.ascent() / 2 + 1), QPointF(x + 18, y - fm.ascent() / 2 + 1))
            p.setPen(QColor(TEXT))
            p.drawText(QPointF(x + 24, y), "earlier nights' median")

    def nearest(self, pos: QPointF, radius: float = 10.0) -> int | None:
        best, bd = None, radius
        for pt, i in self._xy:
            d = math.hypot(pt.x() - pos.x(), pt.y() - pos.y())
            if d <= bd:
                best, bd = i, d
        return best

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        i = self.nearest(ev.position())
        if i is None:
            QToolTip.hideText()
            return
        night, v, r = self.pts[i]
        QToolTip.showText(ev.globalPosition().toPoint(),
                          f"{night}  {r.get('target', '')}\n{r.get('group', '')} ({r.get('tool', '')})\n"
                          f"{self.title}: {v:.3g}{self.unit}", self)


class HistoryDialog(QDialog):
    """Pick a setup and what to chart; the drift findings above, the sessions below."""

    def __init__(self, tools_dir: str | Path, processed: str | Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Optics history")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1000, 720)
        self.tools_dir, self.processed = Path(tools_dir), Path(processed)
        self.data: dict = {}
        lay = QVBoxLayout(self)
        row = FlowLayout()
        row.addWidget(QLabel("Setup:"))
        self.setup_cb = QComboBox()
        self.setup_cb.setMinimumContentsLength(28)
        self.setup_cb.setToolTip("Each gear setup's nights, oldest first (the table lists each light group)")
        self.setup_cb.currentIndexChanged.connect(self._show)
        row.addWidget(self.setup_cb)
        row.addWidget(QLabel("Show:"))
        self.metric_cb = QComboBox()
        for label, col, _u in historylib.METRICS:
            self.metric_cb.addItem(label, col)
        self.metric_cb.currentIndexChanged.connect(self._show)
        row.addWidget(self.metric_cb)
        self.csv_btns = []
        for text, fn, tip in (("Refresh", self.reload, "Read the history file again"),
                              ("Open CSV", self._open_csv, "Open the history file in your spreadsheet program"),
                              ("Show in folder", self._show_csv, "Show the history file in your file manager")):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
            if text != "Refresh":
                self.csv_btns.append(b)
        lay.addLayout(row)
        self.findings = WrapLabel()
        self.findings.setTextFormat(Qt.TextFormat.RichText)
        self.findings.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.findings.setStyleSheet(f"QLabel {{ border: 1px solid {SURFACE['border']}; border-radius: 4px; "
                                    "padding: 4px 8px; }")
        lay.addWidget(self.findings)
        split = QSplitter(Qt.Orientation.Vertical)
        self.chart = Chart()
        split.addWidget(self.chart)
        self.table = QTableWidget(0, len(TABLE_COLS))
        self.table.setHorizontalHeaderLabels([c[0] for c in TABLE_COLS])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.setToolTip("Each night's light groups; double-click one to open its run folder")
        self.table.cellDoubleClicked.connect(self._open_run)
        split.addWidget(self.table)
        split.setSizes([380, 260])
        lay.addWidget(split, 1)
        self.note = muted()
        lay.addWidget(self.note)
        self.reload()

    # ------------------------------------------------------------------ data
    def csv(self) -> Path | None:
        try:
            return historylib.csv_path(self.tools_dir, self.processed)
        except historylib.HistoryUnavailable:
            return None

    def reload(self) -> None:
        keep = self.setup_cb.currentText()
        try:
            self.data = historylib.load(self.tools_dir, self.processed)
            err = ""
        except historylib.HistoryUnavailable as e:
            self.data, err = {}, str(e)
        self.setup_cb.blockSignals(True)
        self.setup_cb.clear()
        warn_icon = look.icon("warn")
        for s, info in self.data.items():
            n = len(info.get("nights") or info["sessions"])
            warn = any(f.get("level") == "warning" for f in info["findings"])
            label = f"{s}  ({n} night{'s' if n != 1 else ''})"
            if warn and warn_icon is not None:
                self.setup_cb.addItem(warn_icon, label, s)          # a drifting setup is marked
            else:
                self.setup_cb.addItem(f"{'⚠ ' if warn else ''}{label}", s)
        i = next((k for k in range(self.setup_cb.count()) if self.setup_cb.itemText(k) == keep), 0)
        self.setup_cb.setCurrentIndex(i)
        self.setup_cb.blockSignals(False)
        cp = self.csv()
        have = cp is not None and cp.is_file()
        for b in self.csv_btns:
            set_applies(b, have, "There is no history file yet: it is written by the first deep-sky or comet run.")
        if err:
            self.note.setText(err)
        elif not self.data:
            self.note.setText(f"No sessions yet: {TOOL_TITLES.get('deepskyproc', 'Deep-sky processing')} (after "
                              f"stacking) and {TOOL_TITLES.get('cometproc', 'Comet processing')} (after locating the "
                              f"comet) add a row per night to {cp}.")
        else:
            self.note.setText(f"From {cp}. A setup is compared once it has 4 nights: its newest 2 against the "
                              f"earlier ones (a night's light groups count as one). Rule-based; it only reports.")
        self._show()

    def current(self) -> tuple[str, dict]:
        s = self.setup_cb.currentData()
        return (s, self.data.get(s, {})) if s else ("", {})

    def _show(self) -> None:
        setup, info = self.current()
        if not info:
            self.findings.setText("<b>No setup to show yet.</b> A deep-sky or comet run adds each night's star size "
                              "and sky to this history; it shows here per gear setup.")
            self.chart.set_points([], "", "")
            self.table.setRowCount(0)
            return
        fs = info.get("findings") or []
        colour = {"warning": STATUS_COLOUR["paused"]}
        if fs:
            lines = [(f"<span style='color:{colour[f['level']]}'>" if f.get("level") in colour else "<span>")
                     + html.escape(f["message"], quote=False) + "</span>" for f in fs]
        else:
            lines = ["Not enough nights yet to compare (a setup needs 4)."]
        self.findings.setText(f"<b>{html.escape(setup, quote=False)}</b><br>" + "<br>".join(lines))
        metric = self.metric_cb.currentData()
        col, unit = historylib.column(metric, info)
        pts = historylib.points(info, col)
        base = float("nan")
        if len(pts) >= 4:                       # the level the newest two nights are compared with
            vals = sorted(v for _n, v, _r in pts[:-2])
            m = len(vals)
            base = vals[m // 2] if m % 2 else 0.5 * (vals[m // 2 - 1] + vals[m // 2])
        self.chart.set_points(pts, self.metric_cb.currentText(), unit, base)
        rows = info.get("sessions") or []
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, (_h, c) in enumerate(TABLE_COLS):
                v = r.get(c)
                it = QTableWidgetItem(TOOL_TITLES.get(str(v), str(v or "")) if c == "tool" else fmt(c, v))
                if j == 0:
                    it.setData(Qt.ItemDataRole.UserRole, str(r.get("run") or ""))
                self.table.setItem(i, j, it)
        self.table.resizeColumnsToContents()

    def _run_folder(self, row: int) -> Path | None:
        it = self.table.item(row, 0)
        run = it.data(Qt.ItemDataRole.UserRole) if it else ""
        if not run:
            return None
        p = Path(str(run).replace("\\", "/"))
        return p if p.is_absolute() else self.processed / p

    def _open_run(self, row: int, _col: int) -> None:
        p = self._run_folder(row)
        if p is not None:
            open_path(p, self)

    def _open_csv(self) -> None:
        cp = self.csv()
        if cp is not None and cp.is_file():
            open_path(cp, self)

    def _show_csv(self) -> None:
        cp = self.csv()
        if cp is not None and cp.is_file():
            show_in_folder(cp, self)
