# Lunar processing (lunarproc)

Lunar processing turns videos and bursts of photos of the Moon into one sharp picture each. It finds
every Moon capture in your photo library, calibrates and stacks it, sharpens and finishes it, and reports
the Moon's phase, libration and colongitude. It joins close-ups taken one after another into a picture of
the whole disc, and combines a mono camera's red, green and blue captures into colour. It is for anyone
who films or photographs the Moon through a telescope or a long lens.

How each step works, with its sources and the tests that check it, is in
[How lunar processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Put your captures in a folder whose name says Moon or Lunar**, anywhere in your photo library, such
  as `Moon/2026-05-26/`. [Library folders](../docs/LIBRARY.md#planets-the-sun-and-the-moon) gives the
  rules. Darks and flats go in folders named so near the captures.
- **Describe your gear** in AstroProc's **Gear** tab: the camera, the telescope or lens, any filters, and
  any Barlow lens, reducer or star diagonal, as a setup. Lunar processing takes the gear only from there,
  and checks it against every capture [1].
- **Set your site** in AstroProc's **Site** tab. The Moon's size, libration and drift are then worked out
  as seen from your site rather than from the Earth's centre, which differ by up to about 2 % and a degree
  [2].

## Quick start

**In AstroProc:** pick **Lunar processing** on the left, keep **Pause at the review points** on, and press
**Run now**. The run pauses after the scan so that you can check `catalog.csv`; then press **Continue**.

**From the command line**, in the `_tools/lunarproc` folder:

| System | First the scan, then the rest |
|---|---|
| Windows | `.venv\Scripts\python.exe -m lunarproc run --root "D:\Astrophotography" --review`, then the command the pause prints |
| macOS and Linux | `.venv/bin/python -m lunarproc run --root /data/astro --review`, then the command the pause prints |

**When it has worked**, each capture has a folder of its own, such as
`_processed/Moon/2026-05-26/<capture>_processed-<date and time>_v<version>/`, with `final.png` in it.

## What it reads

In folders whose name says Moon, Lunar, Luna, Mond or Lune (`general.targets`) [3]:

- **Videos:** SER, AVI, and MP4 or MOV from a camera or a phone.
- **Bursts of stills:** JPEG, TIFF, PNG, camera raw (CR2, CR3, NEF, ARW, DNG and others) or FITS files of
  the same size and exposure, taken within `burst.max_gap_s` of each other. A single raw is a capture too.
- **FITS cubes:** many frames in one file.
- **Calibration:** darks, bias frames, flats and flat-darks, in folders named so (`darks`, `flats`,
  `dark flats`), or marked by SharpCap's frame type or a FITS file's `IMAGETYP`.

Each capture is a **whole disc** (all of the Moon in the frame, at any phase) or a **close-up**. Its filter
comes from a FITS file's `FILTER`, a SharpCap or FireCapture settings file, or a word of its file name
that names a colour filter, such as `Moon_221015_R.ser` or `moon_IR685.ser` [4].

## What it does

For each capture [5]:

| Step | What happens |
|---|---|
| Calibrate | A dark from the same camera, size, gain and exposure, or a bias; hot pixels; a flat from the same session, less its flat-dark, which takes out dust and vignetting. A dusty flat from another session gives a warning. |
| Stack | A whole disc, a crescent too, is followed frame by frame, and the best frames are kept for each part of the disc. A close-up is aligned on its craters. |
| Check the gear | The Moon's measured size against the size the setup and the Moon's distance give, crescents too. A mismatch pauses the run. |
| Sharpen | The blur, measured across the **lit** limb only, is undone as far as the noise allows. The dark limb and the terminator are no edge of the blur. |
| Lift the terminator | `finish.terminator_lift`, from 0 to 1, lifts the slow fall of the light towards the terminator while each crater keeps its own shading, so that the bright limb and the terminator both read. The night side stays dark. |
| Contrast | Crater and mare detail are raised by `finish.contrast`. |
| Colour | For a colour camera: `neutral` grey, `natural` (its faint true colour), `mineral` (that colour raised by `finish.saturation`), or `as-shot`. |
| Orientation | `lunar` (the Moon's north up), `celestial` (north up, east left) or `as-shot`. |
| Report | The phase, libration in longitude and latitude, colongitude, the position angles of the axis and the bright limb, the size and the distance, in `report.json`. The lit share is measured too, and a warning asks whether the capture's time is right when it disagrees with the ephemeris. |

A star diagonal's mirror image is turned back first. The setup's filters decide how a capture is
processed: IR-pass, red, ND and polarising filters give a grey finish. With no filter in the setup, the
picture's colour is looked at; deep red alone is a red or IR-pass filter on a colour camera [6].

**Which way is north:** from `finish.camera_pa_deg` when you give the camera's angle. Otherwise it comes
from the disc's drift across the frames with the mount's tracking off, less the Moon's own motion among
the stars. Failing that, it comes from where the lit side lies, at any phase but full [7].

## Colour from a mono camera

A mono camera's captures through red, green and blue filters are a **colour set** when they are taken one
after another, each within `colour_sets.max_gap_min` of the one before, with the same camera and frame
size [8]. A luminance (clear, or UV/IR-cut) or an IR-pass capture can be part of the set too.

- Each channel is processed as a capture of its own, in grey.
- The channels are aligned onto the luminance, else green. They are turned and shifted, which takes out
  field rotation between filters on an alt-az mount. Then the small warp left between them is taken out,
  so that crater rims don't come out coloured.
- The colour is balanced so that the Moon's average is grey. With a luminance (or IR), the brightness and
  detail are the luminance's and the colour is from red, green and blue (`colour_sets.lum_weight`).

The set is finished as `colour_sets.colour` (`mineral` by default, or `natural`), in
`<date>/colour_HHMM-HHMM_processed-…/`.

## Mosaics

Close-ups taken one after another, each within `mosaic.max_gap_min` of the one before, with the same
camera, frame size and filter, are a **mosaic** [9]. Each panel is processed as a capture. Then the
panels are aligned on their overlaps, matched in brightness, blended, checked against the Moon's size, and
finished like a whole disc, in `<date>/mosaic_HHMM-HHMM_processed-…/`. A mosaic is turned to north from
its lit side, or from `finish.camera_pa_deg`.

## Lunar eclipses

A capture taken during a lunar eclipse, between its first and last penumbral contacts, is **left to eclipse
processing** (eclipseproc), which makes the composite of the Earth's shadow and the timelapse [10].
The contacts are the same wherever the Moon is up. A capture in a folder named for a lunar eclipse, within
17 hours of one, counts too. Such a capture has the status `handoff` in the catalogue, with a warning. Set
`general.eclipse_frames = process` to stack it here anyway.

## What it makes

```
_processed/Moon/catalog.csv, catalog.json            the catalogue (set process = no to leave a capture out)
_processed/Moon/<date>/<capture>_processed-<date and time>_v<version>/
    final.png, final.tif, final.jpg                  the finished picture (TIFF: 16-bit)
    stack_linear.tif, noise_linear.tif               the stack and its noise (32-bit float, linear)
    report.json, session.json                        what was done, the gear, the limb, the phase,
                                                     libration and colongitude
    session_health.md, .json                         what happened during the capture
    capture_advice.md, .json                         what to change next time
_processed/Moon/<date>/mosaic_HHMM-HHMM_processed-…/  a mosaic, with coverage.png
_processed/Moon/<date>/colour_HHMM-HHMM_processed-…/  a colour set
```

- **The session health report** follows each capture from its frames: cloud passing, frames where the
  Moon was lost, the seeing getting worse, and drift across the frame [11]. A close-up has no disc to
  follow, so it gets no drift. It only reports.
- **The capture advice** says what to change next time [12]: the focal ratio against the pixel size.
  A focal ratio 3 to 5 times the pixel size in micrometres samples best; this needs the optic's aperture
  in the Gear tab. It also covers clipping or a dim Moon, single frames longer than 20 ms, too few frames, and a slow frame rate. It
  only advises.

## Other commands

- **`list`** shows the folders, captures, mosaics and colour sets a run would process, for picking with
  `--only`; AstroProc's **Choose…** uses it.
- **`file FILE…`** processes one capture file, or several images as one burst, from outside the library.
- **`scan`** and **`process`** run one stage each; **`init-config FILE`** writes every setting with its
  default.

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (Moon folders are found automatically) or one folder inside it; only ever read (default: general.root in the config) |
| `--out DIR` | Results folder for a single capture (select it with --only); default <library>/_processed/Moon/<date>/<capture> |
| `--output-dir DIR` | Shared output folder: a name inside the library or an absolute path (default _processed) |
| `--config FILE` | JSON settings file (see init-config) |
| `--json` | JSON-lines events on stdout (for AstroProc) |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. --set finish.terminator_lift=0.7 (repeatable; the value is JSON, else text) |
| `--skip-done` | Leave out captures that already have a result (by default every run processes them again into a new <capture>_processed-<YYYYMMDD-HHMM>_v<version> folder) |
| `--overwrite` | Write into the newest existing result folder of a capture instead of a new one |
| `--only ID` | Process exactly this: a folder (Moon/2026-05-01), a capture (Moon/2026-05-01/moon_2130), a mosaic (Moon/2026-05-01/mosaic_2130-2145, with its panels) or a colour set (Moon/2026-05-01/colour_2200-2206, with its channels); a capture named here is processed even if catalog.csv says process = no (repeatable; see the list command) |
| `--match TEXT` | Only captures whose id contains this text, e.g. 2026-05 |
| `--keep-work` | Keep the temporary frame crops (for debugging) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = per capture: the folder's setup, else the camera's locked setup (default auto) |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one |
| `--gear-confirmed` | Carry on when a capture's camera or the Moon's measured size disagrees with the gear setup |
| `--orientation {lunar,celestial,as-shot}` | Lunar (the Moon's north up; default), celestial (north up, east left) or as-shot |
| `--terminator-lift X` | How far the dim ground near the terminator is brought up, 0 (as it is) to 1 (default 0.5) |
| `--colour {neutral,natural,mineral,as-shot}` | A colour camera's capture: neutral grey (default), natural, mineral (raised colour) or as shot |
| `--saturation X` | How much 'mineral' raises the colour (default 3) |
| `--review` | Pause after the scan so you can check catalog.csv (set process = no to leave a capture out) |
| `--from {scan,process}` | First stage to run (e.g. resume after a review) |
<!-- options run: end -->

## Settings

Every setting, with its default, written from the tool itself. Change one with `--set SECTION.KEY=VALUE`,
in a settings file (`init-config FILE` writes one with every default), or in AstroProc's **Settings** tab.
`lunarproc_settings.json` in the tool's folder is a profile that AstroProc lists.

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.root` | `null` | The photo library; normally given with --root |
| `general.output_dir` | `"_processed"` | Shared output folder (a name under the library, or an absolute path) |
| `general.targets` | `["Moon", "Lunar", "Luna", "Mond", "Lune"]` | Folder names (words) that hold Moon captures |
| `general.skip_dirs` | `["_processed", "_tools", "pipp_*", "AS_P*", "logs", "Temp", "RS_*", "WJ_*"]` | Folders never searched |
| `general.calibration_dirs` | `["Cameras"]` | Folders of darks, bias and flats (searched as well) |
| `general.work_dir` | `null` | Folder for the frame crops while a capture is stacked (default: system temp) |
| `general.review` | `false` | Pause at the review point (same as run --review) |
| `general.review_points` | `["scan"]` | Where a review pauses: after the catalogue is made |
| `general.site_lat` | `null` | Observing site, degrees north: gives the Moon's size, libration and drift as seen from there (about 2 % and 1 degree from Earth's centre) |
| `general.site_name` | `""` | A saved site (AstroProc's Site tab) to use for this run; "" = automatic |
| `general.site_lon` | `null` | Observing site, degrees east (west negative) |
| `general.site_h` | `0.0` | Observing site's height, metres |
| `general.eclipse_frames` | `"handoff"` | A capture taken during a lunar eclipse: 'handoff' (not processed here, a warning points to eclipseproc) \| 'process' (stacked anyway). Choices: `"handoff"`, `"process"`. |

**`burst`**

| Setting | Default | What it does |
|---|---|---|
| `burst.max_gap_s` | `8.0` | Still files further apart than this start a new capture |
| `burst.min_frames` | `1` | Fewer files than this in a group are left out (1: a single raw is a capture) |

**`calibration`**

| Setting | Default | What it does |
|---|---|---|
| `calibration.use_darks` | `true` | Subtract a dark (or bias) of the same camera, size, gain and exposure |
| `calibration.use_flats` | `true` | Divide by a flat of the same camera and frame size from the session |
| `calibration.max_exposure_mismatch` | `0.15` | A dark's exposure within this share of the capture's |
| `calibration.flat_max_days` | `0.0` | A flat from another session up to this many days away (0: same session only) |
| `calibration.hot_pixel_sigma` | `6.0` | Hot pixels in the dark (or the frames' median) this far above their neighbours |
| `calibration.max_frames` | `200` | Frames combined into a master dark or flat |

**`stack`**

| Setting | Default | What it does |
|---|---|---|
| `stack.keep_fraction` | `"auto"` | Share of frames each alignment point keeps: 'auto' (by the frame count, more when the seeing was even), or a share (0.5) or percentage (50) |
| `stack.preselect_fraction` | `0.6` | The globally best share kept for the ranking per alignment point |
| `stack.min_frames` | `5` | At least this many frames stacked (of a capture that has them) |
| `stack.max_frames` | `1500` | At most this many frames stacked per alignment point |
| `stack.local_align` | `"auto"` | Alignment points over the disc (auto: when the disc is 60 px or more) |
| `stack.split_alignment` | `false` | Bayer frames: alignment measured on half the pixels, stacked on the other |
| `stack.ap_size` | `"auto"` | Alignment-point box in px, or 'auto' |
| `stack.drizzle` | `"auto"` | 1.0, 1.5, 2.0 or 'auto' (1: the camera's own resolution). Choices: `"auto"`, `1.0`, `1.5`, `2.0`. |
| `stack.reference_frames` | `25` | The best frames averaged into the reference the others are aligned to |

**`finish`**

| Setting | Default | What it does |
|---|---|---|
| `finish.sharpen` | `"auto"` | 'auto' (the blur measured at the lit limb undone, as far as the noise allows) \| 'none'. Choices: `"auto"`, `"none"`. |
| `finish.sharpen_strength` | `1.0` | Multiplier on the sharpening (1 = the measured blur undone) |
| `finish.sharpen_cut` | `0.5` | How far past the blur the finest detail is kept (higher = crisper, grainier) |
| `finish.noise_k` | `2.0` | How strictly noisy detail is left unsharpened (higher = smoother) |
| `finish.terminator_lift` | `0.5` | The stretch: how far the dim ground near the terminator is brought up towards the bright limb (0 = as it is, 1 = all of the disc evenly bright); the craters' own shading is kept |
| `finish.contrast` | `0.5` | Crater and mare detail (local contrast); 0 = none |
| `finish.gamma` | `1.0` | 1 = linear; more brightens the mid-tones |
| `finish.colour` | `"neutral"` | A colour capture: 'neutral' (grey, as the Moon looks) \| 'natural' (its faint true colour, balanced) \| 'mineral' (that colour raised by finish.saturation: the "mineral Moon") \| 'as-shot' (the camera's colour). Choices: `"neutral"`, `"natural"`, `"mineral"`, `"as-shot"`. |
| `finish.saturation` | `3.0` | How much 'mineral' raises the colour (1 = as natural) |
| `finish.colour_smooth_px` | `"auto"` | The colour smoothed over this many px (colour noise), or 'auto' (from finish.saturation) |
| `finish.orientation` | `"lunar"` | 'lunar' (the Moon's north up, from its axis) \| 'celestial' (north up, east left) \| 'as-shot'. North comes from finish.camera_pa_deg, else the disc's drift (tracking off), else where the lit side lies (any phase but full). Choices: `"lunar"`, `"celestial"`, `"as-shot"`. |
| `finish.camera_pa_deg` | `null` | The position angle of the frame's up direction (deg from north through east), when known; leave empty to measure it |
| `finish.margin` | `0.08` | Space around a whole disc in the finished picture (share of its diameter) |

**`mosaic`**

| Setting | Default | What it does |
|---|---|---|
| `mosaic.enabled` | `true` | Close-ups taken one after another assembled into a full-disc mosaic |
| `mosaic.max_gap_min` | `15.0` | Panels starting more than this after the one before start a new mosaic |
| `mosaic.min_panels` | `2` | A mosaic needs at least this many close-ups |
| `mosaic.rotate` | `true` | Panels may be turned against each other (alt-az mounts, field rotation) |
| `mosaic.brightness` | `"gain_offset"` | 'gain_offset' \| 'gradient' \| 'none': how each panel is matched. Choices: `"gain_offset"`, `"gradient"`, `"none"`. |
| `mosaic.blend` | `"multiband"` | 'multiband' \| 'feather'. Choices: `"multiband"`, `"feather"`. |

**`colour_sets`**

| Setting | Default | What it does |
|---|---|---|
| `colour_sets.enabled` | `true` | A mono camera's captures through red, green and blue (and luminance or IR-pass) filters, one after another, combined into a colour picture |
| `colour_sets.max_gap_min` | `15.0` | A capture starting more than this after the one before starts a new set |
| `colour_sets.rotate` | `true` | The channels may be turned against each other (field rotation) |
| `colour_sets.local_align` | `true` | What is left between the channels after that (each stack's own small warp) taken out too, so crater rims don't come out coloured |
| `colour_sets.lum_weight` | `1.0` | With a luminance (L or IR): its share of the brightness (1 = all of it, 0 = RGB's own) |
| `colour_sets.colour` | `"mineral"` | A colour set's colour: 'mineral' \| 'natural' (finish.colour is for colour cameras; a colour set is shot for its colour). Choices: `"mineral"`, `"natural"`. |
<!-- settings: end -->

## Limits

- **Tested on synthetic captures:** the end-to-end check builds a drifting gibbous Moon with darks and a
  flat, a colour camera turned 25°, and four mosaic panels. It adds an LRGB set with field rotation, a
  lunar eclipse capture and a wrong gear setup [13]. Reports from real captures are welcome.
- **No feature labels, no earthshine HDR,** and no finish fitted to hand-processed pictures, as planetary
  processing's `fit` does.
- **A colour set** must be whole discs, or close-ups of one field; mosaics of colour sets aren't assembled.
- **The Moon's ephemeris** is the built-in one, which works offline; JPL Horizons isn't asked.

## Tests

From the `_tools/lunarproc` folder:

| System | Commands |
|---|---|
| Windows | `.venv\Scripts\python.exe -m pytest -q tests`, then `.venv\Scripts\python.exe tests\synthetic_check.py` |
| macOS and Linux | `.venv/bin/python -m pytest -q tests`, then `.venv/bin/python tests/synthetic_check.py` |

`synthetic_check.py` prints `ALL OK` when every check passes.

## References

1. Code: [`astrocore/lucky/gearcheck.py, check_capture`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/gearcheck.py#L95) and [`astrocore/lucky/gearcheck.py, disc_check`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/gearcheck.py#L217). Tests: [`lunarproc/tests/synthetic_check.py, the check on a gibbous Moon`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/tests/synthetic_check.py#L187); [`lunarproc/tests/synthetic_check.py, a wrong setup pauses the run, and --gear-confirmed carries on`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/tests/synthetic_check.py#L294).
2. Code: [`lunarproc/pipeline.py, moon_report`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/lunarproc/pipeline.py#L50) and [`astrocore/sunmoon.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/sunmoon.py). J. Meeus (1998), *Astronomical Algorithms*, 2nd edition, Willmann-Bell: chapter 40, parallax.
3. Code: [`astrocore/lucky/captures.py, detect_target`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/captures.py#L71). Test: [`astrocore/tests/test_lucky_sun.py, test_scan_finds_videos_bursts_and_calibration`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L105).
4. Code: [`astrocore/lucky/lrgb.py, channel_of`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/lrgb.py#L50). Tests: [`astrocore/tests/test_lucky_moon.py, test_channel_of`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L115); [`astrocore/tests/test_lucky_moon.py, test_filters_from_names_and_settings`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L188).
5. Code: [`lunarproc/finish.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/lunarproc/finish.py) and [`lunarproc/pipeline.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/lunarproc/pipeline.py). Tests: [`lunarproc/tests/test_lunarproc.py, test_terminator_lift_brings_up_the_dim_ground`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/tests/test_lunarproc.py#L40); [`lunarproc/tests/test_lunarproc.py, test_moon_report_and_phase_names`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/tests/test_lunarproc.py#L93).
6. Code: [`astrocore/lucky/lightpath.py, guess`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/lightpath.py#L27). Test: [`astrocore/tests/test_lucky_moon.py, test_lightpath_moon_names`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L85).
7. Code: [`astrocore/lucky/disctool.py, north`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/disctool.py#L474) and [`astrocore/lucky/orient.py, north_from_bright_limb`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/orient.py#L173). Tests: [`astrocore/tests/test_lucky_moon.py, test_north_from_the_lit_side`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L54); [`astrocore/tests/test_lucky_moon.py, test_drift_offset_moon_and_sun`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L69).
8. Code: [`astrocore/lucky/lrgb.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/lrgb.py). Tests: [`astrocore/tests/test_lucky_moon.py, test_colour_sets_grouped`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L125); [`astrocore/tests/test_lucky_moon.py, test_register_and_combine_lrgb`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_moon.py#L151).
9. Code: [`astrocore/lucky/disctool.py, process_mosaic`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/disctool.py#L751) and [`astrocore/mosaic.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/mosaic.py). Test: [`lunarproc/tests/synthetic_check.py, the mosaic`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/tests/synthetic_check.py#L234).
10. Code: [`astrocore/sunmoon.py, eclipse_at`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/sunmoon.py#L862) and [`astrocore/lucky/disctool.py, eclipse_of`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/disctool.py#L184). Tests: [`astrocore/tests/test_lucky_sun.py, test_eclipse_windows`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L211); [`lunarproc/tests/synthetic_check.py, the hand-off`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/tests/synthetic_check.py#L262).
11. Code: [`astrocore/health.py, capture_report`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/health.py#L507). Test: [`astrocore/tests/test_health.py, test_capture_cloud_lost_drift_seeing`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_health.py#L156).
12. Code: [`astrocore/advisor.py, capture_advice`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/advisor.py#L521). Test: [`astrocore/tests/test_advisor.py, test_lucky_sampling`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_advisor.py#L37).
13. Test: [`lunarproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/lunarproc/tests/synthetic_check.py).
