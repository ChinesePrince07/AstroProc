"""AstroProc's pictures: the app icon, one icon per tool, and the small icons on buttons, tabs and statuses.

The SVG files are in art/ beside this module (art/README.md says which is which); the app icon is the one
the program is built with (astrogui/icons). Every function falls back quietly: when a file is missing or
Qt can't draw it, `icon()` and friends return None and the caller keeps its text (the glyph it showed before),
so a broken install never shows an empty button.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon, QPixmap

ART = Path(__file__).resolve().parent / "art"

# a tool's category (its --info "category", else the suite's own name for it) -> art/tools/<name>.svg
TOOL_ART = {"planetary": "planetary", "eclipse": "eclipse", "comet": "comet", "deep-space": "deep-sky",
            "deep-sky": "deep-sky", "planning": "planning", "solar": "solar", "lunar": "lunar"}


def app_icon_file() -> Path | None:
    """The program's .ico: from source astrogui/icons, in the built program the copy the spec bundles."""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", None)
        path = Path(base) / "icons" / "AstroProc.ico" if base else None
    else:
        path = Path(__file__).resolve().parents[2] / "icons" / "AstroProc.ico"
    return path if path is not None and path.is_file() else None


def _usable(ic) -> bool:
    try:
        return ic is not None and not bool(ic.isNull()) and isinstance(ic.isNull(), bool)
    except Exception:   # noqa: BLE001 - whatever Qt (or a test's stand-in) says, no icon then
        return False


@lru_cache(maxsize=None)
def _load(path: str) -> QIcon | None:
    if not Path(path).is_file():
        return None
    ic = QIcon(path)
    return ic if _usable(ic) else None


def app_icon() -> QIcon | None:
    """The app icon, every size of the .ico (16 and 20 px without the badge)."""
    p = app_icon_file()
    return _load(str(p)) if p else None


def icon(name: str) -> QIcon | None:
    """A small icon from art/ui (arrows, marks, toolbar and tab icons)."""
    return _load(str(ART / "ui" / f"{name}.svg"))


def status_icon(status: str) -> QIcon | None:
    """A run's status as a coloured dot with a mark (art/status)."""
    return _load(str(ART / "status" / f"{status}.svg"))


def status_icon_file(status: str) -> Path | None:
    p = ART / "status" / f"{status}.svg"
    return p if p.is_file() else None


def tool_art(tool) -> str:
    """Which tool icon a tool gets: attention when it can't run, its category's, else the star."""
    from .common import KNOWN_CATEGORY
    if not getattr(tool, "ok", True):
        return "attention"
    cat = getattr(tool, "category", "") or KNOWN_CATEGORY.get(getattr(tool, "name", ""), "")
    return TOOL_ART.get(cat, "other")


def tool_icon(tool) -> QIcon | None:
    return _load(str(ART / "tools" / f"{tool_art(tool)}.svg"))


def tool_icon_by_art(name: str) -> QIcon | None:
    return _load(str(ART / "tools" / f"{name}.svg"))


def pixmap(ic: QIcon | None, px: int, widget=None) -> QPixmap | None:
    """`ic` drawn at `px` logical pixels, sharp on a high-DPI screen."""
    if ic is None:
        return None
    dpr = widget.devicePixelRatioF() if widget is not None else 1.0
    try:
        return ic.pixmap(QSize(px, px), float(dpr))
    except TypeError:          # older PySide6: no devicePixelRatio argument
        return ic.pixmap(QSize(px, px))


ACCESSIBLE = {"up": "Move up", "down": "Move down", "left": "Previous", "right": "Next"}


def decorate(button, name: str, text: str = "", glyph: str = "") -> bool:
    """Give a button the icon `name` with `text`; without the icon it shows the old glyph (and text) instead.
    True when the icon was used."""
    ic = icon(name)
    # a screen reader names the button by its words; an arrow alone has none, so it gets these
    button.setAccessibleName(text or ACCESSIBLE.get(name, name))
    if ic is not None:
        button.setIcon(ic)
        button.setText(text)
        return True
    button.setText(" ".join(p for p in (glyph, text) if p) if glyph else text)
    return False


def empty_icon() -> QIcon | None:
    return _load(str(ART / "empty.svg"))
