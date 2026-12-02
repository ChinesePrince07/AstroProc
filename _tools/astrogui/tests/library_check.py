"""One _processed folder: the photo library is chosen, never assumed (real Qt, offscreen).

    python tests/library_check.py

Skipped when PySide6 isn't installed.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication([])
from astrogui.ui import main_window  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="librarycheck_"))
top = tmp / "AstroProc"
tools = top / "_tools"
tools.mkdir(parents=True)
lib = tmp / "Photos"
lib.mkdir()
(lib / "M42").mkdir()
settings = Path(os.environ["ASTROGUI_HOME"]) / "settings.json"
settings.write_text(json.dumps({"tools_dir": str(tools), "tools": {
    "old": {"root": str(top)}, "inner": {"root": str(lib / "M42")}}}))

answers = []                  # what the user picks each time AstroProc asks
asked = []


def fake_ask(_parent, start):
    asked.append(start)
    return answers.pop(0)


main_window.ask_for_library = fake_ask
w = main_window.MainWindow()
check(w.library == "" and not asked, "with nothing set, no library is assumed (and building the window asks nothing)")

answers.append("")
check(w.ensure_library() is False and w.library == "", "declined: still no library")
check(asked[-1] == str(top), "the folder picker starts at the AstroProc folder")

sent = []
w.run_panel.run_requested.connect(lambda *a: sent.append(a))
w.planner_panel.run_requested.connect(lambda *a: sent.append(a))
answers.append("")
w.run_panel._request(True)
w.planner_panel.tool = object()            # anything: the gate comes before the tool is used
answers.append("")
w.planner_panel._save("sky")
w.planner_panel.tool = None
check(len(asked) == 3 and not sent, "Run and the Planner's save ask first, and do nothing when declined")

answers.append(str(lib))
check(w.ensure_library() and w.library == str(lib), "a chosen folder becomes the library")
check(json.loads(settings.read_text())["library"] == str(lib), "and is saved")
check(w.run_panel.root.text() == str(lib), "the Run tab's folder is the library")
n = len(asked)
check(w.ensure_library() and len(asked) == n, "it isn't asked again")
state = w.app_settings.data["tools"]
check(state["old"]["root"] == str(lib), "a remembered AstroProc folder becomes the library")
check(state["inner"]["root"] == str(lib / "M42"), "a remembered folder inside the library is kept")

lib2 = tmp / "Photos2"
lib2.mkdir()
state["whole"] = {"root": str(lib)}
w.library = str(lib2)
w._show_library()
check(state["whole"]["root"] == str(lib2) and w.run_panel.root.text() == str(lib2),
      "after a change of library, folders that meant the old one follow it")

# the AstroProc folder, chosen on purpose, is respected
w.library = str(top)
w._show_library()
check(w.run_panel.root.text() == str(top), "the AstroProc folder can be chosen as the library")
w.close()

print(f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
