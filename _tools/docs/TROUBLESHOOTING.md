# Troubleshooting

## Start with Check setup

Press **Check setup** at the top of AstroProc's window. Without the window, run `_tools\doctor.bat` on
Windows, or `./_tools/doctor.sh` on macOS and Linux, in your AstroProc folder.

It checks each tool's Python environment, ASTAP (the optional plate solver), the free disk space,
your gear and site files, and whether the online services answer from your computer. Each problem
comes with a **fix:** line [1]. **Copy report** copies the whole result, to paste into a bug report.

## Messages you may see

**"no targets with raw files found under …"** (deep-sky processing) [2]

No folder in your library has a name that starts with a catalogue name, such as `M42` or `NGC 7000`.
Rename the object's folder, or see *Other folder names* in [Library folders](LIBRARY.md#deep-sky-objects).

**"no planetary captures found under … (folders named after a planet: …)"**, or the same for the Sun or the Moon [3]

No folder on the way to your videos is named after the planet, the Sun or the Moon. A name only in
the file name doesn't count. Put the videos in a folder named after the target, or process one video
with **Process one capture file** (see the [user guide](USER-GUIDE.md#5-process-one-file)).

**"Gear check: …"**, and the run pauses [4]

The photos don't match the gear setup the tool would use: another camera, another focal length, or
an image scale that the photos themselves contradict. Fix or add the setup in the **Gear** tab and run
again. If the setup is right after all, press **Continue** to use it anyway.

**"ASTAP not found: no plate solve …"** [5]

ASTAP, the plate solver, is not installed. It's optional: the tools still work. Without it,
deep-sky and comet processing can't work out exactly where the picture points, so they take the
colour balance from the stars' own colours instead of a star catalogue [6]. To install it, see
[ASTAP's page](https://www.hnsky.org/astap.htm), with a star database such as D50.

**"bad config: Unknown setting '…' in config"** [7]

A settings file, or a `--set` option, names a setting the tool doesn't have. Check its spelling against
the tool's **Settings** tab.

**"setting … is no longer used"**, or **"settings no longer used: the gear comes only from AstroProc's Gear tab"** [8]

A settings file from an older version has a setting that is gone. The run goes on without it. Remove
it from the file, or save the settings again from the **Settings** tab.

**"AstroProc needs PySide6"** [9]

AstroProc's window library is missing. From the source, run the one-click setup again. With the
download, download it again: on Linux, check that your system is new enough (see
[Install](INSTALL.md#before-you-start)).

**"Windows protected your PC"**, or macOS says AstroProc "can't be opened"

The program isn't signed. [Install](INSTALL.md#windows) says what to do.

## A button or setting is greyed out

It doesn't apply to what is selected. Hold the mouse over it, and it says why. While a run is going,
**Run now** is greyed out: use **Add to queue**.

## Without the internet

The tools work offline. A few steps use online services, and fall back when they can't reach them:

- Planet sizes come from JPL Horizons; offline, planetary processing uses its built-in ephemeris [10].
- Comet and asteroid orbits need JPL's Small-Body Database. A comet's positions are downloaded once and kept [11].
- Deep-sky and comet processing need a plate solve and Gaia star colours (from VizieR) for colour
from a star catalogue. Without them, they use the stars' own balance [6].
- Target planning's sky pictures come from SkyView or hips2fits.

## How a run ended

The **Queue** tab and the log say how each run ended. The same codes come back from the command line [12]:

| Code | Meaning |
|---|---|
| 0 | Finished |
| 1 | Nothing to process was found |
| 2 | A wrong option or setting, named in the message |
| 3 | Paused for review, or at a gear check: press **Continue** |
| 4 | A stage failed: the log says which and why |

## Reporting a bug

Press **Bug report** beside the run's log. (For an earlier run, select it in the **Queue** tab first.)
It saves a zip in AstroProc's data folder with the run's log, settings, reports and the versions [13].
It leaves out your photos, your gear and site files, and it takes your user name, your folder paths
and your site out of the text. Nothing is sent. Look through the zip first: the names of folders and
files inside your library are kept. Then open an [issue](https://github.com/mayersjd/AstroProc/issues)
and attach it. [`CONTRIBUTING.md`](../../CONTRIBUTING.md) says what else helps.

## References

1. Code: [`_tools/doctor.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/doctor.py#L2) and [`astrogui/core/doctor.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/astrogui/core/doctor.py#L1). Test: [`astrogui/tests/doctor_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/tests/doctor_check.py#L1).
2. [`deepskyproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/deepskyproc/cli.py#L605).
3. Code: [`planetproc/cli.py`, `_nothing_found`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/planetproc/cli.py#L305-L308) and, for the Sun and the Moon, [`astrocore/lucky/disccli.py`, `nothing_found`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/disccli.py#L129-L131). Test: [`planetproc/tests/test_list_empty.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/tests/test_list_empty.py#L18).
4. For planets, the Sun and the Moon: [`astrocore/lucky/disccli.py`, `gear_message`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/disccli.py#L69-L72); each frame tool writes its own. Test: [`deepskyproc/tests/gear_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/tests/gear_check.py#L228).
5. [`astrocore/platesolve.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/platesolve.py#L215-L216).
6. [`astrocore/finish.py`, the fallback to the stars' own white balance](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/finish.py#L1282).
7. [`astrocore/settings.py`, `merge`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/settings.py#L18). Test: [`astroplan/tests/test_plan.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astroplan/tests/test_plan.py#L497).
8. Code: [`planetproc/config.py`, `RETIRED`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/planetproc/config.py#L170-L172) and [`deepskyproc/config.py`, `RETIRED`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/deepskyproc/config.py#L25-L27). Tests: [`planetproc/tests/test_post.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/tests/test_post.py#L306) and [`deepskyproc/tests/unit_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/tests/unit_check.py#L156).
9. Code: [`astrogui/ui/app.py`, `pyside_missing`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/astrogui/ui/app.py#L21-L35). Test: [`astrogui/tests/core_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/tests/core_check.py#L266).
10. [`planetproc/config.py`, `use_horizons`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/planetproc/config.py#L35).
11. [`astrocore/horizons.py`, its cache](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/horizons.py#L15-L16).
12. Code: [`astrocore/clitools.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/clitools.py#L14); the rule: [the pipeline interface, *Exit codes*](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astro-pipeline-interface.md#L212).
13. Code: [`astrogui/core/bundle.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/astrogui/core/bundle.py#L4-L6). Test: [`astrogui/tests/bundle_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/tests/bundle_check.py#L1).
