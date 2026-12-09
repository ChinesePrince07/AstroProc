# AstroProc user guide

A short tour: try the tools on a small sample library, see what they write, then point them at your
own photos. Each tool's own README has the full list of stages and settings.

## 1. Set up

Follow *Getting started* in the [README](../../README.md): either unpack the download for your system and
start AstroProc, which offers to set up the tools on its first start, or clone the source and run the
one-click setup (`setup.bat`, `setup.command` or `setup.sh`, at the top of the AstroProc folder). Either way
every tool gets its own environment, and AstroProc is the window that runs them all. Your photos stay
where they are: you point AstroProc at them in section 5. You can also run any tool from the command line.

This guide, and every tool's README, are also in AstroProc's **Help** tab (press F1), so you can read
them without leaving the window.

## 2. Try the sample library

[`sample_data/`](../sample_data) holds a small **synthetic** photo library (about 22 MB). No photo in
it is real and nothing in it belongs to a person. The only places in it are public ones (the Royal
Observatory, Greenwich, and Hallgrímskirkja in Reykjavík, for the eclipse), and every picture has a
known answer, so you can tell whether a tool did its job.

| folder in `sample_data/library` | what is in it | tool |
|---|---|---|
| `NGC 9999 - Sample Nebula/2026-01-15` | 8 light, 3 dark, 3 flat and 3 bias FITS frames of a star field with a nebula (a colour sensor, 120 s each, dithered) | deepskyproc |
| `Jupiter/2026-01-10` | an 80-frame SER video of a banded planet, and a dark | planetproc |
| `Moon/2026-05-26` | a 30-frame SER video of the Moon (waxing gibbous, drifting across the frame), darks and a flat | lunarproc |
| `Sun/2026-05-01` | a 30-frame SER video of the Sun with two spots, darks and a flat | solarproc |
| `Total Eclipse/2026-08-12` | the total solar eclipse of 12 August 2026 from Reykjavík: 54 DNG raws from a DSLR on a small refractor (partial phases through a solar filter, diamond rings and beads, three brackets of the corona), flats, darks and bias; the camera's clock is 83 s fast | eclipseproc |
| `C2020 F3 NEOWISE/2020-07-18` | comet NEOWISE from Greenwich: 23 DNG raws from a DSLR with a 200 mm lens (30 s frames, one under passing cloud, and three 2 s frames), darks, flats and bias; the comet moves along its real track (JPL Horizons) among the real stars (Gaia) | cometproc |

Beside the library are `sample_gear.json` (the cameras and optics that "took" them),
`sample_site.json` (the Royal Observatory, Greenwich, and the eclipse's site in Reykjavík) and
`sample_astroplan.json` (astroplan's watch list for the sample run). The sample run uses these
files and never your own.

**Run all seven tools** (from the `_tools` folder):

```
python sample_data/run_samples.py
```

It takes a minute or two. Each tool runs in its own environment if the one-click setup made one,
else in the Python you ran it with (which then needs every tool's requirements). `--only
eclipseproc,cometproc` runs some of them. astroplan plans the watch list for the nights from
10 January 2026 (the night the sample Jupiter was taken), lists the eclipses of 2026 (the sample's is
among them) and makes a shooting plan for the sample eclipse. cometproc and astroplan ask JPL
Horizons for positions the first time, so they need the internet once.

**Or in AstroProc:** the tour AstroProc shows on its first start (again with **Take the tour** in the
**Help** tab) ends with **Try the sample**, which runs Deep-sky processing on a copy of the sample library
with the sample's own gear and site, and opens its results. For another tool, pick it in the **Run** tab, set
**Folder** to `_tools/sample_data/library`, and Run. The sample cameras are not in *your* gear file, so a tool may pause at its gear check and say
so; **Continue** carries on with what it found. (Setting your own gear is section 5.)

**To make the library again** (the seeds are fixed, so it comes out the same): `python sample_data/make_sample_data.py`.

The pictures that come out:

![The four tools' finished pictures from the sample library](images/sample-results.jpg)

The planet is a crude disc and the Sun's granulation a texture, so these are not pretty; they show
that stacking, calibration and sharpening recover the shapes that were put in. On the Moon the
terminator and the crater shading are kept readable, and the Sun has had its limb darkening measured
and the two spots kept.

![The eclipse's phase composite and corona, and the comet](images/sample-eclipse-comet.jpg)

eclipseproc finds the camera's clock error and its angle on the sky from the frames, lays the phases
out along the Sun's real path and merges the brackets into one picture of the corona. cometproc
measures the image scale from the comet's motion against the stars (and JPL Horizons), stacks once
on the stars and once on the comet, and sets the passing-cloud frame aside. The sample's sensor is
small, so these pictures are small too.

## 3. What a tool writes

Everything goes into a `_processed` folder inside your library, sorted by object and date. **Every run
gets its own folder**, stamped with the time and the tool's version, and **nothing is overwritten**:

```
_processed\
  Jupiter\2026-01-10\2026-01-10-0300_0__processed-20261205-2207_v1.0.0\
  Moon\2026-05-26\moon_0200_processed-20261205-2207_v0.2.5\
  Sun\2026-05-01\sun_1400_processed-20261205-2207_v0.2.5\
  NGC 9999 - Sample Nebula\
    2026-01-15_processed-20261205-2207_v1.0.0\       that night: grading, calibration, one stack per setup
    combined_processed-20261205-2207_v1.0.0\         all nights together, finished
```

(Your stamps and versions will differ.) Your originals are only ever read.

In a **planet, Sun or Moon** result folder:

| file | what it is |
|---|---|
| `final.png`, `final.tif` (and `final.jpg` for the Sun and Moon) | the finished picture |
| `stack_linear.tif`, `noise_linear.tif` | the stack before any stretch, and its noise: for your own editing |
| `report.json` | everything measured and chosen: the gear it matched, the frames kept, the settings, warnings |
| `session.json` | the capture's record |

For **deep-sky**, the combined folder has `<optics>\finished\` with `natural.jpg`, `enhanced.jpg`,
`hdr.jpg`, the matching 16-bit `.tif` files, `linear_calibrated.fits` (the calibrated stack, linear,
for editing in other programs), the star colours and the background model. A night's folder holds
`manifest.csv` (each frame, its grade and why it was kept or not), `calibration_plan.csv` (which
darks, flats and bias were used) and `contact_sheets\`.

![One frame, the night's stack and the finished picture](images/sample-nebula-steps.jpg)

Left to right: a single light frame, with its vignetting and sky glow and the nebula barely visible; the stack of the night, calibrated and aligned; and the finish, which removes the background,
sets the colour from the stars and stretches. The sample has no plate solve (ASTAP is a separate
download, see [`DATA-CREDITS.md`](../../DATA-CREDITS.md)), so the colour comes from the stars' own balance.

## 4. Reading a run

- **The window** shows each stage's progress. With *pause at review points* on (the default), a tool
  stops after cataloguing and grading so you can look at what it found, then **Continue**.
- **Warnings** are in the log and in `report.json`: a gear that doesn't match, too few frames, a flat
  that doesn't fit. A warning is not an error: the picture is still written.
- **The calibration check** compares each flat with the frames it corrects: how old it is against
  them, whether another flat fits better and, for deep-sky and comet nights that drifted or were
  dithered, the dust shadows the flat missed (or dust on the flat that has since moved), named by
  where they are ("top-left") and ringed in `calibration_check.jpg` beside the stack. Dust moves when
  the camera comes off, so the usual cure is a flat shot on the same night.
- **The session health report**, `session_health.md` in the run's folder (and the log), tells what
  happened during the night or the capture, as a timeline from each frame's own numbers: "star count
  fell 45 % and the sky rose 1.8x from 02:10 to 02:40: cloud or haze", trailing, soft stars, the
  optics still cooling, focus drift, gaps, and, once the frames are aligned, drift without dithering
  ("dither next time") or a meridian flip. For a planet, Sun or Moon video it tells of cloud passing,
  frames where the target was lost, the seeing changing and the target drifting across the frame. It
  only reports: it explains the rejects, and what to change at the telescope next time.
- **The capture advice**, `capture_advice.md` beside it (and the log), says what to change next
  time, from the same numbers. For a deep-sky or comet night, per group of frames: whether the subs
  were long enough to lift the sky's noise well above the camera's read noise (measured from your
  bias or darks: "subs of 4 s ... read noise adds 68 % to each frame's noise. Subs of 30 s would lift
  the sky's noise to 2.0x the read noise"), whether and by how much to dither, whether the stars are under- or
  oversampled for the pixels, and for a comet the longest sub before its motion smears the coma. For
  a planet, Sun or Moon video: whether the f-ratio suits the pixel size (3 to 5 times the pixel size
  in micrometres, so f/11 to f/19 for 3.75 um pixels; a Barlow too many, or too few), clipping or a
  dim picture, frames too long for the seeing, too few frames, and a planet capture longer than its
  rotation allows. For an eclipse: the partial phases' exposure and how wide the totality bracket
  was. The planner gives the same sampling warning before you go out (the framing preview and the
  plan, from the seeing setting). Advice only: nothing in the result changes.
- **The optics history** keeps one line per deep-sky or comet night and setup in
  `_processed\_calibration\optics_history.csv`: the stars' size and roundness, the star count, the sky,
  how high the target was and the Moon. Once a setup has four nights, a drift is flagged in the log
  ("star size up 29 % since October 2026 on this setup: check focus, collimation and spacing"), and the
  Results tab's **Optics history** button draws each setup's nights as a chart. One soft night is the
  seeing; two in a row after several good ones usually mean the focus, the collimation or the spacing
  moved. It only reports.
- **Satellite and plane trails** in deep-sky and comet frames are found and left out of the frame
  they cross before stacking, so they don't show even in a stack of three frames. The log says how
  many frames carried one ("1 of 11 frames carried satellite or plane trails; 0.25 % of pixel values
  masked before stacking; no frame discarded"), and `trails.jpg` beside the stack (for a comet, beside
  `locate.json`) draws each on its frame. A comet's own tail is never taken for one.
- To redo only the end of a run (a different finish, say), start from a later stage
  (`--from finish`); it reuses what came before, in a new stamped folder.

## 5. Your own library

Keep the library as one folder with a folder per target, and per date inside it, wherever you like
(any drive; nothing is moved or copied). AstroProc asks for its path the first time it starts (change it
later in **AstroProc settings…** → *Photo library*; on the command line it is `--root`); the tools find
their own material in it and write the results to `<library>\_processed`.

| you shot | name the folder | tool |
|---|---|---|
| nebulae, galaxies, clusters | starts with a catalogue designation: `M42 - Orion Nebula`, `NGC 7000`, `IC 434`. Other names: `--set general.target_include='["Night Sky"]'`, or `--set general.target_mode=any` | deepskyproc |
| comets | starts with the comet's designation (`C2020 F3 NEOWISE`, `12P Pons-Brooks`) or contains "comet" | cometproc |
| planets | a folder per planet (`Jupiter`, `Saturn`, `Mars`), a folder per date | planetproc |
| the Sun, the Moon | a name that says `Sun` / `Solar`, `Moon` / `Lunar` | solarproc, lunarproc |
| eclipses | a name with "eclipse"; frames taken during one are also found by their dates | eclipseproc |

Darks, flats and bias frames go in folders named so (`Darks`, `Flats`, `Bias`), next to the lights or
at the top of the library; FITS files also say what they are in their `IMAGETYP`. Between them the tools read camera raw files (Canon, Nikon, Sony and the like), FITS, SER and other
videos, and JPEG, TIFF and PNG; each tool's README lists what it takes.

**Tell it your equipment, once.** In AstroProc's **Gear** tab, add your camera, telescope or lens, and
a setup that ties them together (and filters, a Barlow or reducer if you use them); leave the
setups unlocked and the tools match each capture themselves (a telescope camera with several setups: the one that fits
the image scale they measure, pausing only when they can't tell), or lock one setup to a camera to force it. In the **Site** tab, enter where you observe from. Both are saved next to the tools
(`astro_gear.json`, `astro_site.json`) and used by every tool, so the image scale is checked against
what the frames measure, and the Sun, Moon, planets and eclipses are placed in your sky. The site file
is never part of the repository.

## 6. If something goes wrong

Start with **Check setup** in AstroProc's toolbar (or double-click `_tools\doctor.bat`; `./_tools/doctor.sh`
on macOS and Linux). It checks each tool's environment, ASTAP, disk space, your gear and site files and the
online services from your computer, and says how to fix what it finds. **Copy report** gives you the
results to paste into a bug report.

- **A button or setting is greyed out**: it doesn't apply to what is selected (or, for **Run now**, a run is
  going: use **Add to queue**). Hold the mouse over it and it says why.
- **"No targets found"** (deepskyproc): the folder name doesn't start with a catalogue designation;
  see the table above.
- **A gear-check pause**: the frames' camera or focal length doesn't match your setups, or the image
  scale measured from the frames disagrees with the setup. Add the missing setup in the Gear tab, or
  **Continue** to use what it found anyway (`--gear-confirmed`).
- **"ASTAP not found"**: no plate solve. The tools still work; the photometric colour (from Gaia) and some
  sky checks in deepskyproc and cometproc need a plate solve (ASTAP) and an internet connection.
- **Offline**: planetproc falls back to a built-in ephemeris; the others to their built-in ones for the
  Sun and Moon. Orbits for comets and asteroids need a download.
- **Anything else**: press **Bug report** beside the run's log (or select the run in the Queue tab
  first). It makes a zip of the log, reports, settings and versions, with folder paths, your user name
  and your observing site taken out. Nothing is sent: look through the zip (names of folders and files
  inside your library are kept), then open an issue and attach it; see
  [`CONTRIBUTING.md`](../../CONTRIBUTING.md).
