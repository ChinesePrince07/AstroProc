"""The main window: tool list, Run / Settings / Queue / Results / Planner / Gear / Site / Help tabs, progress and log."""
from __future__ import annotations

import os
import threading
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFrame, QLabel, QLayout, QListWidget, QListWidgetItem, QMainWindow,
                               QMenu, QMessageBox, QScrollArea, QSplitter, QToolBar, QToolButton, QVBoxLayout,
                               QWidget)

from .. import __version__
from ..core.discovery import Tool, discover
from ..core import jobs as jobs_mod
from ..core.jobs import SETUP_ALL, STATUS_PAUSED, Job, offer_setup_all
from ..core import bundle, gearlib, resultslink, sitelib
from ..core import tour as tour_core
from ..core.paths import default_tools_dir, processed_dir, sub_dir, translocated
from ..core.state import AppSettings
from .app import restart_command
from . import look
from .common import (ATTENTION, DEFAULT_UI_SCALE, OPENED, EmptyOverlay, ScrollTabs, breakable, clamp_ui_scale, fit_to_screen, muted,
                     open_path, show_in_folder, tool_list_text, tool_title, use_column_store)
from .dialogs import AboutDialog, AppSettingsDialog, ask_for_library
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
from .tour import TourOverlay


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
        app_icon = look.app_icon()
        if app_icon is not None:
            self.setWindowIcon(app_icon)         # title bar, taskbar, Alt-Tab (app.py sets it for every window)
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
        self._setup_all_offered = False     # asked once per start (a release's first start)
        self.queue = QueueController(self)
        self.doctor_dialog: DoctorDialog | None = None
        self.tour: TourOverlay | None = None
        self._tour_pending = False          # the start asked for the tour when it's due (app.py)
        self._sample_jobs: set[str] = set()     # the tour's sample runs: their results open when they're done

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
        self.statusBar().showMessage("Looking for tools…")
        last = next((j for j in reversed(self.queue.jobs) if j.started), None)
        if last:
            self.progress.show_job(last)
        self.load_tools(force=False)

    def _build_widgets(self):
        """The tabs and panels."""
        # -- widgets
        self.tool_list = QListWidget()
        self.tool_list.setIconSize(QSize(32, 32))          # the tool icons span both lines of an entry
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
        self.tool_empty = EmptyOverlay(self.tool_list, "Finding tools…")      # until the tools have answered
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
        for panel, title, art in ((self.run_panel, "Run", "run"), (self.settings_panel, "Settings", "sliders"),
                                  (self.queue_panel, "Queue", "queue"), (self.results_panel, "Results", "results"),
                                  (self.planner_panel, "Planner", "frame"), (self.gear_panel, "Gear", "camera"),
                                  (self.site_panel, "Site", "site"), (self.help_panel, "Help", "book")):
            i = self.tabs.addPanel(panel, title)
            ic = look.icon(art)
            if ic is not None:
                self.tabs.setTabIcon(i, ic)
        self.tabs.currentChanged.connect(self._tab_changed)
        self._shortcuts()

        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(self.tabs)
        # The run panel scrolls when the window is short, instead of taking the room from the tabs: at the
        # minimum window a paused run left the tabs about 70 px (its banner, chips and log need more).
        self.progress_scroll = QScrollArea()
        self.progress_scroll.setWidgetResizable(True)
        self.progress_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.progress_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.progress_scroll.setWidget(self.progress)
        right.addWidget(self.progress_scroll)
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
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tb.setIconSize(QSize(18, 18))
        self.addToolBar(tb)

        def with_icon(action, art):
            ic = look.icon(art)
            if ic is not None:
                action.setIcon(ic)
            return action
        a = with_icon(QAction("Reload tools", self), "reload")
        a.setShortcut(QKeySequence("F5"))
        a.setToolTip("Ask every tool again what it can do, after you updated one (F5)")
        a.triggered.connect(lambda: self.load_tools(force=True))
        tb.addAction(a)
        a = with_icon(QAction("Open results folder", self), "folder")
        a.setToolTip("Open the photo library's _processed folder in your file manager")
        a.triggered.connect(lambda *_: self.open_results_folder())
        tb.addAction(a)
        a = with_icon(QAction("AstroProc settings…", self), "settings")
        a.setShortcut(QKeySequence("Ctrl+,"))
        a.setToolTip("The photo library, the tools folder, Python per tool and the UI scale (Ctrl+,)")
        a.triggered.connect(self.open_settings)
        tb.addAction(a)
        a = with_icon(QAction("Check setup", self), "doctor")
        a.setToolTip("Check what runs depend on (environments, ASTAP, disk space, gear and site files, online "
                     "services) and see how to fix any problem")
        a.triggered.connect(lambda *_: self.check_setup())
        tb.addAction(a)
        self.check_action = a
        a = with_icon(QAction("Help", self), "help")
        a.setShortcut(QKeySequence("F1"))
        a.setToolTip("The user guide and every README, inside AstroProc (F1). The arrow: About AstroProc.")
        a.triggered.connect(lambda *_: self.show_help())
        menu = QMenu(self)
        guide = with_icon(menu.addAction("User guide"), "book")
        guide.triggered.connect(lambda *_: self.show_help())
        tour = with_icon(menu.addAction("Take the tour"), "star")
        tour.setToolTip("A short walk around the window, ending with a run on the sample library")
        tour.triggered.connect(lambda *_: self.start_tour())
        self.tour_action = tour
        about = with_icon(menu.addAction("About AstroProc"), "info")
        about.triggered.connect(lambda *_: self.show_about())
        self.about_action = about
        a.setMenu(menu)
        tb.addAction(a)
        btn = tb.widgetForAction(a)
        if isinstance(btn, QToolButton):
            btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)      # click: Help; arrow: the menu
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
        self.run_panel.library_requested.connect(self.ensure_library)
        self.help_panel.tour_requested.connect(lambda: self.start_tour())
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
        self.progress.retry_requested.connect(lambda j: self.queue.retry(j, start=True))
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
        # idle, the panel is one line and must show whole; with a run it may scroll down to a few lines
        one_line = int(self.progress.sizeHint().height()) if idle else 0
        self.progress_scroll.setMinimumHeight(max(one_line, 0) if idle else min(140, int(total * 0.3)))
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
        else:
            self.results_panel.set_no_library()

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
        self.statusBar().showMessage("Asking the tools what they can do…")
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
        jobs_mod.TOOL_TITLES.clear()
        jobs_mod.TOOL_TITLES.update({t.name: tool_title(t) for t in tools})     # runs named as listed (set-up runs too)
        self.progress.input_hints = {t.name: (tool_title(t), ((t.info or {}).get("input") or {}).get("contains", "")
                                              .replace("\\", os.sep)) for t in tools}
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
            ic = look.tool_icon(t)
            it = QListWidgetItem(tool_list_text(t, glyph=ic is None))
            if ic is not None:
                it.setIcon(ic)
            it.setData(Qt.ItemDataRole.UserRole, t.name)
            it.setToolTip(f"{tool_title(t)} ({t.name})\n\n{t.error or t.description}".strip())
            if not t.ok:
                it.setForeground(QColor(ATTENTION))
            self.tool_list.addItem(it)
            if t.name == want:
                sel_row = i
        self.tool_list.blockSignals(False)
        ok = sum(t.ok for t in tools)
        self.tool_empty.set_text("" if tools else "No tools found")
        if not tools:
            self.tools_note.setText(f"No tools found in {breakable(str(self.tools_dir))}. Set the tools folder "
                                    f"in AstroProc settings (toolbar).")
            if translocated():
                self.tools_note.setText(
                    "macOS is running AstroProc from a protected copy, so it can't see the _tools folder beside it. "
                    "Quit AstroProc, run  xattr -dr com.apple.quarantine  on the AstroProc folder in Terminal "
                    "(see the README), then open AstroProc.app again.")
        else:
            bad = len(tools) - ok
            self.tools_note.setText(f"{ok} of {len(tools)} tools ready"
                                    + (f"; {bad} need{'s' if bad == 1 else ''} attention (pick one to see why)"
                                       if bad else "") + ".")
        self.tools_note.setToolTip(f"Tools are read from {self.tools_dir}. After updating one, click Reload tools.")
        self.statusBar().showMessage("Tools reloaded" if forced else "Ready", 6000)
        if tools:
            self.tool_list.setCurrentRow(sel_row)
        if not self._setup_all_offered:
            self._setup_all_offered = True
            if offer_setup_all(tools, self.tools_dir):
                QTimer.singleShot(0, self.offer_setup_all)
        if self._tour_pending:
            QTimer.singleShot(300, self._start_due_tour)        # after the set-up question, if there is one

    def offer_setup_all(self, ask: bool = True) -> bool:
        """A downloaded release starts with no tool set up: offer to set them all up at once, with the one-click
        setup (it installs uv and lets it download Python, so nothing has to be installed first). True when the
        set-up run was queued."""
        need = offer_setup_all(self.tools.values(), self.tools_dir)
        busy = any(j.command == SETUP_ALL and j.status in ("queued", "running") for j in self.queue.jobs)
        if not need or busy:
            return False
        if ask:
            names = ", ".join(tool_title(t) for t in need)
            r = QMessageBox.question(
                self, "Set up the tools",
                f"{len(need)} of {len(self.tools)} tools aren't set up yet ({names}).\n\nSet them all up now? Each "
                f"gets its own Python environment. This needs internet and takes a while: it downloads Python 3.13 "
                f"and the tools' packages, and the log shows how it goes. Nothing else on your "
                f"computer is changed, apart from a desktop shortcut to AstroProc.\n\nNot now: set up a tool later "
                f"with Set up environment… in its Run tab.")
            if r != QMessageBox.StandardButton.Yes:
                return False
        job = Job(tool=SETUP_ALL, command=SETUP_ALL, root=str(self.tools_dir))
        self.queue.add(job, front=True, start=True)
        return True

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

    def _shortcuts(self) -> None:
        """Keyboard: run or queue the Run tab's run from anywhere, and go to a tab (UI style guide: Keyboard)."""
        def key(seq, fn):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(fn)

        def press(btn):
            if btn.isEnabled() and btn.isVisible():
                btn.click()
        for seq in ("Ctrl+Return", "Ctrl+Enter"):
            key(seq, lambda: press(self.run_panel.run_btn))
        for seq in ("Ctrl+Shift+Return", "Ctrl+Shift+Enter"):
            key(seq, lambda: press(self.run_panel.queue_btn))
        for i in range(min(self.tabs.count(), 9)):
            key(f"Ctrl+{i + 1}", lambda i=i: self.tabs.setCurrentIndex(i))
            self.tabs.setTabToolTip(i, f"{self.tabs.tabText(i)} (Ctrl+{i + 1})")

    def open_results_folder(self) -> None:
        """The toolbar's Open results folder: says why when there is nothing to open (it did nothing)."""
        if not self.library:
            QMessageBox.information(self, "Open results folder",
                                    "No photo library is chosen yet. Choose it in AstroProc settings…, then this "
                                    "opens its results folder.")
            return
        folder = processed_dir(Path(self.library))
        if not folder.exists():
            QMessageBox.information(self, "Open results folder",
                                    f"No results yet: {folder} appears after the first run.")
            return
        open_path(folder, self)

    def show_about(self):
        """The About box: the icon, the version, each tool's version, the licence and the data credits."""
        dlg = AboutDialog(self.tools, self)
        dlg.help_requested.connect(self.show_help)
        dlg.show()
        return dlg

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
            self._tell("Make a bug report", f"The bug report could not be made: {e}\n\nCheck that there is room on "
                       f"the disk and that you can write to AstroProc's data folder (AstroProc settings… > Open "
                       f"AstroProc's data folder), then try again.", QMessageBox.Icon.Warning)
            return None
        self.statusBar().showMessage(f"Bug report saved: {made.path}", 0)
        show_in_folder(made.path, self)
        notes = "".join(f"\n\nNote: {n}" for n in made.notes)
        self._tell("Make a bug report", f"Saved {made.path.name}\nin {made.path.parent}\n\nPaths, your name and your "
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
                                dict(self.app_settings.get("python", {}) or {}), self, ui_scale=old_scale,
                                titles={n: tool_title(t) for n, t in self.tools.items()})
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
            QMessageBox.information(self, "Change the UI scale", f"The UI scale ({scale} %) applies the next time AstroProc "
                                    f"starts. A run is going, so AstroProc is not restarted now.")
            return
        r = QMessageBox.question(self, "Change the UI scale", f"The UI scale ({scale} %) applies when AstroProc starts again."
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
            QMessageBox.information(self, "Set up environment", "A run is going. Set up the environment when it has "
                                    "finished.")
            return
        r = QMessageBox.question(
            self, "Set up environment",
            f"Give {tool_title(tool)} its own Python environment and install what it needs?\n\nThis makes "
            f"{Path(tool.folder) / '.venv'}. It needs internet and takes a few minutes. Afterwards the tool always runs "
            f"with it.")
        if r != QMessageBox.StandardButton.Yes:
            return
        job = Job(tool=tool.name, command="setup", root=str(tool.folder))       # named by describe(): the title
        self.queue.add(job, front=True, start=True)

    def _job_started(self, job: Job) -> None:
        self.run_panel.set_busy(True)
        tool = self.tools.get(job.tool)
        self.progress.show_job(job, self.queue.tracker(), tool.stages if tool else [])
        self.statusBar().showMessage(f"Running {job.describe()}")

    def _job_event(self, job: Job, ev: dict) -> None:
        if self.progress.job is job:
            self.progress.update_job()

    def _job_text(self, job: Job, text: str, err: bool, n: int = 0) -> None:
        if self.progress.job is job:
            self.progress.append_live(text, err, n)

    def _job_finished(self, job: Job) -> None:
        self.run_panel.set_busy(self.queue.running_job is not None)
        if self.progress.job is job:
            self.progress.update_job()
        if job.command in ("setup", SETUP_ALL):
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
        if (job.id in self._sample_jobs or job.parent in self._sample_jobs) and folder and job.status == "done":
            self._sample_jobs.add(job.id)
            self._show_results(folder)          # the tour said the Results tab opens when it's done

    def _job_selected(self, job: Job) -> None:
        live = self.queue.running_job is job
        tool = self.tools.get(job.tool)
        self.progress.show_job(job, self.queue.tracker() if live else None, tool.stages if tool else [])

    def _continue(self, job: Job, review) -> None:
        nxt = self.queue.continue_job(job, review=review, start=True)
        if nxt is None:
            QMessageBox.warning(self, "Continue run", "This run can't be continued: it didn't say which stage comes next. Run it again from the Run tab instead.")
            return
        if self.queue.running_job is not None and self.queue.running_job is not nxt:
            self.statusBar().showMessage("Queued to continue after the current run.", 10000)

    def _cancel(self) -> None:
        j = self.queue.running_job
        if j and QMessageBox.question(self, "Cancel run", f"Stop “{j.describe()}” now?\n\nResults of the stage that "
                                      f"was running are incomplete.") == QMessageBox.StandardButton.Yes:
            self.queue.cancel_current()

    def _show_results(self, folder: str) -> None:
        self.tabs.setCurrentWidget(self.results_panel)
        own = next((p for p in Path(folder).parents if p.name == "_processed"), None)
        if own is not None and own != self.results_panel.root:      # another library's results (the sample's)
            self.results_panel.set_root(own)
        self.results_panel.select_folder(folder)

    # ---------------------------------------------------------------- the tour
    def request_tour_on_start(self) -> None:
        """At start (app.py): show the tour once the tools are known, if it is due (the first start, or new steps)."""
        self._tour_pending = True
        if self.tools and not self._loading:
            QTimer.singleShot(300, self._start_due_tour)

    def _start_due_tour(self) -> None:
        if not self._tour_pending:
            return
        if QApplication.activeModalWidget() is not None:       # the library or set-up question is still open
            QTimer.singleShot(500, self._start_due_tour)
            return
        self._tour_pending = False
        steps = tour_core.due_steps(tour_core.seen(self.app_settings))
        if steps:
            self.start_tour(steps)

    def start_tour(self, steps: list | None = None) -> TourOverlay | None:
        """The tour over the window (Take the tour, in the Help tab and the Help menu: every step). Returns it, or None if one is showing."""
        if self.tour is not None:
            return None
        tool = tour_core.sample_tool(self.tools)
        self.tour = TourOverlay(self, steps or list(tour_core.STEPS), self._tour_target, self._tour_enter,
                                sample_ok=self._sample_ready(), tool_title=tool_title(tool) if tool else "")
        self.tour.finished.connect(self._tour_finished)
        self.tour.start()
        return self.tour

    def _tour_target(self, target: str):
        """Where a tour step points: (widget, rect in it or None for all of it), or None."""
        if target == "tools":
            return self.tool_list.parentWidget(), None
        if target == "progress":
            return self.progress_scroll, None
        if target.startswith("tab:"):
            bar = self.tabs.tabBar()
            for i in range(self.tabs.count()):
                if self.tabs.tabText(i) == target[4:]:
                    return bar, bar.tabRect(i)
        return None

    def _tour_enter(self, step) -> None:
        """Show the tab a step talks about (the Run tab for the run panel and the tool list)."""
        title = step.target[4:] if step.target and step.target.startswith("tab:") else "Run"
        for i in range(self.tabs.count()):
            if self.tabs.tabText(i) == title:
                self.tabs.setCurrentIndex(i)

    def _tour_finished(self, how: str) -> None:
        self.tour = None
        tour_core.mark_seen(self.app_settings)
        self.tabs.setCurrentWidget(self.run_panel)
        if how == "sample":
            self.run_sample()

    def _sample_ready(self) -> tuple[bool, str]:
        """Whether the tour's sample run can start, and if not, why and what to do."""
        why = tour_core.sample_problem(self.tools_dir)
        if why:
            return False, why
        if tour_core.sample_tool(self.tools) is None:
            if any(j.command in ("setup", SETUP_ALL) and j.status in ("queued", "running") for j in self.queue.jobs):
                return False, ("The tools are being set up (see the Queue tab). When that's done, Take the tour in "
                               "the Help tab offers the sample again.")
            names = ", ".join(tool_title(t) for n in tour_core.SAMPLE_TOOLS if (t := self.tools.get(n)) is not None)
            return False, (f"None of the tools that can run the sample is set up yet ({names or 'none found'}). "
                           f"Set one up with Set up environment… in its Run tab, then take the tour again from "
                           f"Take the tour in the Help tab.")
        return True, ""

    def run_sample(self) -> Job | None:
        """The tour's sample run: the sample library copied into AstroProc's own folder, and a tool run on it with
        the sample's gear and site files. The user's library, gear and site are not touched. Returns the job."""
        ok, why = self._sample_ready()
        if not ok:
            QMessageBox.information(self, "Try the sample library", why)
            return None
        tool = tour_core.sample_tool(self.tools)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            lib = tour_core.prepare_sample(self.tools_dir, sub_dir("sample") / "library")
        except OSError as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Try the sample library", f"The sample library could not be copied: {e}\n\n"
                                f"Check that there is room on the disk, then try again from Take the tour in the Help tab.")
            return None
        QApplication.restoreOverrideCursor()
        job = Job(tool=tool.name, command="run", root=str(lib), env=tour_core.sample_env(self.tools_dir),
                  title=f"{tool_title(tool)} on the sample library")
        self._sample_jobs.add(job.id)
        busy = self.queue.running_job is not None
        self.queue.add(job, front=True, start=True)
        self.statusBar().showMessage("Another run is going: the sample starts when it's done (see the Queue tab)."
                                     if busy else f"Running {job.describe()}", 10000)
        return job

    # ---------------------------------------------------------------- closing
    def closeEvent(self, ev) -> None:  # noqa: N802 (Qt name)
        if not self.gear_panel.confirm_close() or not self.site_panel.confirm_close():
            ev.ignore()
            return
        j = self.queue.running_job
        if j:
            r = QMessageBox.question(self, "Quit AstroProc", f"“{j.describe()}” is still running. Stop it and quit?")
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
