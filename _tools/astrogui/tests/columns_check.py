"""Table and tree columns can be dragged to any width, and the widths are remembered.

    python tests/columns_check.py

Needs real Qt (offscreen). Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from PySide6.QtWidgets import QApplication, QHeaderView, QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core.state import AppSettings  # noqa: E402
from astrogui.ui import common  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication([])
tmp = Path(tempfile.mkdtemp())
store = AppSettings(tmp / "settings.json")
common.use_column_store(store)


def make_tree():
    t = QTreeWidget()
    t.setColumnCount(3)
    t.setHeaderLabels(["A", "B", "C"])
    t.addTopLevelItem(QTreeWidgetItem(["a long first column text " * 3, "b", "c"]))
    return t


# 1. every column is draggable, the first widths follow the defaults / the contents
tree = make_tree()
cols = common.adjustable_columns(tree, "t1", [200, None, None])
h = tree.header()
check(all(h.sectionResizeMode(c) == QHeaderView.ResizeMode.Interactive for c in range(3)), "every column is draggable")
check(h.sectionSize(0) == 200, "default width used")
check(common.MIN_COLUMN <= h.sectionSize(1) <= cols.cap, "a column without a default fits its contents")

# 2. dragging a column sets it and saves it (after the short delay)
h.resizeSection(1, 333)
check(1 in cols._user, "a dragged column counts as set by the user")
cols.save()
check(store.get("columns", {}).get("t1", [0, 0])[1] == 333, "the dragged width is saved")
check(store.get("columns", {}).get("t1", [1])[0] == 0, "a column never dragged is not saved as set")

# 3. a new window of the same table restores it; a column never set still follows the contents
store2 = AppSettings(tmp / "settings.json")
common.use_column_store(store2)
tree2 = make_tree()
cols2 = common.adjustable_columns(tree2, "t1", [200, None, None])
check(tree2.header().sectionSize(1) == 333, "the saved width is restored")
check(tree2.header().sectionSize(0) == 200, "an unset column keeps its default")

# 4. programmatic fits (new rows) don't overwrite a user's width, and don't count as user changes
tree2.addTopLevelItem(QTreeWidgetItem(["x" * 200, "y" * 200, "z"]))
cols2.fit()
check(tree2.header().sectionSize(1) == 333, "fit() leaves a column the user set")
check(0 not in cols2._user, "fit() does not mark columns as set by the user")

# 5. reset forgets the saved widths
cols2.reset()
check("t1" not in (store2.get("columns") or {}), "reset forgets the saved widths")
check(tree2.header().sectionSize(1) != 333, "reset goes back to the first widths")

# 6. tables work the same, and the last column takes the room that is left
tab = QTableWidget(2, 3)
tab.setHorizontalHeaderLabels(["One", "Two", "Three"])
tab.setItem(0, 0, QTableWidgetItem("hello"))
tc = common.adjustable_columns(tab, "t2", [100, 120, None])
check(tab.horizontalHeader().stretchLastSection(), "the last column stretches")
check(tab.horizontalHeader().sectionSize(0) == 100, "table default width used")

# 7. a width below the minimum in a damaged settings file is ignored; no store at all works too
store2.set("columns", {"t3": [5, "x", None]})
t3 = make_tree()
common.adjustable_columns(t3, "t3", [150, 150, None])
check(t3.header().sectionSize(0) == 150, "a nonsense saved width is ignored")
common.use_column_store(None)
t4 = make_tree()
common.adjustable_columns(t4, "t4").save()
check(True, "works without a settings store")

# 8. the real panels use it
try:
    from astrogui.ui.queue_panel import QueuePanel
    from astrogui.ui.settings_panel import SettingsPanel
    common.use_column_store(AppSettings(tmp / "s2.json"))
    sp = SettingsPanel(AppSettings(tmp / "s3.json"))
    check(hasattr(sp, "columns") and sp.columns.header.sectionResizeMode(0) == QHeaderView.ResizeMode.Interactive,
          "Settings tree columns are adjustable")
    check(QueuePanel is not None, "Queue panel imports")
except Exception as e:     # noqa: BLE001
    check(False, f"real panels build: {e!r}")

print("\nall OK" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)
