# Changelog

AstroProc (the window, `_tools/astrogui`). Newest first.

## 1.4.6

- The window's guide is split in two. [The AstroProc window](README.md) is about using it, one section for each part of the window. [Developing the AstroProc window](DEVELOPING.md) says how tools are found and run, how the program is built, and what the tests check. The Help tab lists the new page, and each tool's "how it works" page beside its README. The tour's links open the section about the part of the window they show.

## 1.4.5

- The Help tab lists three new pages after the install guide: **Library folders** (how each tool finds your photos), **Troubleshooting** and the **Glossary**.

## 1.4.4

- The Help tab lists a new page, **Installing AstroProc**, after the README. The documents for contributors (the roadmap, the tool interface spec and the UI style guide) now come after the ones a user needs.

## 1.4.3

- The Run tab's **Workers** box now explains workers for the selected tool, using that tool's own `--workers` help. For planetproc, for example, a worker is one capture processed in parallel. Before, every tool showed deep-sky's stacking note. Tools that take no workers (solarproc, lunarproc) still grey it out and say why.

## 1.4.2

- When AstroProc can't load PySide6, its message now fits the system: it names setup.bat on Windows, setup.command on macOS and ./setup.sh on Linux. A downloaded program is told to download AstroProc again, and on Linux that it needs glibc 2.35 or newer. Before, every system was told to run `py -3.13 -m pip ...`, which exists only on Windows.

## 1.4.1

- Continue and the review text understand the new resume commands, which start with `python -m <tool>`, so a paused run's message still shows without its command line.

## 1.4.0

- **A first-run tour** ([#76](https://github.com/mayersjd/AstroProc/issues/76)). The first time AstroProc starts,
after the photo library and the set-up offer, a short tour dims the window and lights one part at a time: the tool
list, each tab and the run panel, each with a few plain sentences and a link to its page on the docs site.
**Next**, **Back** and **Skip tour** (or the arrow keys and Esc) move through it. Its last step offers **Try the
sample**: the bundled synthetic library is copied into AstroProc's own folder and Deep-sky processing runs on it
with the sample's gear and site files, so your photo library, gear and site are not touched; the Results tab opens
on what it made. **Take the tour**, in the Help tab and in the menu beside the toolbar's **Help**, shows it again
at any time, and an update that adds steps shows just those once. A run can now carry its own environment
variables (kept when it is run again or continued), which is how the sample run reads the sample's files.

## 1.3.0

- **Set up all tools**, for a downloaded release. The program carries its own Python, but the tools don't, and a
  new computer may have no Python at all. When the program starts and some tools have no environment yet, it
  offers to set them all up at once (once per start; **Not now** leaves it). The run goes through the queue and
  its log, using the one-click setup beside the tools folder (`setup.bat`, `setup.sh`), which installs uv and lets
  it download Python 3.13 when they are missing. It keeps the program as it is (no build) and adds the desktop
  shortcut to it.
- **Set up environment…** for one tool uses the same one-click setup when it is there, so it works without a
  Python on the computer and gives the tool the same Python 3.13 environment the one-click setup does. Without it
  (a copy with no `setup.bat`/`setup.sh`), it works as before with the computer's Python and pip.
- A set-up run that doesn't finish is shown as failed (it showed "found nothing to process").
- macOS: when the system runs a downloaded `AstroProc.app` from a protected copy (App Translocation, which hides
  the `_tools` folder beside it), the tool list says so and how to fix it.
- Setup: `setup_all.py --keep-exe` keeps the program that is already there: no build, and no `.venv` for
  astrogui, which only building and running from source need.
- **Sample data for every tool.** eclipseproc, cometproc and astroplan now have samples like the others: a
  synthetic total eclipse (54 raw files, a camera clock 83 s fast), the real comet NEOWISE on its real sky
  (JPL Horizons and Gaia, kept in a small file so the library builds offline), and a sample astroplan profile.
  `_tools/sample_data` builds them, `run_samples.py` runs all seven tools on them, and the user guide shows the
  results. The library is now about 22 MB. Making them found a bug in eclipseproc, fixed in its 1.0.1.

## 1.2.0

- UI polish: pictures in the app icon's style, and the window's rough edges.
  - **Icons.** Each tool has its own round badge in the tool list (32 px, beside both lines), the Run tab's
    title and the Help list, in place of the emoji (which looked different on every system, and 🪐 was missing
    from older fonts); a tool that can't run gets an amber "!" badge. The toolbar, the main tabs, the Gear tabs,
    the Planner's tabs and the queue's statuses have small icons; the ▲ ▼ ◀ ▶ buttons and the ★ ✔ ⚠ marks are
    drawn icons now. Pictures are in `astrogui/ui/art` (see its README), loaded by `ui/look.py`; a missing one
    falls back to the old character.
  - **The window has the app icon** (title bar, taskbar, Alt-Tab) also when AstroProc runs from its `.venv`, and
    on Linux the window is tied to the menu entry (`astroproc.desktop`, `StartupWMClass=AstroProc`).
  - **Empty views say what to do**: an empty queue, the Results tab before the first run (no more tree showing
    only "/"), an empty Gear list; the tool list says "Finding tools…" while it waits.
  - **About AstroProc** (the Help button's menu): the icon, the version, each tool's version, the licence, links
    to the user guide and the data credits.
  - The selection and the main button take the icon's indigo; links its periwinkle.
  - The Run tab shows two lines of a tool's description with More…, so the form starts higher.
  - The Gear tab's "Telescopes and lenses" tab is "Optics" (the full name in its tooltip), so the tabs fit.
  - A long setting value (a list of targets) shows from its start, all of it in its tooltip.
- **Fix**: Check setup opened about 200 px wide (a dialog with a parent starts at 100 x 30, which the fit to the
  screen kept); it opens at 900 x 640.
- **Fix**: AstroProc settings squeezed its "Python per tool" rows (text cut off) once there were seven tools; the
  dialog is as tall as its contents.
- **Fix**: the Planner's picture panes lost their hint ("… appears here") and stayed blank when there was no
  picture.
- A UI style guide for anyone changing the window: `_tools/docs/UI-STYLE-GUIDE.md` (also in the Help tab):
  colours, text, layout helpers, icons, empty states and a checklist.
- Second pass of the polish (the GUI audit of 4 December), brought in line with the style guide:
  - **Running.** Each log line shows once (the live output no longer repeats what the log file already had).
    A paused or stopped run shown from its log has its stage chips right. The review message says what to
    check without the tool's command line or another tool's file names. A failed run has a red message that
    says what failed and what to do, with **Run again**. The bar takes the run's status colour. In a short
    window the run panel scrolls and the tabs keep their room.
  - **Words, not command-line names.** Option labels are in sentence case ("Output folder"), with placeholders
    taken from the help. Settings show readable names with units ("Maximum gap (s)"), Yes/No defaults and the
    key in the tooltip; a filter that matches nothing says so. Runs in the queue are named by the tool's title,
    and a continued run is one row with its paused part folded under it. The settings file in a tool's folder
    is "Tool folder settings". Gear choices are words ("Filter wheel", "DSLR") and counts agree with their
    number.
  - **Results**: the summary says whether it covers one run, a target or everything so far; Latest runs are two
    short lines; picture captions are file names. **Planner**: the status line drops the tool's prefix and is
    coloured for warnings; the eclipse list says once that it is offline. **Gear**: the Folders tab has an
    empty state.
  - **Keyboard**: Ctrl+Enter runs, Ctrl+Shift+Enter queues, Ctrl+1 to Ctrl+8 change tabs, F5 reloads the tools,
    Ctrl+, opens AstroProc settings. Icon-only buttons have names a screen reader can say. Enter in Choose…'s
    filter goes to the list instead of closing the dialog. Help's headings are no longer greyed.
  - Open results folder with no library (or no results yet) says why. Message boxes have titles and curly
    quotes; Browse… buttons show their word. Check setup groups pytest's warnings into one line.
  - The style guide gains progress, logs, charts, names, numbers, tool text, message boxes and keyboard
    sections; colours in the code all come from it (checked by `tests/look_check.py`).
- Third pass (the GUI audit's re-check): every earlier fix verified, and what it found fixed.
  - **Fix: Run again** (the failed run's banner, the Queue) dropped the run's gear setup, site and gear
    confirmation, so a failed run was run again with Auto gear and the usual site. It now repeats every choice
    (`Job.again()`).
  - **Fix: Clear finished** also removed runs paused for review, which then couldn't be continued. They stay.
  - **Fix: Import…** in the Settings tab replaced a saved profile of the same name without asking. It asks, as
    Save as… does.
  - **Fix**: with no photo library chosen, the Planner kept its orbit lists in the planning tool's own folder;
    they go in AstroProc's data folder until there is a library.
  - Pause messages lose their command line however the tool words it ("continue with: …" in every gear check
    and in cometproc's reviews), and keep what comes after it (deepskyproc's calibration check). A gear check
    says what **Continue** does.
  - A run that found nothing to process says where it looked, what the tool looks for and what to do. A
    cancelled run's stage chip says "Cancelled here" (it stayed blue). The exit code is in a tooltip.
  - The first start without a library: the Run tab says so with **Choose library…**; Results says so instead of
    showing the disk's root folder, and greys what needs a library.
  - Tool descriptions end at a sentence or a clause break, not mid-phrase ("…then per…"); the blank band under
    the Folder row is gone. Option placeholders say what the option is for (not "ID"); "ISO", "Filter ND",
    "F-ratio", "Results folder".
  - Settings: a value that won't parse is said in words in the tab ("Stack: Sigma: expected a number"), messages
    name settings that way, the selected setting's whole description shows under the list (a long About was
    cut), a list reads "natural, eye".
  - Gear: Save is greyed while there are problems to fix, Revert and Folders' Remove say why they are greyed,
    "×" in sizes. Planner: a long warning no longer pushes the buttons onto a new line, "85 %", "2 × 1",
    "Site: Auto (your usual site)" as in the Run tab, an empty Eclipses list says what to do, Plan the selected
    target is greyed until one is selected. Planner and set-up runs are named by the tool's title.
  - AstroProc settings: no Windows-only examples on other systems, tools by title, and a folder that doesn't
    exist is said before OK takes it. Check setup no longer counts missing pytest (only the tests use it) as a
    warning. Optics history, the picture viewer and many buttons got tooltips, greyed reasons and the right
    units; form labels end with a colon everywhere; message boxes say what you were doing.
- `AstroProc --selftest` also checks that the pictures were bundled and draw. New checks `tests/look_check.py`
  (also: no colour written as a hex outside `common.py`) and `tests/audit_check.py`.
  Run setup again after the update so the program is rebuilt.

## 1.1.1

- The icon reads better at small sizes: the aperture blades are pale periwinkle round a near-black
  opening (they were mid-blues close to the opening's own colour, so at 16-32 px the lens blurred into one blue
  disc), the inner violet ring is gone, and the blade gaps and the opening are larger. Same on Windows, macOS
  and Linux. Run setup again after the update so the program is rebuilt with it. `icons/`.

## 1.1.0

- AstroProc has an icon: a telescope aperture with an "AP" badge, in navy, violet and gold. It is built
  into `AstroProc.exe` (Windows) and `AstroProc.app` (macOS, on a rounded-square tile); on Linux setup installs
  it into your icon theme (`~/.local/share/icons/hicolor`) and the application-menu entry uses it; the Windows
  desktop shortcut uses it too when it points at the launcher script. At 16 and 20 px the badge is left off
  (it can't be read). A changed icon counts as a change to AstroProc, so run setup again after the update and
  the program is rebuilt with it. `icons/` (new, with its README), `astrogui.spec`, `build_exe.py`,
  `setup_all.py`; `tests/exe_check.py`, `tests/launcher_check.py`.

## 1.0.1

- **Fix**: tzdata is a requirement, so the optics history follows a named site zone on Windows.

## 1.0.0

- **1.0**: The first public release.. Nothing on screen changes.

## 0.29.5

- The Help tab no longer lists the completed roadmap (`ROADMAP-DONE.md` stays with the project's archive, not the public repository); the build no longer bundles it.

## 0.29.4

- The version history moved here from the README's *Changes* section.

## 0.29.3

- The Run panel's and the main window's set-up split into `_build_*` methods; nothing on screen
  changes.

## 0.29.2

- The mouse wheel really does leave a drop-down or number box alone when the pointer is only over it (bug;
  the 0.15.3 fix did not work with a real mouse, because Qt focused the field on the wheel turn before the check).
  Click into a field, or Tab to it, to change it with the wheel. `ui/common.py`; `tests/wheel_check.py`. Run setup
  again after the update so the program is rebuilt.

## 0.29.1

- The Framing view's picture fits the window (bug). With many setups, the readouts and warnings under the
  controls made the whole view taller than the window, so a large picture ran off the bottom of the screen. The
  controls now scroll on their own, and the Planner tab takes the window's height whenever its contents can be
  that small. `ui/planner_panel.py`; `tests/framing_resize_check.py`. Run setup again after the update so the
  program is rebuilt.

## 0.29.0

- **Optics history** in the Results tab (roadmap *Optics and sky history across nights*): a chart per
  gear setup of its nights' star size, elongation, star count, sky level, target altitude and Moon, from the
  library's `_processed\_calibration\optics_history.csv` (deepskyproc 0.23 and cometproc 0.25 write it), with
  astrocore's drift findings above it. AstroProc reads the CSV through the tools folder's own
  `astrocore/astrocore/history.py` (`core/historylib.py`, as the gear and site files), so it needs astrocore
  0.47. `ui/history_dialog.py`; `tests/history_check.py`. Run setup again after the update so the program is
  rebuilt with the button.

## 0.28.0

- What doesn't apply to the selection is **greyed with a reason on hover** instead of hidden or left
  looking usable: the Run tab's options a command doesn't take, the whole form of a tool that can't
  run, **Run now** and **Set up environment…** while a run goes, the Settings tab and its buttons, **Lock to this
  camera** and the filter wheel list in the Gear tab, and the Planner views and buttons that need a site or a
  target. `ui/common.set_applies`; `tests/grey_check.py`.

## 0.27.0

- A **Bug report** button beside the run's log and in the Queue tab zips the run's
  log, job, settings, `report.json` files and the versions, with paths, user and computer names and the
  observing site taken out. `core/bundle.py`, `core/scrub.py`; `tests/bundle_check.py`. Run setup
  again after the update so the program is rebuilt with the button.

## 0.26.1

- The roadmap is two documents: `ROADMAP.md` for what is still open and
  `ROADMAP-DONE.md` for what is done, both in the Help tab.

## 0.26.0

- **Check setup**: a toolbar button and `_tools/doctor.py` (`doctor.bat`, `doctor.sh`)
  check each tool's environment, ASTAP, disk space, the gear and site files and the online services, and
  name the fix for each problem. `core/doctor.py`, `ui/doctor_dialog.py`; `tests/doctor_check.py`. Run
  setup again after the update so the program is rebuilt with the button. PySide6 6.12.0 is no longer
  installed on Python before 3.12: it loses references to `True` and `None` there, and Python crashes.

## 0.25.0

- One `_processed` folder. AstroProc no longer assumes the folder holding `_tools` is the photo library: the first start asks for the library, and nothing runs or is saved from the Planner until one is chosen (the AstroProc folder can still be chosen). The Run tab's remembered folders follow a change of library, and a remembered AstroProc folder becomes the chosen library, so a later run can't write a second `_processed` there. Existing results are not moved. `ui/main_window.py`, `ui/run_panel.py`, `ui/dialogs.py`; `tests/library_check.py`.

## 0.24.1

- Long words no longer set a label's minimum width. On Windows the
  window's contents still asked for 1156 to 1312 px against its 720 px minimum: Windows' text is about twice as
  wide as the Linux test machine's, so a word-wrapped label's longest word (a tools path, a path in the review
  banner) was 450 to 530 px. New `WrapLabel` (`ui/common.py`): a word-wrapped label that allows a line break
  inside any unbroken run of more than 24 characters (`allow_breaks`), so it asks for a dozen characters at
  most; `muted()`, `empty_state()`, the tools note and the review banner use it, and `breakable()` shares the
  rule. `tests/fit_check.py` now runs its whole sequence a second time with the text twice the size (it fails
  without this change). Nothing else about the window changes.

## 0.24.0

- A polish pass over the whole window. Rows of buttons wrap onto a second line instead of
  making the tab wider than the window (every tab now fits at the smallest window size, no sideways scrolling);
  long paths wrap or are shortened with "…"; long drop-downs and tick boxes no longer widen a tab. The run panel
  under the tabs is one line and a hint until a run is shown, then takes 40 % of the height. Each tool is listed
  once with one name, a tool that can't run says what to do, and empty views say why. One base text size on
  every system, and **UI scale** in AstroProc settings (80 to 200 %), applied when AstroProc starts again (it
  offers to restart). `ui/common.py` (`FlowLayout`, `WrapCheckBox`, `apply_ui_scale`), every panel;
  `tests/polish_check.py`.

## 0.23.0

- Setup builds the AstroProc program and rebuilds it after an update. `setup.bat`, `setup.command` and `setup.sh` now build AstroProc with PyInstaller into `AstroProc.exe` (Windows), `AstroProc.app` (macOS) or `AstroProc` (Linux) at the top of the AstroProc folder, instead of leaving an `AstroProc.bat` / `.command` / `.sh` launcher; the desktop shortcut and the Linux menu entry point at it; and running setup again after an update builds it again only if AstroProc itself changed (`build_exe.py` keeps a record of what it was built from). `--rebuild-exe` forces a build, `--no-exe` skips it; if the build fails setup leaves the launcher script, as before. A built AstroProc finds `_tools` beside itself and inside a macOS `.app`; `AstroProc --selftest` checks that a new build starts. `build_exe.py` (new), `astrogui.spec` (a macOS bundle), `selftest.py`, `core/paths.py` (`frozen_tool_dirs`), `setup_all.py`; `build_exe.bat` now just runs setup for this tool; `tests/exe_check.py`, `tests/launcher_check.py`; a manual `Build AstroProc` workflow builds and checks the program on Windows, macOS and Linux.

## 0.21.0

- A warning's items are sub-bullets under it (astrocore 0.41). A tool can now give a warning its separate points (the old settings it ignores, say) as a list instead of one comma-joined sentence; the log shows each on a line of its own, one level in, and the warning still counts once. Also fixed: a run's log shown again (clicking it in the Queue tab, or after the run) left out every line made from the tools' events (stages, warnings, the pause), because the log file keeps those events only as raw lines; they are now built again from them. `core/jobs.py`, `ui/progress_panel.py`; `tests/log_check.py`.

## 0.20.0

- Warnings in the log are easy to read. Each warning is a bullet in the warning colour on a line of its own, with a hanging indent and a little space around it, instead of a plain amber line that blended into its neighbours; the `WARNING:` prefix is dropped from the window (the log file keeps it). The log wraps at the window's edge, so a long warning or path no longer runs off to the right. The log is now a read-only rich-text box (Qt's plain-text box ignores indents and spacing); the colours, fonts and the 20,000-line limit are as before. `ui/progress_panel.py`; `tests/log_check.py` and the test Qt stand-in.

## 0.19.1

- Setup installs pytest (item 2 of the pre-release list). The first full `run_all_tests.bat` on Windows skipped the pytest steps of astrocore, cometproc, astroplan, `sample_data` and the unit tests of solarproc and lunarproc ("not run": no `.venv` had pytest) and crashed two planetproc tests on `import pytest`. `setup_all.py` now installs `pytest` into every tool's `.venv` except astrogui's; `--no-tests` skips it. Three checks that only failed on Windows are fixed: `core_check` (no longer assumes numpy and OpenCV are in the running Python) and `launcher_check` (the executable bit and the `.desktop` quoting are checked on Linux and macOS only). `fit_check` now lists the widest widgets when the contents are wider than the window's minimum; its Windows-only failures are still open. `setup_all.py`; tests.

## 0.19.0

- The Framing picture follows the window (item 17 of the pre-release list). The sky-image pictures in the Planner tab (`ImageView`) take whatever room the layout gives them, in any window size, and keep their aspect ratio; a drawn picture no longer holds the window open at its size. In the Framing view the controls and the pictures sit in a splitter: drag the handle between them to give the picture more or less room (the controls keep 240 to 520 px). `ui/planner_panel.py`; `tests/framing_resize_check.py`.

## 0.18.0

- Adjustable columns (item 15 of the pre-release list). Every column of the Settings tree, Queue, Planner tables, Gear folder assignments and the choose-items dialog can be dragged to any width by its header edge (double-click the edge to fit the column to its contents); the last column takes the room that is left; the widths are remembered between runs (`columns` in `settings.json`). `ui/common.py` `adjustable_columns`; `tests/columns_check.py`.

## 0.17.0

- Outputs are easier to find (item 12 of the pre-release list). The Results tab gains a **Latest runs** list across all tools and a **This run produced** summary (`core/runs.py`); a **Show results** link in the status bar when a run ends; a **`Results` link** at the top of the AstroProc folder to `<library>\_processed` (`core/resultslink.py`), kept up to date when the Photo library setting changes. `tests/results_check.py`.

## 0.16.0

- The repository is one AstroProc folder: the tools are in its `_tools` subfolder, the one-click setup, README and community files at the top (item 11 of the pre-release list). The launcher setup leaves and the desktop/menu shortcut are at the top of the AstroProc folder and start `_tools/astrogui`; the Help tab reads the README, CONTRIBUTING and DATA-CREDITS from the folder above `_tools` (and `AstroProc.exe` bundles them in the same shape); the setup hint names the AstroProc folder. `tests/help_check.py` and `tests/launcher_check.py` check the new places.

## 0.15.4

- The log no longer goes blank when a running job is shown again (clicking it in the Queue tab); its lines are read back from the run's log file and new lines carry on (item 5 of the pre-release list). New check: `tests/log_check.py`.

## 0.15.3

- The mouse wheel scrolls the page when the pointer is over a drop-down, number box or slider, instead of changing it; a field you have clicked into still takes the wheel. New check: `tests/wheel_check.py`.

## 0.13.0

- The **Site** tab holds several named sites (list, *Add site*, *Remove site*, ▲/▼ to reorder, *Lock to this site*; astrocore 0.38). New checks in `tests/site_check.py`.

## 0.15.2

- The Planner tab's Framing view shows a moving bar and the seconds so far under **Frame** while a framing is made, and greys the button until it is back. The first look at a field downloads its sky image, which can take up to a minute when CDS is down.

## 0.15.1

- The Planner tab's Framing note names the service that cut out the sky image (CDS's hips2fits, or NASA's SkyView when CDS gives none; astroplan 0.9.0).

## 0.15.0

- The Gear tab edits **filters**: a Filters tab (built-in list, custom), a setup's *Filters in the light path* and *Filter wheel* lists (a filter is in one or the other), solar filters also in Å, and the ADC, filter wheel and extension as accessory types. Renaming or removing a filter keeps the setups right. New checks in `tests/gear_check.py`.

## 0.14.0

- A **Site** dropdown in the Run tab and the Planner tab picks one of your saved sites for that run (`--site-name`; astrocore 0.39). Auto keeps the lock / GPS-match / first-site rules; a picked site wins over the lock for that run only.

## 0.12.1

- Unused code removed: `jobs.open_command`, `live.library_path`, `common.hline`. Nothing a user sees changes.

## 0.12.0

- The Gear tab's *Camera's default* is now **Lock to this camera** (a setup shows "(locked)" in the
  list). Leave setups unlocked and the tools match each capture themselves; lock one to force it. Gear
  files with the old `default` key open as before and are rewritten with `locked` on Save.

## 0.11.1

- A setup **chosen by the image scale** shows as such in the Results tab's gear
  details, with the measured scale and the runner-up, or, when the scale couldn't choose, the
  setups it chose between and their scales; both say how to settle it for good (a folder or a
  camera default in the Gear tab). The Gear tab's *Camera's default* explains what happens without one.

## 0.11.0

- A **Help** tab (F1 or the toolbar's *Help*): the user guide, the READMEs,
  the interface spec, the roadmap and each tool's README and changelog, read inside the window
  (`ui/help_panel.py`, `core/helpdocs.py`). Pictures and tables are drawn, links between documents
  open in the reader, Back/Forward, Find in the page. The Run tab's **README** button now opens the
  tool's README there, not in the system's default program. `AstroProc.exe` carries the suite's guides
  (`astrogui.spec`), and a copy in the tools folder wins. `tests/help_check.py` (the lists and
  links) and `window_check.py` (real Qt: pictures, tables, links, Back, Find, the README button).
  Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.10.0

- A **Framing** view in the Planner tab (with astroplan 0.7.0): a target over a
  colour sky image with every gear setup's field, the camera angle on a slider, mosaic panels and
  overlap, the sky survey, the chosen setup as its camera sees it, the readouts and the panels'
  centres; *Frame this target* in the Target view opens it, and *Save to library* queues
  `astroplan frame`. `tests/planner_check.py` drives it. Rebuild `AstroProc.exe` (`build_exe.bat`)
  to get it.

## 0.9.0

- The **Site** tab (`ui/site_panel.py`, `core/sitelib.py`) edits the shared site file
  (`astro_site.json`, astrocore 0.27's `astrocore.site`), and every tool run is told where it is
  (`ASTRO_SITE`). The Planner's "set your site" note points to it. New check: `tests/site_check.py`.
  Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.8.1

- The window no longer resizes itself or opens across two monitors (the 0.7.1 fix for the window's size
  did not hold). Cause: the progress panel under the tabs was not in a scroll area, and any long text in
  it (a run's message or error, the session paths, the review banner, one chip per stage) set the whole
  window's minimum width, so a finished run could make the window 1500 px wide; that size was saved and
  restored at the next start. Now the minimum size is fixed and the layout cannot raise it, long text
  in the progress panel is shortened with "…" (the full text is in the tooltip), the stage chips scroll
  sideways, a long path in the review banner wraps, and the window is fitted to the screen again once it
  is shown. `tests/fit_check.py` and `tests/window_check.py` check that the window keeps its size through
  a failed run with long text, a review pause, a finish and every tab. Rebuild `AstroProc.exe`
  (`build_exe.bat`) to get it.

## 0.8.0

- Arrows in the Gear tab to reorder the setups. The order is kept in the gear file and
  is the order of the pick lists in the Run tab and the Planner. Rebuild `AstroProc.exe` (`build_exe.bat`)
  to get it.

## 0.7.1

- Fixes for the window being too large and tabs that didn't scroll. The window is cut down to the screen's usable area when it
  opens, and a saved size or position from a bigger or unplugged monitor is no longer trusted (the
  window comes back onto a screen). Each tab sits in a scroll area, so a tab that needs more room
  scrolls instead of clipping its text or forcing the window past the screen. New check:
  `tests/fit_check.py`. Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.7.0

- **AstroGUI is now AstroProc**, the name of the repository and the suite. The window,
  `AstroProc.exe` and these docs use the new name. The `astrogui\` folder and Python package keep
  their names. The first start copies `%APPDATA%\AstroGUI` (settings, profiles, queue, run logs) to
  `%APPDATA%\AstroProc` and leaves the old folder alone. Rebuild with `build_exe.bat`; the old
  `AstroGUI.exe` in `_tools\` can then be deleted by hand.
- With lunarproc 0.1: lunarproc shows with the Moon icon (category `lunar`, ready since solarproc's). Nothing else was
  needed: it is found, run, chosen from (its colour sets are items of kind `colour` in the Choose
  dialog) and browsed like the other tools, and its gear record shows in the Results tab
  (`tests/gearinfo_check.py` has its records).
- With solarproc 0.1: solarproc shows with a Sun icon (category `solar`; `lunar` has the Moon's ready for
  lunarproc). Nothing else was needed: solarproc is found, run, chosen from and browsed like the other
  tools, its gear record (`gear` in each capture's `session.json`, as planetproc's) shows in the
  Results tab (`tests/gearinfo_check.py` has its records), and its eclipse hand-off is a warning
  message like any other. Rebuild `AstroProc.exe` (`build_exe.bat`) for the icon.

## 0.6.0

- The Results tab shows the gear a run used, above the thumbnails (`core/gearinfo.py`).
  It reads each tool's own record: `gear.json` from cometproc, deepskyproc and eclipseproc, and
  `gear` in planetproc's `session.json`. It shows the setup, the measured image scale and implied
  focal length, the per-frame focal lengths' range (`frame_focal`), the mismatches, and whether
  the run was confirmed. New `tests/gearinfo_check.py`
  uses records written by the tools' own gear tests, and `window_check.py` checks the box.
  Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.5.0

- **Choose…** next to the Run tab's folder, for tools whose `info` has `choose`
  (deepskyproc 0.13, cometproc 0.13, eclipseproc 0.16.2, planetproc 0.6). It runs the tool's
  `list` command on the folder (with the profile's settings), shows what it finds as a tree with
  tick boxes (filter, *Tick all*, *Tick none*, *Tick not done*; the newest results of each item),
  and fills the tool's `--only` with the fewest ids for what's ticked. Ticking everything clears
  it. Also: the real-Qt window check waits for the review banner instead of checking at once.

## 0.4.3

- The Run tab's *Overwrite the newest results* tooltip: every run of a tool now gets its
  own stamped folder, the first one too (astrocore 0.9, deepskyproc 0.12, cometproc 0.12,
  eclipseproc 0.15.2, planetproc 0.4). Only the text changed.

## 0.4.2

- The window counts the tools as loaded only once the tool list is filled and a tool is
  shown (and always clears that flag, even after an error). This fixes an occasional failure of
  the stand-in-Qt test `ui_smoke.py` on GitHub; with real Qt nothing changes, so there's no need
  to rebuild `AstroProc.exe` for it.

## 0.4.1

- Fix: `AstroProc.exe` failed at start with "cannot import name 'QFileSystemModel' from
  'PySide6.QtGui'". PySide6 provides it from `QtWidgets` (Qt 6's C++ moved it to QtGui, but
  PySide6 doesn't). It had been wrong since 0.1, and the stand-in-Qt tests couldn't catch it. New
  `tests/window_check.py` builds the whole window with real Qt and is part of `run_all_tests`.
  Rebuild `AstroProc.exe` (`build_exe.bat`) to get the fix.

## 0.4.0

- The **Gear** tab (`ui/gear_panel.py`, `core/gearlib.py`) edits the shared gear file with
  astrocore's own `gear` module, loaded from the tools folder (needs astrocore 0.7). Tool runs get
  `ASTRO_GEAR`. The Run tab's **Gear setup** drop-down passes `--gear-setup`; continuing after a
  gear-check pause passes `--gear-confirmed` (`Job.gear_setup`, `gear_confirmed`). The Planner
  shows "no gear setups yet" from astroplan. Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.3.0

- The **Planner** tab (`ui/planner_panel.py`, `core/live.py`) for tools with an interactive view
  (`info["interactive"]`: command, protocol, title). Discovery also reads that command's `--help`. A
  "planning" category icon. Rebuild `AstroProc.exe` (`build_exe.bat`) to get it.

## 0.2.3

- An option whose metavar is `NAME` (astroplan's `--target NAME`) is a plain text field,
  not a folder picker. Rebuild `AstroProc.exe` to get it; until then the field still takes a typed
  name, it just has a `…` button you can ignore.

## 0.2.2

- "Open folder" and "Show in folder" work on macOS (Finder) too; the tests no longer open
  Explorer windows. `run_all_tests` in `_tools` runs AstroProc's checks with the tools' tests.

## 0.2

- *Other* commands in the Run tab (`info.extra_commands`); setting descriptions and
  drop-down choices in the Settings tab. Rebuild `AstroProc.exe` (`build_exe.bat`) to get them.

## 0.1

- The first version: the Run, Settings, Queue and Results tabs, review checkpoints with
  **Continue**, settings profiles, and tools found and described at run time (`info`, `--help`).
