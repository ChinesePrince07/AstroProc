#!/usr/bin/env python3
"""AstroProc's pictures and the UI polish pass, with real Qt (offscreen).

The app icon on every window; one icon per tool in the list, the Run tab and the Help list; icons on the
arrow buttons, the toolbar, the tabs and the queue's statuses (each falling back to its old character when
its picture is missing); the messages empty views show; the About box; and two dialogs that opened at the
wrong size (Check setup about 200 px wide, AstroProc settings with its rows squeezed).

    python tests/look_check.py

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
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"
os.environ.pop("ASTRO_GEAR", None)

try:
    from PySide6.QtWidgets import QApplication, QLineEdit, QMessageBox, QPushButton
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)
import realfonts  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)
realfonts.use_real_fonts(app)
from PySide6.QtCore import QSize, Qt  # noqa: E402

from astrogui.ui import look  # noqa: E402
from astrogui.ui.common import STATUS_COLOUR, apply_dark_theme, status_html, tool_list_text  # noqa: E402

apply_dark_theme(app)


def wait(pred, timeout=60.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.02)
    return False


# ---------------------------------------------------------------- the pictures themselves
art = sorted(look.ART.rglob("*.svg"))
bad = [p.relative_to(look.ART).as_posix() for p in art if look._load(str(p)) is None
       or look._load(str(p)).pixmap(QSize(24, 24)).isNull()]
check(len(art) >= 40 and not bad, f"every picture in art/ draws ({len(art)} files; not drawn: {bad})")
ai = look.app_icon()
sizes = sorted(s.width() for s in ai.availableSizes()) if ai else []
check(sizes == [16, 20, 24, 32, 40, 48, 64, 128, 256], f"the app icon has every size of the .ico ({sizes})")
check(set(look.TOOL_ART.values()) | {"other", "attention"} == {p.stem for p in (look.ART / "tools").glob("*.svg")},
      "a tool picture for each category, plus other and attention")
check(all((look.ART / "status" / f"{s}.svg").is_file() for s in STATUS_COLOUR), "a status picture for every status")


class T:
    def __init__(self, name, cat="", ok=True):
        self.name, self.category, self.ok, self.version, self.info = name, cat, ok, "1.0", {}


check([look.tool_art(T(n, c)) for n, c in (("planetproc", "planetary"), ("eclipseproc", "eclipse"),
                                          ("cometproc", "comet"), ("deepskyproc", "deep-space"),
                                          ("solarproc", "solar"), ("lunarproc", "lunar"), ("astroplan", "planning"))]
      == ["planetary", "eclipse", "comet", "deep-sky", "solar", "lunar", "planning"], "each suite tool's picture")
check(look.tool_art(T("lunarproc")) == "lunar", "a suite tool that can't say its category yet still gets its own")
check(look.tool_art(T("mytool", "radio")) == "other" and look.tool_art(T("planetproc", "planetary", ok=False)) == "attention",
      "another kind of tool gets the star; one that can't run the attention badge")
check(tool_list_text(T("planetproc", "planetary"), glyph=False) == "Planetary processing\nplanetproc 1.0"
      and tool_list_text(T("planetproc", "planetary")).startswith("\U0001FA90"),
      "with its icon the list entry is just the name and version; without, the old character leads")
b = QPushButton()
check(look.decorate(b, "up", "Move up", "▲") and b.text() == "Move up" and not b.icon().isNull(),
      "a button with its icon shows the icon and the word")
b2 = QPushButton()
check(not look.decorate(b2, "no-such-icon", "Move up", "▲") and b2.text() == "▲ Move up" and b2.icon().isNull(),
      "a missing picture leaves the button its old character")
check('<img src="file:' in status_html("done") and "Done" in status_html("done") and "<img" not in status_html("done", icon=False),
      "a status line shows its icon before the coloured word")

# ---------------------------------------------------------------- the window, with the fake tool and a broken one
lib = Path(tempfile.mkdtemp(prefix="lib_")) / "Astrophotography"
tools_dir = lib / "_tools"
tools_dir.mkdir(parents=True)
shutil.copytree(HERE / "fake_tools" / "fakeproc", tools_dir / "fakeproc")
(tools_dir / "cometproc" / "cometproc").mkdir(parents=True)                 # a tool that can't run
(tools_dir / "cometproc" / "cometproc" / "__main__.py").write_text("raise SystemExit(3)\n", encoding="utf-8")
(Path(os.environ["ASTROGUI_HOME"]) / "settings.json").write_text(
    json.dumps({"tools_dir": str(tools_dir), "library": str(lib)}))
QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)

from astrogui.ui.main_window import MainWindow  # noqa: E402

w = MainWindow()
w.resize(1200, 820)
w.show()
check(w.tool_empty.isVisible() or not w._loading, "the tool list says it is finding the tools while it waits")
check(wait(lambda: len(w.tools) >= 2 and not w._loading, 120), f"the tools are found ({sorted(w.tools)})")
check(not w.windowIcon().isNull(), "the window has the app icon (title bar, taskbar)")
check(not w.tool_empty.isVisible(), "the 'finding tools' message goes once they are listed")
items = {w.tool_list.item(i).data(Qt.ItemDataRole.UserRole): w.tool_list.item(i) for i in range(w.tool_list.count())}
check(all(not it.icon().isNull() for it in items.values()), "every tool in the list has its icon")
check(items["fakeproc"].text() == "Fake processing\nfakeproc 9.9", f"no emoji in the list ({items['fakeproc'].text()!r})")
check(w.tool_list.iconSize() == QSize(32, 32), "the icons span both lines of an entry (32 px)")

# the Run tab's title
w.tool_list.setCurrentRow(list(items).index("fakeproc"))
app.processEvents()
rp = w.run_panel
check(rp.title_icon.isVisible() and rp.title_icon.pixmap() is not None and not rp.title_icon.pixmap().isNull()
      and "Fake processing" in rp.title.text() and "\U0001F30C" not in rp.title.text(),
      "the Run tab shows the tool's icon beside its name")
rp._set_desc("word " * 80)
check("More…" in rp.desc.text() and len(rp.desc.text()) < 260, "a long description shows two lines and More…")
rp._desc_link("more")
check("Less" in rp.desc.text() and rp.desc.text().count("word") == 80, "More… shows all of it, with Less")
rp._desc_link("less")
check("More…" in rp.desc.text(), "Less shortens it again")
rp._set_desc("A short description.")
check(rp.desc.text() == "A short description.", "a short description is shown as it is")

# toolbar, Help menu, tabs
acts = [a for a in w.findChildren(type(w.check_action)) if a.text() in
        ("Reload tools", "Open results folder", "AstroProc settings…", "Check setup", "Help")]
check(len(acts) == 5 and all(not a.icon().isNull() for a in acts), "every toolbar button has its icon")
helpa = next(a for a in acts if a.text() == "Help")
check(helpa.menu() is not None and "About AstroProc" in [a.text() for a in helpa.menu().actions()],
      "Help has a menu with About AstroProc")
check(all(not w.tabs.tabIcon(i).isNull() for i in range(w.tabs.count())), "every main tab has its icon")
gt = w.gear_panel.tabs
check(gt.tabText(2) == "Optics" and gt.tabToolTip(2) == "Telescopes and lenses"
      and all(not gt.tabIcon(i).isNull() for i in range(6)), "the Gear tabs: icons, and Optics (the long name as tip)")
check(not w.help_panel.list.item(0).icon().isNull(), "the Help list's AstroProc heading has the app icon")

# About
dlg = w.show_about()
app.processEvents()
check(dlg.isVisible() and dlg.pic.pixmap() is not None and not dlg.pic.pixmap().isNull()
      and "fakeproc" in dlg.tools_lab.text() and "9.9" in dlg.tools_lab.text(),
      "About shows the icon and each tool's version")
shown = []
dlg.help_requested.connect(shown.append)
next(b for b in dlg.findChildren(QPushButton) if b.text() == "Data credits").click()
check(shown == ["DATA-CREDITS.md"] and not dlg.isVisible(), "Data credits opens the credits in the Help tab")

# empty views
qp = w.queue_panel
check(not w.queue.jobs and not qp.empty.isHidden() and "Add to queue" in qp.empty.text(),
      f"an empty queue says how to add a run ({qp.empty.text()!r})")
setups = w.gear_panel.editors["setups"]
w.tabs.setCurrentWidget(w.gear_panel)
app.processEvents()
check(setups.list.count() == 0 and not setups.empty.isHidden() and "New setup" in setups.empty.text(),
      f"no setups yet: the list says what to do ({setups.empty.text()!r})")
w.tabs.setCurrentWidget(w.results_panel)
app.processEvents()
rs = w.results_panel
check(not (lib / "_processed").exists() and rs.tree.isHidden() and rs.images_empty.isVisible()
      and "Run now" in rs.images_empty.text(), "Results before the first run: a message, not an empty tree")
(lib / "_processed").mkdir()
rs.set_root(lib / "_processed")
app.processEvents()
check(not rs.tree.isHidden() and rs.latest_empty.isVisible() and "No results yet" in rs.images_empty.text(),
      "once _processed exists the folders show; while it is empty, no results yet is still said")
from astrogui.ui.planner_panel import ImageView  # noqa: E402
iv = ImageView("The field appears here")
iv.show_file(None)
check(iv.text() == "The field appears here", "a Planner picture pane keeps its hint when there is no picture")

# the arrows
check(qp.up_btn.text() == "" and not qp.up_btn.icon().isNull() and not w.site_panel.down_btn.icon().isNull()
      and w.help_panel.back_btn.text() == "Back" and not w.help_panel.back_btn.icon().isNull(),
      "arrow buttons draw an arrow icon, not a ▲ character")

# the two dialogs that opened at the wrong size
from astrogui.ui.dialogs import AppSettingsDialog  # noqa: E402
from astrogui.ui.doctor_dialog import DoctorDialog  # noqa: E402
names = [f"tool{i}" for i in range(9)]
sd = AppSettingsDialog(str(lib), str(tools_dir), names, {}, w)
sd.show()
app.processEvents()
les = [sd.overrides[n] for n in names]
check(all(le.height() >= le.sizeHint().height() - 1 for le in les),
      f"AstroProc settings: no row is squeezed ({min(le.height() for le in les)} >= {les[0].sizeHint().height()})")
sd.close()
dd = DoctorDialog(lambda: (str(tools_dir), str(lib), {}), w)
check(dd.width() >= 600 and dd.height() >= 400, f"Check setup opens at a usable size ({dd.width()} x {dd.height()})")

# the Settings tab: a long value shows from its start
spec = {"key": "general.targets", "default": [], "type": "list"}
ed = w.settings_panel._editor(spec, ["Mercury", "Venus", "Mars", "Jupiter", "Saturn", "Uranus", "Neptune", "Moon"])
check(isinstance(ed, QLineEdit) and ed.cursorPosition() == 0 and "Neptune" in ed.toolTip(),
      "a long setting value shows from its start, all of it in the tooltip")

# the UI style guide's colour tables name colours the code still uses
import re  # noqa: E402
guide = (HERE.parents[1] / "docs" / "UI-STYLE-GUIDE.md").read_text(encoding="utf-8")
colour_part = guide.split("## Colour", 1)[1].split("## Text", 1)[0].split("**Still to bring in line**", 1)[0]
listed = {c.lower() for c in re.findall(r"`(#[0-9A-Fa-f]{6})`", colour_part)}
code = "".join(p.read_text(encoding="utf-8").lower() for p in (HERE.parent / "astrogui" / "ui").rglob("*.py"))
code += "".join(p.read_text(encoding="utf-8").lower() for p in look.ART.rglob("*.svg"))


def rgb(h):
    return f"({int(h[1:3], 16)}, {int(h[3:5], 16)}, {int(h[5:7], 16)})"


gone = sorted(c for c in listed if c not in code and rgb(c) not in code)
check(len(listed) >= 25 and not gone, f"every colour in the UI style guide is still in the code ({len(listed)}; not found: {gone})")
# ... and the panels take theirs from common.py (UI style guide: "never a new hex")
import re as _re  # noqa: E402
stray = [f"{f.name}:{i}" for f in sorted((HERE.parent / "astrogui" / "ui").glob("*.py")) if f.name not in ("common.py", "look.py")
         for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1)
         if _re.search(r"#[0-9a-fA-F]{6}\b|['\"]#[0-9a-fA-F]{3}['\"]", line.split("  #")[0])]
check(not stray, f"no colour is written as a hex outside common.py ({stray})")

w.close()
print("\nALL OK" if not fails else f"\nFAILED: {len(fails)}")
sys.exit(1 if fails else 0)
