# Developing the AstroProc window

This page is for anyone changing the AstroProc window (the `astrogui` folder): how it finds and runs the
tools, how the program is built, and its tests. How to use the window is in
[the AstroProc window](README.md). The rules every change follows are in
[CONTRIBUTING](../../CONTRIBUTING.md).

## Why the window doesn't contain the tools

AstroProc runs each tool as a separate process, from the tool's own folder and its own `.venv`, and learns
what the tool can do by asking it [1]. This solves three problems:

- **Updates without a rebuild.** A new stage, setting or option shows up as soon as the tool has it,
  because the window reads it from the tool's `info` and `--help` each time it starts. The program is built
  again only when the window's own code changes.
- **Each tool's own packages.** Tools need different packages and versions. A tool in its own process with
  its own Python can't break another, or the window.
- **One way to run a tool.** The window runs exactly the command a user could type, with the same
  `--json` events and exit codes [2]. What works in the window works in a script, and the
  window shows the command line it will run.

The alternative, importing every tool into the window, would make one program with every package in it,
rebuilt after every tool change, with one tool's crash taking the window down.

## How AstroProc finds and runs tools

- **What counts as a tool:** a folder in `_tools` holding a package `<name>/__main__.py`; `astrogui` itself
  is skipped [3].
- **Which Python runs it**, first match wins [4]:
  1. the Python set in AstroProc settings;
  2. the tool's `.venv` (`.venv\Scripts\python.exe` on Windows, `.venv/bin/python` elsewhere);
  3. on Windows, the `py` launcher (`py -3.13`, else 3.12, 3.11, 3.10, else `py -3`); elsewhere `python3`, else `python`;
  4. a frozen `<name>.exe` in the tool's `dist` folder, which works but doesn't pick up script changes.
- **How it runs:** `python -m <tool> <command> --root … --json`, with the tool's folder as the working
  folder. AstroProc reads the JSON events (`run_start`, `stage_start`, `progress`, `message`, `stage_done`,
  `review_needed`, `run_done`, `error` and others) and the exit code: 0 ok, 1 nothing to process, 2 bad
  arguments or config, 3 paused for review, 4 stage failed [2].
- **The shared files:** every run is told where the gear and site files are, in the `ASTRO_GEAR` and
  `ASTRO_SITE` environment variables, so every tool reads the same files [5].
- **Caching:** what each tool reports is cached in AstroProc's data folder (`cache` in
  `%APPDATA%\AstroProc` on Windows) until any `.py` file in `_tools` changes; **Reload tools** asks the
  tools again regardless [6]. Asking every tool takes a few seconds, and the answer changes only when
  the code does.
- **Cancel run** stops the tool and its worker processes: `taskkill /T` on Windows, the process group
  elsewhere [7].

For a tool to work fully in AstroProc, it follows the [tool interface](../astro-pipeline-interface.md). In
particular:

- `info` describes the tool;
- options use `argparse`, so `--help` lists them, with "(repeatable)" in the help of repeatable ones
  [8];
- `review_needed`'s message names the stage to resume from (`--from X`).

## Building the program

The one-click setup (`setup.bat`, `setup.command` or `./setup.sh`, at the top of the AstroProc folder) does
this for the window [9]:

1. It makes astrogui's `.venv` and installs PySide6 and PyInstaller into it.
2. It builds AstroProc with PyInstaller (`build_exe.py`): `AstroProc.exe` on Windows (one file),
   `AstroProc.app` on macOS (an application bundle) or `AstroProc` on Linux (one file), at the top of the
   AstroProc folder. PyInstaller builds only for the system it runs on, so each system builds its own.
3. It makes a desktop shortcut (Windows) or menu entry (Linux), and starts AstroProc.

**Only when something changed.** `build_exe.py` records what the last build was made from: the window's code,
`astrogui.spec`, `requirements.txt`, and the Python, PySide6 and PyInstaller versions, in
`build/astroproc-build.json` [10]. If none of these changed (a tool or a guide doesn't count), it says
"up to date" and builds nothing. Windows can't replace a running program, so close AstroProc before setup
rebuilds it.

**Options** (`_tools/setup_all.py`):

- `--rebuild-exe` builds again even if nothing changed;
- `--no-exe` doesn't build the program, and leaves a launcher script (`AstroProc.bat`, `AstroProc.command`
  or `AstroProc.sh`) that starts the window with the `.venv`;
- `--keep-exe` keeps the program already there, as a downloaded release does;
- `--only astrogui` sets up and builds just the window. `build_exe.bat` does `--only astrogui --rebuild-exe`.

The same launcher script is left when a build fails (no internet, or `binutils` missing on Linux), so
AstroProc always starts [11].

**Self-test:** `AstroProc --selftest [report.txt]` starts the window without showing it, and says whether
everything worked, including finding the `_tools` folder beside it [12]. The build workflow on
GitHub runs it on each system's new program.

## Changing the window

The [UI style guide](../docs/UI-STYLE-GUIDE.md), also in the Help tab, has the window's colours, text,
layout helpers, icons and empty states, and a checklist for a change. Its pictures are in
[`astrogui/ui/art`](astrogui/ui/art/README.md).

The first-run tour links each step to a heading of [the AstroProc window](README.md). When you rename a
heading there, change the tour's link in `astrogui/core/tour.py`; `tests/tour_check.py` fails on a link to
a heading that doesn't exist [13].

## Tests

One command runs every tool's tests, each with its own Python, from the `_tools` folder:

| System | Command |
|---|---|
| Windows | `run_all_tests.bat`, or `python run_all_tests.py --quick` |
| macOS and Linux | `./run_all_tests.sh`, or `python3 run_all_tests.py --quick` |

`--quick` skips the slow end-to-end runs. Setup installs pytest into every tool's `.venv` except astrogui's
(`setup.bat --no-tests` skips it); without pytest, the steps that need it are listed as "not run" and the
run fails. `run_all_tests.py --install-pytest` adds it to an older `.venv` [14].

**Qt without a screen:** the checks with real Qt run offscreen (`QT_QPA_PLATFORM=offscreen`). On Windows,
offscreen Qt has to be told where the fonts are (`tests/realfonts.py`, which `run_all_tests.py` uses for
every Qt check); without them it draws each character as a wide square, and layout checks fail
[15].

The window's checks, in `astrogui/tests`:

| Check | What it covers |
|---|---|
| `core_check.py [REAL_TOOLS_DIR]` | Discovery, `--help` parsing, command lines, runs with review, continue and failure, profiles, the queue. It uses a fake tool, plus the real tools' sources if given. |
| `ui_smoke.py` | The window logic, with a stand-in for PySide6 (`tests/qtstub`). |
| `window_check.py [TOOLS_DIR]` | The whole window with real Qt: every UI module imports, every tool shows on every tab, a run pauses for review and continues, Results opens. Run it before `build_exe.bat`: a wrong PySide6 import fails here, not in the program. |
| `planner_check.py [TOOLS_DIR]` | The Planner tab with real Qt and the real astroplan: what's up, the time slider, gear, planning a target, name suggestions, eclipses, *Save to library*, and the restart after a settings change. Needs PySide6 and astroplan's `.venv`; skips without them. |
| `gearinfo_check.py` | The Results tab's gear details, from records the tools' own gear tests wrote (`tests/gear_records`), plus odd and broken files. |
| `gear_check.py [TOOLS_DIR]` | The Gear tab with real Qt and the real astrocore: adding from the list and custom, setups, renaming, saving, matching, refusing a broken file. |
| `rename_check.py` | Renaming a camera or optic keeps the setups pointing at it. |
| `polish_check.py` | Every tab fits at the smallest window, rows of buttons wrap, the idle run panel is one line, the UI scale (kept, clamped, applied before Qt starts, offered in settings). |
| `tour_check.py [TOOLS_DIR]` | The first-run tour: when it is due, and every docs link's page and heading. Every step at the smallest window and with twice the text size, the keys, **Take the tour**, and **Try the sample** on a copy of the sample library. The sample run is skipped when deepskyproc can't run. |
| `log_check.py` | Showing a running job again keeps the log's lines; each warning is a bullet on a line of its own. |
| `grey_check.py` | What doesn't apply is greyed, with a reason on hover, on every tab; a tool that can't run leaves nothing of the last one; run actions are off while a run goes. |
| `wheel_check.py` | The wheel over an unfocused drop-down, number box or slider scrolls the page and leaves the value; a focused one takes it. |
| `columns_check.py` | Column widths: dragged, saved, restored, reset, and a damaged saved width ignored. |
| `history_check.py [TOOLS_DIR]` | The **Optics history** with the real astrocore: setups, a flagged change, too few nights, blank values, no CSV, and the dialog. The Qt part skips without PySide6. |
| `results_check.py` | The latest-runs list and its order, the run summary, the `Results` link (made, moved, a real folder left alone), and the Results tab. The Qt part skips without PySide6. |
| `doctor_check.py` | **Check setup** (`doctor.py`) on made-up tool folders, disks, files and service answers, with no internet; its command line and its window. |
| `bundle_check.py` | The **Bug report** zip: what goes in, that paths, user, computer and site details are gone from every file while ordinary numbers stay, long logs, missing files, and the two buttons. |
| `site_check.py [TOOLS_DIR]` | The Site tab with the real astrocore: typing a site in and saving it, bad values refused, revert, the question on closing, a tool run reading the saved site, a broken file. |
| `launcher_check.py` | The launcher script and menu entry left when the program can't be built. Standard library only. |
| `exe_check.py` | Setup building the program: what counts as a change, placing the result, a failed or missing build, where a built AstroProc looks for `_tools`, shortcuts, `--no-exe` and `--rebuild-exe`, and `--selftest` when PySide6 is installed. |
| `help_check.py` | The Help tab's list of documents, where each is read from (the tools folder first, else the copy inside the program), and where a link goes. |
| `audit_check.py`, `fit_check.py`, `framing_resize_check.py`, `look_check.py`, `release_check.py` | Smaller checks of the queue and review, the layout, the Planner's framing view, the look, and a downloaded release on a computer with no Python. |

## References

1. Code: [`astrogui/core/discovery.py, discover`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/discovery.py#L461) and [`astrogui/core/discovery.py, probe`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/discovery.py#L405). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/core_check.py).
2. The tool interface: [`astro-pipeline-interface.md`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astro-pipeline-interface.md).
3. Code: [`astrogui/core/discovery.py, find_tool_folders`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/discovery.py#L277). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/core_check.py).
4. Code: [`astrogui/core/discovery.py, resolve_launcher`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/discovery.py#L128) and [`astrogui/core/discovery.py, system_python`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/discovery.py#L71). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/core_check.py).
5. Code: [`astrogui/core/discovery.py, set_gear_file`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/discovery.py#L348) and [`astrogui/core/discovery.py, set_site_file`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/discovery.py#L358). Test: [`astrogui/tests/site_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/site_check.py).
6. Code: [`astrogui/core/discovery.py, fingerprint`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/discovery.py#L308) and [`astrogui/core/discovery.py, discover`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/discovery.py#L461). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/core_check.py).
7. Code: [`astrogui/core/runner.py, cancel`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/runner.py#L53).
8. Code: [`astrogui/core/helpparse.py, repeatable`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/helpparse.py#L146). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/core_check.py).
9. Code: [`setup_all.py, main`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/setup_all.py#L349) and [`astrogui/build_exe.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/build_exe.py). Test: [`astrogui/tests/exe_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/exe_check.py).
10. Code: [`astrogui/build_exe.py, STAMP`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/build_exe.py#L42). Test: [`astrogui/tests/exe_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/exe_check.py).
11. Test: [`astrogui/tests/launcher_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/launcher_check.py).
12. Code: [`astrogui/selftest.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/selftest.py). Test: [`astrogui/tests/exe_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/exe_check.py).
13. Code: [`astrogui/core/tour.py, WINDOW`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/astrogui/core/tour.py#L40). Test: [`astrogui/tests/tour_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/tour_check.py).
14. Code: [`run_all_tests.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/run_all_tests.py).
15. Code: [`astrogui/tests/realfonts.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrogui/tests/realfonts.py).
