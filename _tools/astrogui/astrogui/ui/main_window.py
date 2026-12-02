"""The main window: tool list, Run / Settings / Queue / Results / Planner / Gear / Site / Help tabs, progress and log."""
from __future__ import annotations

import os
import threading
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (QApplication, QLabel, QLayout, QListWidget, QListWidgetItem, QMainWindow,
                               QMessageBox, QSplitter, QToolBar, QVBoxLayout, QWidget)

from .. import __version__
from ..core.discovery import Tool, discover
from ..core.jobs import STATUS_PAUSED, Job
from ..core import bundle, gearlib, resultslink, sitelib
from ..core.paths import default_tools_dir, processed_dir
from ..core.state import AppSettings
from .app import restart_command
from .common import (DEFAULT_UI_SCALE, OPENED, ScrollTabs, breakable, clamp_ui_scale, fit_to_screen, muted,
                     open_path, show_in_folder, tool_list_text, tool_title, use_column_store)
from .dialogs import AppSettingsDialog, ask_for_library
from .doctor_dialog import DoctorDialog
from .gear_panel import GearPanel
from .help_panel import HelpPanel
from .planner_panel import PlannerPanel
from .progress_panel import ProgressPanel, result_folder
from .queue import QueueController
from .queue_panel import QueuePanel
from .results_panel import ResultsPanel
from .run_panel import RunPanel
from .settings_panel import SettingsPanel
from .site_panel import SitePanel


# The smallest the window can be dragged to. It is set explicitly and the layout is told not to
# raise it (below): before, whatever label had the longest text decided the window's minimum width, so
# the window grew by itself when a run finished (a long message in the progress panel) and could be
# wider than a monitor, spanning two and impossible to shrink (the window-size bugs came back).
MIN_WINDOW = (720, 460)



class MainWindow(QMainWindow):
    tools_loaded = Signal(object, bool)
    discovery_note = Signal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"AstroProc {__version__}")
        self.resize(1400, 900)          # cut down to the screen below (fit_to_screen)
        self.setMinimumSize(*MIN_WINDOW)
        if self.layout() is not None:
            self.layout().setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self._fitted_when_shown = False
        self.app_settings = AppSettings()
        use_column_store(self.app_settings)          # column widths are remembered here
        td = self.app_settings.get("tools_dir")
        self.tools_dir = Path(td) if td else default_tools_dir()
        gearlib.use_tools_dir(self.tools_dir)          # every tool run reads this gear file
        sitelib.use_tools_dir(self.tools_dir)          # ... and this site file
        # never assumed: results go to <library>\\_processed, so a guess would make a second _processed
        self.library = self.app_settings.get("library") or ""
        self.tools: dict[str, Tool] = {}
        self._loading = False
        self.queue = QueueController(self)
        self.doctor_dialog: DoctorDialog | None = None

        self._build_widgets()
        self._build_toolbar()
        self._connect_signals()
        # after a run: one click from the status bar to what it wrote
        self._last_results = ""
        self.results_link = QLabel()
        self.results_link.setTextFormat(Qt.TextFormat.RichText)
        self.results_link.linkActivated.connect(lambda _href: self._show_results(self._last_results))
        self.results_link.hide()
        self.statusBar().addPermanentWidget(self.results_link)
        self.statusBar().showMessage("Looking for tools …")
        last = next((j for j in reversed(self.queue.jobs) if j.started), None)
        if last:
            self.progress.show_job(last)
        self.load_tools(force=False)

    def _build_widgets(self):
        """The tabs and panels."""
        # -- widgets
        self.tool_list = QListWidget()
        self.tool_list.setIconSize(QSize(28, 28))
        self.tool_list.setSpacing(2)
        self.tool_list.setMinimumWidth(200)
        # a long title is shortened with "…" (full name in the tooltip), not scrolled sideways
        self.tool_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.tool_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tool_list.setWordWrap(False)
        self.tool_list.currentItemChanged.connect(self._tool_selected)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(4, 4, 4, 4)
        ll.addWidget(QLabel("<b>Processing tools</b>"))
        ll.addWidget(self.tool_list, 1)
        self.tools_note = muted()
        ll.addWidget(self.tools_note)

        self.settings_panel = SettingsPanel(self.app_settings)
        self.run_panel = RunPanel(self.app_settings, self.settings_panel.config_for)
        self.run_panel.summary_provider = self.settings_panel.summary
        self.queue_panel = QueuePanel(self.queue)
        self.results_panel = ResultsPanel()
        self.results_panel.tools_dir = self.tools_dir
        self.planner_panel = PlannerPanel(self.app_settings, self.settings_panel.config_for)
        self.gear_panel = GearPanel()
        self.site_panel = SitePanel()
        self.help_panel = HelpPanel()
        self.help_panel.set_tools(self.tools_dir, {})      # the suite's guides don't wait for the tools
        self.progress = ProgressPanel()

        self.tabs = ScrollTabs()
        self.tabs.addPanel(self.run_panel, "Run")
        self.tabs.addPanel(self.settings_panel, "Settings")
        self.tabs.addPanel(self.queue_panel, "Queue")
        self.tabs.addPanel(self.results_panel, "Results")
        self.tabs.addPanel(self.planner_panel, "Planner")
        self.tabs.addPanel(self.gear_panel, "Gear")
        self.tabs.addPanel(self.site_panel, "Site")
        self.tabs.addPanel(self.help_panel, "Help")
        self.tabs.currentChanged.connect(self._tab_changed)

        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.tabs)
        right.addWidget(self.progress)
        right.setSizes([560, 340])
        right.setCollapsible(0, False)
        right.setCollapsible(1, False)          # idle, the run panel is one line; never hidden entirely
        self._right = right
        self.progress.idle_changed.connect(self._progress_idle)
        self._progress_idle(self.progress.is_idle())
        main = QSplitter(Qt.Orientation.Horizontal)
        main.addWidget(left)
        main.addWidget(right)
        main.setSizes([260, 1140])
        self.setCentralWidget(main)

    def _build_toolbar(self):
        """The toolbar."""
        # -- toolbar
        tb = QToolBar("Main")
        tb.setMovable(False)
        self.addToolBar(tb)
        a = QAction("Reload tools", self)
        a.setToolTip("Ask every tool again what it can do (after you updated one)")
        a.triggered.connect(lambda: self.load_tools(force=True))
        tb.addAction(a)
        a = QAction("Open results folder", self)
        a.triggered.connect(lambda: open_path(processed_dir(Path(self.library)), self) if self.library else None)
        tb.addAction(a)
        a = QAction("AstroProc settings…", self)
        a.triggered.connect(self.open_settings)
        tb.addAction(a)
        a = QAction("Check setup", self)
        a.setToolTip("Check what runs depend on (environments, ASTAP, disk space, gear and site files, online "
                     "services) and see how to fix any problem")
        a.triggered.connect(lambda *_: self.check_setup())
        tb.addAction(a)
        self.check_action = a
        a = QAction("Help", self)
        a.setShortcut(QKeySequence("F1"))
        a.setToolTip("The user guide and every README, inside AstroProc (F1)")
        a.triggered.connect(lambda *_: self.show_help())
        tb.addAction(a)
        tb.addSeparator()
        self.lib_lab = QLabel()
        self.lib_lab.setObjectName("muted")
        tb.addWidget(self.lib_lab)
        self._show_library()

    def _connect_signals(self):
        """The panels' signals connected."""
        # -- connections
        self.tools_loaded.connect(self._on_tools)
        self.discovery_note.connect(self.statusBar().showMessage)
        self.run_panel.library_gate = self.ensure_library
        self.planner_panel.library_gate = self.ensure_library
        self.run_panel.run_requested.connect(self._run_requested)
        self.run_panel.setup_requested.connect(self._setup_requested)
        self.run_panel.readme_requested.connect(self.show_tool_readme)
        self.run_panel.edit_settings.connect(lambda: self.tabs.setCurrentWidget(self.settings_panel))
        self.settings_panel.changed.connect(lambda name: self.run_panel.refresh_settings_summary())
        self.settings_panel.changed.connect(self.planner_panel.settings_changed)
        self.planner_panel.run_requested.connect(self._run_requested)
        self.gear_panel.saved.connect(lambda _p: self.planner_panel.gear_changed())
        self.gear_panel.saved.connect(lambda _p: self._refresh_gear_choices())
        self.site_panel.saved.connect(lambda _p: self._refresh_site_choices())
        self.site_panel.saved.connect(lambda _p: self.planner_panel.gear_changed())   # the planner reads it again
        self.queue.job_started.connect(self._job_started)
        self.queue.job_event.connect(self._job_event)
        self.queue.job_text.connect(self._job_text)
        self.queue.job_finished.connect(self._job_finished)
        self.queue_panel.job_selected.connect(self._job_selected)
        self.progress.continue_requested.connect(self._continue)
        self.progress.cancel_requested.connect(self._cancel)
        self.progress.show_results.connect(self._show_results)
        self.progress.report_requested.connect(self.bug_report)
        self.queue_panel.report_requested.connect(self.bug_report)

        geo = self.app_settings.get("geometry")
        if geo:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
            except (TypeError, ValueError):
                pass
        fit_to_screen(self)             # never larger than the screen, never off every screen
        self._refresh_gear_choices()
        self._refresh_site_choices()


    def _progress_idle(self, idle: bool) -> None:
        """Give the tabs the room while no run is shown; when the first run shows, the panel gets 40 %."""
        try:
            sizes = [int(x) for x in self._right.sizes()]
        except TypeError:
            return
        if len(sizes) < 2:
            return
        total = max(sum(sizes), 1)
        if idle:
            self._right.setSizes([total, 0])           # the panel keeps its one line (its minimum)
        elif sizes[1] < total * 0.25:
            self._right.setSizes([int(total * 0.6), total - int(total * 0.6)])

    def showEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        super().showEvent(ev)
        if not self._fitted_when_shown:
            # before the first show Qt does not know the frame (title bar, borders) or where Windows
            # will put the window; fit again now that it does, so it never opens across two monitors
            self._fitted_when_shown = True
            QTimer.singleShot(0, lambda: fit_to_screen(self))

    # ---------------------------------------------------------------- tools
    def _show_library(self) -> None:
        self.lib_lab.setText(f"  Library: {self.library or '(not set)'}    Tools: {self.tools_dir}")
        top = resultslink.top_folder(self.tools_dir)
        self.run_panel.set_library(self.library, str(top) if top else "")
        self.planner_panel.set_library(self.library)
        if self.library:
            self.results_panel.set_root(processed_dir(Path(self.library)))
            self._update_results_link()

    def ensure_library(self) -> bool:
        """True once a photo library is chosen. With none, ask for it (first start, and before a run)."""
        if self.library:
            return True
        folder = ask_for_library(self, str(resultslink.top_folder(self.tools_dir) or Path.home()))
        if not folder:
            self.statusBar().showMessage("No photo library chosen: nothing can run until you choose one "
                                         "(AstroProc settings…).", 15000)
            return False
        self.library = str(Path(folder))
        self.app_settings.set("library", self.library)
        self.app_settings.save()
        self._show_library()
        return True

    def _update_results_link(self) -> None:
        """Keep the `Results` link at the top of the AstroProc folder pointing at this library's _processed."""
        top = resultslink.top_folder(self.tools_dir)
        if top and self.library:
            note = resultslink.ensure(top, processed_dir(Path(self.library)))
            if note:
                self.discovery_note.emit(note)

    def load_tools(self, force: bool = False) -> None:
        if self._loading:
            return
        self._loading = True
        self.statusBar().showMessage("Asking the tools what they can do …")
        overrides = dict(self.app_settings.get("python", {}) or {})
        tools_dir = self.tools_dir

        def work():
            try:
                tools = discover(tools_dir, overrides, force=force, progress=self.discovery_note.emit)
            except Exception as e:   # noqa: BLE001
                self.discovery_note.emit(f"Couldn't read the tools: {e}")
                tools = []
            self.tools_loaded.emit(tools, force)
        threading.Thread(target=work, daemon=True).start()

    def _on_tools(self, tools: list[Tool], forced: bool) -> None:
        try:
            self._fill_tools(tools, forced)
        finally:
            # only now: the list is filled and a tool is shown (ui_smoke.py waits on this flag);
            # cleared even after an error so that Reload tools keeps working
            self._loading = False

    def _fill_tools(self, tools: list[Tool], forced: bool) -> None:
        self.tools = {t.name: t for t in tools}
        self.queue.set_tools(self.tools)
        self.planner_panel.set_tools(self.tools, self.library)
        self.help_panel.set_tools(self.tools_dir, self.tools)
        want = self.app_settings.get("last_tool")
        cur = self.tool_list.currentItem()
        if cur is not None:
            want = cur.data(Qt.ItemDataRole.UserRole)
        self.tool_list.blockSignals(True)
        self.tool_list.clear()
        sel_row = 0
        for i, t in enumerate(tools):
            it = QListWidgetItem(tool_list_text(t))
            it.setData(Qt.ItemDataRole.UserRole, t.name)
            it.setToolTip(f"{tool_title(t)} ({t.name})\n\n{t.error or t.description}".strip())
            if not t.ok:
                it.setForeground(QColor("#ef9a9a"))
            self.tool_list.addItem(it)
            if t.name == want:
                sel_row = i
        self.tool_list.blockSignals(False)
        ok = sum(t.ok for t in tools)
        if not tools:
            self.tools_note.setText(f"No tools found in {breakable(str(self.tools_dir))}. Set the tools folder "
                                    f"in AstroProc settings (toolbar).")
        else:
            bad = len(tools) - ok
            self.tools_note.setText(f"{ok} of {len(tools)} tools ready"
                                    + (f"; {bad} need{'s' if bad == 1 else ''} attention (pick one to see why)"
                                       if bad else "") + ".")
        self.tools_note.setToolTip(f"Tools are read from {self.tools_dir}. After updating one, click Reload tools.")
        self.statusBar().showMessage("Tools reloaded" if forced else "Ready", 6000)
        if tools:
            self.tool_list.setCurrentRow(sel_row)

    def _tool_selected(self, item, _prev) -> None:
        if item is None:
            return
        tool = self.tools.get(item.data(Qt.ItemDataRole.UserRole))
        self.app_settings.set("last_tool", tool.name if tool else None)
        self.settings_panel.set_tool(tool)
        self.run_panel.set_tool(tool)
        self.run_panel.refresh_settings_summary()
        self._apply_settings_tab()

    def _apply_settings_tab(self) -> None:
        """Grey the Settings tab when the selected tool has none to edit. Never while it is showing: the tab
        then says why itself, and stays where you are."""
        item = self.tool_list.currentItem()
        tool = self.tools.get(item.data(Qt.ItemDataRole.UserRole)) if item is not None else None
        why = ""
        if tool is not None and not tool.ok:
            why = f"{tool_title(tool)} can't run yet, so its settings can't be read: see the Run tab."
        elif tool is not None and not tool.settings:
            why = f"{tool_title(tool)} has no settings to edit: its options are in the Run tab."
        i = self.tabs.indexOf(self.settings_panel)
        on = not why or self.tabs.currentWidget() is self.settings_panel
        self.tabs.setTabEnabled(i, on)
        self.tabs.setTabToolTip(i, why)

    def _refresh_site_choices(self) -> None:
        """The saved sites (Site tab) offered in the Run and Planner tabs."""
        try:
            mod = sitelib.load_module(self.tools_dir)
            data = mod.load_all(sitelib.site_file(self.tools_dir))
            names = [s["name"] for s in data["sites"] if s.get("name") and s.get("latitude") is not None]
            note = f"locked: {data['locked']}" if data.get("locked") else ""
        except sitelib.SiteUnavailable:
            names, note = [], "needs astrocore 0.39 in the tools folder"
        except ValueError as e:
            names, note = [], f"the site file can't be read: {e}"
        self.run_panel.set_sites(names, note)
        self.planner_panel.set_sites(names)

    def _refresh_gear_choices(self) -> None:
        """The gear setups (Gear tab) offered in the Run tab."""
        try:
            mod = gearlib.load_module(self.tools_dir)
            g = mod.load(gearlib.gear_file(self.tools_dir))
            names, note = [s["name"] for s in g.get("setups", [])], ""
        except gearlib.GearUnavailable:
            names, note = [], "needs astrocore 0.7 in the tools folder"
        except ValueError as e:
            names, note = [], f"the gear file can't be read: {e}"
        self.run_panel.set_gear_setups(names, note)

    def _tab_changed(self, idx: int) -> None:
        self._apply_settings_tab()
        if self.tabs.widget(idx) is self.results_panel and self.library:
            self.results_panel.set_root(processed_dir(Path(self.library)))
        if self.tabs.widget(idx) is self.run_panel:
            self.run_panel.refresh_settings_summary()
        if self.tabs.widget(idx) is self.planner_panel:
            self.planner_panel.activate()
        if self.tabs.widget(idx) is self.gear_panel:
            self.gear_panel.set_tools_dir(str(self.tools_dir), self.library)
        if self.tabs.widget(idx) is self.site_panel:
            self.site_panel.set_tools_dir(str(self.tools_dir))

    def show_help(self, rel: str | None = None) -> None:
        """Switch to the Help tab (at a document, if given)."""
        self.tabs.setCurrentWidget(self.help_panel)
        if rel:
            self.help_panel.show_rel(rel)

    def show_tool_readme(self, tool: Tool) -> None:
        self.tabs.setCurrentWidget(self.help_panel)
        self.help_panel.show_tool_readme(tool, self)

    def check_setup(self) -> None:
        """Open the setup check (one window; opening it again checks again)."""
        if self.doctor_dialog is None:
            self.doctor_dialog = DoctorDialog(
                lambda: (self.tools_dir, self.library, dict(self.app_settings.get("python", {}) or {})), self)
        d = self.doctor_dialog
        d.show()
        d.raise_()
        d.activateWindow()
        if not d.running:
            d.start()

    def bug_report(self, job: Job):
        """Zip this run for a bug report, show where it is and say what to check. Returns the bundle."""
        try:
            made = bundle.make_bundle(job, self.tools, self.tools_dir, self.library)
        except Exception as e:   # noqa: BLE001 - say why; a half-written zip is never left behind
            self.statusBar().showMessage(f"No bug report made: {e}", 0)
            self._tell("Bug report", f"The bug report could not be made:\n\n{type(e).__name__}: {e}",
                       QMessageBox.Icon.Warning)
            return None
        self.statusBar().showMessage(f"Bug report saved: {made.path}", 0)
        show_in_folder(made.path, self)
        notes = "".join(f"\n\nNote: {n}" for n in made.notes)
        self._tell("Bug report", f"Saved {made.path.name}\nin {made.path.parent}\n\nPaths, your name and your "
                   f"site were taken out. Look through it before you attach it to a GitHub issue: folder and file "
                   f"names inside your library are kept.{notes}", QMessageBox.Icon.Information)
        return made

    def _tell(self, title: str, text: str, icon) -> None:
        """A message that doesn't hold up the window (or a run's progress)."""
        box = QMessageBox(icon, title, text, QMessageBox.StandardButton.Ok, self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.open()
        self.message_box = box

    def open_settings(self) -> None:
        old_scale = clamp_ui_scale(self.app_settings.get("ui_scale", DEFAULT_UI_SCALE))
        dlg = AppSettingsDialog(self.library, str(self.tools_dir), sorted(self.tools),
                                dict(self.app_settings.get("python", {}) or {}), self, ui_scale=old_scale)
        if not dlg.exec():
            return
        new_scale = dlg.ui_scale()
        if new_scale != old_scale:
            self.app_settings.set("ui_scale", new_scale)
            self.app_settings.save()
            QTimer.singleShot(0, lambda: self._offer_restart(new_scale))
        lib, td, overrides = dlg.values()
        changed_tools = td != str(self.tools_dir) or overrides != (self.app_settings.get("python") or {})
        self.library = lib
        self.tools_dir = Path(td) if td else default_tools_dir()
        self.results_panel.tools_dir = self.tools_dir
        self.app_settings.set("library", lib)
        self.app_settings.set("tools_dir", td)
        self.app_settings.set("python", overrides)
        self.app_settings.save()
        self._show_library()
        gearlib.use_tools_dir(self.tools_dir)
        sitelib.use_tools_dir(self.tools_dir)
        self._refresh_gear_choices()
        self._refresh_site_choices()
        if self.tabs.currentWidget() is self.gear_panel:
            self.gear_panel.set_tools_dir(str(self.tools_dir), self.library)
        if self.tabs.currentWidget() is self.site_panel:
            self.site_panel.set_tools_dir(str(self.tools_dir))
        if changed_tools:
            self.load_tools(force=True)

    def _offer_restart(self, scale: int) -> None:
        """A new UI scale applies at the next start: offer to restart now (not while a run is going)."""
        if self.queue.running_job is not None:
            QMessageBox.information(self, "UI scale", f"The UI scale ({scale} %) applies the next time AstroProc "
                                    f"starts. A run is going, so AstroProc is not restarted now.")
            return
        r = QMessageBox.question(self, "UI scale", f"The UI scale ({scale} %) applies when AstroProc starts again."
                                 f"\n\nRestart AstroProc now?")
        if r != QMessageBox.StandardButton.Yes:
            return
        if not self.close():            # the Gear or Site tab has unsaved changes, and the user kept them open
            return
        from PySide6.QtCore import QProcess
        prog, args, cwd = restart_command()
        if os.environ.get("ASTROGUI_NO_OPEN"):         # tests: record, don't start anything
            OPENED.append(" ".join([prog, *args]))
        else:
            QProcess.startDetached(prog, args, cwd)
        QApplication.quit()

    # ---------------------------------------------------------------- runs
    def _run_requested(self, job: Job, now: bool) -> None:
        busy = self.queue.running_job is not None
        self.queue.add(job, front=now, start=now)
        if now and busy:
            self.statusBar().showMessage("Another run is going: this one starts when it's done "
                                         "(see the Queue tab).", 10000)
        elif not now:
            self.statusBar().showMessage(f"Queued: {job.describe()}. Start the queue in the Queue tab.", 10000)

    def _setup_requested(self, tool: Tool) -> None:
        if self.queue.running_job is not None:
            QMessageBox.information(self, "Set up environment", "Wait until the current run has finished.")
            return
        r = QMessageBox.question(
            self, "Set up environment",
            f"Create {tool.folder}\\.venv and install {tool.name}'s requirements.txt into it?\n\n"
            f"This needs internet and takes a few minutes. Afterwards {tool.name} always runs with its own .venv.")
        if r != QMessageBox.StandardButton.Yes:
            return
        job = Job(tool=tool.name, command="setup", root=str(tool.folder), title=f"{tool.name}: set up environment")
        self.queue.add(job, front=True, start=True)

    def _job_started(self, job: Job) -> None:
        self.run_panel.set_busy(True)
        tool = self.tools.get(job.tool)
        self.progress.show_job(job, self.queue.tracker(), tool.stages if tool else [])
        self.statusBar().showMessage(f"Running {job.describe()}")

    def _job_event(self, job: Job, ev: dict) -> None:
        if self.progress.job is job:
            self.progress.update_job()

    def _job_text(self, job: Job, text: str, err: bool) -> None:
        if self.progress.job is job:
            self.progress.append(text, err)

    def _job_finished(self, job: Job) -> None:
        self.run_panel.set_busy(self.queue.running_job is not None)
        if self.progress.job is job:
            self.progress.update_job()
        if job.command == "setup":
            self.load_tools(force=True)
        msg = {"done": "finished", STATUS_PAUSED: "paused for review", "failed": "failed",
               "nothing": "found nothing to process", "cancelled": "was cancelled"}.get(job.status, job.status)
        self.statusBar().showMessage(f"{job.describe()} {msg}", 0)
        QApplication.alert(self, 0)
        folder = result_folder(job) if job.status in ("done", STATUS_PAUSED) else None
        if folder:
            self._last_results = folder
            self.results_link.setText("<a href='results'>Show results</a>")
            self.results_link.setToolTip(folder)
            self.results_link.show()
        if self.library:
            self._update_results_link()      # the first run makes _processed
        if job.status == STATUS_PAUSED and self.progress.job is not job and self.queue.running_job is None:
            self.progress.show_job(job, None, self.tools[job.tool].stages if job.tool in self.tools else [])
        if self.tabs.currentWidget() is self.results_panel:
            self.results_panel.show_folder(self.results_panel.folder)

    def _job_selected(self, job: Job) -> None:
        live = self.queue.running_job is job
        tool = self.tools.get(job.tool)
        self.progress.show_job(job, self.queue.tracker() if live else None, tool.stages if tool else [])

    def _continue(self, job: Job, review) -> None:
        nxt = self.queue.continue_job(job, review=review, start=True)
        if nxt is None:
            QMessageBox.warning(self, "Continue", "This run can't be continued (no next stage known).")
            return
        if self.queue.running_job is not None and self.queue.running_job is not nxt:
            self.statusBar().showMessage("Queued to continue after the current run.", 10000)

    def _cancel(self) -> None:
        j = self.queue.running_job
        if j and QMessageBox.question(self, "Cancel", f"Stop {j.describe()} now?\n\nResults of the stage that "
                                      f"was running are incomplete.") == QMessageBox.StandardButton.Yes:
            self.queue.cancel_current()

    def _show_results(self, folder: str) -> None:
        self.tabs.setCurrentWidget(self.results_panel)
        self.results_panel.select_folder(folder)

    # ---------------------------------------------------------------- closing
    def closeEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        if not self.gear_panel.confirm_close() or not self.site_panel.confirm_close():
            ev.ignore()
            return
        j = self.queue.running_job
        if j:
            r = QMessageBox.question(self, "Quit", f"{j.describe()} is still running. Stop it and quit?")
            if r != QMessageBox.StandardButton.Yes:
                ev.ignore()
                return
        if self.doctor_dialog is not None:
            self.doctor_dialog.stop()
        self.run_panel.remember()
        self.app_settings.set("geometry", self.saveGeometry().toBase64().data().decode())
        self.app_settings.save()
        self.queue.shutdown()
        self.planner_panel.shutdown()
        self.results_panel.shutdown()
        ev.accept()
