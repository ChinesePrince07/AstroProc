"""Gear tab: the shared gear file every tool reads (astro_gear.json in the tools folder).

* Cameras, Optics, Accessories, Filters, Mounts: what you own. Pick a model from the built-in list (the
  drop-down searches as you type; each entry names the spec page its numbers came from) or add
  your own and type its numbers in.
* Setups: named combinations (camera + telescope or lens + accessories + mount), with the
  focal length, f-ratio, image scale and field they give. Leave setups unlocked and the tools match
  each capture themselves: a lens setup for a frame with a lens focal length in EXIF; for a
  telescope (no lens focal length), the camera's only telescope setup, or with two or more (a
  reducer or Barlow changes the image scale) the one that fits the image scale they measure,
  pausing only if none fits (two that fit about equally take the nearest). Lock one telescope setup per camera to
  force it for all of that camera's telescope frames, whatever the scale says; a folder's setup
  settles it for good too.
* Filters: solar films, continuum and narrowband filters, IR-pass, ND ... A setup lists the ones always
  in the light path and, for a camera behind a filter wheel, the ones on the wheel (the tools pick the
  one a frame's FILTER header names). Wavelengths are nm (the summary also gives Å for solar filters).
* Folders: a setup for every capture under a folder, when the automatic match would be wrong
  (the same camera on two telescopes, say).

Nothing is written until Save; Save checks the file first and lists anything to fix.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QCompleter, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem,
                               QTabWidget, QVBoxLayout, QWidget)

from ..core import gearlib
from . import look
from .common import (STATUS_COLOUR, EmptyOverlay, FlowLayout, WrapLabel, adjustable_columns, breakable, muted, open_path, relax_combo,
                     set_applies)

NONE = "(none)"
UNVERIFIED = "  (specs not checked)"          # a model in the built-in list whose numbers no one has checked yet
SINGULAR = {"cameras": "camera", "optics": "telescope or lens", "accessories": "accessory", "filters": "filter",
            "mounts": "mount", "setups": "setup"}

# key, label, widget type, extra (choices / suffix / reference part)
FIELDS = {
    "cameras": [
        ("name", "Name", "text", None),
        ("kind", "Type", "choice", ["dslr", "mirrorless", "astro", "other"]),
        ("exif", "Names in files", "list", "the model as the camera writes it in EXIF or FITS (INSTRUME); separate several names with ;"),
        ("sensor_mm", "Sensor (mm)", "pair_float", "width x height"),
        ("pixels", "Pixels", "pair_int", "width x height"),
        ("pixel_um", "Pixel size (µm)", "float", "0 = from sensor and pixels"),
        ("colour", "Colour sensor", "bool", None),
        ("note", "Note", "text", None),
    ],
    "optics": [
        ("name", "Name", "text", None),
        ("kind", "Type", "choice", ["telescope", "lens"]),
        ("focal_mm", "Focal length (mm)", "float", "a zoom: its longest"),
        ("aperture_mm", "Aperture (mm)", "float", "0 = from the f-number"),
        ("f_number", "f-number (lens)", "float", None),
        ("focal_min_mm", "Zoom from (mm)", "float", "zoom lenses only"),
        ("focal_max_mm", "Zoom to (mm)", "float", None),
        ("design", "Design", "text", None),
        ("note", "Note", "text", None),
    ],
    "accessories": [
        ("name", "Name", "text", None),
        ("kind", "Type", "choice", ["reducer", "barlow", "teleconverter", "flattener", "corrector", "diagonal", "adc",
                                    "filter_wheel", "extension", "other"]),
        ("factor", "Focal length ×", "float", "0.63 reducer, 2 Barlow, 1 flattener"),
        ("mirrors", "Mirrors the image", "bool", None),
        ("note", "Note", "text", None),
    ],
    "filters": [
        ("name", "Name", "text", None),
        ("kind", "Type", "choice", ["white-light", "continuum", "h-alpha", "ca-k", "nd", "polarizer", "ir-pass", "uv-pass",
                                    "uv-ir-cut", "colour", "narrowband", "light-pollution", "other"]),
        ("medium", "Made of", "choice?", ["film", "glass", "herschel wedge", "etalon", "interference", "other"]),
        ("band", "Colour band", "choice?", ["L", "R", "G", "B"]),
        ("centre_nm", "Centre (nm)", "float", "the wavelength the filter is centred on"),
        ("bandwidth_nm", "Bandwidth (nm)", "float", "full width of the pass band"),
        ("range_nm", "Passes from / to (nm)", "pair_float", "for a filter that is not a narrow band, e.g. IR-pass: the shortest "
                                                           "wavelength passed, and the longest (0 = everything above)"),
        ("od", "Optical density", "float", "5 lets 0.001 % through; give this or the transmission"),
        ("transmission", "Transmission (0-1)", "float", "0.9 = 90 %"),
        ("position", "Where it sits", "choice?", ["front", "rear", "other"]),
        ("fits", "Names in FILTER headers", "list", "what a frame's FILTER header or a folder name calls it; separate several names with ;"),
        ("note", "Note", "text", None),
    ],
    "mounts": [
        ("name", "Name", "text", None),
        ("kind", "Type", "choice", ["equatorial", "tracker", "altaz", "fixed"]),
        ("tracking", "Tracks the sky", "bool", None),
        ("payload_kg", "Payload (kg)", "float", None),
        ("note", "Note", "text", None),
    ],
    "setups": [
        ("name", "Name", "text", None),
        ("camera", "Camera", "ref", "cameras"),
        ("optic", "Telescope or lens", "ref", "optics"),
        ("accessories", "Accessories", "refs", "accessories"),
        ("filters", "Filters in the light path", "refs", "filters"),
        ("wheel", "Filter wheel", "refs", "filters"),
        ("mount", "Mount", "ref?", "mounts"),
        ("focal_mm", "Focal length (mm)", "float", "0 = the optic's (set it for a zoom kept at one length)"),
        ("locked", "Lock to this camera", "bool", "force this setup for the camera's telescope frames (no lens focal length); "
                                                  "leave unticked and the measured image scale chooses"),
        ("mirrored", "Mirrored image", "bool", None),
        ("note", "Note", "text", None),
    ],
}
PART_TITLES = {"cameras": "Cameras", "optics": "Telescopes and lenses", "accessories": "Accessories",
               "filters": "Filters", "mounts": "Mounts", "setups": "Setups"}
# a choice's words in the window (the gear file keeps the value on the left)
CHOICE_TEXT = {"dslr": "DSLR", "astro": "Astro camera", "adc": "ADC", "nd": "ND", "ca-k": "Ca-K", "h-alpha": "H-alpha",
               "ir-pass": "IR pass", "uv-pass": "UV pass", "altaz": "Alt-az", "polarizer": "Polariser",
               "white-light": "White light", "filter_wheel": "Filter wheel"}


def choice_text(value: str) -> str:
    if value in CHOICE_TEXT:
        return CHOICE_TEXT[value]
    t = value.replace("_", " ").replace("-", " ")
    return t[:1].upper() + t[1:] if len(t) > 1 else t      # "L", "R", "G", "B" stay as they are


def count(n: int, one: str, many: str | None = None) -> str:
    """ "1 filter", "2 filters" (UI style guide: Numbers and units)."""
    return f"{n} {one if n == 1 else (many or one + 's')}"


FOLDERS_EMPTY = ("No folders tied to a setup. Most captures need none: their camera and lens pick the setup. "
                 "Press Add folder… for one where that guess is wrong.")
# the tab labels (shorter than the titles, so the seven tabs fit) and their icons (look.icon)
PART_TABS = {"optics": "Optics"}
PART_ART = {"setups": "setup", "cameras": "camera", "optics": "telescope", "accessories": "accessory",
            "filters": "filter", "mounts": "mount"}
NEW_NAMES = {"cameras": "New camera", "optics": "New telescope", "accessories": "New accessory",
             "filters": "New filter", "mounts": "New mount", "setups": "New setup"}
REFERENCED_BY = {"cameras": "camera", "optics": "optic", "mounts": "mount"}
# parts a setup lists several of: the setup keys that hold their names
LISTED_IN = {"accessories": ("accessories",), "filters": ("filters", "wheel")}
SOLAR_KINDS = ("white-light", "continuum", "h-alpha", "ca-k")          # shown in Å as well as nm


def _spin(dec: bool, maximum: float, suffix: str = ""):
    w = QDoubleSpinBox() if dec else QSpinBox()
    if dec:
        w.setDecimals(3)
    w.setRange(0, maximum)
    w.setSpecialValueText("—")
    if suffix:
        w.setSuffix(suffix)
    return w


LONG_CHECK_TEXT = 40        # a tick box's own text longer than this goes on a wrapped line under it


class PartEditor(QWidget):
    """A list of your items of one part (cameras, optics ...) and a form for the selected one."""
    changed = Signal()

    def __init__(self, panel: "GearPanel", part: str):
        super().__init__()
        self.panel = panel
        self.part = part
        self.widgets: dict[str, object] = {}
        self._loading = False

        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._show)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel(f"<b>Your {PART_TITLES[part].lower()}</b>"))
        lv.addWidget(self.list, 1)
        self.empty = EmptyOverlay(self.list, self._empty_text())     # until the list is filled
        if part != "setups":
            pick = FlowLayout()
            self.db_combo = QComboBox()
            self.db_combo.setEditable(True)
            self.db_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            relax_combo(self.db_combo, 10)
            self.db_combo.lineEdit().setPlaceholderText("Type to search the built-in list")
            add_db = QPushButton("Add")
            add_db.setToolTip("Add the model chosen in the list")
            add_db.clicked.connect(self.add_from_db)
            pick.addWidget(self.db_combo, 1)
            pick.addWidget(add_db)
            lv.addLayout(pick)
        else:
            self.db_combo = None
        row = FlowLayout()
        b = QPushButton("Add custom" if part != "setups" else "New setup")
        b.setToolTip("Add one of your own and type its numbers in" if part != "setups"
                     else "Put a camera, a telescope or lens and its accessories together")
        b.clicked.connect(self.add_custom)
        row.addWidget(b)
        self.dup_btn = QPushButton("Duplicate")
        self.dup_btn.setToolTip("Make a copy of the selected one, to change a few numbers")
        self.dup_btn.clicked.connect(self.duplicate)
        row.addWidget(self.dup_btn)
        self.del_btn = QPushButton("Remove")
        self.del_btn.setToolTip("Take the selected one out of your gear (not saved until you press Save)")
        self.del_btn.clicked.connect(self.remove)
        row.addWidget(self.del_btn)
        lv.addLayout(row)
        self.up_btn = self.down_btn = None
        if part == "setups":
            order = FlowLayout()
            self.up_btn = QPushButton()
            self.down_btn = QPushButton()
            look.decorate(self.up_btn, "up", "Move up", "▲")
            look.decorate(self.down_btn, "down", "Move down", "▼")
            tip = ("The order of this list is the order of the setup pick lists in the Run tab and the "
                   "Planner. It also decides between two lens setups that fit a frame equally well.")
            for btn, delta, key in ((self.up_btn, -1, "Alt+Up"), (self.down_btn, 1, "Alt+Down")):
                btn.setToolTip(f"{tip}  ({key})")
                btn.setShortcut(key)
                btn.clicked.connect(lambda _=False, d=delta: self.move(d))
                order.addWidget(btn)
            lv.addLayout(order)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 0, 0, 0)
        self.form = QFormLayout()
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        for key, label, kind, extra in FIELDS[part]:
            w = self._make(key, kind, extra)
            self.widgets[key] = w
            self.form.addRow(label + ":", w)
            if kind == "bool" and extra and len(extra) > LONG_CHECK_TEXT:
                self.form.addRow("", muted(extra))      # wrapped under the box, not one 800 px line beside it
        rv.addLayout(self.form)
        self.derived = WrapLabel()
        self.derived.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        rv.addWidget(self.derived)
        self.source = muted()
        self.source.setOpenExternalLinks(True)
        rv.addWidget(self.source)
        rv.addStretch(1)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([330, 560])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(split)
        self._enable_form(False)

    # ---------------------------------------------------------------- widgets
    def _make(self, key, kind, extra):
        if kind == "text":
            w = QLineEdit()
            w.editingFinished.connect(lambda k=key: self._edited(k))
        elif kind == "list":
            w = QLineEdit()
            w.setToolTip(extra or "")
            w.editingFinished.connect(lambda k=key: self._edited(k))
        elif kind in ("choice", "choice?"):
            w = relax_combo(QComboBox(), 12)
            if kind == "choice?":
                w.addItem("", "")
            for c in extra:
                w.addItem(choice_text(c), c)          # "DSLR", "Filter wheel"; the file keeps "dslr", "filter_wheel"
            w.currentIndexChanged.connect(lambda _i, k=key: self._edited(k))
        elif kind in ("ref", "ref?"):
            w = relax_combo(QComboBox(), 14)
            w.currentIndexChanged.connect(lambda _i, k=key: self._edited(k))
        elif kind == "refs":
            w = QListWidget()
            w.setMaximumHeight(110)
            w.itemChanged.connect(lambda _it, k=key: self._edited(k))
        elif kind == "bool":
            w = QCheckBox(extra if extra and len(extra) <= LONG_CHECK_TEXT else "")
            if extra:
                w.setToolTip(extra)
            w.toggled.connect(lambda _b, k=key: self._edited(k))
        elif kind == "float":
            w = _spin(True, 100000)
            if extra:
                w.setToolTip(extra)
            w.valueChanged.connect(lambda _v, k=key: self._edited(k))
        elif kind in ("pair_float", "pair_int"):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            a, b = (_spin(kind == "pair_float", 100000), _spin(kind == "pair_float", 100000))
            h.addWidget(a)
            h.addWidget(QLabel("×"))
            h.addWidget(b)
            w.pair = (a, b)
            for s in (a, b):
                s.valueChanged.connect(lambda _v, k=key: self._edited(k))
        else:
            raise ValueError(kind)
        w.kind = kind
        return w

    def _enable_form(self, on: bool) -> None:
        for w in [*self.widgets.values(), self.del_btn, self.dup_btn]:
            set_applies(w, on, "Nothing selected: add one on the left.")
        self._update_move_buttons()

    def _update_move_buttons(self) -> None:
        """The arrows are off at the ends of the list and when nothing is selected."""
        if self.up_btn is None:
            return
        row, n = self.list.currentRow(), len(self.items())
        has = 0 <= row < n
        set_applies(self.up_btn, True)          # (their own tooltips come back)
        set_applies(self.down_btn, True)
        if not (has and row > 0):
            set_applies(self.up_btn, False, "Already at the top." if has else "Nothing selected.")
        if not (has and row < n - 1):
            set_applies(self.down_btn, False, "Already at the bottom." if has else "Nothing selected.")

    # ---------------------------------------------------------------- data
    def items(self) -> list[dict]:
        return self.panel.gear.setdefault(self.part, [])

    def current(self) -> dict | None:
        i = self.list.currentRow()
        it = self.items()
        return it[i] if 0 <= i < len(it) else None

    def refresh(self, select: str | None = None) -> None:
        """Re-list the items (after a load, add or rename)."""
        name = select or (self.current() or {}).get("name")
        self._loading = True
        self.list.clear()
        for x in self.items():
            self.list.addItem(QListWidgetItem(self._label(x)))
        self.empty.set_text("" if self.items() else self._empty_text())
        self._loading = False
        names = [x["name"] for x in self.items()]
        row = names.index(name) if name in names else (0 if names else -1)
        self.list.setCurrentRow(row)
        self._show(row)

    def _empty_text(self) -> str:
        """What the empty list says to do."""
        if self.part == "setups":
            return ("No setups yet. Add your camera and telescope or lens in their tabs, then press New setup "
                    "to put them together.")
        return (f"No {PART_TITLES[self.part].lower()} yet. Search the built-in list below and press Add, "
                f"or press Add custom.")

    def _label(self, x: dict) -> str:
        if self.part == "setups":
            r = self.panel.resolve(x)
            star = " (locked)" if x.get("locked") else ""
            return f"{x['name']}{star}" + (f"   ({r.focal_mm:.0f} mm)" if r else "   (incomplete)")
        if self.part == "cameras":
            return x["name"]
        if self.part == "optics":
            return f"{x['name']}   ({float(x.get('focal_mm') or 0):.0f} mm)"
        return x["name"]

    def fill_db(self, db: dict) -> None:
        if self.db_combo is None:
            return
        names = [e["name"] + ("" if e.get("verified", True) else UNVERIFIED) for e in db.get(self.part, [])]
        self.db_combo.clear()
        self.db_combo.addItems(names)
        self.db_combo.setCurrentIndex(-1)
        comp = QCompleter(names, self.db_combo)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        comp.setMaxVisibleItems(20)
        self.db_combo.setCompleter(comp)

    def _refs(self) -> None:
        """Fill the setup form's camera / optic / accessory / mount choices."""
        g = self.panel.gear
        for key, _label, kind, part in FIELDS[self.part]:
            w = self.widgets[key]
            if kind in ("ref", "ref?"):
                w.blockSignals(True)
                w.clear()
                if kind == "ref?":
                    w.addItem(NONE)
                w.addItems([x["name"] for x in g.get(part, [])])
                w.blockSignals(False)
            elif kind == "refs":
                w.blockSignals(True)
                w.clear()
                for x in g.get(part, []):
                    it = QListWidgetItem(x["name"])
                    it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    it.setCheckState(Qt.CheckState.Unchecked)
                    w.addItem(it)
                w.blockSignals(False)

    def _show(self, row: int) -> None:
        if self._loading:
            return
        x = self.current()
        self._loading = True
        try:
            if self.part == "setups":
                self._refs()
            self._enable_form(x is not None)
            for key, _label, kind, _extra in FIELDS[self.part]:
                self._set(self.widgets[key], kind, (x or {}).get(key), key)
        finally:
            self._loading = False
        self._update_derived()
        self._update_move_buttons()
        self._apply_fields()

    def _apply_fields(self) -> None:
        """Grey the fields that make no sense for the item shown, saying why. A field that already holds a
        value stays usable, so it can be taken out again."""
        x = self.current()
        none = "Nothing selected: add one on the left."
        for w in [*self.widgets.values(), self.del_btn, self.dup_btn]:
            set_applies(w, x is not None, none)
        if x is None:
            return
        if self.part == "setups":
            g = self.panel.gear
            optic = next((o for o in g.get("optics", []) if o["name"] == x.get("optic")), {})
            why = ""
            if not x.get("camera"):
                why = "Choose a camera first."
            elif optic.get("kind") == "lens":
                why = "Locking is for telescope setups: a lens is matched by its focal length."
            set_applies(self.widgets["locked"], not why or bool(x.get("locked")), why)
            used = set(x.get("accessories") or [])
            has_wheel = any(a.get("kind") == "filter_wheel" and a["name"] in used for a in g.get("accessories", []))
            set_applies(self.widgets["wheel"], has_wheel or bool(x.get("wheel")),
                        "This setup has no filter wheel: tick one under Accessories (its type: Filter wheel).")
        elif self.part == "optics":
            for key in ("focal_min_mm", "focal_max_mm"):
                if key in self.widgets:
                    set_applies(self.widgets[key], x.get("kind") == "lens" or bool(x.get(key)),
                                "For zoom lenses only: Type is not lens.")

    def _set(self, w, kind, v, key) -> None:
        if kind in ("text",):
            w.setText("" if v is None else str(v))
        elif kind == "list":
            w.setText("; ".join(v or []))
        elif kind in ("choice", "choice?"):
            i = w.findData(str(v)) if v else 0
            w.setCurrentIndex(max(i, 0))
        elif kind in ("ref", "ref?"):
            i = w.findText(str(v)) if v else -1
            w.setCurrentIndex(i if i >= 0 else (0 if kind == "ref?" else -1))
        elif kind == "refs":
            want = set(v or [])
            for i in range(w.count()):
                it = w.item(i)
                it.setCheckState(Qt.CheckState.Checked if it.text() in want else Qt.CheckState.Unchecked)
        elif kind == "bool":
            if v is None and key == "tracking":
                v = True
            w.setChecked(bool(v) if v is not None else (key == "colour"))
        elif kind == "float":
            w.setValue(float(v) if isinstance(v, (int, float)) else 0.0)
        elif kind in ("pair_float", "pair_int"):
            a, b = w.pair
            vals = v if isinstance(v, (list, tuple)) and len(v) == 2 else (0, 0)
            a.setValue(type(a.value())(vals[0] or 0))
            b.setValue(type(b.value())(vals[1] or 0))

    def _get(self, w, kind, key=None):
        if kind == "text":
            return w.text().strip()
        if kind == "list":
            return [p.strip() for p in w.text().split(";") if p.strip()]
        if kind in ("choice", "choice?"):
            return w.currentData() or ""
        if kind == "ref":
            return w.currentText() or None
        if kind == "ref?":
            t = w.currentText()
            return None if t in ("", NONE) else t
        if kind == "refs":
            return [w.item(i).text() for i in range(w.count())
                    if w.item(i).checkState() == Qt.CheckState.Checked]
        if kind == "bool":
            return w.isChecked()
        if kind == "float":
            return float(w.value()) or None
        a, b = w.pair
        vals = [a.value(), b.value()]
        if key == "range_nm":                  # [shortest, longest]; longest 0 = everything above
            return [vals[0], vals[1] or None] if vals[0] else None
        return vals if all(vals) else None

    def _edited(self, key: str) -> None:
        if self._loading:
            return
        x = self.current()
        if x is None:
            return
        kind = self.widgets[key].kind
        new = self._get(self.widgets[key], kind, key)
        if key == "name":
            if not new or new == x["name"]:
                self.widgets[key].setText(x["name"])
                return
            if new in {y["name"] for y in self.items()}:
                QMessageBox.warning(self, f"Rename {SINGULAR[self.part]}", f"There is already one called “{new}”. Choose another name.")
                self.widgets[key].setText(x["name"])
                return
            self.panel.rename(self.part, x["name"], new)
            x["name"] = new
            self.panel.mark_dirty()
            self.refresh(select=new)
            return
        if new in (None, "", []):
            x.pop(key, None)
        else:
            x[key] = new
        if self.part == "mounts" and key == "kind":
            x["tracking"] = new != "fixed"
            self._show(self.list.currentRow())
        if self.part == "setups" and key in ("filters", "wheel") and new:
            other = "wheel" if key == "filters" else "filters"       # not both always in the path and on the wheel
            kept = [n for n in x.get(other) or [] if n not in new]
            if len(kept) != len(x.get(other) or []):
                if kept:
                    x[other] = kept
                else:
                    x.pop(other, None)
                w = self.widgets[other]
                w.blockSignals(True)
                for i in range(w.count()):
                    it = w.item(i)
                    if it.text() in new:
                        it.setCheckState(Qt.CheckState.Unchecked)
                w.blockSignals(False)
        if self.part == "setups" and key == "locked" and new:
            for y in self.items():          # one locked setup per camera
                if y is not x and y.get("camera") == x.get("camera"):
                    y.pop("locked", None)
        if self.part != "setups" and key not in ("note", "exif", "kind"):
            x.pop("from_database", None)          # your numbers now, not the list's
            x.pop("source", None)
        self.panel.mark_dirty()
        self.list.item(self.list.currentRow()).setText(self._label(x))
        self._update_derived()
        self._apply_fields()

    def _update_derived(self) -> None:
        x = self.current()
        self.source.setText("")
        if x is None:
            self.derived.setText("")
            return
        mod = self.panel.mod
        if self.part == "cameras" and mod:
            p, s = mod.camera_pixel_um(x), mod.camera_sensor_mm(x)
            bits = [f"pixel {p:.2f} µm" if p else "pixel size unknown",
                    f"sensor {s[0]:.1f} × {s[1]:.1f} mm" if s else "sensor size unknown"]
            self.derived.setText(", ".join(bits))
        elif self.part == "optics":
            f, a = x.get("focal_mm"), x.get("aperture_mm") or (
                (x["focal_mm"] / x["f_number"]) if x.get("focal_mm") and x.get("f_number") else None)
            self.derived.setText(f"f/{f / a:.1f}" if f and a else "")
        elif self.part == "setups":
            r = self.panel.resolve(x)
            if r is None:
                self.derived.setText("<i>Choose a camera and a telescope or lens.</i>")
            else:
                t = r.describe()
                if r.zoom:
                    t += f"<br>a zoom ({r.zoom[0]:.0f}-{r.zoom[1]:.0f} mm): each frame's EXIF focal length is used"
                self.derived.setText(f"<b>{t}</b>")
        elif self.part == "filters" and mod:
            self.derived.setText(self._filter_summary(x))
        else:
            self.derived.setText("")
        src = x.get("source")
        if src:
            links = " ; ".join(f'<a href="{u}">{u}</a>' if u.startswith("http") else u for u in src.split(" ; "))
            self.source.setText(f"Numbers from: {links}")

    def _filter_summary(self, x: dict) -> str:
        """What the filter passes and how much light: the numbers the tools use, nm (Å too for solar filters)."""
        mod, bits = self.panel.mod, []
        band = mod.filter_band_nm(x)
        solar = x.get("kind") in SOLAR_KINDS
        if band:
            lo, hi = band
            if hi is None:
                bits.append(f"passes {lo:g} nm and longer")
            else:
                bits.append(f"passes {lo:g}-{hi:g} nm" + (f" ({lo * 10:g}-{hi * 10:g} Å)" if solar else ""))
        centre = mod.filter_centre_nm(x)
        if centre and solar:
            bits.append(f"centre {centre:g} nm = {centre * 10:g} Å")
        t = mod.filter_transmission(x)
        if t is not None:
            od = mod.filter_od(x)
            bits.append(f"lets through {t * 100:.4g} % (OD {od:.2g})")
        return ", ".join(bits) if bits else "<i>No pass band or density given.</i>"

    # ---------------------------------------------------------------- actions
    def _unique(self, base: str) -> str:
        names = {x["name"] for x in self.items()}
        if base not in names:
            return base
        i = 2
        while f"{base} ({i})" in names:
            i += 1
        return f"{base} ({i})"

    def add_from_db(self) -> None:
        if not self.panel.mod or self.db_combo is None:
            return
        text = self.db_combo.currentText().replace(UNVERIFIED, "").strip()
        entry = self.panel.mod.from_database(self.part, text)
        if entry is None:
            hits = self.panel.mod.find(self.part, text, limit=2)
            entry = self.panel.mod.from_database(self.part, hits[0]["name"]) if len(hits) == 1 else None
        if entry is None:
            QMessageBox.information(self, "Add from the list", "Choose a model from the list (type part of its name), "
                                                  "or use Add custom and type its numbers in.")
            return
        for k in ("brand", "model"):
            entry.pop(k, None)
        entry["name"] = self._unique(entry["name"])
        self.items().append(entry)
        self.panel.mark_dirty()
        self.refresh(select=entry["name"])
        self.panel.parts_changed(self.part)

    def add_custom(self) -> None:
        g = self.panel.gear
        name = self._unique(NEW_NAMES[self.part])
        x = {"name": name}
        if self.part == "cameras":
            x.update(kind="dslr", colour=True)
        elif self.part == "optics":
            x.update(kind="telescope")
        elif self.part == "accessories":
            x.update(kind="reducer", factor=1.0)
        elif self.part == "filters":
            x.update(kind="other")
        elif self.part == "mounts":
            x.update(kind="equatorial", tracking=True)
        elif self.part == "setups":
            if g.get("cameras"):
                x["camera"] = g["cameras"][0]["name"]
            if g.get("optics"):
                x["optic"] = g["optics"][0]["name"]
        self.items().append(x)
        self.panel.mark_dirty()
        self.refresh(select=name)
        self.panel.parts_changed(self.part)
        self.widgets["name"].setFocus()
        self.widgets["name"].selectAll()

    def move(self, delta: int) -> None:
        """Move the selected item up (-1) or down (+1) in the list; the order is saved in the gear file."""
        items, i = self.items(), self.list.currentRow()
        j = i + delta
        if not (0 <= i < len(items) and 0 <= j < len(items)):
            return
        name = items[i]["name"]
        items[i], items[j] = items[j], items[i]
        self.panel.mark_dirty()
        self.refresh(select=name)
        self.panel.parts_changed(self.part)

    def duplicate(self) -> None:
        x = self.current()
        if x is None:
            return
        y = copy.deepcopy(x)
        y["name"] = self._unique(x["name"] + " copy")
        y.pop("locked", None)
        self.items().append(y)
        self.panel.mark_dirty()
        self.refresh(select=y["name"])
        self.panel.parts_changed(self.part)

    def remove(self) -> None:
        x = self.current()
        if x is None:
            return
        used = self.panel.used_by(self.part, x["name"])
        if used:
            r = QMessageBox.question(self, f"Remove {SINGULAR[self.part]}", f"“{x['name']}” is used by {', '.join(used)}. Remove it anyway? "
                                                   "Those setups will need another one.")
            if r != QMessageBox.StandardButton.Yes:
                return
        self.items().remove(x)
        if self.part == "setups":
            self.panel.gear["folders"] = {k: v for k, v in self.panel.gear.get("folders", {}).items() if v != x["name"]}
        elif self.part in LISTED_IN:
            for s in self.panel.gear.get("setups", []):
                for k in LISTED_IN[self.part]:
                    if x["name"] in (s.get(k) or []):
                        kept = [a for a in s[k] if a != x["name"]]
                        if kept:
                            s[k] = kept
                        else:
                            s.pop(k, None)
        self.panel.mark_dirty()
        self.refresh()
        self.panel.parts_changed(self.part)


class FoldersEditor(QWidget):
    """Folder -> setup overrides."""

    def __init__(self, panel: "GearPanel"):
        super().__init__()
        self.panel = panel
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(muted("Every capture under one of these folders uses its setup, whatever the camera "
                            "and lens say. Use it when the automatic match is wrong, e.g. one camera on two "
                            "telescopes without EXIF focal lengths."))
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Folder", "Setup"])
        self.columns = adjustable_columns(self.table, "gear-folders", [420, None])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        lay.addWidget(self.table, 1)
        self.empty = EmptyOverlay(self.table, FOLDERS_EMPTY)
        row = FlowLayout()
        b = QPushButton("Add folder…")
        b.setToolTip("Pick a folder whose captures always use one setup")
        b.clicked.connect(self.add)
        row.addWidget(b)
        b = self.remove_btn = QPushButton("Remove")
        b.setToolTip("Take the selected folder off the list")
        b.clicked.connect(self.remove)
        row.addWidget(b)
        self.table.itemSelectionChanged.connect(self._buttons)
        row.addStretch(1)
        lay.addLayout(row)

    def refresh(self) -> None:
        folders = self.panel.gear.get("folders") or {}
        names = [s["name"] for s in self.panel.gear.get("setups", [])]
        self.table.setRowCount(0)
        self.empty.set_text("" if folders else FOLDERS_EMPTY)
        for folder, setup in sorted(folders.items()):
            r = self.table.rowCount()
            self.table.insertRow(r)
            self.table.setItem(r, 0, QTableWidgetItem(folder))
            combo = QComboBox()
            combo.addItems(names if setup in names else names + [setup])
            combo.setCurrentText(setup)
            combo.currentTextChanged.connect(lambda t, f=folder: self._set(f, t))
            self.table.setCellWidget(r, 1, combo)
        self._buttons()

    def _buttons(self) -> None:
        set_applies(self.remove_btn, bool(self.table.selectedItems()), "Select a folder in the list first.")

    def _set(self, folder: str, setup: str) -> None:
        self.panel.gear.setdefault("folders", {})[folder] = setup
        self.panel.mark_dirty()

    def add(self) -> None:
        names = [s["name"] for s in self.panel.gear.get("setups", [])]
        if not names:
            QMessageBox.information(self, "Add folder", "Make a setup first, in the Setups tab: a folder is tied to one.")
            return
        d = QFileDialog.getExistingDirectory(self, "Captures in this folder use one setup", self.panel.library or "")
        if not d:
            return
        self.panel.gear.setdefault("folders", {})[str(Path(d))] = names[0]
        self.panel.mark_dirty()
        self.refresh()

    def remove(self) -> None:
        r = self.table.currentRow()
        if r < 0:
            return
        folder = self.table.item(r, 0).text()
        self.panel.gear.get("folders", {}).pop(folder, None)
        self.panel.mark_dirty()
        self.refresh()


class GearPanel(QWidget):
    saved = Signal(str)

    def __init__(self):
        super().__init__()
        self.tools_dir: str = ""
        self.library: str = ""
        self.mod = None
        self.gear: dict = {"cameras": [], "optics": [], "accessories": [], "filters": [], "mounts": [], "setups": [],
                           "folders": {}}
        self.path: Path | None = None
        self.dirty = False
        self._saved_text = ""

        head = FlowLayout()
        self.title = WrapLabel("<b>Gear</b>")
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status = muted()
        head.addWidget(self.status, 1)
        self.save_btn = QPushButton("Save")
        self.save_btn.setToolTip("Write your gear to the gear file every tool reads")
        self.save_btn.clicked.connect(self.save)
        self.revert_btn = QPushButton("Revert")
        self.revert_btn.setToolTip("Throw away the changes since the last save")
        self.revert_btn.clicked.connect(self.revert)
        self.folder_btn = QPushButton("Open folder")
        self.folder_btn.setToolTip("Open the folder that holds the gear file")
        self.folder_btn.clicked.connect(lambda: open_path(self.path.parent, self) if self.path else None)
        for b in (self.save_btn, self.revert_btn, self.folder_btn):
            head.addWidget(b)

        self.tabs = QTabWidget()
        self.editors = {p: PartEditor(self, p) for p in ("setups", "cameras", "optics", "accessories", "filters", "mounts")}
        for p, e in self.editors.items():
            i = self.tabs.addTab(e, PART_TABS.get(p, PART_TITLES[p]))
            self.tabs.setTabToolTip(i, PART_TITLES[p])
            ic = look.icon(PART_ART[p])
            if ic is not None:
                self.tabs.setTabIcon(i, ic)
        self.folders = FoldersEditor(self)
        self.tabs.addTab(self.folders, "Folders")
        self.tabs.currentChanged.connect(self._tab_changed)
        self.problems = WrapLabel()
        self.problems.setStyleSheet(f"color: {STATUS_COLOUR['paused']}")      # the warning colour
        self.placeholder = muted()

        lay = QVBoxLayout(self)
        lay.addWidget(self.title)           # the file's path wraps on its own line
        lay.addLayout(head)
        lay.addWidget(muted("Your gear, shared by every tool: the planner ranks targets for these setups; "
                            "processing tools match each capture to one (by camera, lens focal length or folder) "
                            "for its pixel size and focal length."))
        lay.addWidget(self.placeholder)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.problems)
        self._enable(False)

    # ---------------------------------------------------------------- state
    def set_tools_dir(self, tools_dir: str, library: str = "") -> None:
        self.library = library
        if str(tools_dir) == self.tools_dir and self.mod is not None:
            return
        self.tools_dir = str(tools_dir)
        self.path = gearlib.use_tools_dir(tools_dir)
        try:
            self.mod = gearlib.load_module(tools_dir)
        except gearlib.GearUnavailable as e:
            self.mod = None
            self.placeholder.setText(f"The gear editor needs astrocore 0.7 or later in the tools folder: {e}")
            self._enable(False)
            return
        self.placeholder.setText("")
        for e in self.editors.values():
            e.fill_db(self.mod.database())
        self.load()

    def _enable(self, on: bool) -> None:
        self.tabs.setVisible(on)
        self.placeholder.setVisible(not on)
        for b in (self.save_btn, self.revert_btn):
            set_applies(b, on, "The gear editor can't start: see the message above.")

    def load(self) -> None:
        if self.mod is None:
            return
        try:
            self.gear = self.mod.load(self.path)
            note = "" if self.path.is_file() else " (new: nothing saved yet)"
        except ValueError as e:
            QMessageBox.warning(self, "Read the gear file", f"The gear file could not be read, so an empty one is shown "
                                              f"(Save would replace it):\n{e}")
            self.gear = self.mod.empty()
            note = " (unreadable)"
        self._saved_text = json.dumps(self.gear, sort_keys=True)
        self.dirty = False
        self.title.setText(f"<b>Gear</b>  {breakable(str(self.path))}{note}")
        self._enable(True)
        for e in self.editors.values():
            e.refresh()
        self.folders.refresh()
        self._status()

    def mark_dirty(self) -> None:
        self.dirty = json.dumps(self.gear, sort_keys=True) != self._saved_text
        self._status()

    def _status(self) -> None:
        n = {p: len(self.gear.get(p, [])) for p in ("setups", "cameras", "optics", "filters")}
        self.status.setText(", ".join((count(n["setups"], "setup"), count(n["cameras"], "camera"),
                                       count(n["optics"], "telescope or lens", "telescopes and lenses"),
                                       count(n["filters"], "filter")))
                            + ("   — unsaved changes" if self.dirty else ""))
        probs = self.mod.validate(self.gear) if self.mod else []
        # greyed with the reason (the Site tab's way); Save was clickable with problems listed, then refused
        if self.mod is not None:
            for b, ok, why in ((self.save_btn, self.dirty and not probs,
                                "Fix the problems listed at the bottom first." if probs
                                else "There are no unsaved changes."),
                               (self.revert_btn, self.dirty, "There are no unsaved changes.")):
                set_applies(b, True)
                if not ok:
                    set_applies(b, False, why)
        self.problems.setText(("⚠ To fix before saving: " + "; ".join(probs)) if probs else "")

    def resolve(self, setup: dict):
        if self.mod is None:
            return None
        try:
            return self.mod.resolve(self.gear, setup)
        except (TypeError, ValueError, KeyError):
            return None

    def used_by(self, part: str, name: str) -> list[str]:
        out = []
        for s in self.gear.get("setups", []):
            if part in LISTED_IN and any(name in (s.get(k) or []) for k in LISTED_IN[part]):
                out.append(s["name"])
            elif part in REFERENCED_BY and s.get(REFERENCED_BY[part]) == name:
                out.append(s["name"])
        if part == "setups":
            out += [f"folder {f}" for f, v in (self.gear.get("folders") or {}).items() if v == name]
        return out

    def rename(self, part: str, old: str, new: str) -> None:
        """Keep setups and folders pointing at an item that was renamed."""
        for s in self.gear.get("setups", []):
            if part in LISTED_IN:
                for k in LISTED_IN[part]:
                    if k in s:
                        s[k] = [new if a == old else a for a in s[k]]
            elif part in REFERENCED_BY and s.get(REFERENCED_BY[part]) == old:
                s[REFERENCED_BY[part]] = new
        if part == "setups":
            self.gear["folders"] = {k: (new if v == old else v) for k, v in (self.gear.get("folders") or {}).items()}

    def parts_changed(self, part: str) -> None:
        if part != "setups":
            self.editors["setups"].refresh()
        self.folders.refresh()

    def _tab_changed(self, _i: int) -> None:
        w = self.tabs.currentWidget()
        if w is self.editors["setups"]:
            self.editors["setups"].refresh()
        elif w is self.folders:
            self.folders.refresh()

    # ---------------------------------------------------------------- save
    def save(self) -> bool:
        if self.mod is None:
            return False
        for e in self.editors.values():          # a text field still being typed in
            w = e.widgets.get("name")
            if w is not None and w.hasFocus():
                e._edited("name")
        probs = self.mod.validate(self.gear)
        if probs:
            QMessageBox.warning(self, "Save gear", "Not saved. Fix these first:\n\n• " + "\n• ".join(probs))
            return False
        try:
            p = self.mod.save(self.gear, self.path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Save gear", f"Could not save {self.path}:\n{e}")
            return False
        self._saved_text = json.dumps(self.gear, sort_keys=True)
        self.dirty = False
        self.title.setText(f"<b>Gear</b>  {breakable(str(p))}")
        self._status()
        self.saved.emit(str(p))
        return True

    def revert(self) -> None:
        self.load()

    def confirm_close(self) -> bool:
        """Before the window closes: offer to save unsaved changes. False = don't close."""
        if not self.dirty or self.mod is None:
            return True
        r = QMessageBox.question(self, "Save gear", "Save the changes to your gear?",
                                 QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                                 | QMessageBox.StandardButton.Cancel)
        if r == QMessageBox.StandardButton.Save:
            return self.save()
        return r == QMessageBox.StandardButton.Discard
