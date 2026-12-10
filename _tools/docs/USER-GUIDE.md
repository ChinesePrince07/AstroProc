# AstroProc user guide

This guide takes you from a fresh install to your first results: the sample library, then your own
photos. It uses AstroProc's window throughout. Every tool can also run from the command line; each
tool's guide shows how.

**Before you start:** install AstroProc and let it set up its tools, as [Install](INSTALL.md)
says. The words this guide uses are explained in the [glossary](GLOSSARY.md).

You can read this guide, and every other, inside AstroProc: press F1 for the **Help** tab.

## 1. Try the sample library

AstroProc comes with a small sample library: made-up photos of a nebula, Jupiter, the Moon, the
Sun, a total solar eclipse and a comet. Every picture in it was made by a script with a known
answer, so you can see whether a tool did its job. None of it is a real photo [1].

**In the window:** open the **Help** tab and press **Take the tour**. Its last step, **Try it on the
sample library**, copies the sample library into AstroProc's own folder and runs Deep-sky processing
on it, with the sample's own gear and site. Your library, gear and site are not touched [2]. When the
run ends, the **Results** tab shows what it made.

**Another tool on the sample:** pick the tool on the left. On the **Run** tab, press **Browse…** next to
**Folder** and choose `_tools/sample_data/library` in your AstroProc folder, then press **Run now**.
The sample's cameras are not in your gear, so the tool may pause at its gear check and say so.
Press **Continue** to carry on.

What is in the sample library [1]:

| Folder in `_tools/sample_data/library` | What is in it | Tool |
|---|---|---|
| `NGC 9999 - Sample Nebula/2026-01-15` | 8 exposures of 120 s of a star field with a nebula, with darks, flats and bias frames | Deep-sky processing |
| `Jupiter/2026-01-10` | A video of 80 frames of a banded planet, and a dark | Planetary processing |
| `Moon/2026-05-26` | A video of 30 frames of the Moon, with darks and a flat | Lunar processing |
| `Sun/2026-05-01` | A video of 30 frames of the Sun with two spots, with darks and a flat | Solar processing |
| `Total Eclipse/2026-08-12` | 54 raw photos from a camera on a small telescope, from the partial phases to the corona, with flats, darks and bias frames | Eclipse processing |
| `C2020 F3 NEOWISE/2020-07-18` | 23 raw photos of comet NEOWISE through a 200 mm lens, one of them under passing cloud | Comet processing |

The sample's comet moves along the real comet's path among real stars [3], and the eclipse is the
real one of 12 August 2026, seen from Reykjavík [4].

![The finished pictures of four tools on the sample library](images/sample-results.jpg)

![The eclipse's phase composite and corona, and the comet](images/sample-eclipse-comet.jpg)

The sample's pictures are small and plain on purpose. They show that each step works: the stack
recovers the shapes that were put into the frames, and the calibration takes out what the camera
and the optics added.

## 2. Choose your photo library

Your photo library is the folder that holds your astro photos and videos. It can be on any drive, and
it can be organised your way, as long as the folder names tell the tools what is in them:

- a deep-sky object's folder starts with its catalogue name: `M42 - Orion Nebula`, `NGC 7000`;
- planets, the Sun and the Moon: a folder on the way to the files is named after them: `Jupiter`,
  `Sun`, `Moon`;
- a comet's folder starts with its designation, such as `C2020 F3 NEOWISE`, or contains "comet";
- an eclipse's folder contains "eclipse".

[Library folders](LIBRARY.md) gives each tool's rules, with examples, and where to keep darks, flats
and bias frames.

To choose it, press **AstroProc settings…** at the top of the window, and pick the folder under
*Photo library*. AstroProc asks for it on its first start. Nothing is copied or moved.

## 3. Describe your gear and your site

The tools measure your pictures in pixels. To turn that into sizes on the sky, and to check that
nothing is off, they need to know your equipment and where you are.

- **Gear tab:** add your camera and your telescope or lens, then a **setup** that puts them together,
  with any reducer, Barlow lens or filter you use. You can add several setups. Each tool works out
  which setup took each set of photos.
- **Site tab:** add where you observe from. The tools use it to place the Sun, the Moon, the planets
  and eclipses in your sky.

Both are saved in your AstroProc folder (`_tools/astro_gear.json` and `_tools/astro_site.json`),
and every tool reads them.

## 4. Run a tool

1. Pick the tool on the left.
2. On the **Run** tab, the **Folder** is your photo library. To process one object or one night only,
   choose its folder instead, or press **Choose…** and tick what to process.
3. Leave **All stages** and **Pause at the review points** on, and press **Run now**.

A run goes through the tool's **stages** one after another (for deep-sky: inventory, calibrate, stack,
integrate, finish [5]). The progress bar and the log show each one.

At a **review point** the run pauses, so you can look at what the tool found before it carries on.
The message says what to check, such as which frames it rejected. Press **Continue** when you're
happy. A run can also pause at a **gear check**, when the photos don't match the setup it would use:
fix the setup in the **Gear** tab and run again, or press **Continue** to use it anyway.

To process again from a later stage, for example to finish with other settings, choose that stage in
**All stages, starting at**. The earlier stages' results are reused, and the new results go into a
new folder.

## 5. Process one file

Planetary, solar and lunar processing can process a single video, or a burst of photos, from
anywhere: it doesn't need to be in your photo library.

1. Pick the tool, and on the **Run** tab choose **Other** and **Process one capture file**.
2. In **Extra arguments**, type the file's full path in quotes, for example
   `"D:\Astrophotography\Jupiter\2026-01-10\jupiter_0300.ser"`. For a burst, type each photo's path.
3. Press **Run now**.

The results go into a new folder next to the file, such as `planetproc_jupiter_0300_processed-<date and time>_v<version>`. Since the file may not be in your photo library, they don't go into `_processed` [6].

## 6. Find and read the results

Results go into the `_processed` folder of your photo library, sorted by object and date. The
**Results** tab lists the newest runs of every tool, and **Open results folder** opens the folder.
**Every run makes a new folder**, named with the date and time of the run and the tool's version, so
nothing is ever overwritten. The sample library's runs, for example, make:

```
_processed/
  NGC 9999 - Sample Nebula/
    2026-01-15_processed-20261210-1132_v1.0.7/   one night: sorting, calibration, a stack per setup
    combined_processed-20261210-1132_v1.0.7/     every night together, and the finished pictures
  Jupiter/2026-01-10/2026-01-10-0300_0__processed-20261210-1132_v1.2.5/
  Moon/2026-05-26/moon_0200_processed-20261210-1132_v0.2.7/
  Sun/2026-05-01/sun_1400_processed-20261210-1132_v0.2.7/
  Solar Eclipse/2026-08-12_processed-20261210-1132_v1.0.5/
  C2020 F3 NEOWISE/2020-07-18_processed-20261210-1133_v0.25.11/
```

An eclipse's results go under `Solar Eclipse` or `Lunar Eclipse`, whatever its own folder is called [7].

The pictures to look at first:

| Tool | Finished pictures |
|---|---|
| Deep-sky | `combined_…/<optics>/finished/`: `enhanced.jpg`, `hdr.jpg`, and 16-bit TIFF copies |
| Planets, Sun, Moon | `final.png` and `final.tif` (and `final.jpg` for the Sun and Moon) |
| Eclipse | `hdr/` (the corona) and `composite/` (the phases) |
| Comet | `finished/`: `composite.jpg` (sharp stars and a sharp comet), `comet.jpg`, `hdr.jpg` |

The result folders also hold the stack before any stretching, as a linear TIFF or FITS file, for
finishing in another program, and `report.json` files with everything the tool measured and chose.

### The reports

Each run also writes short reports in plain words, beside its results and in the log. They only
report: they never change a picture [8].

| Report | What it tells you |
|---|---|
| `session_health.md` | What happened during the night or the video, from each frame's own numbers: cloud, haze, trailing, focus drift, the target drifting out of the frame |
| `capture_advice.md` | What to change next time: exposure length, dithering, the focal ratio for your pixel size, the length of a planet video |
| The calibration check | Deep-sky and comet nights: whether each flat fits the frames it corrects, and where it missed dust shadows (`calibration_check.jpg` beside the stack, when it could measure them) |
| `optics_history.md` | Deep-sky and comet nights: star size and shape night by night, and a warning when they drift (focus, collimation) |
| `trails.jpg` | Deep-sky and comet frames: the satellite and plane trails found and left out of the stack (only when there are some) |

A **warning** in the log is not an error: the picture is still written.

## 7. If something goes wrong

Press **Check setup** at the top of the window. It checks the tools, ASTAP (the optional plate
solver), the free disk space, your gear and site files and the online services, and says how to fix
each problem. [Troubleshooting](TROUBLESHOOTING.md) explains the messages you are most likely to see,
and how to send a bug report.

## References

1. The sample library and what is in it: code, [`sample_data/make_sample_data.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/sample_data/make_sample_data.py#L8-L20) (the deep-sky exposures: [line 235](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/sample_data/make_sample_data.py#L235)); test, [`sample_data/test_sample_data.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/sample_data/test_sample_data.py#L40).
2. The tour's last step: code, [`astrogui/core/tour.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/astrogui/core/tour.py#L91-L96) and [`astrogui/ui/main_window.py`, `run_sample`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/astrogui/ui/main_window.py#L795-L798); test, [`astrogui/tests/tour_check.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrogui/tests/tour_check.py#L1).
3. The comet's track from JPL Horizons and its stars from Gaia DR3: [`sample_data/sample_comet.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/sample_data/sample_comet.py#L8-L9); the sources are credited in [`DATA-CREDITS.md`](../../DATA-CREDITS.md).
4. The sample eclipse: [`sample_data/sample_eclipse.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/sample_data/sample_eclipse.py#L1). The path of totality of 12 August 2026 passes over western Iceland, Reykjavík included: NASA Scientific Visualization Studio, [*Animations of the August 12, 2026, Total Solar Eclipse*](https://svs.gsfc.nasa.gov/5656).
5. [`deepskyproc/cli.py`, `STAGES`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/deepskyproc/deepskyproc/cli.py#L47).
6. Code, [`astrocore/lucky/disccli.py`, `cmd_file`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/lucky/disccli.py#L325); test of the `file` command, [`planetproc/tests/test_sample_jupiter.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/planetproc/tests/test_sample_jupiter.py#L31).
7. [`eclipseproc/sessions.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/eclipseproc/eclipseproc/sessions.py#L378).
8. The reports: [`astrocore/health.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/health.py#L1) (tests: [`test_health.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/tests/test_health.py#L56)), [`astrocore/advisor.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/advisor.py#L1) ([`test_advisor.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/tests/test_advisor.py#L23)), [`astrocore/history.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/history.py#L1) ([`test_history.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/tests/test_history.py)), [`astrocore/trails.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/trails.py#L1) ([`test_trails.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/tests/test_trails.py)), and the calibration check's pictures in [`astrocore/stack.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/astrocore/stack.py#L44-L46) ([`test_calcheck.py`](https://github.com/mayersjd/AstroProc/blob/55a3cddb0dbf8c5251c45d24cba51dc7c40853c6/_tools/astrocore/tests/test_calcheck.py)).
