# AstroProc: one window for all the astrophotography tools

AstroProc runs the processing tools in `_tools\` (deepskyproc, eclipseproc,
cometproc, planetproc, solarproc, lunarproc, the planner astroplan, and any tool added later) from one window. You can:

- pick the folder, the stages and the options;
- watch the progress;
- stop at the review checkpoints and **Continue** with one click;
- edit settings and keep them as profiles;
- queue several runs;
- browse the finished pictures;
- plan what to photograph, live, in the **Planner** tab (with astroplan).

**Updating a tool never needs a rebuild.** AstroProc doesn't contain the tools. Each time it
starts (or when you click **Reload tools**) it:

- finds every tool folder in `_tools\`;
- runs the tool from its own folder, with its own `.venv`;
- asks the tool itself what it can do: `info` for stages, review points and settings, and
  `--help` for its options.

So a new stage, setting or option shows up as soon as the tool has it. The program itself is
built again only when AstroProc itself changes, and setup does that for you.

## Setup (once, and again after an update)

```
D:\AstroProc\                  the AstroProc folder (the clone)
  setup.bat  setup.command  setup.sh
  AstroProc.exe                 made by setup: AstroProc.app on macOS, AstroProc on Linux
  _tools\
    astrogui\        (this folder)
    astroplan\  cometproc\  deepskyproc\  eclipseproc\  lunarproc\  planetproc\  solarproc\
```

Run the one-click setup for your system (`setup.bat`, `setup.command` or `./setup.sh`, at the top of
the AstroProc folder, one level above `_tools`). For AstroProc it:

1. makes astrogui's `.venv` and installs PySide6 into it, and PyInstaller too;
2. builds AstroProc with PyInstaller (`build_exe.py`, which setup runs with that `.venv`) into
   `AstroProc.exe` (Windows, one file), `AstroProc.app` (macOS, an application bundle) or `AstroProc`
   (Linux, one file), at the top of the AstroProc folder. PyInstaller can only build for the system it
   runs on, so each system builds its own. It takes a few minutes;
3. makes a desktop shortcut (Windows) or application-menu entry (Linux) to it, removes the launcher
   script an earlier setup left, and starts it.

**Run setup again after an update.** `build_exe.py` keeps a record of what the last build was made from
(AstroProc's own code, `astrogui.spec` and `requirements.txt`, and the Python, PySide6 and PyInstaller
versions) in `astrogui\build\astroproc-build.json`. If nothing changed, or only a tool or a guide did,
it says "up to date" and builds nothing; otherwise it builds again and replaces the program. If AstroProc
is running (Windows can't replace a running program), close it and run setup again.

Options (`_tools/setup_all.py`): `--rebuild-exe` builds again even if nothing changed, `--no-exe` doesn't
build the program (setup leaves an `AstroProc.bat`, `AstroProc.command` or `AstroProc.sh` launcher script
that starts AstroProc with the `.venv` instead), `--only astrogui` sets up and builds just this.
`build_exe.bat` here does `--only astrogui --rebuild-exe`. The same launcher script is left when a build
fails (no internet, `binutils` missing on Linux), so AstroProc always starts.

`AstroProc --selftest [report.txt]` starts the window without showing it and says whether everything
worked, including finding the `_tools` folder beside it (the build workflow on GitHub runs it on each
system's new program).

AstroProc takes the folder above `_tools` as the photo library only until you choose yours in **AstroProc settings…** (your photos stay where they are).

**Each tool runs with its own Python environment** (its `.venv` folder). Every tool on the PC
has one, made on Python 3.13 by the one-click setup. A tool without one, for example in a
fresh copy of the repository, runs with `py -3.13`, which works only if that Python has the
tool's packages. To fix that, select the tool and click **Set up environment…**: AstroProc
creates the tool's `.venv` and installs its `requirements.txt`, with the one-click setup beside the tools
folder (`setup.bat` or `setup.sh`, so no Python is needed on the computer; without one, with the computer's
Python and pip).

**A downloaded release** (since 1.3) comes with the program but no tool set up. When the program starts and some
tools have no `.venv`, it offers **Set up all tools**: one run in the queue that runs the one-click setup with
`--keep-exe --no-launch` (every tool's `.venv`, the desktop shortcut, and the program left as it is). It asks once
per start; answer **Not now** to set tools up one by one later.

## Using it

**Tools (left).** Every tool AstroProc found, with its version. A tool in red needs attention,
and the Run tab says why and what to do. Usually it's one of two things:

- its Python is missing packages: click **Set up environment…**;
- it doesn't follow the shared interface yet (it has no `info` command): see
  `astro-pipeline-interface.md` and *How AstroProc finds and runs tools* below.

**Greyed out.** A control, setting or tab that makes no sense for what is selected is greyed, not
hidden; hold the mouse over it for the reason. On the Run tab this follows what the tool says it can
do (its `info` and `--help`).

**Run tab.**

- **Folder**: the whole photo library (the tool finds its own material) or one folder inside it.
  **Choose…** (for tools that offer it) lists what the tool finds there (targets and nights,
  planets, date folders and captures, eclipses) with tick boxes and each item's newest results;
  OK fills the tool's `--only` option with what you ticked. Ticking everything clears it.
- **What to run**:
  - all stages, optionally starting at a later one (`--from`);
  - pause at the review points (`--review`, on by default);
  - or one stage only;
  - or **Other**: commands outside the pipeline, e.g. planetproc's `post`. Their options
    come from their `--help`, and the folder is optional when the tool says so;
  - workers, and *Overwrite the newest results*. Off by default: every run makes its own
    `<name>_processed-<date-time>_v<version>` folder and keeps the earlier ones.
- **Gear setup** (tools that take `--gear-setup`, e.g. cometproc): one of your setups from the
  Gear tab, or *Auto* (each night matched by camera, lens focal length and folder). The tools take
  the gear only from there. When the frames' EXIF or the measured image scale disagree with the
  setup, the run pauses with what disagrees (e.g. "the effective focal length is about 800 mm");
  **Continue** carries on with the setup (`--gear-confirmed`), or run again with another setup.
- **Tool options**: built from the tool's `--help`. For example `--target`, `--night` (several
  values separated by `;`), `--site` and `--designation` (cometproc), and `--session`
  (eclipseproc).
- **Extra arguments**: anything else, as on the command line, e.g.
  `--set finish.sky_level=0.12`.
- The **command line** that will run is shown at the bottom.
- **Run now** starts the run. **Add to queue** queues it. While a run is going, **Run now** and
  **Set up environment…** are greyed: to run something next, add it to the queue and use **Run
  selected next** in the Queue tab.

AstroProc remembers the last choices per tool.

**Review checkpoints.** When a run pauses (for example deepskyproc after the inventory), a
yellow banner appears with the tool's message:

- **Open review folder**, or **Look at it in Results**: the contact sheets, `manifest.csv`,
  `track.jpg` … Double-click a CSV in Results to open it in Excel and edit it.
- **Continue** runs from the next stage, as the tool says, and pauses again at the next
  review point.
- **Continue to the end** doesn't pause again.

**Settings tab.** Every setting the tool reports, with its default.

- The *About* column says what each setting does (from the tool), and settings with a fixed
  set of values are drop-down lists. Changed values are **bold**. *Only changed* and the
  filter box (which also searches the descriptions) help you find things.
- A run uses the form as it is, unsaved edits included. The values go to the tool as a
  `--config` file holding only what differs from the defaults.
- **Profiles**:
  - *Defaults*;
  - the tool's own settings file, e.g. `cometproc_settings.json` (cometproc starts with it);
  - your own profiles in `%APPDATA%\AstroProc\profiles\<tool>\`.
- **Save as…** makes a profile. **Import…** turns any config JSON (e.g. from `init-config`)
  into one.
- If a tool drops a setting, the profile still opens: that key is listed and left out of runs.

**Queue tab.**

- Runs go one at a time, in order. **Start queue** runs them all.
- A run that pauses for review stays *Paused* until you **Continue** it, and the queue moves
  on to the next run.
- **Run selected next**, the up and down arrows to reorder, **Run again**, **Log**.
- Click any run to see its log below.

**Results tab.**

- **Latest runs** (top left): the newest runs of every tool, newest first; click one to open it.
  When a run ends, **Show results** appears in the status bar and takes you to its folder.
- **This run produced**, above the thumbnails: when it ran and with which version, how many pictures
  (and how many are in `finished\`), the other files by type, the size, and a count of gear warnings.
- All results are in one place, `<photo library>\_processed`. AstroProc asks for the library on its
  first start and runs nothing until it is chosen.
- **Optics history** (button at the top): each gear setup's deep-sky and comet nights as a chart (star
  size, elongation, star count, sky level, the target's altitude, the Moon), from
  `_processed\_calibration\optics_history.csv`, which deepskyproc and cometproc fill one row per night
  and light group. Once a setup has 4 nights, its newest 2 are compared with the earlier ones and a
  drift is flagged above the chart ("star size up 29 % since October 2026 on this setup: check focus,
  collimation and spacing"); the dashed line is the earlier nights' level. Hover a point for its
  night, double-click a row of the table to open that run's folder. It only reads the CSV.
- A **`Results` link** at the top of the AstroProc folder (beside `README.md`) opens the same
  `_processed` folder from a file manager, wherever the Photo library setting points; AstroProc makes
  it again when the setting changes (`core/resultslink.py`; a junction on Windows, a symlink elsewhere;
  a real folder called `Results` is never replaced).
- Browse `_processed\` by object and date. Each run is a `<name>_processed-<date-time>_v<version>`
  folder (a plain-named folder holds results from before every run was stamped).
- Thumbnails show every picture in the folder and its subfolders, `finished\` first.
- Double-click a picture to view it: mouse wheel zooms, arrow keys step through the pictures.
- Below the thumbnails: CSV/JSON/TIFF/FITS/MP4 files, opened with their usual program.
- **Gear**, above the thumbnails, for a run's folder or any folder inside it: the gear the run
  used, as its tool recorded it (`gear.json`, or planetproc's `session.json`). It shows:
  - the setup and how it was matched;
  - the focal length and image scale the setup gives;
  - the image scale measured from the pictures and the focal length that implies;
  - the focal length measured in each frame (its range, median and any drift over the night);
  - anything that disagreed with the frames, and whether the run was confirmed
    (`--gear-confirmed`).

  **Open record** opens that file; **Focal lengths** opens the per-frame focal lengths, when the
  tool wrote them.

**Planner tab.** A live view of a planning tool. A tool offers one with
`info["interactive"]`; today that is astroplan (protocol `astroplan/1`).

- The first time you open the tab, AstroProc starts the tool's `serve` process with its own Python,
  the photo library and the tool's settings profile from the Settings tab. It keeps it running,
  and restarts it when you change the settings, or when you click **Restart**.
- Pick the night (◀ ▶ *Tonight*), the gear setups to compare and *Offline*, then use the views:
  - **What's up**: the whole night or *At one time* with the time slider, the kinds of target, the
    lowest altitude. Shows the ranked table, sky map, altitudes through the night, events
    (Moon, meteor showers, close pairs, eclipses) and the selected target's details.
    Double-click a target to plan it.
  - **Target**: type a name (with suggestions) for its nights, plan text, best-night chart and the
    field with your setups.
  - **Eclipses**: eclipses ahead with a chart of each visible one.
  - **Framing**: a target over a colour sky image with every setup's field; pick the setup the mosaic
    is for, turn the camera (angle slider), set panels and overlap. Shows every setup over the sky,
    the chosen one as its camera sees it, the readouts (scale, sampling, the target's size) and the
    panels' centres. The first look at a field downloads its image (a moving bar under **Frame**
    shows it is working); after that it is cached.
- Every change answers within a second (a new field's sky image takes a few seconds the first time).
- **Save to library** queues the tool's ordinary command (sky / plan / eclipses / frame), so the result is
  kept in `_processed\_plans\` like every other run.

**Gear tab.** Your gear, in one file every tool reads: `_tools\astro_gear.json`.

- **Cameras, Optics (telescopes and lenses), Accessories, Filters, Mounts**: pick a model from the built-in list (the
  drop-down searches as you type: about 150 cameras — DSLR, mirrorless, ZWO, QHY, Player One — and
  popular telescopes, lenses, reducers, Barlows and mounts) and press **Add**, or **Add custom**
  and type the numbers in. Each built-in entry shows the spec page its numbers came from; entries
  marked *(unchecked)* came from the older camera table and haven't been checked yet. Editing a
  built-in entry's numbers makes them yours (the source link goes). Accessories include the ADC, filter
  wheel and extension tube. **Filters** (solar film, continuum, Ca-K, H-alpha, IR-pass, ND, narrowband ...)
  take a pass band (centre and bandwidth, or from-to for an IR-pass; nm) and an optical density or
  transmission; a line under the form says what the filter passes and how much light (Å too for the
  solar ones). *Names in FILTER headers* are what a frame's FILTER header or a folder name calls it.
- **Setups**: a camera + a telescope or lens + accessories + a mount, with the focal length,
  f-ratio, image scale and field they give. Leave them unlocked and the tools match each
  capture themselves (for a telescope with several setups, by the image scale they measure). Tick
  **Lock to this camera** on one telescope setup per camera to force it for that camera's frames with no
  lens focal length in EXIF (a telescope on a T-ring), whatever the scale says. Frames with a lens focal length are matched to your lens setups (a zoom: any focal
  length in its range).
  **Move up / Move down** (Alt+Up, Alt+Down) put the selected setup where you want it in the list.
  The order is saved in the gear file and is the order of the setup pick lists in the Run tab and the
  Planner. It also decides between two lens setups that fit a frame equally well.
  Each setup also lists the **filters in the light path** and the **filter wheel** (the ones a frame's FILTER
  header chooses between).
- **Folders**: every capture under a folder uses one setup, when the automatic match would be
  wrong (one camera on two telescopes, say).
- **Save** checks the file and lists anything to fix; renaming a camera or optic keeps the setups
  pointing at it. A running Planner restarts to use the new setups. Tool runs are told where the
  file is (`ASTRO_GEAR`).

**Site tab.** Where you observe from, in one file every tool reads: `_tools\astro_site.json`
(not part of the repository; `astro_site.example.json` shows the format). Keep as many sites as you
observe from: *Add site*, *Remove site*, and the up and down arrows to reorder. eclipseproc matches the frames' GPS to the nearest one (within
25 km); every other tool uses the first in the list, so put your main site first. *Lock to this
site* makes every tool use that one and skips the GPS matching, as a camera's locked gear setup does.
Each site has a name, latitude and
longitude (degrees north and east; south and west negative), height above sea level and time zone
(an IANA name such as `Europe/London`, a fixed offset such as `UTC-5`, or `local`).

- cometproc, astroplan, eclipseproc, solarproc and lunarproc use it when their own settings give no
  site; a site in a tool's settings profile, or given for one run, still wins.
- **Save** checks the values first (numbers, ranges, latitude and longitude together) and lists
  anything to fix. A running Planner restarts to use the new site. Tool runs are told where the
  file is (`ASTRO_SITE`).

**First-run tour.** The first time AstroProc starts (after it asks for the photo library, and offers to set
up the tools), a short tour shows you around: the window is dimmed but for one part at a time (the tool
list, each tab, the run panel), with a few sentences on what it is for and a link to its page on the
[docs site](https://mayersjd.github.io/AstroProc/). **Next**, **Back** and **Skip tour** move through it, or
the arrow keys and Esc. Its last step offers **Try the sample**: the sample library (`_tools/sample_data`) is
copied into AstroProc's own folder (`sample` in its data folder) and Deep-sky processing runs on it, with the
sample's gear and site files, so your photo library, gear file and site file aren't touched. When it's done the
Results tab opens on what it made. **Take the tour** (in the Help tab, and in the menu beside the toolbar's
**Help**) shows it again at any time. It is not shown by itself again, unless an update adds steps to it:
then only those.

**Help tab (F1).** The guides and READMEs, read inside AstroProc: the user guide, the README, this
guide, the tool interface spec, the two roadmap documents, contributing and data credits, then each tool's own
README and changelog. Pictures and tables are drawn; links between documents open in the reader
(**Back** and **Forward** work), web links in your browser, a link to a folder in your file manager.
**Find** looks in the open page, and **Take the tour** shows the first-run tour again. The Run tab's **README** button opens the selected tool's README
here. A document in the tools folder is the one shown (so a newer guide, or a tool's README after an
update, needs no rebuild); the suite's own guides also travel inside `AstroProc.exe`, so the tab works
from a bare exe.

**Progress and log (bottom).** Stage chips, progress bar, warnings (each a bullet on its own line), and the full log. Every run's
log is kept in `%APPDATA%\AstroProc\runs\<id>\log.txt`, together with the exact settings file
and command used (`job.json`, `config.json`).

**Bug report** (beside the run's log, and in the Queue tab). One click zips that run for a GitHub
issue: its log, the job and the settings passed to the tool (and the tool folder's own settings file),
the `report.json` files the run wrote, and the AstroProc, tool, astrocore, Python and system versions.
The zip goes to `bug_reports` in AstroProc's data folder (`%APPDATA%\AstroProc` on Windows) and its
folder opens. **Nothing is sent**: you attach it yourself.

- **Taken out**: the library, tools, data, temporary and home folders become names such as `<library>`;
  any other full path keeps only its last part; your user and computer names; the observing site (saved
  site names, coordinates, time zones, and what is worked out from the site, such as the Sun's altitude
  and azimuth and the eclipse contact times).
- **Kept**: folder and file names inside the library, dates and times, gear. No automatic check catches
  everything, so **look through the zip before you attach it**.
- **Not included**: photos and other results, the site file, the gear file.

**Check setup** (toolbar). Checks what a run quietly depends on and names the fix for each problem.
It opens a window and runs at once (**Check again** repeats it):

- **Tools**: each tool's `.venv` (or the Python set for it), its Python version, that every package in
  `requirements.txt` loads, pytest, and that the tool starts;
- **Plate solving**: ASTAP and a star database (optional, so only a warning);
- **Disk and library**: that results can be written to the photo library, and the free space (a warning
  under 20 GB, a problem under 2 GB);
- **Gear and site**: both files can be read and are valid, with at least one setup and one site;
- **Online services**: VizieR (Gaia) and its mirrors, NASA SkyView, CDS hips2fits, JPL Horizons and
  Small-Body Database, Helioviewer. Each is asked with the Python of the tool that uses it, so that
  program's certificates, proxy and firewall rules apply. A failure is named: certificate, proxy,
  firewall, DNS, or the service's own error. Untick **Check online services** to skip them.

The first problem is selected, with how to fix it below. **Copy report** puts the results on the
clipboard for a bug report (it holds folder paths, never your site's coordinates). Nothing is changed or
installed; a small file is written to the library and removed at once, to see that it can be. The same
check runs without the window: `_tools\doctor.bat` (`./doctor.sh`), or `python doctor.py` in `_tools`
(`--offline`, `--root DIR`, `--json`, `--timeout S`; exit code 1 when something failed). It looks for
ASTAP as the tools do with their own settings files; an `astap_path` set only in an AstroProc settings
profile isn't seen. AstroProc doesn't contain the checks: they are in `_tools\doctor.py`, so they
update with the tools.

**About AstroProc** (the arrow beside the toolbar's **Help**, with **Take the tour**): the version, each
tool's version, the licence, and links to this guide and the data credits.

**AstroProc settings** (toolbar):

- photo library;
- tools folder;
- a different Python for one tool, if needed (e.g. `py -3.11` or a full path);
- **UI scale** (80 to 200 %): makes all of AstroProc bigger or smaller (text, buttons and pictures
  together), for a high-resolution screen or to fit more on a small one. It applies when AstroProc starts
  again; AstroProc offers to restart (not while a run is going). A `QT_SCALE_FACTOR` you set yourself is
  multiplied by it.

**Keyboard.** **Ctrl+Enter** runs the Run tab's run now and **Ctrl+Shift+Enter** adds it to the queue,
from any tab; **Ctrl+1** to **Ctrl+8** go to the tabs; **F5** reloads the tools, **Ctrl+,** opens
AstroProc settings and **F1** the Help tab. The full list is in the
[UI style guide](../docs/UI-STYLE-GUIDE.md#keyboard-and-accessibility).

## How AstroProc finds and runs tools

- **What counts as a tool**: a folder in `_tools\` holding a package `<name>\__main__.py`
  (`astrogui` itself is skipped).
- **Which Python runs it**, first match wins:
  1. the Python set in AstroProc settings;
  2. `<tool>\.venv\Scripts\python.exe`;
  3. `py -3.13` (else 3.12, 3.11, 3.10, else `py -3`);
  4. a frozen `dist\<name>.exe`. This works, but doesn't pick up script changes.
- **How it runs**: `python -m <tool> <command> --root … --json`, with the tool's folder as
  the working folder. AstroProc reads the JSON events (`run_start`, `stage_start`,
  `progress`, `message`, `stage_done`, `review_needed`, `run_done`, `error` …) and the exit
  code (0 ok, 1 nothing, 2 bad arguments, 3 paused, 4 failed).
- **Caching**: what each tool reports is cached in `%APPDATA%\AstroProc\cache\` until any
  `.py` file in `_tools\` changes. **Reload tools** asks the tools again regardless.
- **Cancel run** stops the tool and its worker processes.

For a tool to work fully in AstroProc it follows `astro-pipeline-interface.md`. In particular:

- `info` describes the tool;
- options use argparse, so `--help` lists them, with "(repeatable)" in the help of
  repeatable ones;
- `review_needed`'s message names the resume stage (`--from X`).

## Changing the window

The [UI style guide](../docs/UI-STYLE-GUIDE.md) (also in the Help tab) has the window's colours, text,
layout helpers, icons and empty states, and a checklist for a change. Its pictures are in
[`astrogui/ui/art`](astrogui/ui/art/README.md).

## Tests

One command runs every tool's tests, each with its own Python: `run_all_tests.bat` in `_tools`
(double-click; `run_all_tests.sh` on macOS/Linux), or `python run_all_tests.py --quick` to skip
the slow end-to-end runs. Setup installs pytest into every tool's `.venv`
(except astrogui's; `setup.bat --no-tests` skips it), because many steps need it: without it they
are listed as "not run" and the run fails (`--install-pytest` adds it to an older `.venv`). On GitHub, AstroProc's checks run with the quick suite on every
push, with real Qt offscreen. On Windows, offscreen Qt has to be told where the fonts are
(`tests/realfonts.py`, and `run_all_tests.py` for every Qt check); without them it draws each character as a
wide square and layout checks fail.

- `tests/core_check.py [REAL_TOOLS_DIR]`: discovery, `--help` parsing, command lines, runs
  with review/continue/failure, profiles, queue. It uses a fake tool, plus the real tools'
  sources if given.
- `tests/ui_smoke.py`: drives the window logic with a PySide6 stand-in (`tests/qtstub`).
- `tests/window_check.py [TOOLS_DIR]`: the whole window with real Qt (offscreen). Every UI module
  imports, every tool shows on every tab, a run pauses for review and continues, Results opens.
  Run it before `build_exe.bat`: a wrong PySide6 import fails here instead of in the exe.
- `tests/planner_check.py [TOOLS_DIR]`: the Planner tab with real Qt (offscreen) and the real
  astroplan.
  - Checks what's up, the time slider, gear, planning a target, name suggestions, eclipses,
    *Save to library* and the restart after a settings change.
  - Needs PySide6 (AstroProc's .venv) and astroplan's .venv. Skips without them.
- `tests/gearinfo_check.py`: the Results tab's gear details, from records the tools' own gear
  tests wrote (`tests/gear_records/`), plus odd and broken files.
- `tests/gear_check.py [TOOLS_DIR]`: the Gear tab with real Qt and the real astrocore: adding from
  the list and custom, setups, renaming, saving, matching, refusing a broken file.
- `tests/polish_check.py`: real Qt (offscreen): every tab fits its area at the smallest window (with a tool
  that works and one that can't run, every Gear page), rows of buttons wrap, the idle run panel is one line,
  the tool list and messages, the UI scale (kept, clamped, applied before Qt starts, offered in settings).
- `tests/tour_check.py [TOOLS_DIR]`: the first-run tour: when it is due (the first start, after an update that adds
  steps, never again after it is taken or skipped), every docs link's page and heading, and with real Qt every step
  at the smallest window and with twice the text size (its part lit, its tab shown, the card beside it), the keys,
  **Take the tour**, and **Try the sample** running the real deepskyproc on a copy of the sample library, leaving
  the photo library alone. The sample run is skipped when deepskyproc can't run here.
- `tests/log_check.py`: real Qt (offscreen): showing a running job again (the Queue tab) keeps the log's lines.
- `tests/grey_check.py`: real Qt (offscreen): what doesn't apply is greyed with a reason on hover, on the Run,
  Settings, Queue, Gear, Site and Planner tabs; a tool that can't run leaves nothing of the last one; run actions
  are off while a run goes; the tooltips come back.
- `tests/wheel_check.py`: real Qt (offscreen): the wheel over an unfocused drop-down, number box or slider scrolls the page and leaves the value; a focused one takes it. With Qt 6.8 or newer it also turns the wheel through the window, as the mouse does.
- `tests/columns_check.py`: real Qt (offscreen): columns are draggable, a dragged width is saved and restored, new rows leave it alone, reset forgets it, a damaged saved width is ignored, no settings store needed.
- `tests/history_check.py [TOOLS_DIR]`: the **Optics history** with the real astrocore `history.py`: setups,
  the drift flagged, a setup with too few nights, blank values, no CSV, and with real Qt the dialog's chart,
  metrics, table and the Results tab's button. Qt part skipped without PySide6.
- `tests/results_check.py`: the latest-runs list and its order (a same-minute `-2` run is the later one), the run summary, the `Results` link (made, moved, a real folder left alone) and, with Qt, the Results tab and the folder "Show results" opens. Qt part skipped without PySide6.
- `tests/doctor_check.py`: the setup check (`doctor.py`) on made-up tool folders, disks, files and
  service answers (no internet), its command line, and with real Qt the **Check setup** window.
- `tests/bundle_check.py`: the **Bug report** zip: what goes in (this run's reports, not an older
  run's), that paths, user, computer, site names, coordinates and time zones are gone from every file
  while ordinary numbers and settings stay, long logs, missing files, and with real Qt the two buttons.
- `tests/launcher_check.py`: the launcher script and menu entry that `setup_all.py` leaves when the program can't be built (text for each system, replaced on re-run, really starts the GUI entry point on Linux/macOS, `--no-shortcut`). Standard library only.
- `tests/exe_check.py`: setup building the program (`build_exe.py`): the name per system, what counts as a change (code, spec, requirements and versions; not a guide), placing the result without losing the old one, a failed or missing build, where a built AstroProc looks for `_tools`, shortcuts to the program, old launcher scripts removed, `--no-exe` and `--rebuild-exe`; and `astrogui_main.py --selftest` when PySide6 is installed. Standard library otherwise.
- `tests/site_check.py [TOOLS_DIR]`: the Site tab with the real astrocore: typing a site in and
  saving it, bad values refused, revert, the question on closing, a tool run reading the saved site,
  a broken file. Real Qt when PySide6 is installed, else the stand-in.

## Limitations

- The window is tested with real Qt offscreen on Linux (`window_check.py`, also on GitHub) and
  with a stand-in for Qt (`ui_smoke.py`). If something misbehaves on Windows, the error is shown
  and saved in `%APPDATA%\AstroProc\crash.log`.
- One run at a time: processing is memory-heavy. (The Planner's live process is separate and light.)
- Closing AstroProc stops a running job. Queued runs are kept for next time.

