"""Settings tab: a form built from the tool's `info` settings, saved as reusable profiles."""
from __future__ import annotations

import html
import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from ..core import profiles as P
from ..core.discovery import Tool
from ..core.helpparse import LABEL_WORDS
from .common import (STATUS_COLOUR, EmptyOverlay, FlowLayout, adjustable_columns, empty_state, muted, relax_combo,
                     set_applies, show_in_folder, tool_title)

# a setting's unit, the last word of its key ("max_gap_s"), shown after its name
UNITS = {"s": "s", "sec": "s", "min": "min", "h": "h", "hours": "h", "deg": "°", "px": "px", "mm": "mm",
         "um": "µm", "pct": "%", "percent": "%", "arcsec": "\"", "arcmin": "'", "m": "m", "km": "km", "mb": "MB",
         "gb": "GB", "c": "°C", "kb": "KB"}


def setting_label(name: str) -> str:
    """A setting's key as the Settings tab shows it: "max_gap_s" -> "Maximum gap (s)", "use_horizons" ->
    "Use horizons", a section "general" -> "General". The key itself stays in the tooltip and the filter."""
    parts = [w for w in name.replace("-", "_").split("_") if w]
    unit = UNITS.get(parts[-1].lower()) if len(parts) > 1 else None
    if unit:
        parts = parts[:-1]
    text = " ".join(LABEL_WORDS.get(w.lower(), w) for w in parts) or name
    return text[:1].upper() + text[1:] + (f" ({unit})" if unit else "")


def default_text(value, typ: str = "") -> str:
    """A setting's default as the Value column would show it: Yes/No for a true/false setting."""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return P.format_value(value, typ)


class _State:
    def __init__(self, tool: Tool, profile: P.Profile):
        self.tool = tool
        self.profile = profile
        self.values: dict = {}       # every known setting: current value
        self.comments: dict = {}
        self.unknown: list[str] = []
        self.dirty = False
        self.errors: dict[str, str] = {}

    @property
    def defaults(self) -> dict:
        return {s["key"]: s.get("default") for s in self.tool.settings}


class SettingsPanel(QWidget):
    changed = Signal(str)            # tool name

    def __init__(self, app_settings, parent=None):
        super().__init__(parent)
        self.app_settings = app_settings
        self.tool: Tool | None = None
        self.states: dict[str, _State] = {}
        self._loading = False

        lay = QVBoxLayout(self)
        top = FlowLayout()
        top.addWidget(QLabel("Profile:"))
        self.profile_box = relax_combo(QComboBox(), 18)
        self.profile_box.activated.connect(self._profile_chosen)
        top.addWidget(self.profile_box)
        self.save_btn = QPushButton("Save")
        self.save_btn.setToolTip("Save the changes into this profile")
        self.save_btn.clicked.connect(self.save)
        self.saveas_btn = QPushButton("Save as…")
        self.saveas_btn.setToolTip("Keep these settings as a new profile, under a name you choose")
        self.saveas_btn.clicked.connect(self.save_as)
        self.revert_btn = QPushButton("Revert")
        self.revert_btn.setToolTip("Throw away unsaved changes")
        self.revert_btn.clicked.connect(self.revert)
        self.reset_btn = QPushButton("All defaults")
        self.reset_btn.setToolTip("Set every setting back to the tool's default (not saved until you Save)")
        self.reset_btn.clicked.connect(self.reset_defaults)
        self.import_btn = QPushButton("Import…")
        self.import_btn.setToolTip("Make a profile from a settings file (JSON), for example one the tool wrote for you "
                                   "or one from another computer")
        self.import_btn.clicked.connect(self.import_file)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setToolTip("Delete this profile (you are asked first)")
        self.delete_btn.clicked.connect(self.delete_profile)
        self.folder_btn = QPushButton("Show file")
        self.folder_btn.setToolTip("Show this profile's file in your file manager")
        self.folder_btn.clicked.connect(self.show_file)
        for b in (self.save_btn, self.saveas_btn, self.revert_btn, self.reset_btn, self.import_btn,
                  self.delete_btn, self.folder_btn):
            top.addWidget(b)
        top.addStretch(1)
        lay.addLayout(top)

        flt = QHBoxLayout()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter settings (e.g. sigma, finish., moon)")
        self.filter.setToolTip("Shows the settings whose name or description contains this text")
        self.filter.textChanged.connect(self._apply_filter)
        self.only_changed = QCheckBox("Only changed")
        self.only_changed.toggled.connect(self._apply_filter)
        flt.addWidget(self.filter, 1)
        flt.addWidget(self.only_changed)
        lay.addLayout(flt)

        self.note = muted()
        self.note.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.note)

        self.empty = empty_state()
        self.empty.hide()
        lay.addWidget(self.empty, 1)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Setting", "Value", "Default", "About"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(False)
        self.columns = adjustable_columns(self.tree, "settings", [300, 280, 140, None])
        lay.addWidget(self.tree, 1)
        self.no_match = EmptyOverlay(self.tree)          # the filter matched nothing
        # the selected setting in full: a long About was cut with "…" in its column, whole only on hover
        self.about = muted("Pick a setting to read all about it here.")
        self.about.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.about)
        self.tree.currentItemChanged.connect(self._show_about)
        self._items: dict[str, QTreeWidgetItem] = {}
        self._editors: dict[str, QWidget] = {}
        self._set_enabled(False)

    def _show_empty(self, text: str) -> None:
        """Nothing to edit: say why (and what to do) in place of the empty table."""
        self.empty.setText(text)
        self.empty.setVisible(bool(text))
        self.tree.setVisible(not text)

    # ---------------------------------------------------------------- public
    def set_tool(self, tool: Tool | None) -> None:
        self.tool = tool
        why = ""
        if not tool:
            why = "Pick a tool on the left."
        elif not tool.ok:
            why = f"{tool_title(tool)} can't run yet: see the Run tab."
        elif not tool.settings:
            why = f"{tool_title(tool)} has no settings to edit."
        self._set_enabled(not why, why)
        if not tool or not tool.ok:
            self.tree.clear()
            self.profile_box.clear()
            self.note.setText("")
            self._show_empty("Pick a tool on the left to see its settings." if not tool else
                             f"{tool_title(tool)} needs attention, so its settings can't be read yet. "
                             f"See the Run tab for what to do, then click Reload tools.")
            return
        if not tool.settings:
            self._show_empty(f"{tool_title(tool)} has no settings to edit here. Its options are in the Run tab.")
        else:
            self._show_empty("")
        st = self.states.get(tool.name)
        if st is None or st.tool is not tool:
            old = st
            st = self._new_state(tool)
            if old is not None and old.dirty:
                # keep unsaved edits across a tool reload
                for k, v in old.values.items():
                    if k in st.values:
                        st.values[k] = v
                st.dirty = True
        self._fill_profiles(st)
        self._build_tree(st)

    def config_for(self, tool: Tool):
        """(profile label, config dict or None, has unsaved edits, problems) for a run of this tool."""
        st = self.states.get(tool.name) or self._new_state(tool)
        cfg = P.build_config(st.values, tool.settings, st.comments)
        cfg_real = {k: v for k, v in cfg.items() if not k.startswith("_")}
        problems = [f"{self._name_of(tool, k)}: {e}" for k, e in st.errors.items()]
        if st.unknown:
            problems.append("left out (the tool doesn't know them any more): " + ", ".join(st.unknown))
        label = st.profile.display + (" (unsaved changes)" if st.dirty else "")
        return label, (cfg if cfg_real else None), st.dirty, problems

    @staticmethod
    def _name_of(tool: Tool, key: str) -> str:
        """A setting as the tab names it ("Stack: Sigma" for stack.sigma)."""
        spec = next((s for s in tool.settings if s["key"] == key), {})
        sec, name = P.split_key(key)
        label = spec.get("title") or setting_label(name or key)
        return f"{setting_label(sec)}: {label}" if sec else label

    def summary(self, tool: Tool) -> str:
        st = self.states.get(tool.name) or self._new_state(tool)
        n = len(P.overrides_only(st.values, tool.settings))
        return f"{st.profile.display}{' *' if st.dirty else ''}: {n} setting{'s' if n != 1 else ''} changed from default"

    # ---------------------------------------------------------------- state
    def _new_state(self, tool: Tool) -> _State:
        profs = P.list_profiles(tool.name, tool.settings_files())
        want = self.app_settings.tool_state(tool.name).get("profile")
        prof = next((p for p in profs if p.path and str(p.path) == want), None)
        if prof is None and want != P.DEFAULTS_NAME:
            # a tool's own settings file (cometproc_settings.json) is the tool's own profile: start with it
            prof = next((p for p in profs if p.kind == "tool"), None)
        prof = prof or profs[0]
        st = _State(tool, prof)
        self._load_into(st, prof)
        self.states[tool.name] = st
        return st

    def _load_into(self, st: _State, prof: P.Profile) -> None:
        st.profile = prof
        st.values = dict(st.defaults)
        st.comments, st.unknown, st.errors = {}, [], {}
        try:
            lp = P.load_profile(prof.path, st.tool.settings)
            for k, v in lp.values.items():
                if k in st.values:
                    st.values[k] = v
            st.comments, st.unknown = lp.comments, lp.unknown
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Open profile", f"Couldn't read {prof.path}:\n{e}")
        st.dirty = False
        self.app_settings.tool_state(st.tool.name)["profile"] = str(prof.path) if prof.path else P.DEFAULTS_NAME

    def _fill_profiles(self, st: _State) -> None:
        self.profile_box.blockSignals(True)
        self.profile_box.clear()
        self._profiles = P.list_profiles(st.tool.name, st.tool.settings_files())
        sel = 0
        for i, p in enumerate(self._profiles):
            self.profile_box.addItem(p.label)
            if (p.path and st.profile.path and Path(p.path) == Path(st.profile.path)) or \
                    (p.path is None and st.profile.path is None):
                sel = i
        self.profile_box.setCurrentIndex(sel)
        self.profile_box.blockSignals(False)
        self._update_note(st)

    def _apply_buttons(self, st: _State) -> None:
        """Save, Revert and Delete are greyed when they have nothing to act on."""
        if not st.tool.settings:
            return                          # all greyed by _set_enabled, with the reason
        set_applies(self.save_btn, st.profile.kind != "defaults",
                    "The tool's defaults aren't a file: use Save as… to keep your changes.")
        set_applies(self.revert_btn, st.dirty, "There are no unsaved changes.")
        set_applies(self.delete_btn, st.profile.kind == "user", "Only a profile you saved can be deleted.")

    def _update_note(self, st: _State) -> None:
        self._apply_buttons(st)
        n = len(P.overrides_only(st.values, st.tool.settings))
        bits = [f"{len(st.tool.settings)} settings from {st.tool.name} {st.tool.version}; "
                f"{n} changed from default (bold)."]
        if st.profile.kind == "defaults":
            bits.append("Changes here apply to the next run; use Save as… to keep them as a profile.")
        elif st.profile.path:
            bits.append(f"Profile file: {st.profile.path}")
        if st.dirty:
            bits.append("Unsaved changes (used by the next run as they are).")
        if st.unknown:
            bits.append("Not used any more by the tool (left out of runs): " + ", ".join(st.unknown))
        text = html.escape("  ".join(bits))
        if st.errors:
            # in words, not only the red border (principle 5), and what happens and what to do (principle 4)
            text += (f"<br><span style='color:{STATUS_COLOUR['failed']}'>⚠ Can't use: "
                     + "; ".join(html.escape(f"{self._name_of(st.tool, k)} ({e})") for k, e in st.errors.items())
                     + ". A run keeps the old value until you fix it (the field in red).</span>")
        self.note.setText(text)

    # ---------------------------------------------------------------- tree
    def _build_tree(self, st: _State) -> None:
        self._loading = True
        self.tree.clear()
        self._items.clear()
        self._editors.clear()
        sections: dict[str, QTreeWidgetItem] = {}
        bold = QFont()
        bold.setBold(True)
        for s in st.tool.settings:
            key = s["key"]
            sec, name = P.split_key(key)
            parent = sections.get(sec)
            if parent is None:
                parent = QTreeWidgetItem([setting_label(sec) if sec else "", "", "", ""])
                parent.setToolTip(0, sec)
                parent.setFirstColumnSpanned(True)
                parent.setFont(0, bold)
                self.tree.addTopLevelItem(parent)
                sections[sec] = parent
            tip = s.get("help") or s.get("description") or ""
            label = s.get("title") or setting_label(name or key)
            item = QTreeWidgetItem([label, "", default_text(s.get("default"), s.get("type") or ""), tip])
            if tip:
                item.setToolTip(3, tip)
            item.setToolTip(0, f"{key}  ({s.get('type', '')})" + (f"\n{tip}" if tip else ""))
            item.setToolTip(2, default_text(s.get("default"), s.get("type") or ""))
            item.setData(0, Qt.ItemDataRole.UserRole, key)
            parent.addChild(item)
            self._items[key] = item
            ed = self._editor(s, st.values.get(key))
            self.tree.setItemWidget(item, 1, ed)
            self._editors[key] = ed
            self._style_item(st, key)
        self.sections = sections                  # by key ("general"): their rows show readable names
        self.tree.expandAll()
        self._loading = False
        self._apply_filter()

    def _show_about(self, item, _prev=None) -> None:
        key = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        spec = next((x for x in (self.tool.settings if self.tool else []) if x["key"] == key), None)
        if spec is None:
            self.about.setText("Pick a setting to read all about it here.")
            return
        about = spec.get("help") or spec.get("description") or "No description from the tool."
        about = about[:1].upper() + about[1:] + ("" if about.rstrip()[-1:] in ".!?" else ".")
        self.about.setText(f"<b>{html.escape(item.text(0))}</b> ({html.escape(key)}): {html.escape(about)} "
                           f"Default: {html.escape(default_text(spec.get('default'), spec.get('type') or '') or '(none)')}.")

    def _editor(self, s: dict, value) -> QWidget:
        key, typ = s["key"], (s.get("type") or "")
        choices = s.get("choices")
        if typ == "bool":
            cb = QCheckBox("Yes" if value else "No")       # says it in words, like the Default column
            cb.setChecked(bool(value))
            cb.toggled.connect(lambda v, k=key, c=cb: (c.setText("Yes" if v else "No"), self._edited(k, v)))
            return cb
        if choices:
            box = QComboBox()
            box.setEditable(False)
            for c in choices:
                box.addItem(P.format_value(c), c)
            idx = next((i for i, c in enumerate(choices) if c == value), -1)
            if idx < 0 and value is not None:
                box.addItem(P.format_value(value), value)
                idx = box.count() - 1
            box.setCurrentIndex(max(idx, 0))
            box.currentIndexChanged.connect(lambda i, k=key, b=box: self._edited(k, b.itemData(i)))
            return box
        le = QLineEdit(P.format_value(value, typ))
        # a long value (a list of targets) shows from its start, not its end, and whole in the tooltip
        le.setCursorPosition(0)
        le.setToolTip(le.text() if len(le.text()) > 30 else "")
        if "null" in typ or s.get("default") is None:
            le.setPlaceholderText("(none)")
        le.editingFinished.connect(lambda k=key, w=le: self._text_edited(k, w))
        return le

    def _text_edited(self, key: str, w: QLineEdit) -> None:
        st = self.states.get(self.tool.name) if self.tool else None
        if not st:
            return
        spec = next(s for s in st.tool.settings if s["key"] == key)
        try:
            v = P.parse_value(w.text(), spec.get("type", ""), spec.get("default"))
        except ValueError as e:
            st.errors[key] = str(e)
            w.setStyleSheet(f"border: 1px solid {STATUS_COLOUR['failed']};")
            w.setToolTip(str(e))
            self._update_note(st)
            self.changed.emit(st.tool.name)
            return
        had = st.errors.pop(key, None)
        if had:
            self._update_note(st)
        w.setStyleSheet("")
        w.setToolTip(w.text() if len(w.text()) > 30 else "")
        if v != st.values.get(key) or type(v) is not type(st.values.get(key)):
            self._edited(key, v)

    def _edited(self, key: str, value) -> None:
        if self._loading or not self.tool:
            return
        st = self.states[self.tool.name]
        st.values[key] = value
        st.dirty = True
        self._style_item(st, key)
        self._update_note(st)
        self.changed.emit(st.tool.name)

    def _style_item(self, st: _State, key: str) -> None:
        item = self._items.get(key)
        if not item:
            return
        f = item.font(0)
        f.setBold(key in P.overrides_only({key: st.values.get(key)}, st.tool.settings))
        item.setFont(0, f)

    def _apply_filter(self, *_):
        text = self.filter.text().strip().lower()
        only = self.only_changed.isChecked()
        st = self.states.get(self.tool.name) if self.tool else None
        changed = set(P.overrides_only(st.values, st.tool.settings)) if st else set()
        shown = 0
        for i in range(self.tree.topLevelItemCount()):
            sec = self.tree.topLevelItem(i)
            visible = 0
            for j in range(sec.childCount()):
                it = sec.child(j)
                key = it.data(0, Qt.ItemDataRole.UserRole)
                show = (not text or text in key.lower() or text in it.text(0).lower()
                        or text in (it.text(3) or "").lower()) and (not only or key in changed)
                it.setHidden(not show)
                visible += show
            sec.setHidden(visible == 0)
            shown += visible
        if text and not shown:
            self.no_match.set_text(f"No setting matches “{self.filter.text().strip()}”. Try part of its name or "
                                   f"of what it does, or clear the filter.")
        elif only and not shown and self.tree.topLevelItemCount():
            self.no_match.set_text("No setting is changed from its default in this profile.")
        else:
            self.no_match.set_text("")

    def _set_enabled(self, on: bool, why: str = "Pick a tool on the left.") -> None:
        for w in (self.profile_box, self.save_btn, self.saveas_btn, self.revert_btn, self.reset_btn,
                  self.import_btn, self.delete_btn, self.folder_btn, self.filter, self.only_changed):
            set_applies(w, on, why)
        self.tree.setEnabled(on)

    # ---------------------------------------------------------------- profile actions
    def _st(self) -> _State | None:
        return self.states.get(self.tool.name) if self.tool else None

    def _confirm_discard(self, st: _State) -> bool:
        if not st.dirty:
            return True
        r = QMessageBox.question(self, "Change profile",
                                 f"Discard the unsaved changes to “{st.profile.display}”?",
                                 QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
        return r == QMessageBox.StandardButton.Discard

    def _profile_chosen(self, idx: int) -> None:
        st = self._st()
        if not st or idx < 0 or idx >= len(self._profiles):
            return
        prof = self._profiles[idx]
        if not self._confirm_discard(st):
            self._fill_profiles(st)
            return
        self._load_into(st, prof)
        self.app_settings.save()
        self._fill_profiles(st)
        self._build_tree(st)
        self.changed.emit(st.tool.name)

    def _check_errors(self, st: _State) -> bool:
        if st.errors:
            QMessageBox.warning(self, "Save profile", "Fix these first (their fields are in red):\n" +
                                "\n".join(f"{self._name_of(st.tool, k)}: {e}" for k, e in st.errors.items()))
            return False
        return True

    def save(self) -> None:
        st = self._st()
        if not st or not self._check_errors(st):
            return
        if st.profile.kind == "defaults":
            self.save_as()
            return
        try:
            P.save_profile(st.profile.path, st.values, st.tool.settings, st.comments)
        except OSError as e:
            QMessageBox.warning(self, "Save profile", f"Couldn't save {st.profile.path}:\n{e}")
            return
        st.dirty = False
        st.unknown = []
        self._fill_profiles(st)
        self.changed.emit(st.tool.name)

    def save_as(self) -> None:
        st = self._st()
        if not st or not self._check_errors(st):
            return
        name, ok = QInputDialog.getText(self, "Save profile", f"Name for this {tool_title(st.tool)} profile:")
        if not ok or not name.strip():
            return
        path = P.user_profile_dir(st.tool.name) / f"{P.safe_name(name.strip())}.json"
        if path.exists() and QMessageBox.question(self, "Save profile", f"Replace the profile “{path.stem}”?") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            P.save_profile(path, st.values, st.tool.settings, st.comments)
        except OSError as e:
            QMessageBox.warning(self, "Save profile", f"Couldn't save {path}:\n{e}")
            return
        st.profile = P.Profile(path.stem, path, "user")
        st.dirty = False
        self.app_settings.tool_state(st.tool.name)["profile"] = str(path)
        self.app_settings.save()
        self._fill_profiles(st)
        self.changed.emit(st.tool.name)

    def revert(self) -> None:
        st = self._st()
        if not st:
            return
        self._load_into(st, st.profile)
        self._fill_profiles(st)
        self._build_tree(st)
        self.changed.emit(st.tool.name)

    def reset_defaults(self) -> None:
        st = self._st()
        if not st:
            return
        st.values = dict(st.defaults)
        st.errors = {}
        st.dirty = True
        self._build_tree(st)
        self._update_note(st)
        self.changed.emit(st.tool.name)

    def import_file(self) -> None:
        st = self._st()
        if not st:
            return
        fn, _ = QFileDialog.getOpenFileName(self, "Import settings", str(st.tool.folder), "JSON (*.json)")
        if not fn:
            return
        try:
            cfg = json.loads(Path(fn).read_text(encoding="utf-8"))
            if not isinstance(cfg, dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Import profile", f"Couldn't read {fn}:\n{e}")
            return
        dest = P.user_profile_dir(st.tool.name) / f"{P.safe_name(Path(fn).stem)}.json"
        if dest.exists() and QMessageBox.question(
                self, "Import profile", f"There is already a profile called “{dest.stem}”. Replace it with the "
                                        f"imported settings?") != QMessageBox.StandardButton.Yes:
            return                     # Save as… asks; Import replaced a saved profile without a word
        flat, comments = P.flatten(cfg)
        values = dict(st.defaults)
        unknown = []
        for k, v in flat.items():
            if k in values:
                values[k] = v
            else:
                unknown.append(k)
        try:
            P.save_profile(dest, values, st.tool.settings, comments)
        except OSError as e:
            QMessageBox.warning(self, "Import profile", f"Couldn't save the profile {dest}:\n{e}\n\nCheck that you "
                                "can write to AstroProc's data folder, then try again.")
            return
        self._load_into(st, P.Profile(dest.stem, dest, "user"))
        self.app_settings.save()
        self._fill_profiles(st)
        self._build_tree(st)
        self.changed.emit(st.tool.name)
        if unknown:
            QMessageBox.information(self, "Import profile", "These keys aren't settings of the tool and were left out:\n"
                                    + "\n".join(unknown))

    def delete_profile(self) -> None:
        st = self._st()
        if not st or st.profile.kind != "user" or not st.profile.path:
            return
        if QMessageBox.question(self, "Delete profile", f"Delete the profile “{st.profile.display}”?") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            Path(st.profile.path).unlink()
        except OSError as e:
            QMessageBox.warning(self, "Delete profile", f"Couldn't delete {st.profile.path}:\n{e}\n\nClose any program "
                                "that has it open, then try again (Show file finds it).")
            return
        self._load_into(st, P.Profile(P.DEFAULTS_NAME, None, "defaults"))
        self.app_settings.save()
        self._fill_profiles(st)
        self._build_tree(st)
        self.changed.emit(st.tool.name)

    def show_file(self) -> None:
        st = self._st()
        if not st:
            return
        if st.profile.path:
            show_in_folder(st.profile.path, self)
        else:
            d = P.user_profile_dir(st.tool.name)
            d.mkdir(parents=True, exist_ok=True)
            show_in_folder(d, self)
