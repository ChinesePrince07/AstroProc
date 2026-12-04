"""The optics history (astrocore.history) in the Results tab: the CSV read through the tools folder's
own history.py, a setup's drift flagged, the chart and the sessions table.

    python tests/history_check.py [TOOLS_DIR]

TOOLS_DIR holds astrocore (default: the _tools folder this AstroProc is in). The first half is Qt-free
(core/historylib.py); the second needs real Qt (offscreen) and is skipped when PySide6 isn't installed.
"""
import csv
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"
sys.path.insert(0, str(HERE.parent))

from astrogui.core import historylib  # noqa: E402

TOOLS = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent.parent
fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


tmp = Path(tempfile.mkdtemp(prefix="historycheck_"))
proc = tmp / "lib" / "_processed"
cp = proc / "_calibration" / "optics_history.csv"
cp.parent.mkdir(parents=True)
COLS = ["night", "start", "tool", "version", "target", "group", "setup", "camera", "focal_mm", "exposure_s", "frames",
        "fwhm_px", "fwhm_arcsec", "elongation", "stars", "sky", "altitude_deg", "moon_illumination", "run"]
rows = []
for night, fw in (("2026-10-02", 2.0), ("2026-10-09", 2.05), ("2026-10-20", 1.95), ("2026-11-18", 2.6),
                  ("2026-11-21", 2.55)):
    rows.append({"night": night, "start": night + "T21:00:00", "tool": "deepskyproc", "version": "0.23.0",
                 "target": "M42", "group": "1250mm_ISO800_30s", "setup": "Mak / 20D", "camera": "Canon EOS 20D",
                 "focal_mm": "1250", "exposure_s": "30", "frames": "40", "fwhm_px": f"{fw:.2f}",
                 "fwhm_arcsec": f"{fw * 1.2:.3f}", "elongation": "1.12", "stars": "400", "sky": "0.03",
                 "altitude_deg": "45", "moon_illumination": "0.2", "run": f"M42\\{night}_processed-x_v0.23.0"})
rows.append({"night": "2026-11-01", "start": "2026-11-01T20:00:00", "tool": "cometproc", "target": "C2026 A1",
             "group": "200mm_ISO1600_60s", "camera": "Canon EOS 4000D", "focal_mm": "200", "exposure_s": "60",
             "frames": "30", "fwhm_px": "3.1", "fwhm_arcsec": "", "elongation": "1.2", "stars": "900", "sky": "0.05",
             "run": "C2026 A1\\2026-11-01_processed-x_v0.25.0"})
with open(cp, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=COLS)
    w.writeheader()
    w.writerows(rows)

# ---------------------------------------------------------------- Qt-free
data = historylib.load(TOOLS, proc)
check(set(data) == {"Mak / 20D", "Canon EOS 4000D at 200 mm (no setup)"},
      f"setups read through astrocore's history.py ({sorted(data)})")
mak = data.get("Mak / 20D", {})
check(mak.get("metric") == "fwhm_arcsec" and [s["night"] for s in mak.get("sessions", [])][0] == "2026-10-02",
      "the Mak's sessions, oldest first, its star size in arcseconds")
kinds = [(f["kind"], f["level"]) for f in mak.get("findings", [])]
check(("star_size", "warning") in kinds and "since October 2026" in mak["findings"][0]["message"],
      f"the Mak's star size drift is flagged ({[f['message'] for f in mak.get('findings', [])]})")
check(data["Canon EOS 4000D at 200 mm (no setup)"]["findings"] == [], "a setup with one session is not judged")
col, unit = historylib.column("fwhm", mak)
check(col == "fwhm_arcsec" and unit == '"' and historylib.column("fwhm", {"metric": "fwhm_px"})[1] == " px",
      "the star size's column follows the setup")
check(len(historylib.points(mak, "altitude_deg")) == 5
      and historylib.points(data["Canon EOS 4000D at 200 mm (no setup)"], "altitude_deg") == [],
      "blank values are left out of the chart")
check(historylib.load(TOOLS, tmp / "empty" / "_processed") == {}, "no CSV yet: nothing, no error")
try:
    historylib.load(tmp, proc)
    check(False, "a tools folder without history.py says so")
except historylib.HistoryUnavailable as e:
    check("0.47" in str(e), f"a tools folder without history.py says so ({e})")

# ---------------------------------------------------------------- real Qt
try:
    import PySide6.QtWidgets  # noqa: F401
    REAL = True
except ImportError:
    REAL = False
if REAL:
    from PySide6.QtWidgets import QApplication

    from astrogui.ui.history_dialog import HistoryDialog
    from astrogui.ui.results_panel import ResultsPanel

    app = QApplication.instance() or QApplication([])
    dlg = HistoryDialog(TOOLS, proc)
    items = [dlg.setup_cb.itemText(i) for i in range(dlg.setup_cb.count())]
    marked = [dlg.setup_cb.itemText(i) for i in range(dlg.setup_cb.count()) if not dlg.setup_cb.itemIcon(i).isNull()]
    check(len(items) == 2 and (marked == ["Mak / 20D  (5 nights)"]
                               or any(t.startswith("⚠ Mak / 20D  (5 nights)") for t in items)),
          f"the setups listed, the drifting one marked with the warning icon ({items}, marked {marked})")
    dlg.setup_cb.setCurrentIndex(next(i for i, t in enumerate(items) if "Mak" in t))
    app.processEvents()
    check("star size up" in dlg.findings.text() and "#f0b429" in dlg.findings.text(), "the warning shown above the chart")
    check(len(dlg.chart.pts) == 5 and dlg.chart.unit == '"' and abs(dlg.chart.base - 2.4) < 0.01,
          f"the chart: 5 nights in arcseconds, the earlier nights' median as its line ({dlg.chart.base:.3f})")
    dlg.resize(900, 650)
    dlg.show()
    app.processEvents()
    img = dlg.chart.grab()
    check(not img.isNull() and len(dlg.chart._xy) == 5, "the chart draws its points")
    i = dlg.chart.nearest(dlg.chart._xy[0][0])
    check(i == 0, "the nearest point under the mouse is found (its tooltip)")
    dlg.metric_cb.setCurrentIndex([dlg.metric_cb.itemData(k) for k in range(dlg.metric_cb.count())].index("elongation"))
    app.processEvents()
    check(dlg.chart.unit == "" and all(abs(v - 1.12) < 1e-9 for _n, v, _r in dlg.chart.pts), "elongation charted")
    check(dlg.table.rowCount() == 5 and dlg.table.item(0, 0).text() == "2026-10-02"
          and dlg.table.item(0, 6).text() == "2.40", "the sessions table, oldest first")
    check(dlg._run_folder(0) == proc / "M42" / "2026-10-02_processed-x_v0.23.0", "a session's run folder is found")
    cdlg = [i for i, t in enumerate(items) if "4000D" in t][0]
    dlg.setup_cb.setCurrentIndex(cdlg)
    app.processEvents()
    check("needs 4" in dlg.findings.text(), "a setup with too few sessions says so")
    dlg.close()
    empty = HistoryDialog(TOOLS, tmp / "none" / "_processed")
    check(empty.setup_cb.count() == 0 and "No sessions yet" in empty.note.text(), "an empty library explains itself")
    empty.close()
    rp = ResultsPanel()
    rp.tools_dir = TOOLS
    rp.set_root(proc)
    d2 = rp.show_history()
    check(d2 is not None and d2.setup_cb.count() == 2, "the Results tab's Optics history button opens it")
    d2.close()
    rp.shutdown()
else:
    print("SKIP: PySide6 is not installed (the real-Qt checks)")

print("ALL PASSED" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
