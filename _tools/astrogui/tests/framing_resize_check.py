"""The Framing view's picture follows the window and the handle between controls and picture moves
(real Qt, offscreen; no astroplan needed: a synthetic picture stands in for a framing).

    python tests/framing_resize_check.py

Prints SKIP and exits 0 when PySide6 isn't installed.
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTROGUI_HOME"] = tempfile.mkdtemp(prefix="astrogui_home_")
os.environ["ASTROGUI_NO_OPEN"] = "1"

try:
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
except ImportError:
    print("SKIP: PySide6 is not installed")
    sys.exit(0)

from astrogui.core.state import AppSettings  # noqa: E402
from astrogui.ui.common import ScrollTabs  # noqa: E402
from astrogui.ui.planner_panel import ImageView, PlannerPanel  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


app = QApplication.instance() or QApplication(sys.argv)
tmp = Path(tempfile.mkdtemp(prefix="framing_"))
png = tmp / "framing.png"
img = QImage(800, 400, QImage.Format.Format_RGB32)      # 2:1, so the aspect ratio is checkable
img.fill(QColor("navy"))
img.save(str(png))


def shown(v: ImageView):
    """The size of the picture on screen, in logical pixels."""
    pm = v.pixmap()
    return (pm.width() / pm.devicePixelRatio(), pm.height() / pm.devicePixelRatio())


def fits(v: ImageView):
    w, h = shown(v)
    return w <= v.width() + 1 and h <= v.height() + 1 and (w >= v.width() - 2 or h >= v.height() - 2)


panel = PlannerPanel(AppSettings(), lambda tool: ("test profile", {}, False, []))
panel.show()
panel.placeholder.hide()
panel.views.show()            # as when astroplan is there
panel.views.setCurrentIndex(3)
panel.resize(1100, 700)
app.processEvents()
view = panel.f_all
view.show_file(str(png))
app.processEvents()
w1 = view.width()
check(fits(view), "the picture fills the room it has")
w, h = shown(view)
check(abs(w / h - 2.0) < 0.05, "the aspect ratio is kept")

panel.resize(1500, 950)
app.processEvents()
check(view.width() > w1 and fits(view), "a bigger window gives a bigger picture")
big = shown(view)[0]

check(view.minimumSizeHint().width() <= 200 and view.minimumSizeHint().height() <= 150,
      "a drawn picture does not hold the window open at its size")
panel.resize(900, 600)
app.processEvents()
check(view.width() < w1 and fits(view) and shown(view)[0] < big, "a smaller window shrinks it again (it can get smaller)")

panel.resize(1100, 700)
app.processEvents()
# the controls can start at their minimum (what they need: with Windows' font that is the starting width), where the
# handle can't move toward them: move it away first, then back (moveSplitter keeps to the widths, as a drag does)
side = panel.f_split.widget(0)
start = side.width()
panel.f_split.moveSplitter(start + 80, 1)
app.processEvents()
before, wide = view.width(), side.width()
panel.f_split.moveSplitter(start, 1)
app.processEvents()
check(side.width() < wide and view.width() > before and fits(view),
      "dragging the handle toward the controls gives the picture more room")
check(panel.f_split.widget(0).width() >= 240, "the controls keep a usable width")

# as in the main window (a scroll area per tab), with the readouts of many setups under the controls
tabs = ScrollTabs()
panel = PlannerPanel(AppSettings(), lambda tool: ("test profile", {}, False, []))
tabs.addPanel(panel, "Planner")
panel.placeholder.hide()
panel.views.show()
panel.views.setCurrentIndex(3)
panel.f_note.setText("\n".join(["Mak 1250 mm / Barlow 3x / ZWO ASI224MC: the target is larger than the frame (5243% of "
                                "the short side): a mosaic, or a shorter focal length"] * 14))
panel.f_all.show_file(str(png))
for width, height in ((1500, 700), (900, 600)):
    tabs.resize(width, height)
    tabs.show()
    for _ in range(10):
        app.processEvents()
    viewport = tabs.currentWidget().parentWidget()
    view = panel.f_all
    bottom = view.mapTo(viewport, view.rect().bottomRight())
    check(bottom.x() <= viewport.width() and bottom.y() <= viewport.height() and fits(view),
          f"{width}x{height}: long readouts leave the whole picture on screen")
side = panel.f_split.widget(0)
check(side.verticalScrollBar().maximum() > 0, "the readouts scroll beside the picture")
check(side.widget().minimumSizeHint().width() <= side.viewport().width(), "no control is cut off at the side")

if fails:
    print(f"{len(fails)} FAILED")
    sys.exit(1)
print("all OK")
