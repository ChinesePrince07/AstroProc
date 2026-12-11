# Solar processing (solarproc)

Solar processing turns videos and bursts of photos of the Sun in white light into one sharp picture each.
It finds every Sun capture in your photo library, calibrates and stacks it, sharpens and finishes it, and
joins close-ups taken one after another into a picture of the whole disc. It is for anyone who films the
Sun through a telescope with a solar filter.

> **Safety:** never point a telescope or camera at the Sun without a proper solar filter over the front
> of the optics, or a Herschel wedge. Solar processing only processes the pictures.

How each step works, with its sources and the tests that check it, is in
[How solar processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Put your captures in a folder whose name says Sun or Solar**, anywhere in your photo library, such as
  `Sun/2026-05-01/`. [Library folders](../docs/LIBRARY.md#planets-the-sun-and-the-moon) gives the rules.
  Darks and flats go in folders named so near the captures.
- **Describe your gear** in AstroProc's **Gear** tab: the camera, the telescope, the solar filter, and
  any Barlow lens, reducer or star diagonal, as a setup. Solar processing takes the gear only from there,
  and checks it against every capture [1].
- **Set your site** in AstroProc's **Site** tab. It is used to find which captures were taken during an
  eclipse.

## Quick start

**In AstroProc:** pick **Solar processing** on the left, keep **Pause at the review points** on, and press
**Run now**. The run pauses after the scan so that you can check `catalog.csv`; then press **Continue**.

**From the command line**, in the `_tools/solarproc` folder:

| System | First the scan, then the rest |
|---|---|
| Windows | `.venv\Scripts\python.exe -m solarproc run --root "D:\Astrophotography" --review`, then the command the pause prints |
| macOS and Linux | `.venv/bin/python -m solarproc run --root /data/astro --review`, then the command the pause prints |

**When it has worked**, each capture has a folder of its own, such as
`_processed/Sun/2026-05-01/<capture>_processed-<date and time>_v<version>/`, with `final.png` in it.

## What it reads

In folders whose name says Sun, Solar, Sonne or Soleil (`general.targets`) [2]:

- **Videos:** SER, AVI, and MP4 or MOV from a camera or a phone.
- **Bursts of stills:** JPEG, TIFF, PNG, camera raw (CR2, CR3, NEF, ARW, DNG and others) or FITS files of
  the same size and exposure, taken within `burst.max_gap_s` of each other. A single raw is a capture too.
- **FITS cubes:** many frames in one file.
- **Calibration:** darks, bias frames, flats and flat-darks, in folders named so (`darks`, `flats`,
  `dark flats`), or marked by SharpCap's frame type or a FITS file's `IMAGETYP`.

Each capture is a **whole disc** (all of the Sun in the frame) or a **close-up** of its surface.

## What it does

For each capture [3]:

| Step | What happens |
|---|---|
| Calibrate | A dark from the same camera, size, gain and exposure, or a bias; hot pixels; a flat from the same session, less its flat-dark, which takes out dust, vignetting and a filter's rings. A dusty flat from another session gives a warning. |
| Stack | A whole disc is followed frame by frame, and the best frames are kept for each part of the disc. A close-up is aligned on its granulation. |
| Check the gear | The disc's measured size against the size the setup and the Sun's distance give. A mismatch pauses the run. |
| Sharpen | The blur, measured across the limb, is undone as far as the noise allows. |
| Limb darkening | Always measured, and divided out as far as `finish.flatten_limb` says, from 0 (as it looks) to 1 (an evenly lit disc). |
| Contrast | Sunspots, faculae and granulation are raised by `finish.contrast`. |
| Colour | `neutral` grey, a warm `solar` tint, or `as-shot`. |
| Orientation | `solar` (the Sun's north up), `celestial` (north up, east left) or `as-shot`. |

A star diagonal's or Herschel wedge's mirror image is turned back first. The setup's filter decides how a
capture is processed; with no filter in the setup, the picture's colour is looked at [4]. H-alpha and
Ca-K captures are finished as white light, with a warning.

**Which way is north:** from `finish.camera_pa_deg` when you give the camera's angle; else from the
disc's drift across the frames with the mount's tracking off [5]. With tracking on and no angle given,
the picture is left as shot, with a warning.

## Mosaics

Close-ups taken one after another, each within `mosaic.max_gap_min` of the one before, with the same
camera, frame size and filter, are a **mosaic** [6]. Each panel is processed as a capture. Then the
panels are aligned on their overlaps, matched in brightness, blended, checked against the Sun's size, and
finished like a whole disc, in `<date>/mosaic_HHMM-HHMM_processed-…/`. A mosaic is turned to north only with
`finish.camera_pa_deg`, since close-ups have no drift to measure.

## Eclipses

A capture taken during a solar eclipse is **left to eclipse processing** (eclipseproc), which makes the
phase composite, the timelapse and the corona [7]. Where it was taken comes from the frames' own GPS,
else from your site. A capture counts when it is:

- between first and last contact at that place (with no site at all: within a few hours of greatest
  eclipse anywhere);
- from frames whose GPS puts them where an eclipse was seen, within 17 hours, since the camera's clock
  may be set to another time zone;
- in a folder named for a solar eclipse, such as `Total Solar Eclipse`, within 17 hours of one anywhere.

Such a capture has the status `handoff` in the catalogue, with a warning. Set
`general.eclipse_frames = process` to stack it here anyway; the Moon's disc is then left out of the stack
and the limb fit.

## What it makes

```
_processed/Sun/catalog.csv, catalog.json           the catalogue (set process = no to leave a capture out)
_processed/Sun/<date>/<capture>_processed-<date and time>_v<version>/
    final.png, final.tif, final.jpg                the finished picture (TIFF: 16-bit)
    stack_linear.tif, noise_linear.tif             the stack and its noise (32-bit float, linear)
    report.json, session.json                      what was done, the gear, the limb, the Sun's P, B0 and L0
    session_health.md, .json                       what happened during the capture
    capture_advice.md, .json                       what to change next time
_processed/Sun/<date>/mosaic_HHMM-HHMM_processed-…/ a mosaic, with coverage.png
```

- **The session health report** follows each capture from its frames: cloud passing, frames where the
  Sun was lost, the seeing getting worse, and drift across the frame [8]. A close-up has no disc to
  follow, so it gets no drift. It only reports.
- **The capture advice** says what to change next time [9]: the focal ratio against the pixel size.
  A focal ratio 3 to 5 times the pixel size in micrometres samples best; this needs the optic's aperture
  in the Gear tab. It also covers clipping or a dim Sun, single frames longer than 20 ms, too few frames, and a slow frame rate. It
  only advises.

## Other commands

- **`list`** shows the folders, captures and mosaics a run would process, for picking with `--only`;
  AstroProc's **Choose…** uses it.
- **`file FILE…`** processes one capture file, or several images as one burst, from outside the library.
- **`scan`** and **`process`** run one stage each; **`init-config FILE`** writes every setting with its
  default.

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (Sun folders are found automatically) or one folder inside it; only ever read (default: general.root in the config) |
| `--out DIR` | Results folder for a single capture (select it with --only); default <library>/_processed/Sun/<date>/<capture> |
| `--output-dir DIR` | Shared output folder: a name inside the library or an absolute path (default _processed) |
| `--config FILE` | JSON settings file (see init-config) |
| `--json` | JSON-lines events on stdout (for AstroProc) |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. --set finish.flatten_limb=0.7 (repeatable; the value is JSON, else text) |
| `--skip-done` | Leave out captures that already have a result (by default every run processes them again into a new <capture>_processed-<YYYYMMDD-HHMM>_v<version> folder) |
| `--overwrite` | Write into the newest existing result folder of a capture instead of a new one |
| `--only ID` | Process exactly this: a folder (Sun/2026-05-01), a capture (Sun/2026-05-01/sun_0930) or a mosaic (Sun/2026-05-01/mosaic_0930-0945, with its panels); a capture named here is processed even if catalog.csv says process = no (repeatable; see the list command) |
| `--match TEXT` | Only captures whose id contains this text, e.g. 2026-05 |
| `--keep-work` | Keep the temporary frame crops (for debugging) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = per capture: the folder's setup, else the camera's locked setup (default auto) |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one |
| `--gear-confirmed` | Carry on when a capture's camera or the Sun's measured size disagrees with the gear setup |
| `--orientation {solar,celestial,as-shot}` | Solar (the Sun's north up; default), celestial (north up, east left) or as-shot |
| `--flatten-limb X` | Limb darkening divided out, 0 (as it looks; default) to 1 (an evenly lit disc) |
| `--colour {neutral,solar,as-shot}` | Neutral grey (default), a warm solar tint, or the camera's colour |
| `--review` | Pause after the scan so you can check catalog.csv (set process = no to leave a capture out) |
| `--from {scan,process}` | First stage to run (e.g. resume after a review) |
<!-- options run: end -->

## Settings

Every setting, with its default, written from the tool itself. Change one with `--set SECTION.KEY=VALUE`,
in a settings file (`init-config FILE` writes one with every default), or in AstroProc's **Settings** tab.

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.root` | `null` | The photo library; normally given with --root |
| `general.output_dir` | `"_processed"` | Shared output folder (a name under the library, or an absolute path) |
| `general.targets` | `["Sun", "Solar", "Sonne", "Soleil"]` | Folder names (words) that hold Sun captures |
| `general.skip_dirs` | `["_processed", "_tools", "pipp_*", "AS_P*", "logs", "Temp", "RS_*", "WJ_*"]` | Folders never searched |
| `general.calibration_dirs` | `["Cameras"]` | Folders of darks, bias and flats (searched as well) |
| `general.work_dir` | `null` | Folder for the frame crops while a capture is stacked (default: system temp) |
| `general.review` | `false` | Pause at the review point (same as run --review) |
| `general.review_points` | `["scan"]` | Where a review pauses: after the catalogue is made |
| `general.site_lat` | `null` | Observing site, degrees north: narrows the eclipse check to the eclipse as seen there, and gives the Sun's size from there |
| `general.site_name` | `""` | A saved site (AstroProc's Site tab) to use for this run; "" = automatic |
| `general.site_lon` | `null` | Observing site, degrees east (west negative) |
| `general.site_h` | `0.0` | Observing site's height, metres |
| `general.eclipse_frames` | `"handoff"` | A capture taken during a solar eclipse: 'handoff' (not processed here, a warning points to eclipseproc) \| 'process' (stacked anyway, the Moon's disc left out of the stack and the limb fit). Choices: `"handoff"`, `"process"`. |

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
| `finish.sharpen` | `"auto"` | 'auto' (the blur measured at the limb undone, as far as the noise allows) \| 'none'. Choices: `"auto"`, `"none"`. |
| `finish.sharpen_strength` | `1.0` | Multiplier on the sharpening (1 = the measured blur undone) |
| `finish.sharpen_cut` | `0.5` | How far past the blur the finest detail is kept (higher = crisper, grainier) |
| `finish.noise_k` | `2.0` | How strictly noisy detail is left unsharpened (higher = smoother) |
| `finish.flatten_limb` | `0.0` | Limb darkening divided out: 0 = the Sun as it looks (darker limb), 1 = an evenly lit disc (more contrast for spots and faculae near the limb) |
| `finish.contrast` | `1.0` | Sunspot, facula and granulation contrast (local contrast); 0 = none |
| `finish.gamma` | `1.0` | 1 = linear; more brightens the mid-tones |
| `finish.colour` | `"neutral"` | 'neutral' (grey, as white light is) \| 'solar' (a warm yellow tint) \| 'as-shot' (the camera's colour). Choices: `"neutral"`, `"solar"`, `"as-shot"`. |
| `finish.orientation` | `"solar"` | 'solar' (the Sun's north up, from the P angle) \| 'celestial' (north up, east left) \| 'as-shot'. North comes from finish.camera_pa_deg, else the disc's drift (tracking off); when neither is known, as shot. Choices: `"solar"`, `"celestial"`, `"as-shot"`. |
| `finish.camera_pa_deg` | `null` | The position angle of the frame's up direction (deg from north through east), when known; leave empty to measure it from the drift |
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
<!-- settings: end -->

## Limits

- **White light only:** H-alpha and Ca-K captures are processed as white light, with a warning.
- **A mosaic's north** needs the camera's angle, `finish.camera_pa_deg`.
- **Tested on synthetic captures:** the end-to-end check builds a drifting whole disc with darks and a
  flat, four mosaic panels, an eclipse capture, and a wrong and a mirrored gear setup [10].

## Tests

From the `_tools/solarproc` folder:

| System | Commands |
|---|---|
| Windows | `.venv\Scripts\python.exe -m pytest -q tests`, then `.venv\Scripts\python.exe tests\synthetic_check.py` |
| macOS and Linux | `.venv/bin/python -m pytest -q tests`, then `.venv/bin/python tests/synthetic_check.py` |

`synthetic_check.py` prints `ALL OK` when every check passes.

## References

1. Code: [`astrocore/lucky/gearcheck.py, check_capture`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/gearcheck.py#L95) and [`astrocore/lucky/gearcheck.py, disc_check`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/gearcheck.py#L217). Tests: [`astrocore/tests/test_lucky_sun.py, test_disc_check_against_the_ephemeris`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L162); [`solarproc/tests/synthetic_check.py, a wrong setup pauses the run, and --gear-confirmed carries on`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/tests/synthetic_check.py#L204).
2. Code: [`astrocore/lucky/captures.py, detect_target`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/captures.py#L71). Test: [`astrocore/tests/test_lucky_sun.py, test_scan_finds_videos_bursts_and_calibration`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L105).
3. Code: [`solarproc/finish.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/solarproc/finish.py) and [`astrocore/lucky/disctool.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/disctool.py). Tests: [`solarproc/tests/test_solarproc.py, test_limb_darkening_kept_or_flattened`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/tests/test_solarproc.py#L40); [`solarproc/tests/test_solarproc.py, test_crop_rotation_and_colour`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/tests/test_solarproc.py#L58).
4. Code: [`astrocore/lucky/lightpath.py, choose`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/lightpath.py#L57). Test: [`astrocore/tests/test_lucky_sun.py, test_light_path_from_setup_or_picture`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L196).
5. Code: [`astrocore/lucky/disctool.py, north`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/disctool.py#L474) and [`astrocore/lucky/disctool.py, rotation`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/disctool.py#L715). Test: [`astrocore/tests/test_lucky_sun.py, test_north_from_drift_and_camera_angle`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L178).
6. Code: [`astrocore/lucky/disctool.py, process_mosaic`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/disctool.py#L751) and [`astrocore/mosaic.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/mosaic.py). Test: [`solarproc/tests/synthetic_check.py, the mosaic`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/tests/synthetic_check.py#L170).
7. Code: [`astrocore/lucky/disctool.py, eclipse_of`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/lucky/disctool.py#L184). Tests: [`astrocore/tests/test_lucky_sun.py, test_eclipse_windows`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L211); [`astrocore/tests/test_lucky_sun.py, test_eclipse_handoff_away_from_the_saved_site`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_lucky_sun.py#L240).
8. Code: [`astrocore/health.py, capture_report`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/health.py#L507). Test: [`astrocore/tests/test_health.py, test_capture_cloud_lost_drift_seeing`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_health.py#L156).
9. Code: [`astrocore/advisor.py, capture_advice`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/advisor.py#L521). Test: [`astrocore/tests/test_advisor.py, test_lucky_sampling`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/tests/test_advisor.py#L37).
10. Test: [`solarproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/solarproc/tests/synthetic_check.py).
