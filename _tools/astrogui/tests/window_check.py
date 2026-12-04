"""The whole AstroProc window with real Qt (offscreen): every module imports, the window opens,
every tool and tab can be shown, a run pauses for review and continues, results show, and the
window closes. This is the check that would have caught a wrong PySide6 import before a build.

    python tests/window_check.py [TOOLS_DIR] [SCREENSHOT_DIR]

TOOLS_DIR is the _tools folder to copy the tools from (default: the one this AstroProc is in).
Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import importlib
import json
import os
import pkgutil
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ.pop("ASTRO_GEAR", None)

try:
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)


def wait(pred, timeout=120.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return False


# ---------------------------------------------------------------- every UI module imports with real Qt
import astrogui.ui as ui_pkg  # noqa: E402

for m in pkgutil.iter_modules(ui_pkg.__path__):
    try:
        importlib.import_module(f"astrogui.ui.{m.name}")
        check(True, f"astrogui.ui.{m.name} imports")
    except Exception as e:   # noqa: BLE001
        check(False, f"astrogui.ui.{m.name} imports ({type(e).__name__}: {e})")

# ---------------------------------------------------------------- a library with the real tools + the fake one
src = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parents[1]
shots = Path(sys.argv[2]) if len(sys.argv) > 2 else None
lib = Path(tempfile.mkdtemp(prefix="lib_")) / "Astrophotography"
tools_dir = lib / "_tools"
tools_dir.mkdir(parents=True)
for d in sorted(src.iterdir()):
    if d.is_dir() and not d.name.startswith((".", "_")) and d.name != "astrogui" and (d / d.name).is_dir():
        shutil.copytree(d, tools_dir / d.name, ignore=shutil.ignore_patterns("__pycache__", ".venv*", "tests"))
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
(Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
    json.dumps({"tools_dir": str(tools_dir), "library": str(lib)}))

errors = []
QMessageBox.critical = staticmethod(lambda *a, **k: errors.append(a[2]) or QMessageBox.StandardButton.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
hook_errors = []
sys.excepthook = lambda t, v, tb: hook_errors.append(f"{t.__name__}: {v}")

from astrogui.ui.common import apply_dark_theme  # noqa: E402
from astrogui.ui.main_window import MainWindow  # noqa: E402

apply_dark_theme(app)
w = MainWindow()
w.resize(1400, 900)
w.show()
check(wait(lambda: bool(w.tools) and not w._loading), "window opens and finds the tools")
print("     tools:", {n: ("ready" if t.ok else "needs attention") for n, t in w.tools.items()})
check("fakeproc" in w.tools and w.tools["fakeproc"].ok, "fake tool ready")


def shot(name):
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        w.grab().save(str(shots / f"{name}.png"))


# every tool on every tab
size0 = (w.width(), w.height())
names = list(w.tools)
for i, name in enumerate(names):
    w.tool_list.setCurrentRow(i)
    for t in range(w.tabs.count()):
        w.tabs.setCurrentIndex(t)
        app.processEvents()
    w.tabs.setCurrentIndex(0)
    app.processEvents()
    shot(f"run_{name}")
check(not hook_errors, f"every tool on every tab without errors {hook_errors[:3]}")
check((w.width(), w.height()) == size0, f"switching tools and tabs never resizes the window ({size0} -> {w.width()}x{w.height()})")

# Choose...: the tool lists what it finds, you tick some, --only is filled in
from PySide6.QtCore import Qt  # noqa: E402
w.tool_list.setCurrentRow(names.index("fakeproc"))
app.processEvents()
rp = w.run_panel
check(rp.choose_btn.isVisible(), "Choose... button shown for a tool that offers it")
dlg = rp.open_choose()
check(dlg is not None and wait(lambda: bool(dlg.items), 60), f"the tool's list arrives ({dlg and dlg.error})")
N = dlg._nodes if dlg else {}
check(dlg is not None and dlg.ticked() == {"M1/2026-01-01", "M1/2026-01-02"}
      and N["M1"].checkState(0) == Qt.CheckState.Checked and N["M2"].checkState(0) == Qt.CheckState.Unchecked,
      "starts with what a run would do (an item the tool marks unticked stays unticked)")
if dlg is not None:
    N["M2"].setCheckState(0, Qt.CheckState.Checked)            # a parent ticks its children
    N["M1/2026-01-01"].setCheckState(0, Qt.CheckState.Unchecked)
    app.processEvents()
    check(dlg.ticked() == {"M1/2026-01-02", "M2/2026-02-01"}
          and N["M1"].checkState(0) == Qt.CheckState.PartiallyChecked, "ticking parents and children")
    dlg.filter.setText("02-01")
    app.processEvents()
    check(N["M1"].isHidden() and not N["M2/2026-02-01"].isHidden(), "the filter hides what doesn't match")
    dlg.filter.setText("")
    shot("choose")
    dlg._accept()
    app.processEvents()
f = rp.choose_field()
check(f is not None and f.get() == ["M1/2026-01-02", "M2"] and rp.cmd.text().count("--only") == 2,
      f"OK fills --only ({f and f.get()}; {rp.cmd.text()})")
d2 = rp.open_choose()                                        # opened again: today's choice is ticked
check(d2 is not None and wait(lambda: bool(d2.items), 60) and d2.ticked() == {"M1/2026-01-02", "M2/2026-02-01"},
      "reopened with the current choice")
if d2 is not None:
    d2._tick_all()
    d2._accept()                                             # everything ticked: no --only needed
    app.processEvents()
check(f is not None and f.get() is None, "ticking everything clears --only")
d3 = rp.open_choose()
if d3 is not None:
    d3.reject()                                              # cancel while it may still be listing
app.processEvents()
f.set(["M1/2026-01-02", "M2"])
rp._changed()

# a run: pause for review, continue to the end
w.run_panel.run_btn.click()
q = w.queue
check(wait(lambda: q.jobs and q.jobs[-1].status == "paused"), "run pauses for review")
check(wait(lambda: w.progress.banner.isVisible(), 10), "review banner shown")
check("only: ['M1/2026-01-02', 'M2']" in Path(q.jobs[-1].log_path).read_text(encoding="utf-8"),
      "the run got the chosen --only ids")
shot("review")
check((w.width(), w.height()) == size0, f"a run pausing for review does not resize the window ({w.width()}x{w.height()})")
w.progress.cont_nopause.click()
check(wait(lambda: q.jobs[-1].status == "done" and q.running_job is None), "continued to the end")
shot("done")
check((w.width(), w.height()) == size0, f"a run finishing does not resize the window ({w.width()}x{w.height()})")

# results
w.progress._show_results()
app.processEvents()
check(w.tabs.currentWidget() is w.results_panel, "results tab shown")
rp = w.results_panel
check(rp.gear_box.isHidden(), "no gear record: no gear box")
# a run folder with the gear its tool recorded (a real cometproc record, from its gear test)
shutil.copy(HERE / "gear_records" / "cometproc_paused_gear.json", Path(rp.folder) / "gear.json")
rp.show_folder(rp.folder)
app.processEvents()
check(not rp.gear_box.isHidden() and "setup 'Mak'" in rp.gear_lab.text()
      and "not confirmed" in rp.gear_lab.text(), "gear box shows the run's setup and mismatches")
sub = Path(rp.folder) / "finished"
sub.mkdir(exist_ok=True)
rp.show_folder(sub)
app.processEvents()
check(not rp.gear_box.isHidden(), "a run's subfolder shows the run's gear too")
check(rp.gear_csv.isHidden(), "no per-frame focal lengths: no button")
wait(lambda: False, 1.0)
shot("results")

# ---------------------------------------------------------------- Help tab: guides read inside the window
from astrogui.ui import common as ui_common  # noqa: E402

hp = w.help_panel
ui_common.OPENED.clear()
w.show_help()
app.processEvents()
check(w.tabs.currentWidget() is hp, "Help tab shown")
check("docs/USER-GUIDE.md" in hp.docs and "README.md" in hp.docs, f"suite guides listed ({list(hp.docs)[:4]})")
check(any(k.endswith("/README.md") and not k.startswith(("docs", "astrogui")) for k in hp.docs),
      "each tool's README is listed")
from PySide6.QtGui import QAction  # noqa: E402
helps = [a for a in w.findChildren(QAction) if a.text() == "Help"]
check(len(helps) == 1 and helps[0].shortcut().toString() == "F1", "toolbar Help action with F1")
hp.show_rel("docs/USER-GUIDE.md")
txt = hp.browser.toPlainText()
check("AstroProc user guide" in txt and len(txt) > 2000, f"the user guide is drawn ({len(txt)} characters)")
doc = hp.browser.document()
imgs = 0
blk = doc.begin()
while blk.isValid():
    it = blk.begin()
    while not it.atEnd():
        if it.fragment().charFormat().isImageFormat():
            imgs += 1
        it += 1
    blk = blk.next()
check(imgs >= 2, f"the guide's pictures are drawn ({imgs})")
from PySide6.QtGui import QTextTable  # noqa: E402
tables = [f for f in doc.rootFrame().childFrames() if isinstance(f, QTextTable)]
check(len(tables) >= 1, f"the guide's tables are drawn ({len(tables)})")
shot("help")
for rel in list(hp.docs):
    hp.show_rel(rel)
    check(len(hp.browser.toPlainText()) > 20, f"{rel} opens in the reader")

# links: another document, the web, a folder, a dead link, an anchor
hp.show_rel("docs/USER-GUIDE.md")
hp.follow("../README.md")
check(hp._current is not None and hp._current.name == "README.md" and hp._current.parent.name != "docs",
      "a link to another document opens it in the reader")
check(hp.back_btn.isEnabled(), "Back is available after following a link")
hp.browser.backward()
app.processEvents()
check(hp._current is not None and hp._current.name == "USER-GUIDE.md", "Back returns to the guide")
check(hp.list.currentItem() is not None and hp.list.currentItem().data(Qt.ItemDataRole.UserRole) == "docs/USER-GUIDE.md",
      "the list follows Back")
hp.follow("https://example.com/page")
check("https://example.com/page" in ui_common.OPENED, "a web link goes to the browser")
hp.follow("../no-such-file.md")
check("isn't there" in hp.note.text(), "a dead link says so")
n = len(ui_common.OPENED)
hp.follow("../sample_data")
check(len(ui_common.OPENED) == n + 1, "a link to a folder opens the folder")
hp.follow("#somewhere")
check(hp._current.name == "USER-GUIDE.md", "an anchor stays on the page")

# find
hp.find_edit.setText("sample")
check(hp.find_next(), "find a word on the page")
hp.find_edit.setText("zzzqqqxxx-not-there")
check(not hp.find_next() and "isn't on this page" in hp.note.text(), "find says when it isn't there")

# the Run tab's README button reads in the Help tab
with_readme = [n for n in names if (w.tools[n].folder / "README.md").is_file()]
check(bool(with_readme), "some tool has a README")
w.tabs.setCurrentWidget(w.run_panel)
w.tool_list.setCurrentRow(names.index(with_readme[0]))
app.processEvents()
n = len(ui_common.OPENED)
w.run_panel._open_readme()
app.processEvents()
check(w.tabs.currentWidget() is hp and hp._current == w.tools[with_readme[0]].folder / "README.md",
      f"README button shows {with_readme[0]}'s README in the Help tab")
check(len(ui_common.OPENED) == n, "... and opens nothing outside AstroProc")
check(hp.list.currentItem() is not None and hp.list.currentItem().data(Qt.ItemDataRole.UserRole) == f"{with_readme[0]}/README.md",
      "... with its entry highlighted")

# a tool without a README: no crash, no external program
w.tool_list.setCurrentRow(names.index("fakeproc"))
app.processEvents()
w.run_panel._open_readme()
app.processEvents()
check(len(ui_common.OPENED) == n, "a tool with no README opens nothing outside AstroProc")

# the copy in the tools folder wins over the bundled one
(tools_dir / "docs").mkdir(exist_ok=True)
(tools_dir / "docs" / "USER-GUIDE.md").write_text("# Guide from the tools folder\n\nMARKER-LOCAL\n", encoding="utf-8")
hp.set_tools(tools_dir, w.tools)
hp.show_rel("docs/USER-GUIDE.md")
check("MARKER-LOCAL" in hp.browser.toPlainText(), "a guide in the tools folder is the one shown")
w.tabs.setCurrentIndex(0)

check(not errors, f"no error dialogs {errors[:2]}")
check(not hook_errors, f"no uncaught exceptions {hook_errors[:3]}")
w.close()
app.processEvents()
print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
