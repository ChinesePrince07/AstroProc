"""Run tab: choose folder, stages and options for the selected tool, then run or queue it."""
from __future__ import annotations

import html
import os
import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QRadioButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from ..core.choose import choose_spec
from ..core.discovery import Tool
from ..core.helpparse import MANAGED, OptionSpec
from ..core.jobs import Job, build_args, quote_cmd
from . import look
from .common import (BASE_POINT_SIZE, MUTED, STATUS_COLOUR, ElidedLabel, FlowLayout, WrapLabel, breakable, muted, open_path,
                     relax_combo, scaled_font, set_applies, tool_glyph, tool_title, WrapCheckBox)

PICK_TOOL = "Pick a tool on the left first."


def _folder_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def workers_tip(help_text: str) -> str:
    """The Workers box's tooltip from the tool's own --workers help, as a sentence: what a worker is and what it
    costs differ per tool (planetproc: captures processed in parallel; deepskyproc: stacking processes)."""
    t = " ".join((help_text or "").split()) or "parallel processes"
    t = t[:1].upper() + t[1:]
    return t if t.endswith(".") else t + "."


class _OptionField:
    def __init__(self, spec: OptionSpec, widget: QWidget, getter, setter):
        self.spec, self.widget, self.get, self.set = spec, widget, getter, setter


class RunPanel(QWidget):
    run_requested = Signal(object, bool)       # Job, start now
    setup_requested = Signal(object)            # Tool
    edit_settings = Signal()
    readme_requested = Signal(object)           # Tool: show its README in the Help tab
    library_requested = Signal()                # the first run's Choose library… (the main window asks for it)

    def __init__(self, app_settings, config_provider, parent=None):
        super().__init__(parent)
        self.app_settings = app_settings
        self.config_provider = config_provider     # tool -> (label, config, dirty, problems)
        self.summary_provider = None               # tool -> str
        self.tool: Tool | None = None
        self.library: str = ""
        self.library_gate = lambda: True       # the main window's: False while no library is chosen
        self._fields: list[_OptionField] = []
        self._fields_cmd: str | None = None
        self._restoring = False
        self._busy = False                     # a run is going (set_busy)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)

        self._build_header(lay)
        fl = self._build_source(lay)
        self._build_stages(fl)
        self._build_tool_options(fl)
        lay.addStretch(1)
        self.all_radio.setChecked(True)
        self.set_tool(None)

    def _build_header(self, lay):
        """The header: the tool's title, its buttons and the error box."""
        # -- header
        self.title = WrapLabel("Pick a tool on the left")
        self.title.setObjectName("title")
        self.title_icon = QLabel()            # the tool's icon (look.tool_icon), beside its name
        self.title_icon.hide()
        title_row = QHBoxLayout()
        title_row.addWidget(self.title_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addWidget(self.title, 1)
        lay.addLayout(title_row)
        head = FlowLayout()
        self.launcher_lab = ElidedLabel(min_width=60, hint_cap=360)
        self.launcher_lab.setObjectName("muted")
        head.addWidget(self.launcher_lab, 1)
        self.setup_btn = QPushButton("Set up environment…")
        self.setup_btn.setToolTip("Create the tool's .venv and install its requirements.txt "
                                  "(needs internet; takes a few minutes)")
        self.setup_btn.clicked.connect(lambda: self.tool and self.setup_requested.emit(self.tool))
        head.addWidget(self.setup_btn)
        self.folder_btn = QPushButton("Tool folder")
        self.folder_btn.setToolTip("Open the tool's own folder in your file manager")
        self.folder_btn.clicked.connect(lambda: self.tool and open_path(self.tool.folder, self))
        head.addWidget(self.folder_btn)
        self.readme_btn = QPushButton("README")
        self.readme_btn.setToolTip("Read the tool's README in the Help tab: what it needs, its stages and settings")
        self.readme_btn.clicked.connect(self._open_readme)
        head.addWidget(self.readme_btn)
        lay.addLayout(head)
        self.desc = muted()
        self.desc.setTextFormat(Qt.TextFormat.RichText)
        self.desc.linkActivated.connect(self._desc_link)
        self._desc_full, self._desc_open = "", False
        lay.addWidget(self.desc)

        self.error_box = QFrame()
        self.error_box.setObjectName("errorbanner")
        eb = QVBoxLayout(self.error_box)
        self.error_lab = WrapLabel()
        self.error_lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        eb.addWidget(self.error_lab)
        lay.addWidget(self.error_box)
        self.error_box.hide()

        # the first start without a photo library: say so where you would run something, with the way to fix it
        self.lib_box = QFrame()
        self.lib_box.setObjectName("banner")
        lb = FlowLayout(self.lib_box)
        lb.setContentsMargins(8, 6, 8, 6)
        lb.addWidget(WrapLabel("<b>No photo library chosen yet.</b> Nothing can run until you choose the folder "
                               "that holds your photos."), 1)
        choose_lib = QPushButton("Choose library…")
        choose_lib.setToolTip("Pick your photo library: results go into one _processed folder inside it")
        choose_lib.clicked.connect(self.library_requested.emit)
        lb.addWidget(choose_lib)
        lay.addWidget(self.lib_box)
        self.lib_box.hide()

    def _build_source(self, lay):
        """What to process: the folder, and the session chooser."""
        # -- what to process
        self.form_box = QWidget()
        fl = QVBoxLayout(self.form_box)
        fl.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.form_box)

        g1 = QGroupBox("What to process")
        g1v = QVBoxLayout(g1)
        g1l = QFormLayout()
        g1l.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        g1v.addLayout(g1l)
        row = FlowLayout()
        self.root = QLineEdit()
        self.root.setMinimumWidth(160)
        self.root.setPlaceholderText("Photo library, or one folder inside it")
        self.root.textChanged.connect(self._changed)
        row.addWidget(self.root, 1)
        b = QPushButton("Browse…")
        b.setToolTip("Choose the folder to process")
        b.clicked.connect(self._browse_root)
        row.addWidget(b)
        lib = QPushButton("Whole library")
        lib.setToolTip("Let the tool find everything it recognises in the photo library")
        lib.clicked.connect(lambda: self.root.setText(self.library))
        row.addWidget(lib)
        self.choose_btn = QPushButton("Choose…")
        self.choose_btn.setToolTip("List what the tool finds in this folder and tick what to process")
        self.choose_btn.clicked.connect(lambda: self.open_choose())
        row.addWidget(self.choose_btn)
        self.choose_dialog = None
        g1l.addRow("Folder:", row)
        # under the form, not a row of it: as a form row it was given the height of a narrower label and centred
        # in it, which left a blank band under the Folder row
        self.input_hint = muted()
        self.input_hint.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        g1v.addWidget(self.input_hint)
        fl.addWidget(g1)
        return fl

    def _build_stages(self, fl):
        """What to run: the stages, workers, overwrite, gear and site rows."""
        # -- what to run
        g2 = QGroupBox("What to run")
        g2l = QVBoxLayout(g2)
        self.mode = QButtonGroup(self)
        r1 = FlowLayout()
        self.all_radio = QRadioButton("All stages, starting at")
        self.mode.addButton(self.all_radio)
        r1.addWidget(self.all_radio)
        self.start_box = relax_combo(QComboBox(), 14)
        self.start_box.currentIndexChanged.connect(self._changed)
        r1.addWidget(self.start_box)
        r1.addStretch(1)
        g2l.addLayout(r1)
        self.review_cb = QCheckBox("Pause at the review points")
        self.review_cb.toggled.connect(self._changed)
        g2l.addWidget(self.review_cb)
        r2 = FlowLayout()
        self.one_radio = QRadioButton("One stage only:")
        self.mode.addButton(self.one_radio)
        r2.addWidget(self.one_radio)
        self.stage_box = relax_combo(QComboBox(), 14)
        self.stage_box.currentIndexChanged.connect(self._command_changed)
        r2.addWidget(self.stage_box)
        r2.addStretch(1)
        g2l.addLayout(r2)
        r2b = FlowLayout()
        self.other_radio = QRadioButton("Other:")
        self.other_radio.setToolTip("Commands outside the processing pipeline (e.g. planning a night)")
        self.mode.addButton(self.other_radio)
        r2b.addWidget(self.other_radio)
        self.other_box = relax_combo(QComboBox(), 14)
        self.other_box.currentIndexChanged.connect(self._command_changed)
        r2b.addWidget(self.other_box)
        r2b.addStretch(1)
        self.other_row = QWidget()
        self.other_row.setLayout(r2b)
        g2l.addWidget(self.other_row)
        self.other_desc = muted()
        g2l.addWidget(self.other_desc)
        self.other_radio.toggled.connect(self._command_changed)
        self.all_radio.toggled.connect(self._command_changed)
        self.stages_lab = muted()
        g2l.addWidget(self.stages_lab)
        r3 = FlowLayout()
        r3.addWidget(QLabel("Workers:"))
        self.workers = QSpinBox()
        self.workers.setRange(0, 64)
        self.workers.setSpecialValueText("Tool default")
        self.workers.setToolTip("Parallel processes.")      # the selected tool's own --workers help, once one is picked
        self.workers.valueChanged.connect(self._changed)
        r3.addWidget(self.workers)
        r3.addSpacing(20)
        self.overwrite_cb = QCheckBox("Overwrite the newest results")
        self.overwrite_cb.setToolTip("Instead of a new stamped folder. Normally every run writes its own "
                                     "<name>_processed-<date-time>_v<version> folder and keeps the earlier results.")
        self.overwrite_cb.toggled.connect(self._changed)
        r3.addWidget(self.overwrite_cb)
        r3.addStretch(1)
        g2l.addLayout(r3)
        r4 = FlowLayout()
        r4.addWidget(QLabel("Gear setup:"))
        self.gear_box = relax_combo(QComboBox(), 22)
        self.gear_box.setToolTip("Your gear from the Gear tab. Auto matches each night's frames to a setup by camera, "
                                 "lens focal length and folder. The run pauses for you to confirm when the frames' "
                                 "EXIF or the measured image scale disagree with the setup.")
        self.gear_box.addItem("Auto (match each capture)", "auto")
        self.gear_box.currentIndexChanged.connect(self._changed)
        r4.addWidget(self.gear_box)
        self.gear_note = muted()
        r4.addWidget(self.gear_note, 1)
        self.gear_row = QWidget()
        self.gear_row.setLayout(r4)
        g2l.addWidget(self.gear_row)
        r5 = FlowLayout()
        r5.addWidget(QLabel("Site:"))
        self.site_box = relax_combo(QComboBox(), 22)       # room for its Auto entry
        self.site_box.setToolTip("Your sites from the Site tab. Auto uses the locked site if there is one; eclipseproc "
                                 "otherwise picks the saved site nearest the frames' GPS, and the other tools the first "
                                 "in the list. A site picked here is used for this run whatever is locked.")
        self.site_box.addItem("Auto (your usual site)", "auto")
        self.site_box.currentIndexChanged.connect(self._changed)
        r5.addWidget(self.site_box)
        self.site_note = muted()
        r5.addWidget(self.site_note, 1)
        self.site_row = QWidget()
        self.site_row.setLayout(r5)
        g2l.addWidget(self.site_row)
        fl.addWidget(g2)

    def _build_tool_options(self, fl):
        """The tool's options (from its --help), the settings line, the command preview and the run buttons."""
        # -- tool options (from --help)
        self.opt_group = QGroupBox("Tool options")
        self.opt_form = QFormLayout(self.opt_group)
        self.opt_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        fl.addWidget(self.opt_group)
        g4 = QGroupBox("Extra arguments")
        g4l = QVBoxLayout(g4)
        self.extra = QLineEdit()
        self.extra.setPlaceholderText('Anything else, as on the command line, e.g. --set finish.sky_level=0.12')
        self.extra.textChanged.connect(self._changed)
        g4l.addWidget(self.extra)
        fl.addWidget(g4)

        # -- settings
        g5 = QGroupBox("Settings")
        g5l = QHBoxLayout(g5)
        self.settings_lab = WrapLabel()
        g5l.addWidget(self.settings_lab, 1)
        eb2 = self.edit_btn = QPushButton("Edit settings…")
        eb2.clicked.connect(self.edit_settings.emit)
        g5l.addWidget(eb2)
        fl.addWidget(g5)

        # -- command preview and buttons
        self.cmd = WrapLabel()
        self.cmd.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.cmd.setFont(scaled_font(mono=True, rel=0.9))
        self.cmd.setObjectName("muted")
        fl.addWidget(self.cmd)
        btns = FlowLayout(right=True)  # at the right edge; wraps at a large UI scale instead of widening
        btns.addStretch(1)
        self.queue_btn = QPushButton("Add to queue")
        self.queue_btn.setToolTip("Put this run at the end of the queue (Ctrl+Shift+Enter)")
        self.queue_btn.clicked.connect(lambda: self._request(False))
        btns.addWidget(self.queue_btn)
        self.run_btn = QPushButton("Run now")
        self.run_btn.setToolTip("Start this run now (Ctrl+Enter)")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(lambda: self._request(True))
        btns.addWidget(self.run_btn)
        fl.addLayout(btns)

    # ---------------------------------------------------------------- tool
    def set_gear_setups(self, names: list[str], note: str = "") -> None:
        """The setups in the shared gear file (Gear tab), offered for runs of tools that take --gear-setup."""
        cur = self.gear_box.currentData() or "auto"
        if self.tool and self.tool.ok:
            cur = self.app_settings.tool_state(self.tool.name).get("gear_setup") or cur
        self.gear_box.blockSignals(True)
        self.gear_box.clear()
        self.gear_box.addItem("Auto (match each capture)", "auto")
        for n in names:
            self.gear_box.addItem(n, n)
        if cur not in ("auto", *names):
            self.gear_box.addItem(f"{cur} (not in the gear file)", cur)
        self.gear_box.setCurrentIndex(max(self.gear_box.findData(cur), 0))
        self.gear_box.blockSignals(False)
        self.gear_note.setText(note or ("" if names else "no setups yet: add your gear in the Gear tab"))
        self._changed()

    def set_sites(self, names: list[str], note: str = "") -> None:
        """The sites in the shared site file (Site tab), offered for runs of tools that take --site-name."""
        cur = self.site_box.currentData() or "auto"
        if self.tool and self.tool.ok:
            cur = self.app_settings.tool_state(self.tool.name).get("site_name") or cur
        self.site_box.blockSignals(True)
        self.site_box.clear()
        self.site_box.addItem("Auto (your usual site)", "auto")
        for n in names:
            self.site_box.addItem(n, n)
        if cur not in ("auto", *names):
            self.site_box.addItem(f"{cur} (not in the site file)", cur)
        self.site_box.setCurrentIndex(max(self.site_box.findData(cur), 0))
        self.site_box.blockSignals(False)
        self.site_note.setText(note)
        self._changed()

    def set_library(self, library: str, astroproc_folder: str = "") -> None:
        """Folders that meant "the whole library" follow the library: the previous one, and the
        AstroProc folder (which AstroProc used to assume). Left as they were, a later run would write
        a second _processed there."""
        stale = {_folder_key(p) for p in (self.library, astroproc_folder) if p}
        if library:
            stale.discard(_folder_key(library))
        else:
            stale = set()
        self.library = library
        self.lib_box.setVisible(not library)
        if stale:
            for st in self.app_settings.data.get("tools", {}).values():
                if st.get("root") and _folder_key(st["root"]) in stale:
                    st["root"] = library
        cur = self.root.text().strip()
        if not cur or _folder_key(cur) in stale:
            self.root.setText(library)

    # the tool's description: two or three lines, with More… for the rest (it used to push the form down)
    DESC_SHORT = 170

    @classmethod
    def short_desc(cls, text: str) -> str:
        """The start of a description shown before More…: the sentences (or clauses ending in ";") that fit in
        about 260 characters, else the whole first sentence when it ends by 400, else up to a clause break (a comma
        or colon outside brackets) with "…". It
        used to stop mid-phrase ("…then per… More…") in five of the six tools."""
        ends = [m.end() for m in re.finditer(r"[.;](?=\s|$)", text)]
        fit = [e for e in ends if 60 <= e <= cls.DESC_SHORT + 90]
        first = next((e for e in ends if e >= 60), None)
        if fit:
            cut = fit[-1]
        elif first is not None and first <= cls.DESC_SHORT + 230:
            cut = first
        else:
            # no sentence ends soon enough: stop at the last clause break (", " or ": " outside brackets)
            depth, cut = 0, -1
            for i, ch in enumerate(text[:cls.DESC_SHORT + 90]):
                depth += (ch == "(") - (ch == ")")
                if depth == 0 and ch in ",:" and text[i + 1:i + 2] == " " and i >= 60:
                    cut = i
            if cut < 0:
                cut = text.rfind(" ", 0, cls.DESC_SHORT)
            return text[:cut if cut > 60 else cls.DESC_SHORT].rstrip(" ,;:(") + "…"
        return text[:cut].rstrip(";").rstrip() + ("." if text[cut - 1] == ";" else "")

    def _set_desc(self, text: str, open_: bool = False) -> None:
        self._desc_full, self._desc_open = text, open_
        short = self.short_desc(text) if text else ""
        if not text or short.rstrip(".…") == text.rstrip(".") or len(text) <= len(short) + 30 or open_:
            more = " <a href='less'>Less</a>" if open_ and short.rstrip(".…") != text.rstrip(".") else ""
            self.desc.setText(html.escape(text) + more)
            return
        self.desc.setText(html.escape(short) + " <a href='more'>More…</a>")

    def _desc_link(self, href: str) -> None:
        self._set_desc(self._desc_full, href == "more")

    def set_tool(self, tool: Tool | None) -> None:
        if self.tool is not None and not self._restoring:
            self._remember()
        self.tool = tool
        for w in (self.folder_btn, self.readme_btn):          # greyed with the reason, not hidden (principle 2)
            set_applies(w, tool is not None, PICK_TOOL)
        if tool is None:
            set_applies(self.setup_btn, False, PICK_TOOL)
            self.title.setText("Pick a tool on the left")
            self.title_icon.hide()
            self._set_desc("")
            self.launcher_lab.setText("")
            self._blank_form("Pick a tool on the left.")
            self.error_box.hide()
            return
        pm = look.pixmap(look.tool_icon(tool), 32, self)
        if pm is not None:
            self.title_icon.setPixmap(pm)
            prefix = ""
        else:
            prefix = tool_glyph(tool) + "  "
        self.title_icon.setVisible(pm is not None)
        sub = f"{tool.name} {tool.version}".strip()
        sub = "" if sub == tool_title(tool) else sub           # a broken tool's title is its name: once is enough
        self.title.setText(f"{prefix}{html.escape(tool_title(tool))}"
                           + (f"  <span style='font-size:{BASE_POINT_SIZE}pt; color:{MUTED}'>"     # the base size beside the title
                              f"{html.escape(sub)}</span>" if sub else ""))
        self._set_desc(tool.description or "")
        lab = tool.launcher.label if tool.launcher else "no Python found"
        self.launcher_lab.setText(f"runs with: {lab}")
        self.launcher_lab.setToolTip(" ".join(tool.launcher.argv) if tool.launcher else "")
        if tool.error:
            self.error_lab.setText(f"<b>{html.escape(tool_title(tool))} can't run yet.</b><br>"
                                   f"{breakable(tool.error)}<br><br>"
                                   + ("<b>What to do:</b> click <b>Set up environment…</b> above (needs internet, "
                                      "a few minutes), or run setup in the AstroProc folder for every tool at once. "
                                      "Then click <b>Reload tools</b>." if self._needs_setup()
                                      else "<b>What to do:</b> fix the problem above (an old tool: update it to the "
                                      "version that came with this AstroProc), then click <b>Reload tools</b>. The "
                                      "tool's README (button above) says what it needs."))
            self.error_box.show()
        else:
            self.error_box.hide()
        if not tool.ok:
            self._blank_form(f"{tool_title(tool)} can't run yet: see the message at the top of this tab.")
            self._apply_run_buttons()
            return
        set_applies(self.form_box, True)
        self._apply_run_buttons()
        title = tool_title(tool)
        set_applies(self.edit_btn, bool(tool.settings), f"{title} has no settings to edit.")
        contains = ((tool.info or {}).get("input") or {}).get("contains", "")
        contains = contains.replace("\\", os.sep)          # the tools write Windows paths ("Cameras\\")
        if contains.lower().startswith("nothing is read"):
            hint = contains[:1].upper() + contains[1:]       # astroplan: "Nothing is read: …", not "looks for: nothing"
        else:
            hint = f"{tool_title(tool)} looks for: {contains}" if contains else ""
        self.input_hint.setText(hint)
        self._restoring = True
        self.start_box.clear()
        self.start_box.addItems(tool.stages)
        self.stage_box.clear()
        self.stage_box.addItems(tool.stage_commands)
        for w in (self.one_radio, self.stage_box):
            set_applies(w, bool(tool.stage_commands), f"{title} can't run a single stage on its own.")
        self.other_box.clear()
        for d in tool.extra_commands:
            self.other_box.addItem(d.get("title") or d["name"], d["name"])
        set_applies(self.other_row, bool(tool.extra_commands),
                    f"{title} has nothing to run outside its processing stages.")
        self.other_desc.setVisible(False)
        self._restore()
        self._restoring = False
        self._command_changed()

    def _blank_form(self, reason: str) -> None:
        """No tool that can run: nothing of the previous tool stays in the form, and all of it is greyed."""
        set_applies(self.form_box, True)
        was, self._restoring = self._restoring, True
        for box in (self.start_box, self.stage_box, self.other_box):
            box.clear()
        for lab in (self.input_hint, self.stages_lab, self.other_desc, self.settings_lab, self.cmd):
            lab.setText("")
        self.other_desc.setVisible(False)
        self.extra.setText("")
        self.review_cb.setText("Pause at the review points")
        self._clear_options()
        self._restoring = was
        set_applies(self.form_box, False, reason)

    def _needs_setup(self) -> bool:
        t = self.tool
        return bool(t and t.package is not None and (t.launcher is None or t.launcher.kind != "venv" or not t.ok))

    def set_busy(self, busy: bool) -> None:
        """A run is going (or has just finished): what would start another one now is greyed."""
        self._busy = bool(busy)
        self._apply_run_buttons()

    def _apply_run_buttons(self) -> None:
        t = self.tool
        if t is None:
            return
        why = ""
        if t.package is None:
            why = f"There is nothing to set up: no Python package was found in {tool_title(t)}'s folder."
        elif not self._needs_setup():
            why = f"{tool_title(t)} already runs with its own environment (.venv)."
        elif self._busy:
            why = "A run is going: set up the environment when it has finished."
        set_applies(self.setup_btn, not why, why)
        if t.ok:
            set_applies(self.run_btn, not self._busy,
                        "A run is going: use Add to queue (Run selected next in the Queue tab puts it first).")

    def refresh_settings_summary(self) -> None:
        if self.tool and self.tool.ok and self.summary_provider:
            _, _, _, problems = self.config_provider(self.tool)
            txt = self.summary_provider(self.tool)
            if problems:
                txt += (f"<br><span style='color:{STATUS_COLOUR['failed']}'>Not used, fix in the Settings tab: "
                        + "; ".join(html.escape(p) for p in problems) + "</span>")
            self.settings_lab.setText(txt)
        self._changed()

    # ---------------------------------------------------------------- command and options
    def command(self) -> str:
        if self.other_radio.isChecked() and self.other_box.currentData():
            return self.other_box.currentData()
        if self.one_radio.isChecked() and self.stage_box.currentText():
            return self.stage_box.currentText()
        return "run"

    def _command_changed(self, *_):
        if not self.tool or not self.tool.ok:
            return
        cmd = self.command()
        is_run = cmd == "run"
        name = tool_title(self.tool)
        what_cmd = self._cmd_words(cmd)
        has_from = self.tool.supports("run", "--from")
        set_applies(self.start_box, is_run and has_from,
                    "Choose All stages to pick where to start." if has_from
                    else f"{name} always starts at its first stage.")
        rv = self.tool.option("run", "--review")
        rp = self.tool.review_points
        set_applies(self.review_cb, True)
        self.review_cb.setText("Pause at the review points" + (f" (after {', '.join(rp)})" if rv and rp else ""))
        self.review_cb.setToolTip(rv.help if rv is not None else "")
        set_applies(self.review_cb, rv is not None and is_run,
                    f"{name} has no review points to pause at." if rv is None
                    else "Pausing at the review points is for All stages only.")
        for w, flag, what in ((self.workers, "--workers", "a number of workers"),
                              (self.overwrite_cb, "--overwrite", "an overwrite option"),
                              (self.gear_row, "--gear-setup", "a gear setup"),
                              (self.site_row, "--site-name", "a site")):
            set_applies(w, self.tool.supports(cmd, flag), f"{name} doesn't take {what} for {what_cmd}.")
        wo = self.tool.option(cmd, "--workers")
        if wo is not None:                                # what a worker is differs per tool (#119)
            self.workers.setToolTip(workers_tip(wo.help))
        spec = choose_spec(self.tool, cmd)
        set_applies(self.choose_btn, True)
        if spec is None:
            set_applies(self.choose_btn, False, f"{name} can't list what it would process for {what_cmd}, so there "
                                                "is nothing to tick.")
        else:
            opt = next((f.spec.label for f in self._fields if spec["option"] in f.spec.flags), None)
            self.choose_btn.setToolTip((spec.get("title") or "Choose") + ": list what the tool finds in this folder "
                                       "and tick what to process" + (f" (fills {opt})" if opt else ""))
        self.stages_lab.setText("Stages: " + " → ".join(self.tool.stages)
                                + ("    Review points: " + ", ".join(rp) if rp else ""))
        ex = self.tool.extra(cmd)
        self.other_desc.setVisible(ex is not None)
        if ex is not None:
            txt = ex.get("description") or ""
            if ex.get("outputs"):
                txt += f"  Results: {ex['outputs']}"
            if not self.tool.root_required(cmd):
                txt += "  (The folder is optional for this.)"
            self.other_desc.setText(txt.strip())
        if not self._restoring:
            self._remember()
        self._build_options(cmd)
        self._changed()

    def _cmd_words(self, cmd: str) -> str:
        """A command in words, for a greyed control's reason: "a whole run", "the stack stage on its own", or an
        extra command's title ("Plan a night")."""
        if cmd == "run":
            return "a whole run"
        ex = self.tool.extra(cmd) if self.tool else None
        if ex is not None:
            return f"“{ex.get('title') or cmd}”"
        return f"the {cmd} stage on its own"

    def _clear_options(self) -> None:
        set_applies(self.opt_group, True)
        while self.opt_form.rowCount():
            self.opt_form.removeRow(0)
        self._fields = []
        self._fields_cmd = None

    def _build_options(self, cmd: str) -> None:
        self._clear_options()
        self._fields_cmd = cmd
        specs = [o for o in self.tool.options.get(cmd, []) if not (set(o.flags) & MANAGED)]
        saved = self.app_settings.tool_state(self.tool.name).get("options", {}).get(cmd, {})
        for spec in specs:
            f = self._field(spec)
            self._fields.append(f)
            if spec.flag in saved:
                try:
                    f.set(saved[spec.flag])
                except (TypeError, ValueError):
                    pass
            label = QLabel(spec.label + (" *" if spec.required else "") + ":")
            label.setToolTip(spec.help)
            self.opt_form.addRow(label, f.widget)
        if not specs:
            self.opt_form.addRow("", muted("None for this command."))
            set_applies(self.opt_group, False, f"{tool_title(self.tool)} has no options of its own for "
                                               f"{self._cmd_words(cmd)}.")

    def _field(self, spec: OptionSpec) -> _OptionField:
        tip = spec.help + (f"\n({spec.flag} {spec.metavar or ''})" if spec.flag else "")
        if spec.kind == "switch":
            text = spec.help or spec.label
            cb = WrapCheckBox(text[:1].upper() + text[1:])         # the tool's help as a label: sentence case
            cb.setToolTip(spec.flag)
            cb.toggled.connect(self._changed)
            return _OptionField(spec, cb, lambda: True if cb.isChecked() else None,
                                lambda v: cb.setChecked(bool(v)))
        if spec.kind == "choice":
            box = relax_combo(QComboBox(), 12)
            box.addItem("(Tool default)", None)
            for c in spec.choices or []:
                box.addItem(c, c)
            box.setToolTip(tip)
            box.currentIndexChanged.connect(self._changed)

            def set_choice(v, b=box):
                i = b.findData(v)
                b.setCurrentIndex(i if i >= 0 else 0)
            return _OptionField(spec, box, lambda: box.currentData(), set_choice)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        le = QLineEdit()
        ph = spec.hint
        if spec.repeatable:
            ph += "   (several: separate with ;)"
        le.setPlaceholderText(ph.strip())
        le.setToolTip(tip)
        le.textChanged.connect(self._changed)
        h.addWidget(le, 1)
        if spec.kind in ("dir", "file"):
            bb = QPushButton("Browse…")       # its own width: at a fixed 32 px the padding left one dot
            bb.setToolTip("Choose a folder" if spec.kind == "dir" else "Choose a file")
            bb.clicked.connect(lambda _=False, e=le, s=spec: self._browse_for(e, s))
            h.addWidget(bb)

        def get(e=le, s=spec):
            t = e.text().strip()
            if not t:
                return None
            if s.repeatable:
                return [x.strip() for x in t.split(";") if x.strip()]
            return t

        def set_(v, e=le):
            e.setText("; ".join(v) if isinstance(v, list) else ("" if v is None else str(v)))
        return _OptionField(spec, w, get, set_)

    # ---------------------------------------------------------------- choose
    def choose_field(self) -> _OptionField | None:
        spec = choose_spec(self.tool, self.command())
        if spec is None:
            return None
        return next((f for f in self._fields if spec["option"] in f.spec.flags), None)

    def open_choose(self):
        """Open the Choose... dialog (not blocking); its OK fills the tool's --only option."""
        spec = choose_spec(self.tool, self.command())
        field = self.choose_field()
        if spec is None or field is None:
            return None
        root = self.root.text().strip() or self.library
        if not root or not Path(root).exists():
            QMessageBox.warning(self, "Choose what to process", "Choose a folder that exists first: type it, or "
                                "press Browse… or Whole library.")
            return None
        from .choose_dialog import ChooseDialog
        _, cfg, _, _ = self.config_provider(self.tool)
        cur = field.get()
        dlg = ChooseDialog(self.tool, spec, root, cfg, cur if isinstance(cur, list) else ([cur] if cur else []), self)

        def apply():
            if dlg.chosen is not None:
                field.set(dlg.chosen)
                self._changed()
        dlg.accepted.connect(apply)
        self.choose_dialog = dlg
        dlg.open()
        return dlg

    def _browse_for(self, le: QLineEdit, spec: OptionSpec) -> None:
        start = self.root.text().strip() or self.library
        if spec.kind == "dir":
            d = QFileDialog.getExistingDirectory(self, spec.label, start)
            if d:
                d = str(Path(d))
                le.setText(f"{le.text().strip()}; {d}" if spec.repeatable and le.text().strip() else d)
        else:
            f, _ = QFileDialog.getOpenFileName(self, spec.label, start)
            if f:
                le.setText(str(Path(f)))

    def _browse_root(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Folder to process", self.root.text().strip() or self.library)
        if d:
            self.root.setText(str(Path(d)))

    def _open_readme(self) -> None:
        if self.tool:
            self.readme_requested.emit(self.tool)       # read inside AstroProc (the Help tab)

    # ---------------------------------------------------------------- job
    def build_job(self) -> Job | None:
        if not self.tool or not self.tool.ok:
            return None
        cmd = self.command()
        options = {}
        for f in self._fields:
            v = f.get()
            if v not in (None, "", []):
                options[f.spec.flag] = v
        label, cfg, dirty, problems = self.config_provider(self.tool)
        ex = self.tool.extra(cmd)
        return Job(tool=self.tool.name, command=cmd, root=self.root.text().strip(),
                   title_of_command=(ex.get("title") or "") if ex else "",
                   start_stage=(self.start_box.currentText() or None) if cmd == "run" else None,
                   review=self.review_cb.isChecked() and self.review_cb.isEnabled() and cmd == "run",
                   overwrite=self.overwrite_cb.isChecked() and self.overwrite_cb.isEnabled(),
                   workers=self.workers.value() or None, options=options, extra=self.extra.text(),
                   gear_setup=(self.gear_box.currentData() or "auto") if self.tool.supports(cmd, "--gear-setup") else "",
                   site_name=(self.site_box.currentData() or "auto") if self.tool.supports(cmd, "--site-name") else "",
                   profile=label, config=cfg)

    def _changed(self, *_):
        if self._restoring or not self.tool or not self.tool.ok:
            return
        job = self.build_job()
        if job is None:
            return
        if job.start_stage == (self.tool.stages[0] if self.tool.stages else None):
            job.start_stage = None
        try:
            argv = self.tool.argv(build_args(job, self.tool, "<settings.json>" if job.config else None))
            self.cmd.setText(quote_cmd(argv))
        except (RuntimeError, ValueError) as e:
            self.cmd.setText(str(e))

    def _request(self, now: bool) -> None:
        if not self.library_gate():
            return
        job = self.build_job()
        if job is None:
            return
        if job.start_stage == (self.tool.stages[0] if self.tool.stages else None):
            job.start_stage = None
        need_root = self.tool.root_required(job.command)
        title = f"Run {tool_title(self.tool)}"
        if not job.root and need_root:
            QMessageBox.warning(self, title, "Choose the folder to process first: press Browse…, or Whole library.")
            return
        if job.root and not Path(job.root).exists():
            QMessageBox.warning(self, title, f"The folder to process doesn't exist:\n{job.root}\n\nChoose another with "
                                "Browse…, or press Whole library.")
            return
        missing = [f.spec.label for f in self._fields if f.spec.required and f.get() in (None, "", [])]
        if missing:
            QMessageBox.warning(self, title, f"Fill in {', '.join(missing)} under Tool options, then press "
                                f"{'Run now' if now else 'Add to queue'} again.")
            return
        _, _, _, problems = self.config_provider(self.tool)
        if problems:
            r = QMessageBox.question(self, title, "Some settings can't be used:\n\n" + "\n".join(problems)
                                     + "\n\nRun anyway (those settings keep their previous value)? To fix them, press "
                                     "No and see the Settings tab.")
            if r != QMessageBox.StandardButton.Yes:
                return
        if job.overwrite and QMessageBox.question(
                self, "Overwrite results", "Write into the newest existing results folder, replacing what's there?") \
                != QMessageBox.StandardButton.Yes:
            return
        self._remember()
        self.app_settings.save()
        self.run_requested.emit(job, now)

    # ---------------------------------------------------------------- remember choices per tool
    def remember(self) -> None:
        self._remember()

    def _remember(self) -> None:
        if not self.tool or not self.tool.ok:
            return
        st = self.app_settings.tool_state(self.tool.name)
        st["root"] = self.root.text().strip()
        st["start"] = self.start_box.currentText()
        st["review"] = self.review_cb.isChecked()
        st["one_stage"] = self.one_radio.isChecked()
        st["other"] = self.other_radio.isChecked()
        st["other_cmd"] = self.other_box.currentData()
        st["stage"] = self.stage_box.currentText()
        st["workers"] = self.workers.value()
        st["gear_setup"] = self.gear_box.currentData() or "auto"
        st["site_name"] = self.site_box.currentData() or "auto"
        st["extra"] = self.extra.text()
        if self._fields:
            opts = st.setdefault("options", {})
            cmd = self._fields_cmd or self.command()
            opts[cmd] = {f.spec.flag: f.get() for f in self._fields if f.get() not in (None, "", [])}

    def _restore(self) -> None:
        st = self.app_settings.tool_state(self.tool.name)
        self.root.setText(st.get("root") or self.library)
        i = self.start_box.findText(st.get("start", ""))
        self.start_box.setCurrentIndex(max(i, 0))
        self.review_cb.setChecked(st.get("review", True))
        j = self.stage_box.findText(st.get("stage", ""))
        self.stage_box.setCurrentIndex(max(j, 0))
        k = self.other_box.findData(st.get("other_cmd"))
        self.other_box.setCurrentIndex(max(k, 0))
        if st.get("other") and self.tool.extra_commands:
            self.other_radio.setChecked(True)
        else:
            (self.one_radio if st.get("one_stage") and self.tool.stage_commands else self.all_radio).setChecked(True)
        self.workers.setValue(int(st.get("workers") or 0))
        g = self.gear_box.findData(st.get("gear_setup") or "auto")
        self.gear_box.setCurrentIndex(max(g, 0))
        s = self.site_box.findData(st.get("site_name") or "auto")
        self.site_box.setCurrentIndex(max(s, 0))
        self.extra.setText(st.get("extra", ""))
        self.overwrite_cb.setChecked(False)
