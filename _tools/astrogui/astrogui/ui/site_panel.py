"""Site tab: the shared site file every tool reads (astro_site.json in the tools folder).

Observing sites: a name, latitude and longitude, height and time zone each. Add as many as you
observe from. cometproc, astroplan, eclipseproc, solarproc and lunarproc use them when their own
settings give no site (a site in a tool's settings, or given for one run, still wins). eclipseproc
picks the saved site nearest the frames' GPS; the other tools use the first site in the list. *Lock to
this site* makes every tool use that one, as a camera's locked gear setup is. The file stays on this
computer: it is not part of the repository.

Nothing is written until Save; Save checks the values first and lists anything to fix.
"""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFormLayout, QLineEdit, QListWidget, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from ..core import sitelib
from . import look
from .common import (STATUS_COLOUR, FlowLayout, WrapLabel, breakable, muted, open_path, set_applies)

# key, label, placeholder
FIELDS = [
    ("name", "Name", "e.g. Home, or the dark-sky site"),
    ("latitude", "Latitude (°)", "degrees north; south is negative, e.g. -33.86"),
    ("longitude", "Longitude (°)", "degrees east; west is negative, e.g. -96.80"),
    ("elevation_m", "Height (m)", "above sea level; 0 if unsure"),
    ("timezone", "Time zone", "an IANA name such as Europe/London or America/Chicago, a fixed offset "
                              "such as UTC-5, or local (this computer's)"),
]


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


class SitePanel(QWidget):
    saved = Signal(str)

    def __init__(self):
        super().__init__()
        self.tools_dir: str = ""
        self.mod = None
        self.path: Path | None = None
        self.dirty = False
        self._saved_text = ""
        self._loading = False
        self.sites: list[dict] = [{}]       # the form text of every site, as typed
        self.cur = 0                         # the site the form shows
        self.locked: int | None = None       # index of the locked site

        head = FlowLayout()
        self.title = WrapLabel("<b>Site</b>")
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status = muted()
        head.addWidget(self.status, 1)
        self.save_btn = QPushButton("Save")
        self.save_btn.setToolTip("Write your sites to the site file every tool reads")
        self.save_btn.clicked.connect(self.save)
        self.revert_btn = QPushButton("Revert")
        self.revert_btn.setToolTip("Throw away the changes since the last save")
        self.revert_btn.clicked.connect(self.revert)
        self.folder_btn = QPushButton("Open folder")
        self.folder_btn.setToolTip("Open the folder that holds the site file")
        self.folder_btn.clicked.connect(lambda: open_path(self.path.parent, self) if self.path else None)
        for b in (self.save_btn, self.revert_btn, self.folder_btn):
            head.addWidget(b)

        self.list = QListWidget()
        self.list.setMaximumHeight(110)
        self.list.currentRowChanged.connect(self._select)
        side = FlowLayout()
        self.add_btn = QPushButton("Add site")
        self.add_btn.setToolTip("Add another place you observe from")
        self.add_btn.clicked.connect(self.add_site)
        self.remove_btn = QPushButton("Remove site")
        self.remove_btn.setToolTip("Take the shown site off the list (not saved until you press Save)")
        self.remove_btn.clicked.connect(self.remove_site)
        self.lock_btn = QPushButton("Lock to this site")
        self.lock_btn.setToolTip("Make every tool use this site, whatever the frames' GPS or the list's order say")
        self.lock_btn.clicked.connect(self.toggle_lock)
        self.up_btn = QPushButton()
        look.decorate(self.up_btn, "up", glyph="▲")
        self.up_btn.setToolTip("Move this site up: the first site is the one tools use when nothing says where you were")
        self.up_btn.clicked.connect(lambda: self.move_site(-1))
        self.down_btn = QPushButton()
        look.decorate(self.down_btn, "down", glyph="▼")
        self.down_btn.setToolTip("Move this site down")
        self.down_btn.clicked.connect(lambda: self.move_site(1))
        for b in (self.add_btn, self.remove_btn, self.lock_btn, self.up_btn, self.down_btn):
            side.addWidget(b)
        side.addStretch(1)
        self.form_box = QWidget()
        form = QFormLayout(self.form_box)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.edits: dict[str, QLineEdit] = {}
        for key, label, hint in FIELDS:
            e = QLineEdit()
            e.setPlaceholderText(hint)
            e.textChanged.connect(self._changed)
            self.edits[key] = e
            form.addRow(label + ":", e)
        self.problems = WrapLabel()
        self.problems.setStyleSheet(f"color: {STATUS_COLOUR['paused']}")      # the warning colour
        self.placeholder = muted()

        lay = QVBoxLayout(self)
        lay.addWidget(self.title)           # the file's path wraps on its own line
        lay.addLayout(head)
        lay.addWidget(muted("Where you observe from, shared by every tool: the planner's rise and set times and "
                            "eclipse contacts, the comet's position from JPL, the Sun's and Moon's size and "
                            "orientation. A site set in a tool's own settings, or given for one run, still wins. "
                            "The file stays on this computer."))
        lay.addWidget(self.placeholder)
        lay.addWidget(self.list)
        lay.addLayout(side)
        lay.addWidget(self.form_box)
        lay.addWidget(self.problems)
        lay.addStretch(1)
        self._enable(False)

    # ---------------------------------------------------------------- state
    def set_tools_dir(self, tools_dir: str) -> None:
        if str(tools_dir) == self.tools_dir and self.mod is not None:
            return
        self.tools_dir = str(tools_dir)
        self.path = sitelib.use_tools_dir(tools_dir)
        try:
            self.mod = sitelib.load_module(tools_dir)
        except sitelib.SiteUnavailable as e:
            self.mod = None
            self.placeholder.setText(f"The site editor needs astrocore 0.39 or later in the tools folder: {e}")
            self._enable(False)
            return
        self.placeholder.setText("")
        self.load()

    def _enable(self, on: bool) -> None:
        self.form_box.setVisible(on)
        self.list.setVisible(on)
        self.placeholder.setVisible(not on)
        for b in (self.save_btn, self.revert_btn, self.add_btn, self.remove_btn, self.lock_btn, self.up_btn,
                  self.down_btn):
            set_applies(b, on, "The site editor can't start: see the message above.")

    def values(self) -> dict:
        """What the form holds, as the file would store it (raw text where a number doesn't parse)."""
        return {k: e.text().strip() for k, e in self.edits.items()}

    def _parsed(self) -> tuple[list[dict] | None, list[str]]:
        """Every site normalised, and what is wrong with them (raw text where a number doesn't parse)."""
        if self.mod is None:
            return None, []
        try:
            sites = [self.mod.normalise(s) for s in self.sites]
        except ValueError as e:
            return None, [str(e)]
        return sites, self.mod.validate_all(sites, self._locked_name(sites))

    def _locked_name(self, sites=None) -> str | None:
        sites = sites if sites is not None else self.sites
        if self.locked is None or self.locked >= len(sites):
            return None
        return (sites[self.locked].get("name") or "").strip() or None

    def _label(self, i: int) -> str:
        name = (self.sites[i].get("name") or "").strip() or f"(site {i + 1})"
        return name + (" (locked)" if i == self.locked else "")

    def _refresh_list(self) -> None:
        self._loading = True
        self.list.clear()
        for i in range(len(self.sites)):
            self.list.addItem(self._label(i))
        self.list.setCurrentRow(self.cur)
        self._loading = False

    def _show(self) -> None:
        self._loading = True
        for k, e in self.edits.items():
            e.setText(_text(self.sites[self.cur].get(k)))
        self._loading = False

    def _state(self) -> str:
        return json.dumps([self.sites, self.locked], sort_keys=True)

    def load(self) -> None:
        if self.mod is None:
            return
        try:
            data = self.mod.load_all(self.path)
            note = "" if self.path.is_file() else " (new: nothing saved yet)"
        except ValueError as e:
            QMessageBox.warning(self, "Read the site file", f"The site file could not be read, so an empty one is shown "
                                              f"(Save would replace it):\n{e}")
            data = {"sites": [self.mod.empty()], "locked": None}
            note = " (unreadable)"
        self.sites = [{k: _text(s.get(k)) for k in self.edits} for s in data["sites"]]
        names = [s["name"] for s in data["sites"]]
        self.locked = names.index(data["locked"]) if data.get("locked") in names else None
        self.cur = self.locked if self.locked is not None else 0
        self._refresh_list()
        self._show()
        self._saved_text = self._state()
        self.dirty = False
        self.title.setText(f"<b>Site</b>  {breakable(str(self.path))}{note}")
        self._enable(True)
        self._status()

    def _select(self, row: int) -> None:
        if self._loading or row < 0 or row >= len(self.sites):
            return
        self.cur = row
        self._show()
        self._status()

    def _changed(self, *_a) -> None:
        if self._loading:
            return
        self.sites[self.cur] = self.values()
        self._loading = True
        item = self.list.item(self.cur)
        if item is not None:
            item.setText(self._label(self.cur))
        self._loading = False
        self.dirty = self._state() != self._saved_text
        self._status()

    def add_site(self) -> None:
        self.sites.append({k: "" for k in self.edits})
        self.cur = len(self.sites) - 1
        self._refresh_list()
        self._show()
        self.edits["name"].setFocus()
        self.dirty = self._state() != self._saved_text
        self._status()

    def remove_site(self) -> None:
        if len(self.sites) <= 1:
            self.sites = [{k: "" for k in self.edits}]
            self.locked = None
        else:
            del self.sites[self.cur]
            if self.locked == self.cur:
                self.locked = None
            elif self.locked is not None and self.locked > self.cur:
                self.locked -= 1
            self.cur = min(self.cur, len(self.sites) - 1)
        self._refresh_list()
        self._show()
        self.dirty = self._state() != self._saved_text
        self._status()

    def move_site(self, delta: int) -> None:
        """Move the shown site up (-1) or down (+1) the list; the lock and the selection go with it."""
        j = self.cur + delta
        if not 0 <= j < len(self.sites):
            return
        self.sites[self.cur], self.sites[j] = self.sites[j], self.sites[self.cur]
        if self.locked == self.cur:
            self.locked = j
        elif self.locked == j:
            self.locked = self.cur
        self.cur = j
        self._refresh_list()
        self.dirty = self._state() != self._saved_text
        self._status()

    def toggle_lock(self) -> None:
        self.locked = None if self.locked == self.cur else self.cur
        self._refresh_list()
        self.dirty = self._state() != self._saved_text
        self._status()

    def _status(self) -> None:
        sites, probs = self._parsed()
        mine = self.mod.normalise(self.sites[self.cur]) if self.mod is not None and sites is not None else None
        unsaved = "   — unsaved changes" if self.dirty else ""
        lock = f"   — locked: every tool uses {self._locked_name()}" if self._locked_name() else ""
        if mine is None and not probs:
            self.status.setText("")
        elif mine is not None and mine.get("latitude") is not None and not [p for p in probs if "latitude" in p]:
            self.status.setText(self.mod.describe(mine) + lock + unsaved)
        else:
            self.status.setText("No site set yet: fill in the form below" + unsaved)
        self.lock_btn.setText("Unlock" if self.locked == self.cur else "Lock to this site")
        on = self.mod is not None
        named = bool((self.sites[self.cur].get("name") or "").strip())
        for b, ok, why in ((self.up_btn, on and self.cur > 0, "Already at the top."),
                           (self.down_btn, on and self.cur < len(self.sites) - 1, "Already at the bottom."),
                           (self.lock_btn, on and named, "Give the site a name first."),
                           (self.save_btn, on and self.dirty, "There are no unsaved changes."),
                           (self.revert_btn, on and self.dirty, "There are no unsaved changes.")):
            set_applies(b, True)
            if not ok:
                set_applies(b, False, why)
        self.problems.setText(("⚠ To fix before saving: " + "; ".join(probs)) if probs else "")

    # ---------------------------------------------------------------- save
    def save(self) -> bool:
        if self.mod is None:
            return False
        sites, probs = self._parsed()
        if probs or sites is None:
            QMessageBox.warning(self, "Save site", "Not saved. Fix these first:\n\n• " + "\n• ".join(probs))
            return False
        try:
            p = self.mod.save_all(sites, self._locked_name(sites), self.path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Save site", f"Could not save {self.path}:\n{e}")
            return False
        self.load()
        self.saved.emit(str(p))
        return True

    def revert(self) -> None:
        self.load()

    def confirm_close(self) -> bool:
        """Before the window closes: offer to save unsaved changes. False = don't close."""
        if not self.dirty or self.mod is None:
            return True
        r = QMessageBox.question(self, "Save site", "Save the changes to your site?",
                                 QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                                 | QMessageBox.StandardButton.Cancel)
        if r == QMessageBox.StandardButton.Save:
            return self.save()
        return r == QMessageBox.StandardButton.Discard
