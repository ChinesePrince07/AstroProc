# AstroProc

[![Tests](https://github.com/mayersjd/AstroProc/actions/workflows/tests.yml/badge.svg)](https://github.com/mayersjd/AstroProc/actions/workflows/tests.yml)
[![Docs](https://github.com/mayersjd/AstroProc/actions/workflows/docs.yml/badge.svg)](https://mayersjd.github.io/AstroProc/)

Hands-off processing tools for astrophotography. Point a tool at your photo library and it
finds its own material, sorts and grades the frames, calibrates, stacks and finishes them,
and writes the results into one shared `_processed` folder. Your original files are only
ever read, and earlier results are never overwritten.

**The docs are also a website,** with search: [mayersjd.github.io/AstroProc](https://mayersjd.github.io/AstroProc/).
It is built from these same files (this README, the user guide, each tool's README and changelog).

| folder | what it does |
|---|---|
| [`eclipseproc`](_tools/eclipseproc/README.md) | solar and lunar eclipses: HDR corona, ring of fire, diamond ring, phase composite, timelapse |
| [`deepskyproc`](_tools/deepskyproc/README.md) | nebulae, galaxies, clusters: calibrate, stack every night, combine all nights (HDR), finish with photometric colour |
| [`planetproc`](_tools/planetproc/README.md) | planets (lucky imaging): track, grade, align, stack and sharpen videos and bursts |
| [`solarproc`](_tools/solarproc/README.md) | the Sun in white light (lucky imaging): whole disc or close-ups, darks and flats, limb darkening, the Sun's north up, full-disc mosaics; eclipse frames left to eclipseproc |
| [`lunarproc`](_tools/lunarproc/README.md) | the Moon (lucky imaging): any phase, whole disc or close-ups, a stretch for the limb and the terminator, grey, natural or mineral colour, LRGB from a mono camera, phase, libration and colongitude, the Moon's north up, full-disc mosaics; lunar eclipse frames left to eclipseproc |
| [`cometproc`](_tools/cometproc/README.md) | comets: stacks on the stars and on the comet, composite, tail tools, photometry |
| [`astroplan`](_tools/astroplan/README.md) | planning: what's up tonight, the best nights for a target, eclipses ahead, ranked for your gear |
| [`astrocore`](_tools/astrocore/README.md) | shared code used by the tools above (no command of its own) |
| [`astrogui`](_tools/astrogui/README.md) | **AstroProc**, the window: run, review, queue and browse every tool, plus the Planner, Gear and Site tabs |

Each tool's own `CHANGELOG.md` lists its versions. The window is a convenience: every tool also
runs on its own from the command line.

All tools follow one contract, [`astro-pipeline-interface.md`](_tools/astro-pipeline-interface.md):
the same commands (`info`, `init-config`, `run`, one command per stage), JSON events, exit
codes, review checkpoints and output layout. That is how AstroProc drives any of them without
containing their code, and why a tool update never needs a GUI rebuild.

## Layout on disk

A clone is one **AstroProc** folder: the tools are in `_tools\`. All results go into one `_processed\`
folder inside your photo library. **Your photos stay where they are.** Nothing needs to be moved or
copied into this folder: you tell AstroProc where your photo library is (below).

```
AstroProc\                 the clone (any name works)
  _tools\                  the tools
    astrocore\ astrogui\ astroplan\ cometproc\ deepskyproc\ eclipseproc\ lunarproc\ planetproc\ solarproc\
    docs\ sample_data\      the user guide and the docs site's build; a small synthetic library to try the tools on
    astro_gear.json        your cameras, optics and setups (AstroProc's Gear tab; not in the repository,
                           made when you first save there)
    astro_site.json        where you observe from (AstroProc's Site tab; not in the repository,
                           astro_site.example.json shows the format)
    run_all_tests.bat      the tests (.sh on macOS/Linux)
    doctor.bat             the setup check (.sh on macOS/Linux; Check setup in AstroProc)
  _processed\              results, only if you choose this folder as your photo library (see below)
  setup.bat  setup.command  setup.sh               the one-click setup
  AstroProc.exe            the program setup builds (AstroProc.app on macOS, AstroProc on Linux)
  Results                  a link AstroProc keeps to <photo library>\_processed, wherever that is
  README.md  LICENSE  ...
```

**Where your photos are.** Point AstroProc at your photo library, a folder with one folder per
object (and per date inside it), anywhere on any drive: **AstroProc settings…** → *Photo library*, or
`--root` on the command line. Results go to `<photo library>\_processed`, and the other `_` folders
(`_reference`, `_plans`) live there too. AstroProc asks for the library the first time it starts and
runs nothing until you have chosen it. If you don't have a library yet, you can choose the AstroProc
folder and build it there.

Git only looks after `_tools\` and the few files at the top of the AstroProc folder; anything else
in it (photos, `_processed\`, the program setup builds) is ignored (see `.gitignore`), so `git pull` never
touches it. A folder whose name starts with `_` is never searched for photos.

**Finding what a run made.** The `Results` link beside this README opens `<photo library>\_processed`
(a symbolic link on macOS/Linux, a folder junction on Windows), and AstroProc points it at the new
library whenever you change the setting. It is made once AstroProc has started with a `_processed`
folder to point at, i.e. after the first run. A real folder you made called `Results` is never replaced.
In AstroProc, the **Results** tab lists the latest runs of every tool and says what the one you pick
produced, and **Show results** in the status bar takes you there when a run ends.

## Getting started

There are two ways to get AstroProc: a ready-made download, or the source with the one-click setup. Both end up
with the same folder, and both need an internet connection the first time.

### The download (no Git, no build)

1. From the [latest release](https://github.com/mayersjd/AstroProc/releases/latest), download the file for your
   system and unpack it where you want your AstroProc folder:

   | System  | File | Start |
   |---------|------|-------|
   | Windows | `AstroProc-<version>-windows.zip` | `AstroProc.exe` |
   | macOS (Apple silicon) | `AstroProc-<version>-macos.zip` | `AstroProc.app` (once, first: see below) |
   | Linux (glibc 2.35 or newer: Ubuntu 22.04, Debian 12, Fedora 36 or later) | `AstroProc-<version>-linux.tar.gz` | `./AstroProc` |

2. Start AstroProc. On its first start it offers **Set up all tools**: say yes, and it gives every tool its own
   Python environment, downloading [uv](https://docs.astral.sh/uv) and Python 3.13 for them (you don't need
   Python installed). This takes a while; the log shows how it goes. It also makes a desktop shortcut (Windows)
   or an application menu entry (Linux). A short tour then shows you around the window; once the tools are set
   up, **Take the tour** in the **Help** tab ends with a first run on the sample library.
3. Then choose your photo library, set up your gear and try a tool: steps 3 and 4 of the source below.

The programs aren't signed, so the system warns the first time:

- **Windows**: "Windows protected your PC". Click **More info**, then **Run anyway**.
- **macOS**: an app downloaded from the internet carries a quarantine mark, and an unsigned one is then refused
  ("can't be opened") or run from a hidden copy that can't see the `_tools` folder beside it. Clear the mark
  once, in Terminal, on the unpacked folder:
  `xattr -dr com.apple.quarantine ~/Downloads/AstroProc-<version>-macos` (your folder's path; you can drag
  the folder into the Terminal window to type it). Then double-click `AstroProc.app`. The download is built for
  Apple silicon; on an Intel Mac use the source and `setup.command`.

To update, download the new release and unpack it beside the old one; copy your `_tools/astro_gear.json` and
`_tools/astro_site.json` across (your photos, results and AstroProc's settings are elsewhere and stay as they
are).

### The source (Git and the one-click setup)

1. Clone this repository where you want your AstroProc folder:
   `git clone https://github.com/mayersjd/AstroProc.git` (or download the ZIP and unpack it).
2. Run the one-click setup for your system, in that folder. It installs [uv](https://docs.astral.sh/uv) (a small Python
   manager) if you don't have it, downloads Python 3.13 for you, gives every tool its own `.venv`, and
   starts AstroProc. You don't need to install Python first, but you do need an internet connection
   and a few minutes.

   | System  | Run |
   |---------|-----|
   | Windows | double-click `setup.bat` |
   | macOS   | double-click `setup.command` (or `./setup.sh` in Terminal) |
   | Linux   | `./setup.sh` |

   All three do the same thing through `_tools/setup_all.py`, which you can also run yourself
   (`--only cometproc,astrogui`, `--rebuild`, `--python 3.12`, `--no-launch`, `--no-shortcut`, `--no-tests`,
   `--no-exe`, `--rebuild-exe`, `--keep-exe`). It is safe to run again: tools that are ready are skipped. uv's installer comes from `astral.sh`; if you'd rather not pipe it
   into a shell, install uv yourself first (any way you like) and the scripts will use it.
3. In AstroProc, choose your photo library (**AstroProc settings…** → *Photo library*; your photos
   are not copied or moved), set up your gear in the **Gear** tab, then run a tool from the **Run** tab.

4. Not sure where to begin? Try the tools on the small synthetic sample library in
   [`_tools/sample_data/`](_tools/sample_data) (`python _tools/sample_data/run_samples.py`); the
   [user guide](_tools/docs/USER-GUIDE.md) walks through it and through your own library. It, and every
   README, can also be read inside AstroProc: press F1 for its **Help** tab.

If something doesn't work, click **Check setup** in AstroProc (or run `_tools\doctor.bat` /
`./_tools/doctor.sh`): it checks the tools' environments, ASTAP, disk space, your gear and site files and
the online services, and names the fix for each problem.

With the source, setup also builds AstroProc itself into a program for your system, at the top of the AstroProc folder:
`AstroProc.exe` (Windows), `AstroProc.app` (macOS: double-click it in Finder) or `AstroProc` (Linux), and
makes a shortcut to it: **AstroProc** on the Windows desktop, or in the application menu on Linux. Use
those to start AstroProc later. The first build takes a few minutes and downloads
[PyInstaller](https://pyinstaller.org); every system builds its own program (one built on Windows can't run
on a Mac), which is why setup does it rather than the repository carrying it. The downloads on the releases
page are this same build, made for each system by GitHub Actions (`.github/workflows/release.yml`).

**After an update of the source** (`git pull`), run setup again. It builds the program again only if AstroProc itself
changed; a tool's update never needs that, because the program runs the tools from their own folders.
`--rebuild-exe` builds it again anyway. If the build can't be done (no internet, or `binutils` missing on
Linux), setup says why and leaves a small launcher script instead (`AstroProc.bat`, `AstroProc.command`
or `AstroProc.sh`), so AstroProc still starts; `--no-exe` does that on purpose. Run setup again if you
move the folder, and it refreshes the shortcut.

Instead of the one-click setup you can set up one tool by hand, with **Set up environment…** in
AstroProc, or `py -3.13 -m venv .venv` followed by
`.venv\Scripts\python.exe -m pip install -r requirements.txt` in its folder. To move every tool to a
different Python at once, run setup again with `--rebuild --python 3.12` (for example
`setup.bat --rebuild --python 3.12`); it deletes and recreates each tool's `.venv`.

Linux note: AstroProc's window needs the usual Qt system libraries (on Debian/Ubuntu,
`sudo apt install libegl1 libxcb-cursor0 libxkbcommon-x11-0`), and building the program needs `binutils`
(`sudo apt install binutils`).

macOS note: the one-click setup and the program build are checked on macOS by the *Build AstroProc*
workflow (the setup runs, `AstroProc.app` is built and its window opens), but the tools have not been
used on a Mac with real photos yet. Reports of what works and what doesn't are welcome (see
[`CONTRIBUTING.md`](CONTRIBUTING.md)).

Each tool's README covers its stages, settings and outputs in detail.

## Tests

`_tools\run_all_tests.bat` (or `run_all_tests.sh`, or `python run_all_tests.py --quick` in `_tools`) runs every
tool's tests, each with its own Python, and writes logs to `_tools\_test_logs\`. The tests build
synthetic data with known answers, so no photos are needed. They run on Windows and Linux
(the tests themselves haven't been run on macOS yet).

`pytest` (or `python -m pytest`) from `_tools` also works, in one Python with every
tool's requirements installed: it runs the pytest-style tests of every tool together (astrocore,
astroplan, cometproc, planetproc, solarproc, lunarproc and the developer tools; a few minutes), for an
editor's test panel, say.
`run_all_tests.py` remains the full check: it also runs the check scripts (deepskyproc,
eclipseproc, AstroProc, planetproc's) and gives each tool its own Python.

On GitHub, the **Tests** workflow (`.github/workflows/tests.yml`) runs `ruff` and, on Linux, the quick
suite on every push and pull request (Python 3.13 and 3.10), and the full suite (slow end-to-end runs
included, about an hour) every Sunday, on 3.13. Windows runs the quick suite every Sunday, on 3.13, and
its full suite when started by hand. By hand, from the Actions tab (**Tests -> Run workflow**), pick the
suite (quick or full) and the system (linux, windows or both). Each run's logs are kept for 14 days.

## Versions

Each tool has its own version and its own `CHANGELOG.md`; the suite's releases are tagged `v<version>`
and each tool's `<tool>-v<version>`. The suite's version is AstroProc's version, and
[CONTRIBUTING](CONTRIBUTING.md#version-numbers) says how version numbers are chosen (pull requests add changelog fragments, and `_tools/dev/bump.py` sets the numbers when they merge). Version 1.0 is the first public release.

## Help, ideas and data

Questions and show-and-tell go in [Discussions](https://github.com/mayersjd/AstroProc/discussions);
bugs and feature requests in [Issues](https://github.com/mayersjd/AstroProc/issues) (there are forms
for both). Real frames from cameras and telescopes the maintainer does not own are the most useful
contribution: see [`CONTRIBUTING.md`](CONTRIBUTING.md), which also says how to send code. Please
follow the [Code of Conduct](CODE_OF_CONDUCT.md); security problems are reported privately, see
[`SECURITY.md`](SECURITY.md).

## What's next

[`ROADMAP.md`](_tools/ROADMAP.md) lists what is planned for each tool and for the suite; each tool's
`CHANGELOG.md` says what has been done. To help, start with the issues labelled
[good first issue](https://github.com/mayersjd/AstroProc/labels/good%20first%20issue) or
[help wanted](https://github.com/mayersjd/AstroProc/labels/help%20wanted).

## Licence

MIT (see [`LICENSE`](LICENSE)). The object catalogue in `_tools/astrocore/astrocore/data/openngc.csv.gz`
is OpenNGC by Mattia Verga, under CC BY-SA 4.0 (`_tools/astrocore/astrocore/data/OPENNGC-LICENSE.txt`).
Orbits and ephemerides come from JPL's Small-Body Database and Horizons; star colours from Gaia DR3.
[`DATA-CREDITS.md`](DATA-CREDITS.md) credits every data source, program and library the suite uses.
