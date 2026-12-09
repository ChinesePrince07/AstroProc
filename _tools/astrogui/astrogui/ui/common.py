"""Small shared helpers for the UI."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPalette, QWheelEvent
from PySide6.QtWidgets import (QAbstractScrollArea, QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QLayout, QMessageBox, QScrollArea, QSizePolicy, QSlider,
                               QTabWidget, QVBoxLayout, QWidget, QWidgetItem)

from ..core.paths import CREATE_NO_WINDOW, IS_WINDOWS

CATEGORY_ICON = {"planetary": "\U0001FA90", "eclipse": "\U0001F311", "comet": "☄",
                 "deep-space": "\U0001F30C", "deep-sky": "\U0001F30C", "planning": "\U0001F52D",
                 "solar": "\u2600", "lunar": "\U0001F313"}
STATUS_COLOUR = {"queued": "#9aa5b1", "running": "#4ea1ff", "done": "#4cc38a", "paused": "#f0b429",
                 "resumed": "#8f9bb3", "nothing": "#9aa5b1", "failed": "#ef5350", "cancelled": "#8f9bb3"}
# The app icon's colours (UI style guide: Colour). Navy is also the text on a status-coloured chip or bar.
NAVY, PERIWINKLE, GOLD = "#141a3c", "#9aa6f2", "#f2b84b"
# the run log's lines (UI style guide: Logs)
LOG_COLOUR = {"error": "#ef9a9a", "milestone": PERIWINKLE, "heading": "#dee2e8", "command": "#8f9bb3"}
# charts (the optics history): data series in this order, then the axes, grid, labels and the reference line
CHART_SERIES = (PERIWINKLE, GOLD, "#e8e4ff", "#8f9bb3")
CHART = {"axis": "#9aa5b1", "grid": "#30353e", "text": "#dee2e8", "reference": "#8f9bb3"}
# surfaces and text (UI style guide: Surfaces and text, Meaning), for the few places a stylesheet or rich text
# needs one: never a new hex in a panel
MUTED, DISABLED_TEXT, ATTENTION = "#9aa5b1", "#787d85", "#ef9a9a"
SURFACE = {"window": "#262a32", "button": "#30353e", "border": "#454b55", "hover": "#3a4150"}
# the first-run tour: the window dimmed around what a step points at (black, alpha 0-255)
TOUR_DIM_ALPHA = 165
STATUS_TEXT = {"queued": "Queued", "running": "Running", "done": "Done", "paused": "Paused for review",
               "resumed": "Continued", "nothing": "Nothing to process", "failed": "Failed",
               "cancelled": "Cancelled"}


BUG_REPORT_TIP = ("Zip this run's log, reports, settings and versions for a GitHub issue, with paths, your name "
                  "and your site taken out. Nothing is sent.")


# The suite's own tools, for a tool that can't say its title yet (no .venv, a broken install): the list
# shows the same name it will show once the tool works, instead of its folder name.
KNOWN_TITLES = {"astroplan": "Target planning", "cometproc": "Comet processing",
                "deepskyproc": "Deep-sky processing", "eclipseproc": "Solar and lunar eclipse processing",
                "lunarproc": "Lunar processing", "planetproc": "Planetary processing",
                "solarproc": "Solar processing (white light)"}
KNOWN_CATEGORY = {"astroplan": "planning", "cometproc": "comet", "deepskyproc": "deep-sky", "eclipseproc": "eclipse",
                  "lunarproc": "lunar", "planetproc": "planetary", "solarproc": "solar"}


def tool_title(t) -> str:
    """The tool's display name: its own title, else the suite's name for it, else its folder name."""
    own = (t.info or {}).get("title")
    return own or KNOWN_TITLES.get(t.name, t.name)


def tool_glyph(t) -> str:
    """The character shown for a tool where its icon (look.tool_icon) can't be drawn."""
    return "⚠" if not t.ok else CATEGORY_ICON.get(t.category or KNOWN_CATEGORY.get(t.name, ""), "✨")


def tool_list_text(t, glyph: bool = True) -> str:
    """The two lines of a tool in the list: title, then the version, or what is wrong. With `glyph` (no icon
    beside it) the title starts with the tool's character. The folder name is only repeated when it differs
    from the title shown (it is what the tool is called on the command line)."""
    title = tool_title(t)
    sub = f"{t.name} {t.version}".strip() if t.ok else "needs attention"
    if glyph:
        return f"{tool_glyph(t)}  {title}\n      {sub}"
    return f"{title}\n{sub}"


class WheelGuard(QObject):
    """Keeps the mouse wheel from changing a field by accident while the page is being scrolled.

    A drop-down, number box or slider that has not been clicked into (no focus) ignores the wheel, so
    the wheel is handed to the scroll area or tree around the field, which scrolls. Once the field is
    clicked into, the wheel changes it as usual.

    Qt gives drop-downs and number boxes `WheelFocus`: a wheel turn from the mouse focuses them before
    any event filter sees it. So the guard also takes the wheel out of each field's focus policy
    (click and Tab still focus it)."""
    FIELDS = (QComboBox, QAbstractSpinBox, QSlider)

    def eventFilter(self, obj, ev) -> bool:      # noqa: N802 (Qt name)
        kind = ev.type()
        if kind in (QEvent.Type.Polish, QEvent.Type.Show) and isinstance(obj, self.FIELDS):
            if obj.focusPolicy() == Qt.FocusPolicy.WheelFocus:
                obj.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            return False
        if kind == QEvent.Type.Wheel and isinstance(obj, self.FIELDS) and not obj.hasFocus():
            area = obj.parentWidget()
            while area is not None and not isinstance(area, QAbstractScrollArea):
                area = area.parentWidget()
            if area is not None:        # the page (or tree) the field sits in scrolls instead
                view = area.viewport()
                pos = obj.mapTo(view, ev.position().toPoint())
                QApplication.sendEvent(view, QWheelEvent(
                    QPointF(pos), ev.globalPosition(), ev.pixelDelta(), ev.angleDelta(), ev.buttons(),
                    ev.modifiers(), ev.phase(), ev.inverted(), ev.source()))
            return True
        return False


def install_wheel_guard(app: QApplication) -> WheelGuard:
    guard = WheelGuard(app)
    app.installEventFilter(guard)
    return guard


# ---- columns you can drag, remembered between runs --------------------------------------------------
_COLUMN_STORE = None        # the AppSettings that keeps the widths (set once by the main window)
MIN_COLUMN = 40


def use_column_store(app_settings) -> None:
    """Where the column widths are kept (`columns` in AstroProc's settings file)."""
    global _COLUMN_STORE
    _COLUMN_STORE = app_settings


def _saved_widths(key: str) -> list:
    try:
        w = (_COLUMN_STORE.get("columns") or {}).get(key) if _COLUMN_STORE is not None else None
    except AttributeError:
        w = None
    return [int(x) for x in w] if isinstance(w, list) and all(isinstance(x, (int, float)) for x in w) else []


class AdjustableColumns(QObject):
    """Lets the columns of a table or tree be dragged to any width, and remembers the widths.

    Every column is Interactive (drag the edge of a header; double-click the edge to fit the column to
    its contents) and the last one takes the room that is left. `defaults` gives each column's first
    width (None = fit to the contents, capped at `cap`); a width you have set earlier replaces it.
    Call `fit()` again after the table is filled if its contents change; columns you have set stay."""

    def __init__(self, view, key: str, defaults: list | None = None, cap: int = 520, stretch_last: bool = True):
        super().__init__(view)
        self.view, self.key, self.cap = view, key, cap
        self.defaults = list(defaults or [])
        self.header = view.horizontalHeader() if hasattr(view, "horizontalHeader") else view.header()
        self._quiet = True              # programmatic resizes are not "set by the user"
        self.header.setSectionsMovable(False)
        self.header.setMinimumSectionSize(MIN_COLUMN)
        self.header.setStretchLastSection(stretch_last)
        for c in range(self.header.count()):
            self.header.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
        self._user: set[int] = set()    # columns that have a width from the user (saved or dragged now)
        saved = _saved_widths(key)
        for c, w in enumerate(saved[:self.header.count()]):
            if w >= MIN_COLUMN:
                self.header.resizeSection(c, w)
                self._user.add(c)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.save)
        self.header.sectionResized.connect(self._resized)
        self.fit()

    def fit(self) -> None:
        """First widths for the columns the user has not set: the default, else the contents (capped)."""
        self._quiet = True
        try:
            for c in range(self.header.count()):
                if c in self._user:
                    continue
                want = self.defaults[c] if c < len(self.defaults) else None
                if want is None:
                    try:
                        self.view.resizeColumnToContents(c)
                    except AttributeError:
                        pass
                    want = min(self.header.sectionSize(c), self.cap)
                self.header.resizeSection(c, max(int(want), MIN_COLUMN))
        finally:
            self._quiet = False

    def _resized(self, col: int, _old: int, _new: int) -> None:
        if not self._quiet:
            self._user.add(col)
            self._timer.start()

    def widths(self) -> list[int]:
        return [self.header.sectionSize(c) for c in range(self.header.count())]

    def save(self) -> None:
        if _COLUMN_STORE is None:
            return
        cols = dict(_COLUMN_STORE.get("columns") or {})
        old = _saved_widths(self.key)
        now = self.widths()
        # a column the user never set keeps whatever was saved for it (or stays unsaved, as 0)
        cols[self.key] = [now[c] if c in self._user else (old[c] if c < len(old) else 0) for c in range(len(now))]
        _COLUMN_STORE.set("columns", cols)
        _COLUMN_STORE.save()

    def reset(self) -> None:
        """Back to the first widths (and forget the saved ones)."""
        self._user.clear()
        if _COLUMN_STORE is not None:
            cols = dict(_COLUMN_STORE.get("columns") or {})
            cols.pop(self.key, None)
            _COLUMN_STORE.set("columns", cols)
            _COLUMN_STORE.save()
        self.fit()


def adjustable_columns(view, key: str, defaults: list | None = None, **kw) -> AdjustableColumns:
    return AdjustableColumns(view, key, defaults, **kw)


# ---- text size and UI scale ---------------------------------------------------------------------------
# One base size for every platform (Qt's own default is 9 pt on Windows, 10 on Linux, 13 on macOS, so the
# window looked different everywhere and small on Windows). Everything else is relative to it.
BASE_POINT_SIZE = 10
UI_SCALES = (80, 90, 100, 110, 125, 150, 175, 200)      # percent, offered in AstroProc settings
DEFAULT_UI_SCALE = 100


def clamp_ui_scale(value) -> int:
    """A saved UI scale made safe: a whole percent between the smallest and largest offered, else 100."""
    try:
        v = int(round(float(value)))
    except (TypeError, ValueError):
        return DEFAULT_UI_SCALE
    return min(max(v, UI_SCALES[0]), UI_SCALES[-1])


def apply_ui_scale(percent) -> float:
    """Scale the whole interface (text, widgets, pictures) by `percent`. Must run before the QApplication is
    made: Qt reads QT_SCALE_FACTOR once. A QT_SCALE_FACTOR set by the user outside AstroProc is multiplied,
    not replaced. Returns the factor set."""
    pct = clamp_ui_scale(percent)
    try:
        outside = float(os.environ.get("ASTROGUI_OUTSIDE_SCALE") or os.environ.get("QT_SCALE_FACTOR") or 1.0)
    except ValueError:
        outside = 1.0
    os.environ["ASTROGUI_OUTSIDE_SCALE"] = repr(outside)        # so a second call does not compound
    factor = outside * pct / 100.0
    if abs(factor - 1.0) > 1e-6:
        os.environ["QT_SCALE_FACTOR"] = repr(round(factor, 4))
    else:
        os.environ.pop("QT_SCALE_FACTOR", None)
    return factor


def scaled_font(base: QFont | None = None, rel: float = 1.0, bold: bool = False, mono: bool = False) -> QFont:
    """A font `rel` times the base size (BASE_POINT_SIZE), for headings and the log. The UI scale applies on top."""
    f = QFont(base) if base is not None else QFont(QApplication.font())
    if mono:
        f = QFont("Consolas")
        f.setStyleHint(QFont.StyleHint.Monospace)
        f.setFamilies(["Consolas", "Menlo", "DejaVu Sans Mono", "Liberation Mono", "monospace"])
    f.setPointSizeF(max(BASE_POINT_SIZE * rel, 6.0))
    if bold:
        f.setBold(True)
    return f


# ---- a row that wraps instead of widening the window --------------------------------------------------
class FlowLayout(QLayout):
    """A row of widgets that wraps onto more lines when there is not room for all of them on one.

    A QHBoxLayout full of buttons is never narrower than all its buttons side by side, so every tab whose top
    row had six or seven buttons (or a long path) was wider than its area and got a horizontal scroll bar. This
    one is only as wide as its widest item. Items added with a stretch share the room left on their line (a
    path label, a search box); `addStretch` and `addSpacing` are accepted for drop-in use and do nothing.
    `right=True` puts each line's items at the right edge (a row of buttons ending in the main one)."""

    def __init__(self, parent=None, spacing: int = 6, right: bool = False):
        super().__init__(parent)
        self._items: list[tuple[object, int]] = []
        self._gap = spacing
        self._right = bool(right)
        self.setContentsMargins(0, 0, 0, 0)

    # -- QLayout's interface
    def addItem(self, item) -> None:            # noqa: N802 (Qt name)
        self._items.append((item, 0))

    def addWidget(self, w: QWidget, stretch: int = 0, alignment=None) -> None:   # noqa: N802
        self.addChildWidget(w)
        self._items.append((QWidgetItem(w), int(stretch)))
        self.invalidate()

    def addStretch(self, stretch: int = 0) -> None:       # noqa: N802  (a line break would surprise; ignored)
        pass

    def addSpacing(self, size: int) -> None:              # noqa: N802
        pass

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i: int):                   # noqa: N802
        return self._items[i][0] if 0 <= i < len(self._items) else None

    def takeAt(self, i: int):                   # noqa: N802
        if 0 <= i < len(self._items):
            item = self._items.pop(i)[0]
            self.invalidate()
            return item
        return None

    def spacing(self) -> int:
        return self._gap

    def setSpacing(self, s: int) -> None:       # noqa: N802
        self._gap = int(s)
        self.invalidate()

    def expandingDirections(self):              # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:        # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:            # noqa: N802
        return self._place(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._place(rect, apply=True)

    def _visible(self):
        return [(it, st) for it, st in self._items if not it.isEmpty()]

    def sizeHint(self) -> QSize:                # noqa: N802  (everything on one line)
        vis = self._visible()
        m = self.contentsMargins()
        w = sum(it.sizeHint().width() for it, _ in vis) + self._gap * max(len(vis) - 1, 0)
        h = max((it.sizeHint().height() for it, _ in vis), default=0)
        return QSize(w + m.left() + m.right(), h + m.top() + m.bottom())

    def minimumSize(self) -> QSize:             # noqa: N802  (only the widest item has to fit)
        vis = self._visible()
        m = self.contentsMargins()
        w = max((it.minimumSize().width() for it, _ in vis), default=0)
        h = max((it.minimumSize().height() for it, _ in vis), default=0)
        return QSize(w + m.left() + m.right(), h + m.top() + m.bottom())

    def _place(self, rect: QRect, apply: bool) -> int:
        m = self.contentsMargins()
        left, top = rect.x() + m.left(), rect.y() + m.top()
        avail = max(rect.width() - m.left() - m.right(), 1)
        lines: list[list] = [[]]
        used = 0
        for it, st in self._visible():
            w = max(min(it.sizeHint().width(), avail), it.minimumSize().width())
            if lines[-1] and used + self._gap + w > avail:
                lines.append([])
                used = 0
            used += (self._gap if lines[-1] else 0) + w
            lines[-1].append([it, st, w])
        y = top
        for line in lines:
            if not line:
                continue
            used = sum(w for _, _, w in line) + self._gap * (len(line) - 1)
            spare = max(avail - used, 0)
            total_st = sum(st for _, st, _ in line)
            if spare and total_st:
                for entry in line:
                    entry[2] += spare * entry[1] // total_st
            h = max(it.sizeHint().height() if not it.hasHeightForWidth() else it.heightForWidth(w)
                    for it, _, w in line)
            x = left + (spare if self._right and not total_st else 0)
            for it, _, w in line:
                ih = it.heightForWidth(w) if it.hasHeightForWidth() else min(it.sizeHint().height(), h)
                ih = max(min(ih, h), it.minimumSize().height())
                if apply:
                    it.setGeometry(QRect(x, y + (h - ih) // 2, w, ih))
                x += w + self._gap
            y += h + self._gap
        return y - self._gap - top + m.top() + m.bottom() if y > top else m.top() + m.bottom()


class WrapCheckBox(QWidget):
    """A tick box whose text wraps onto more lines (a QCheckBox's text never wraps, so a long one set the
    width of the whole tab). Clicking the text ticks the box, as with a QCheckBox. Offers the QCheckBox
    calls the panels use: isChecked, setChecked, toggled, text."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self.box = QCheckBox()
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.label.setMinimumWidth(80)
        self.label.mousePressEvent = lambda _ev: self.box.isEnabled() and self.box.toggle()
        h.addWidget(self.box, 0, Qt.AlignmentFlag.AlignTop)
        h.addWidget(self.label, 1)
        self.toggled = self.box.toggled

    def isChecked(self) -> bool:                # noqa: N802 (Qt name)
        return self.box.isChecked()

    def setChecked(self, on: bool) -> None:     # noqa: N802
        self.box.setChecked(on)

    def text(self) -> str:
        return self.label.text()

    def setToolTip(self, tip: str) -> None:     # noqa: N802
        super().setToolTip(tip)
        self.box.setToolTip(tip)
        self.label.setToolTip(tip)


def flow_row(*widgets: QWidget, spacing: int = 6) -> FlowLayout:
    """A FlowLayout holding `widgets` (None skipped)."""
    row = FlowLayout(spacing=spacing)
    for w in widgets:
        if w is not None:
            row.addWidget(w)
    return row


def set_applies(widget: QWidget, on: bool, reason: str = "") -> None:
    """Grey out what doesn't apply to what is selected, with one line on hover saying why (never hide it).

    `on` False disables `widget` and shows `reason` as the tooltip of it and everything in it (a child's own
    tooltip would otherwise win over the reason); `on` True enables it and gives the tooltips back. A tooltip
    that depends on the selection is set after `set_applies(widget, True)` and before the next grey."""
    for w in [widget, *widget.findChildren(QWidget)]:
        own = w.property("ownTip")
        if not on:
            if own is None:
                w.setProperty("ownTip", w.toolTip())
            w.setToolTip(reason)
        elif own is not None:
            w.setToolTip(own)
            w.setProperty("ownTip", None)
    widget.setEnabled(on)


def relax_combo(combo: QComboBox, chars: int = 12) -> QComboBox:
    """A drop-down that does not insist on being as wide as its longest entry (a long camera or setup name
    made the Gear tab 1150 px wide). It still shows the whole entry in the open list."""
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(chars)
    return combo


def apply_dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    f = QFont(app.font())
    f.setPointSizeF(BASE_POINT_SIZE)
    app.setFont(f)
    p = QPalette()
    base, alt, text, mid = QColor(30, 33, 39), QColor(38, 42, 50), QColor(222, 226, 232), QColor(48, 53, 62)
    p.setColor(QPalette.ColorRole.Window, alt)
    p.setColor(QPalette.ColorRole.WindowText, text)
    p.setColor(QPalette.ColorRole.Base, base)
    p.setColor(QPalette.ColorRole.AlternateBase, alt)
    p.setColor(QPalette.ColorRole.ToolTipBase, mid)
    p.setColor(QPalette.ColorRole.ToolTipText, text)
    p.setColor(QPalette.ColorRole.Text, text)
    p.setColor(QPalette.ColorRole.Button, mid)
    p.setColor(QPalette.ColorRole.ButtonText, text)
    p.setColor(QPalette.ColorRole.BrightText, QColor(255, 90, 90))
    p.setColor(QPalette.ColorRole.Highlight, QColor(74, 85, 181))       # the app icon's indigo
    p.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
    p.setColor(QPalette.ColorRole.Link, QColor(154, 166, 242))        # ... and its periwinkle
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor(130, 136, 146))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(120, 125, 133))
    app.setPalette(p)
    app.setStyleSheet("""
        QToolTip { border: 1px solid #50565f; padding: 4px; }
        QGroupBox { border: 1px solid #454b55; border-radius: 4px; margin-top: 10px; padding-top: 6px; }
        QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
        QPushButton { padding: 4px 12px; }
        QPushButton#primary { background: #4f5bc4; color: white; font-weight: bold; padding: 6px 18px; }
        QPushButton#primary:hover { background: #5d69d2; }
        QPushButton#primary:disabled { background: #3a4250; color: #8a919c; }
        QFrame#banner { background: #4a3b12; border: 1px solid #f0b429; border-radius: 4px; }
        QFrame#errorbanner { background: #4a1e1e; border: 1px solid #ef5350; border-radius: 4px; }
        QFrame#tourcard { background: #30353e; border: 1px solid #9aa6f2; border-radius: 6px; }
        QFrame#tourcard QLabel { background: transparent; border: none; }
        QLabel#muted { color: #9aa5b1; }
        QLabel#title { font-size: 15pt; font-weight: bold; }
        QLabel#subtitle { color: #9aa5b1; }
        QLabel#empty { color: #9aa5b1; padding: 18px; }
        QWidget#emptyoverlay QLabel { color: #9aa5b1; background: transparent; }
        QToolBar { spacing: 2px; padding: 2px; border-bottom: 1px solid #454b55; }
        QToolBar QToolButton { padding: 3px 8px; border: 1px solid transparent; border-radius: 3px; }
        QToolBar QToolButton:hover { background: #3a4150; border-color: #50565f; }
        QToolBar QToolButton:pressed { background: #4f5bc4; }
    """)


_TAG_OR_RUN = re.compile(r"(<[^>]*>)")
_ENTITY_OR_CHAR = re.compile(r"&#?\w+;|.", re.S)
LONG_WORD = 24          # an unbroken run longer than this (characters) gets a line break allowed every CHUNK
CHUNK = 12


def allow_breaks(text: str) -> str:
    """The text with a line break allowed (a zero-width space) inside every unbroken run of more than LONG_WORD
    characters, so no single word sets a word-wrapped label's minimum width. The label then shrinks to what a
    word of CHUNK characters needs, whatever the font size (Windows' wider text made the paths in the
    progress panel and the tools note ask for 530 px). HTML tags are left alone and an entity counts as one
    character."""
    out = []
    for part in _TAG_OR_RUN.split(text):
        if part.startswith("<") and part.endswith(">"):
            out.append(part)
            continue
        for piece in re.split(r"(\s+|\u200b)", part):
            if len(piece) <= LONG_WORD or piece.isspace() or piece == "\u200b":
                out.append(piece)
                continue
            chars = _ENTITY_OR_CHAR.findall(piece)
            out.append("\u200b".join("".join(chars[i:i + CHUNK]) for i in range(0, len(chars), CHUNK)))
    return "".join(out)


class WrapLabel(QLabel):
    """A word-wrapped label that wraps anywhere inside a long word (a path, a long name) and never asks for more
    width than a few characters. A plain QLabel's minimum width is its longest word, which at Windows' text
    sizes was wider than the window's minimum."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setText(text)

    def setText(self, text: str) -> None:        # noqa: N802 (Qt's name)
        super().setText(allow_breaks(text))


def muted(text: str = "") -> QLabel:
    lab = WrapLabel(text)
    lab.setObjectName("muted")
    return lab


def breakable(text: str) -> str:
    """HTML-escaped, with a line break allowed after every slash and backslash, for a word-wrapped label that
    shows a path: a path with no spaces is one unbreakable word that would set the label's minimum width."""
    import html
    return allow_breaks(html.escape(text).replace("\\", "\\\u200b").replace("/", "/\u200b"))


def empty_state(text: str = "") -> QLabel:
    """The message a view shows when it has nothing to show yet: centred, wrapped, muted, with what to do next."""
    lab = WrapLabel(text)
    lab.setObjectName("empty")
    lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lab


class EmptyOverlay(QWidget):
    """What an empty list or table says, drawn over its middle: the faint aperture picture (art/empty.svg) and a
    line of what to do next. Show it with `set_text(text)`, hide it with `set_text("")`. It follows the view's
    size and lets clicks through, so the view works as before."""

    def __init__(self, view: QAbstractScrollArea, text: str = ""):
        host = view.viewport() if hasattr(view, "viewport") else view
        super().__init__(host)
        self.setObjectName("emptyoverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay = QVBoxLayout(self)
        lay.addStretch(1)
        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        from .look import empty_icon, pixmap
        pm = pixmap(empty_icon(), 64, self)
        if pm is not None:
            self.pic.setPixmap(pm)
        lay.addWidget(self.pic)
        self.lab = WrapLabel("")
        self.lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lab)
        lay.addStretch(1)
        self._host = host
        host.installEventFilter(self)
        self.set_text(text)

    def text(self) -> str:
        return self.lab.text()

    def set_text(self, text: str) -> None:
        self.lab.setText(text)
        self.setVisible(bool(text))
        if text:
            self._fit()
            self.raise_()

    def _fit(self) -> None:
        self.setGeometry(0, 0, self._host.width(), self._host.height())

    def eventFilter(self, obj, ev) -> bool:      # noqa: N802 (Qt name)
        if obj is self._host and ev.type() == QEvent.Type.Resize:
            self._fit()
        return False


OPENED: list[str] = []          # what was opened while ASTROGUI_NO_OPEN is set (tests)


def _system_open(argv_or_path) -> None:
    """Hand a file or folder to the system: Explorer on Windows, Finder (`open`) on macOS,
    xdg-open elsewhere. With ASTROGUI_NO_OPEN set (the test suite) nothing is opened."""
    if os.environ.get("ASTROGUI_NO_OPEN"):
        OPENED.append(str(argv_or_path))
        return
    if isinstance(argv_or_path, list):
        subprocess.Popen(argv_or_path, creationflags=CREATE_NO_WINDOW if IS_WINDOWS else 0)
    elif IS_WINDOWS:
        os.startfile(str(argv_or_path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(argv_or_path)])
    else:
        subprocess.Popen(["xdg-open", str(argv_or_path)])


def open_url(url: str) -> None:
    """Open a web (or mailto) link in the system's browser. Recorded in OPENED while testing."""
    if os.environ.get("ASTROGUI_NO_OPEN"):
        OPENED.append(url)
        return
    QDesktopServices.openUrl(QUrl(url))


def open_path(path: str | Path, parent: QWidget | None = None) -> None:
    """Open a file or folder with the system's default program (Explorer/Finder for folders)."""
    p = Path(path)
    if not p.exists():
        QMessageBox.warning(parent, "Open", f"{p}\ndoesn't exist (yet).")
        return
    try:
        _system_open(p)
    except OSError as e:
        QMessageBox.warning(parent, "Open", f"Couldn't open {p}:\n\n{e}")


def show_in_folder(path: str | Path, parent: QWidget | None = None) -> None:
    p = Path(path)
    if IS_WINDOWS and p.is_file():
        _system_open(["explorer", "/select,", str(p)])
    elif sys.platform == "darwin" and p.is_file():
        _system_open(["open", "-R", str(p)])
    else:
        open_path(p if p.is_dir() else p.parent, parent)


def status_html(status: str, icon: bool = True) -> str:
    """A run's status in colour, after its status icon (art/status) when there is one."""
    col = STATUS_COLOUR.get(status, MUTED)
    img = ""
    if icon:
        from .look import status_icon_file
        f = status_icon_file(status)
        if f is not None:
            img = f'<img src="{f.as_uri()}" width="14" height="14" style="vertical-align:middle">&nbsp;'
    return f'{img}<span style="color:{col}; font-weight:bold">{STATUS_TEXT.get(status, status)}</span>'




# -- window size, and tabs that scroll instead of clipping ---------------------------------------

def _screens():
    return [sc.availableGeometry() for sc in QApplication.screens()]


def fit_to_screen(win: QWidget, default_w: int = 1400, default_h: int = 900) -> None:
    """Make the window fit a screen's usable area (the part not under the taskbar).

    A size larger than the screen is cut down, and a position that is off every connected screen
    (a monitor unplugged since the last run, a saved size from a bigger display) is replaced by
    the middle of the primary screen. A window that spans two screens is put on the one it mostly
    covers. Call after the saved geometry is restored, and again once the window is shown (before
    the first show the frame is only a guess).

    The window's minimum size is lowered to the screen if the screen is smaller than it, so it can
    always be resized."""
    areas = _screens()
    if not areas or win.isMaximized() or win.isFullScreen():
        return
    frame = win.frameGeometry()
    geo = QRect(win.pos(), win.size())
    # the screen the window mostly sits on: the one with the largest overlap, else the primary one
    best, best_area = None, 0
    for a in areas:
        inter = a.intersected(frame)
        size = max(inter.width(), 0) * max(inter.height(), 0)
        if size > best_area:
            best, best_area = a, size
    visible = best is not None and best_area >= 0.25 * max(frame.width() * frame.height(), 1)
    target = best if visible else areas[0]
    extra_w = max(frame.width() - win.width(), 8)       # title bar and borders (guessed before the first show)
    extra_h = max(frame.height() - win.height(), 40)
    max_w, max_h = max(target.width() - extra_w, 200), max(target.height() - extra_h, 150)
    win.setMinimumSize(min(win.minimumWidth(), max_w), min(win.minimumHeight(), max_h))
    w = min(geo.width() or default_w, max_w)
    h = min(geo.height() or default_h, max_h)
    win.resize(max(w, 200), max(h, 150))
    frame = win.frameGeometry()
    if not visible:
        x = target.x() + (target.width() - frame.width()) // 2
        y = target.y() + (target.height() - frame.height()) // 2
    else:
        x = min(max(frame.x(), target.x()), target.x() + target.width() - frame.width())
        y = min(max(frame.y(), target.y()), target.y() + target.height() - frame.height())
    win.move(x, y)


class ElidedLabel(QLabel):
    """A one-line label that shortens its text with "…" instead of widening the window.

    A plain QLabel will not be narrower than its text, so a long message (an error, a path) set on
    one of them after a run pushes the whole window wider. This one is happy at any width from
    `min_width` up; the full text is in the tooltip and in text(). `hint_cap` limits the width it asks
    for when there is room, so one long message does not squeeze the widgets next to it."""

    def __init__(self, text: str = "", parent=None, min_width: int = 0, hint_cap: int | None = None):
        super().__init__(parent)
        self._full = ""
        self._min_w = min_width
        self._cap = hint_cap
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def _flat(self) -> str:
        return " ".join(self._full.split())

    def setText(self, text: str) -> None:        # noqa: N802 (Qt name)
        self._full = text or ""
        self._elide()
        self.updateGeometry()

    def text(self) -> str:
        return self._full

    def _elide(self) -> None:
        flat = self._flat()
        w = self.width()
        shown = flat
        if w > 0:
            shown = self.fontMetrics().elidedText(flat, Qt.TextElideMode.ElideRight, max(w - 2, 0))
        super().setText(shown)
        self.setToolTip(self._full if shown != flat else "")

    def resizeEvent(self, ev) -> None:           # noqa: N802 (Qt name)
        super().resizeEvent(ev)
        self._elide()

    def sizeHint(self) -> QSize:                 # noqa: N802
        w = self.fontMetrics().horizontalAdvance(self._flat()) + 2 * self.margin() + 4
        if self._cap:
            w = min(w, self._cap)
        return QSize(max(w, self._min_w), super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:          # noqa: N802
        return QSize(self._min_w, super().sizeHint().height())


class ChipStrip(QScrollArea):
    """A row of widgets that scrolls sideways when the window is narrower than the row, instead of
    forcing the window wider. Add widgets to `row`; call `reserve(height)` once the chips exist."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        self.row = QHBoxLayout(inner)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(4)
        self.setWidget(inner)
        self.reserve(24)

    def reserve(self, chip_height: int) -> None:
        """Fixed height: the chips plus room for the scroll bar, so showing it moves nothing."""
        self.setFixedHeight(chip_height + self.horizontalScrollBar().sizeHint().height() + 2)


class ScrollTabs(QTabWidget):
    """A tab widget whose tabs each sit in a scroll area.

    A tab that needs more room than the window has scrolls instead of being squeezed until its text
    is clipped, and it no longer forces the whole window to be bigger than the screen. The panel
    methods (widget, currentWidget, setCurrentWidget, indexOf) still speak in the panels themselves."""

    def addPanel(self, panel: QWidget, title: str) -> int:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidget(panel)
        return self.addTab(area, title)

    @staticmethod
    def _inner(w):
        return w.widget() if isinstance(w, QScrollArea) else w

    def _outer_of(self, panel):
        for i in range(self.count()):
            if self._inner(super().widget(i)) is panel:
                return super().widget(i)
        return panel

    def widget(self, index):
        return self._inner(super().widget(index))

    def currentWidget(self):
        return self._inner(super().currentWidget())

    def setCurrentWidget(self, panel):
        super().setCurrentWidget(self._outer_of(panel))

    def indexOf(self, panel):
        return super().indexOf(self._outer_of(panel))
