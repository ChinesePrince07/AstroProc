"""The UI polish pass, with real Qt (offscreen):

* rows of buttons wrap (FlowLayout), so no tab is wider than its area at the window's minimum size;
* the run panel is one line while no run is shown, and the full panel once one is;
* each tool shows once in the list, with one name, and a tool that can't run says what to do;
* the UI scale setting (AstroProc settings) is kept, clamped, and applied before Qt starts;
* a long tick-box text wraps, and clicking it ticks the box.

    python tests/polish_check.py

Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ.pop("QT_SCALE_FACTOR", None)
os.environ.pop("ASTROGUI_OUTSIDE_SCALE", None)
import realfonts  # noqa: E402  (before the QApplication: it says where the fonts are)

try:
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea, QWidget
except ImportError as e:
    print("SKIP: PySide6 is not installed (%s)" % e)
    sys.exit(0)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


# -- the UI scale is set before the QApplication exists (Qt reads QT_SCALE_FACTOR once)
from astrogui.ui import common  # noqa: E402

check(common.clamp_ui_scale(150) == 150 and common.clamp_ui_scale("125") == 125, "a saved UI scale is kept")
check(common.clamp_ui_scale(500) == common.UI_SCALES[-1] and common.clamp_ui_scale(10) == common.UI_SCALES[0],
      "a UI scale out of range is clamped")
check(common.clamp_ui_scale("big") == 100 and common.clamp_ui_scale(None) == 100, "a broken UI scale means 100 %")
common.apply_ui_scale(150)
check(os.environ.get("QT_SCALE_FACTOR") == "1.5", "150 % sets QT_SCALE_FACTOR=1.5")
common.apply_ui_scale(100)
check("QT_SCALE_FACTOR" not in os.environ, "100 % leaves Qt's own scaling alone")
os.environ.pop("ASTROGUI_OUTSIDE_SCALE", None)
os.environ["QT_SCALE_FACTOR"] = "2"
common.apply_ui_scale(125)
check(os.environ.get("QT_SCALE_FACTOR") == "2.5", "a QT_SCALE_FACTOR set outside AstroProc is multiplied (2 x 125 %)")
common.apply_ui_scale(125)
check(os.environ.get("QT_SCALE_FACTOR") == "2.5", "applying it twice does not compound")
os.environ.pop("QT_SCALE_FACTOR", None)
os.environ.pop("ASTROGUI_OUTSIDE_SCALE", None)

from astrogui.ui.app import restart_command  # noqa: E402

prog, args, cwd = restart_command()
check(prog == sys.executable and args and args[0].endswith("astrogui_main.py") and Path(args[0]).exists(),
      f"restart starts astrogui_main.py again ({args})")

app = QApplication([])
check(realfonts.use_real_fonts(app), "text is drawn with a real font (see tests/realfonts.py)")
common.apply_dark_theme(app)
check(abs(app.font().pointSizeF() - common.BASE_POINT_SIZE) < 0.01, "one base text size on every platform")

# -- FlowLayout: only as wide as its widest item, and taller when it wraps
host = QWidget()
row = common.FlowLayout()
host.setLayout(row)
buttons = [QPushButton("A button with some text %d" % k) for k in range(7)]
for b in buttons:
    row.addWidget(b)
row.addStretch(1)       # accepted and ignored
widest = max(b.minimumSizeHint().width() for b in buttons)
total = sum(b.sizeHint().width() for b in buttons)
check(row.minimumSize().width() <= widest + 2, f"a wrapping row is only as wide as its widest button "
      f"({row.minimumSize().width()} vs {total} side by side)")
one_line = row.heightForWidth(total + 100)
narrow = row.heightForWidth(widest + 10)
check(narrow >= 5 * one_line, f"narrow, the row wraps onto more lines ({one_line} -> {narrow} px)")
host.resize(widest + 10, narrow)
host.show()
app.processEvents()
check(all(QRect(QPoint(0, 0), host.size()).contains(b.geometry()) for b in buttons), "every button stays inside the row")
host.resize(total + 100, one_line)
app.processEvents()
check(len({b.y() for b in buttons}) == 1, "with room, the buttons sit on one line")

stretch_host = QWidget()
srow = common.FlowLayout()
stretch_host.setLayout(srow)
grow, fixed = QPushButton("grow"), QPushButton("fixed")
srow.addWidget(grow, 1)
srow.addWidget(fixed)
stretch_host.resize(600, 40)
stretch_host.show()
app.processEvents()
check(grow.width() > 600 - fixed.width() - 30, "an item added with a stretch takes the room left on its line")

# -- a long tick box wraps, and clicking the text ticks it
wc = common.WrapCheckBox("leave out the captures that already have a result from an earlier run, " * 3)
wc.resize(220, 200)
wc.show()
app.processEvents()
check(wc.minimumSizeHint().width() < 220, f"a long tick box text wraps ({wc.minimumSizeHint().width()} px wide)")
seen = []
wc.toggled.connect(seen.append)
ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, wc.label.rect().center(), wc.label.mapToGlobal(wc.label.rect().center()),
                 Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
QApplication.sendEvent(wc.label, ev)
check(wc.isChecked() and seen == [True], "clicking the text ticks the box")

# -- the whole window: a tools folder with a working tool and one that can't run
lib = Path(tempfile.mkdtemp(prefix="lib_")) / "Astrophotography"
tools_dir = lib / "_tools"
tools_dir.mkdir(parents=True)
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
broken = tools_dir / "cometproc" / "cometproc"
broken.mkdir(parents=True)
(broken / "__init__.py").write_text("")
(broken / "__main__.py").write_text("import sys\nraise SystemExit('cometproc: this test tool cannot start')\n")
SUITE = HERE.parent.parent          # the real astrocore and the sample gear file, so the Gear tab is filled
if (SUITE / "astrocore").is_dir() and (SUITE / "sample_data" / "sample_gear.json").is_file():
    shutil.copytree(SUITE / "astrocore", tools_dir / "astrocore",
                    ignore=shutil.ignore_patterns(".venv", "__pycache__", "tests", "*.fits", "*.png"))
    shutil.copy2(SUITE / "sample_data" / "sample_gear.json", tools_dir / "astro_gear.json")
(Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
    json.dumps({"tools_dir": str(tools_dir), "library": str(lib), "ui_scale": 125}))

from astrogui.core.jobs import Job  # noqa: E402
from astrogui.ui.main_window import MIN_WINDOW, MainWindow  # noqa: E402

w = MainWindow()
w.show()
t0 = time.time()
while time.time() - t0 < 60 and (w._loading or len(w.tools) < 2):
    app.processEvents()
    time.sleep(0.05)
check(set(w.tools) >= {"fakeproc", "cometproc"}, f"both tools found ({sorted(w.tools)})")

texts = {w.tool_list.item(i).data(Qt.ItemDataRole.UserRole): w.tool_list.item(i).text()
         for i in range(w.tool_list.count())}
ct = texts.get("cometproc", "")
c_item = next(w.tool_list.item(i) for i in range(w.tool_list.count())
              if w.tool_list.item(i).data(Qt.ItemDataRole.UserRole) == "cometproc")
check(ct.startswith("Comet processing") and ct.count("Comet processing") == 1 and "cometproc" not in ct
      and not c_item.icon().isNull(),
      f"a tool that can't run shows its proper name once, with the attention icon ({ct!r})")
check(w.tool_list.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
      "a long tool name is shortened, not scrolled sideways")
note = w.tools_note.text()
check("1 of 2 tools ready" in note and "attention" in note and str(tools_dir) not in note,
      f"one short tool count, without the folder ({note!r})")

# the idle run panel is one line and a hint
pp = w.progress
check(pp.job is None and pp.is_idle(), "no run shown at first")
check(not pp.log.isVisible() and not pp.bar.isVisible() and pp.idle_hint.isVisible(),
      "idle: no empty log box or progress bar, a hint instead")
w.resize(1100, 800)
app.processEvents()
sizes = w._right.sizes()
check(sizes[1] < 0.25 * sum(sizes), f"idle, the run panel leaves the room to the tabs ({sizes})")

# a tool that can't run: the Run tab says what to do, the Settings tab says why it is empty
row = list(w.tools).index("cometproc")
w.tool_list.setCurrentRow(row)
app.processEvents()
err = w.run_panel.error_lab.text()
check(w.run_panel.error_box.isVisibleTo(w.run_panel) and "can't run yet" in err and "What to do" in err,
      "the Run tab says the tool can't run, and what to do")
w.tabs.setCurrentWidget(w.settings_panel)
app.processEvents()
sp = w.settings_panel
check(sp.empty.isVisible() and not sp.tree.isVisible() and "Run tab" in sp.empty.text(),
      "the Settings tab explains why there is nothing to edit")

def widest(root, n=8):
    """Which visible widgets ask for the most width, printed when a tab does not fit (Windows' wider
    text can fail a tab by tens of pixels where Linux fits)."""
    from PySide6.QtWidgets import QAbstractScrollArea, QWidget
    rows = []
    for c in root.findChildren(QWidget):
        scrolled = False
        a = c.parentWidget()
        while a is not None and a is not root:
            if isinstance(a, QAbstractScrollArea):
                scrolled = True
                break
            a = a.parentWidget()
        if c.isVisibleTo(root) and not scrolled:
            text = (getattr(c, "text", None) and c.text()) or ""
            par = c.parentWidget()
            rows.append((c.minimumSizeHint().width(), type(c).__name__, c.objectName(),
                         type(par).__name__ if par is not None else "", str(text)[:40]))
    for width, kind, name, par, text in sorted(rows, reverse=True)[:n]:
        print("      wide: %5d  %s %s (in %s) %r" % (width, kind, name, par, text))


# every tab fits its area at the window's minimum size (no sideways scrolling)
w.resize(*MIN_WINDOW)
for sel in ("fakeproc", "cometproc"):
    w.tool_list.setCurrentRow(list(w.tools).index(sel))
    for i in range(w.tabs.count()):
        w.tabs.setCurrentIndex(i)
        for _ in range(5):
            app.processEvents()
        panel = w.tabs.widget(i)
        area = panel.parentWidget().parentWidget()
        need = panel.minimumSizeHint().width()
        room = area.viewport().width()
        check(need <= room, f"{sel}: the {w.tabs.tabText(i)} tab fits its area at the minimum window ({need} <= {room})")
        if need > room:
            widest(panel)
        if panel is w.gear_panel:
            from PySide6.QtWidgets import QTabWidget
            parts = panel.findChild(QTabWidget)
            for k in range(parts.count() if parts else 0):
                parts.setCurrentIndex(k)
                app.processEvents()
                need = panel.minimumSizeHint().width()
                check(need <= room, f"{sel}: Gear > {parts.tabText(k)} fits ({need} <= {room})")
                if need > room and k == 0:
                    widest(panel)
    inner = w.run_panel.findChild(QScrollArea)
    ok_form = inner.widget().minimumSizeHint().width() <= inner.viewport().width()
    check(ok_form, f"{sel}: the Run tab's form fits without sideways scrolling")
    if not ok_form:
        print("      form needs %d, room %d" % (inner.widget().minimumSizeHint().width(), inner.viewport().width()))
        widest(inner.widget())

# a run shows: the full panel, with room
job = Job(tool="fakeproc", command="run", root=str(lib), title="fakeproc run")
job.status = "running"
pp.show_job(job, None, ["scan", "stack", "finish"])
w.resize(1100, 800)
app.processEvents()
sizes = w._right.sizes()
check(not pp.is_idle() and pp.log.isVisibleTo(pp) and pp.bar.isVisibleTo(pp) and not pp.idle_hint.isVisibleTo(pp),
      "a run shown: stages, progress bar and log")
check(sizes[1] >= 0.25 * sum(sizes), f"the run panel gets room when a run shows ({sizes})")

# UI scale in AstroProc settings: the dialog shows the saved value and gives back the pick
from astrogui.ui.dialogs import AppSettingsDialog  # noqa: E402

dlg = AppSettingsDialog(str(lib), str(tools_dir), ["fakeproc"], {}, w, ui_scale=125)
check(dlg.ui_scale() == 125, "the settings dialog shows the saved UI scale")
dlg.scale.setCurrentIndex(dlg.scale.findData(150))
check(dlg.ui_scale() == 150, "a new UI scale can be picked")
dlg.deleteLater()

w.close()
w.deleteLater()
app.processEvents()
print("\n%s" % ("all OK" if not fails else "FAILED: %d" % len(fails)))
sys.exit(1 if fails else 0)
