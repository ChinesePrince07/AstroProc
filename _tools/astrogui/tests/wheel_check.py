"""The mouse wheel over a drop-down, number box or slider scrolls the page instead of changing it,
unless the field has been clicked into (focus).

    python tests/wheel_check.py

Needs real Qt (offscreen). Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from PySide6.QtCore import QDate, QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (QApplication, QComboBox, QDateEdit, QDateTimeEdit, QDoubleSpinBox, QLabel,
                                   QPushButton, QScrollArea, QSlider, QSpinBox, QTreeWidget, QTreeWidgetItem,
                                   QVBoxLayout, QWidget)
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.ui.common import install_wheel_guard  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def wheel(w, dy=-120):
    """One wheel notch (dy < 0 = scroll down) over the middle of widget w."""
    pos = QPointF(w.rect().center())
    ev = QWheelEvent(pos, w.mapToGlobal(pos), QPoint(0, 0), QPoint(0, dy), Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(w, ev)
    QApplication.processEvents()


def make_fields():
    combo = QComboBox()
    combo.addItems(["a", "b", "c", "d"])
    spin = QSpinBox()
    spin.setRange(0, 100)
    spin.setValue(50)
    dspin = QDoubleSpinBox()
    dspin.setRange(0, 100)
    dspin.setValue(50)
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(50)
    return combo, spin, dspin, slider


app = QApplication.instance() or QApplication(sys.argv)
install_wheel_guard(app)

# ---- fields in a scroll area (the Run / Gear / Planner pages) ----
page = QWidget()
lay = QVBoxLayout(page)
fields = make_fields()
for f in fields:
    lay.addWidget(f)
    lay.addWidget(QLabel("x\n" * 12))            # enough height that the page scrolls
area = QScrollArea()
area.setWidgetResizable(True)
area.setWidget(page)
area.resize(400, 300)
area.show()
app.processEvents()
bar = area.verticalScrollBar()
check(bar.maximum() > 0, "the test page is taller than its window")
start = {id(f): (f.currentIndex() if isinstance(f, QComboBox) else f.value()) for f in fields}


def value(f):
    if isinstance(f, QDateEdit):
        return f.date().toString(Qt.DateFormat.ISODate)
    return f.currentIndex() if isinstance(f, QComboBox) else f.value()


for f in fields:
    name = type(f).__name__
    area.ensureWidgetVisible(f)
    app.processEvents()
    bar.setValue(0)
    f.clearFocus()
    before = bar.value()
    wheel(f)
    check(value(f) == start[id(f)], f"{name}: the wheel does not change it without focus")
    check(bar.value() > before, f"{name}: the wheel scrolls the page instead")

# a field that has been clicked into takes the wheel
for f in fields:
    name = type(f).__name__
    f.setFocus()
    app.processEvents()
    check(f.hasFocus(), f"{name}: can be focused here")
    bar.setValue(0)
    before_scroll = bar.value()
    wheel(f)
    check(value(f) != start[id(f)], f"{name}: the wheel changes it once it has focus")
    check(bar.value() == before_scroll, f"{name}: the page stays put while a focused field takes the wheel")
    f.clearFocus()

# ---- a drop-down inside a tree (the Settings tab) ----
tree = QTreeWidget()
tree.setColumnCount(2)
for i in range(40):
    it = QTreeWidgetItem(tree, [f"setting {i}"])
    box = QComboBox()
    box.addItems(["one", "two", "three"])
    tree.setItemWidget(it, 1, box)
tree.resize(400, 200)
tree.show()
app.processEvents()
box = tree.itemWidget(tree.topLevelItem(0), 1)
box.clearFocus()
app.processEvents()
tbar = tree.verticalScrollBar()
check(tbar.maximum() > 0, "the settings tree scrolls")
wheel(box)
check(box.currentIndex() == 0, "tree: the wheel over a drop-down does not change it")
check(tbar.value() > 0, "tree: the wheel scrolls the tree instead")

# ---- the wheel as the mouse sends it: through the window ----
# QApplication.sendEvent (above) skips Qt's focus-on-wheel step, which runs before any event filter, so
# only an event that enters through the window shows whether a hovered field stays unfocused.
fields = make_fields()
editable = QComboBox()
editable.setEditable(True)
editable.addItems(["a", "b", "c", "d"])
date = QDateEdit(QDate(2026, 6, 15))
date.setCurrentSection(QDateTimeEdit.Section.DaySection)
fields = [*fields, editable, date]
page = QWidget()
lay = QVBoxLayout(page)
other = QPushButton("elsewhere")
lay.addWidget(other)
for f in fields:
    lay.addWidget(f)
    lay.addWidget(QLabel("x\n" * 12))
area = QScrollArea()
area.setWidgetResizable(True)
area.setWidget(page)
area.resize(400, 300)
area.show()
area.activateWindow()
app.processEvents()
bar = area.verticalScrollBar()
for f in fields:
    check(f.focusPolicy() != Qt.FocusPolicy.WheelFocus, f"{type(f).__name__}: the wheel cannot give it focus")


def mouse_wheel(w, dy=-120):
    pos = QPointF(w.mapTo(w.window(), w.rect().center()))
    QTest.wheelEvent(w.window().windowHandle(), pos, QPoint(0, dy))
    QApplication.processEvents()


if hasattr(QTest, "wheelEvent"):       # Qt 6.8 and newer
    for f in fields:
        name = "editable QComboBox" if f is editable else type(f).__name__
        bar.setValue(0)
        area.ensureWidgetVisible(f, 0, 100)
        other.setFocus(Qt.FocusReason.OtherFocusReason)
        app.processEvents()
        old, at = value(f), bar.value()
        check(at < bar.maximum(), f"mouse, {name}: the page has room to scroll")
        mouse_wheel(f)
        check(value(f) == old and not f.hasFocus(), f"mouse, {name}: hovering leaves value and focus alone")
        check(bar.value() > at, f"mouse, {name}: the page scrolls instead")

        area.ensureWidgetVisible(f, 0, 100)
        f.setFocus(Qt.FocusReason.MouseFocusReason)
        app.processEvents()
        old, at = value(f), bar.value()
        mouse_wheel(f)
        check(value(f) != old, f"mouse, {name}: the wheel changes it once it has focus")
        check(bar.value() == at, f"mouse, {name}: the page stays put")
else:
    print("SKIP: the wheel through the window (needs Qt 6.8)")

print("\nFAILED: " + "; ".join(fails) if fails else "\nall ok")
sys.exit(1 if fails else 0)
