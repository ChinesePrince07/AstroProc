# Changelog

Results are never overwritten: every run writes its own stamped folder
(`<night>_processed-YYYYMMDD-HHMM_v<version>`, since 0.12 the first run too).

## 1.0.7

- The `jpeg` switch is gone from `stack.outputs` and `integrate.outputs`: nothing read it, and the preview JPEGs are always written because AstroProc and the reviews show them. A settings file that still has it loads as before, with a warning that it is no longer used.

## 1.0.6

- Every setting now has a line of help, so the Settings tab's About column explains them all. Before, 9 had none: `general.target_match`, `general.target_exclude`, `inventory.contact_sheets`, the `outputs` and `jpeg_quality` of stack and integrate, and `finish.tiff16` and `finish.jpeg_quality`. `outputs.jpeg` is marked as not read (#148).

## 1.0.5

- A paused run's resume command (after a review or a gear check) now starts with the Python that runs deepskyproc, for example `.venv\Scripts\python.exe -m deepskyproc run ...`, so it can be pasted as printed. Before, it started with a bare `deepskyproc`, which the one-click setup does not install. Needs astrocore 1.1.8.

## 1.0.4

- **Fix** ([#91](https://github.com/mayersjd/AstroProc/issues/91)): on Windows, nights of FITS frames (an
astronomy camera, or the sample library) are read again instead of every file being "could not be read".
Needs astrocore 1.1.5. Results elsewhere are unchanged.

## 1.0.3

- **Fix** ([#15](https://github.com/mayersjd/AstroProc/issues/15), with astrocore 1.1.3): a later stage run with `--overwrite` into the newest run folder (`run --from calibrate --overwrite`) no longer crashes with `SameFileError` while reusing the earlier stages. Needs astrocore 1.1.3. Results are unchanged.

## 1.0.2

- **Fix** ([#55](https://github.com/mayersjd/AstroProc/issues/55), with astrocore 1.1.2): FITS subs from an astronomy camera on a telescope (NINA, ASIAIR, SharpCap, APT) now match your telescope setup by the focal length in their header (`FOCALLEN`, with or without the reducer or Barlow), instead of finding no setup and pausing at the gear check. The gear check no longer calls that focal length a lens on a telescope setup. Results change for such nights: the setup's pixel size and focal length give the image scale, plate-solve hints and reports. No change for DSLR raws.

## 1.0.1

- **Fix**: tzdata is a requirement, so the optics history's local times follow a named site zone on Windows instead of the computer's.

## 1.0.0

- **1.0**: The first public release. Needs astrocore 1.0; `integrate._f` is astrocore's `values.to_float`. No change in any result.

## 0.23.2

- **The integration split**: `integrate_optics` (197 lines) calls its steps (adding the stacks, combining them, writing the files), now functions of their own. Nothing in any result changes.

## 0.23.1

- **Command-line pieces through astrocore**: its parser from astrocore's `clitools`; `main` shorter (a night's run folder and stages, the combined targets and the end of the run are their own functions). The options, their `--help` text and every result are unchanged. Needs astrocore 0.50.

## 0.23.0

- **Optics history across nights** (astrocore 0.47's `history`). After stacking, each light group's row (the accepted lights' median star size in pixels and arcseconds, elongation, star count and sky level, the setup, the target's altitude and the Moon from the shared site file) goes into the library's `_processed\_calibration\optics_history.csv` (a re-run of the night replaces its row), and `optics_history.md` / `.json` beside `manifest.csv` say whether each setup has drifted against its earlier nights (from 4 nights: star size up 25 %, stars less round, fewer stars), also in the log as warnings. AstroProc's Results tab charts it. Results unchanged. Needs astrocore 0.47.

## 0.22.0

- **Capture advice: what to change next time** (astrocore 0.46's `advisor`, the same in every tool). After stacking, `capture_advice.md` (to read) and `capture_advice.json` beside `manifest.csv`, per light group: the sub length against the read noise (the calibrated frames' noise against the group's master bias or dark: "subs of 4 s: the sky's noise is 0.7x the read noise (read-noise limited), so read noise adds 68 % to each frame's noise. Subs of 30 s would lift the sky's noise to 2.0x the read noise"), dithering with an amount from the star size, and the sampling from the measured star size against the image scale. The things to change go in the log too. Nothing in any result changes. Needs astrocore 0.46.

## 0.21.0

- **Satellite and plane trails: reported, and masked before stacking** (astrocore 0.45's `trails`). Each frame is searched for straight streaks while it is measured; streaks at the same place in several frames (spikes, nebula edges, bad columns) are ignored. With `stack.trails` = `mask` (the default) each trail's pixels are left out of its frame before both stacking passes, so a stack too small for the clip (under `stack.min_clip_frames`) or several trails over the same sky can't leak into the result; `report` only reports, `off` skips the search. Each stack's `report.json` → `trails`, `trails.jpg` with the trails drawn, a `trails` map in `maps.npz`, and a log line ("1 of 11 frames carried satellite or plane trails; 0.25 % of pixel values masked before stacking; no frame discarded"). Stacks without trails are unchanged to the bit. Needs astrocore 0.45. Synthetic check: the trails of the 11-, 6- and 3-frame stacks found in their frames only and removed (the 3-frame stack, which can't be clipped, kept 311 ADU of its trail before), none on the night that has none.

## 0.20.0

- **Session health report** (astrocore 0.44's `health`): after the inventory, and again after stacking, `session_health.md` and `.json` in the night's folder tell the night as a timeline per light group: cloud or haze, trailing, soft stars, the sky brightening, the optics cooling, focus drift, gaps, and from the stacks' registration drift without dithering (or frames that hardly moved, or that were dithered), jumps and meridian flips, dimming stars. Listed in the log and in the stages' outputs. Results unchanged. Needs astrocore 0.44. Synthetic check: night 1's steady, undithered drift is found.

## 0.19.0

- **Calibration check: dust and flats against the lights** (astrocore 0.43's `calcheck`). After the inventory, `summary.json`'s `calibration_check`: each group's flat, its age against the lights (a library flat over 30 days away is a warning), a flat that fits the vignetting no better than none, and a library flat that fits clearly better than the one chosen. After stacking, each stack's `report.json` and `stacks\summary.json`: the dust shadows the flat does not cover and the dust the flat carries that the lights no longer have, from the fixed sensor pattern, named by where they are, with the flat set and its age, as warnings with one item per spot, and `calibration_check.jpg` with them ringed. The review pauses after the inventory and after stacking count the warnings. Results unchanged. Needs astrocore 0.43. Synthetic check: the dust shadow the flat misses is found where it is, and only it (the nebula's core is left out).

## 0.18.5

- The warning about old gear settings lists them as its items, one per line in AstroProc's log, and names AstroProc's Gear tab. Needs astrocore 0.41.

## 0.18.4

- `--set` is parsed by `astrocore.settings.apply_sets`, shared by every tool; needs astrocore 0.37. Unchanged for users.

## 0.18.3

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.18.2

- `refresh_results.bat` asks for the photo library (drop it on the file, or type it) instead of using a fixed `D:\Astrophotography`; the old `ci/` workflow copy is gone (the repository's own workflow runs the tests).

## 0.18.1 — the camera's default setup is now "locked"

- Wording, `gear.json` (`how`: "camera locked") and tests, from astrocore 0.35. Nothing else changes.

## 0.18.0 — the plate solve chooses the setup when no default is ticked

- **The image scale chooses among a camera's telescope setups**. A light group from a camera
  with two or more telescope setups and none its default (one camera on a telescope with and without a
  reducer) no longer pauses after the inventory. It is stacked with the camera's pixel size (no focal
  length yet), then the stack's plate solve chooses the setup: the nearest, when it is clearly the
  nearest (within 35 %), recorded in `gear.json` (`how` "camera, then the image scale", `scale_pick`
  with the measured scale and the runner-up). The plate solve gets the setups' middle scale as its
  hint (a blind try follows). Two setups that fit about equally, none that fits, or no plate solve
  (ASTAP missing, `platesolve.check_stacks` off) pause after stacking and list the setups with their
  scales. Groups that match a default, a folder or a lens setup give the same results as before.
  Needs astrocore 0.33.

## 0.17.1 — the gear check's steps from astrocore

- **The gear check's steps are astrocore's** (`astrocore.gearframes`, shared by deepskyproc,
  cometproc and eclipseproc): matching the frames to a setup, what disagrees with their EXIF, the setup
  record, the no-setup fallback, the image-scale check, the focal-length drift and `gear.json`. The tool
  keeps how it measures its image scale. Records and messages unchanged, except: a zoom lens (or the
  EXIF focal length with no setup) is set to the median frame's focal length, each frame counted. Needs astrocore 0.31.

## 0.17.0 — large sensors: the stack in bands of rows

- With astrocore 0.14: when even one stacking worker wouldn't fit with the frame whole, each group
  is stacked in bands of rows (`stack.bands`, "auto"), with exactly the same result. A 61-megapixel
  camera stacks in 16 GB.
- The stacking workers now follow the measured memory for the camera's actual size (they assumed
  8 megapixels), and the stack uses less memory in any case (see astrocore 0.14).
- Checked: the synthetic nights at 1 and 3 bands with one worker give byte-identical stacks and
  finished pictures.

## 0.16.0 — row banding per frame, focal length per frame

- **Row banding removed from each frame before stacking** (astrocore 0.13, `stack.deband_frames`,
  on): 0.15 removed what was left of it in the finished picture; now each frame's rows are evened
  out before the frames are added, so undithered frames that drifted along the rows (the M45
  telescope nights) no longer stack it into streaks. Only frames whose rows clearly stand out from
  their noise are changed. The stack log says how many; `frame_banding` in each stack's report.
- **Each frame's focal length** (`stacks/focal_lengths.csv`: frame, group, time, scale to the
  reference, focal length): from how much its stars had to be scaled to line up with the stack's
  reference frame, whose focal length is the plate-solved one when the stack was solved (else the
  gear's or EXIF's). A summary per group in gear.json and session.json (`frame_focal`); a change of
  more than 1 % over the night (refocused, spacing slipped, zoom knocked) is noted as a warning,
  not a pause. (Frames more than 3 % off the reference don't align at all.)
- Needs astrocore 0.13.

## 0.15.0 — short stacks aligned, colour corners, row banding

- **Short stacks aligned**: three of the M42 telescope stacks (6-8 frames, spread over several
  pointings, so usable over only a quarter to half of their field) were left out as "too few
  stars": star detection measured the noise with the unusable part counted as zeros and found
  nothing. Now it measures it where the stack is usable (astrocore 0.12), and a stack with fewer
  than the usual 8 matches is accepted with 4 when a stack of the same night agrees on its
  rotation and scale (`aligned_by: "same night"` in the report). All three are now used.
- **Colour vignetting** (`integrate.colour_vignetting`, on): each stack's colour change from the
  middle of the field to its edge (a flat from another night: on the 200 mm M42 nights the sky is
  0.9-1.7 % redder in the corners) is measured on the sky and divided out before the stacks are
  combined; green, and so the brightness, untouched. Report: `colour_vignetting` per stack.
  (0.14's finish already hid the pink corner in the pictures; this fixes it in the linear data.)
- **Row banding that changes along the row** (astrocore 0.12's finish): the horizontal streaks of
  the M45 telescope picture (3 s frames, undithered, drifted along the rows).
- Needs astrocore 0.12.

## 0.14.0 — a cleaner, darker finish

Compared with hand-processed pictures (DSS and an editor), the automatic ones had a brighter,
grainier and blotchier sky, black specks, and stars in solid, clipped colours. With astrocore 0.11:

- **`natural` is new**: the sky about 14-18 of 255 (it was 33) and clean -- where there is only sky,
  brightness and colour are averaged out (`finish.background_smoothing`, `sky_smoothing_px`,
  `sky_grain`); the black specks are gone; faint nebulosity and galaxy arms keep their
  brightness above the darker sky (`finish.stretch_level`). On M42, M31 and M45 (200 mm) the
  sky's grain fell 2-3x and its blotches 2x.
- **Stars**: in their true (pale) colour by default (`finish.star_colour = "true"`), without the
  saturation boost (`finish.star_saturation`), cores fading to white; small stars lose their
  red/blue fringes. Stars with a clipped colour channel: 10-20 % -> 1-2 %.
- **Edge tints**: a colour tint along a frame edge (the red strip on the M45 and M31 200 mm
  pictures) is removed with the sky (`finish.background_colour_detail`).
- **Colour balance**: stars inside a bright nebula are no longer trusted; with too few others, the
  balance this camera gave with its other optics is used (the M42 telescope picture's teal core
  and the cyan Pleiades stars came from 72 stars mostly inside M42's glow).
- `eye` is no longer made by default (`natural` now shows stars the same way); add it with
  `finish.looks`.
- Needs astrocore 0.11. Only the finish changed: `run --from finish` re-finishes every target in
  about a minute each.

## 0.13.0 — choose targets and nights

- New `list` command: every target and its nights that a run would process, with the newest run
  folder of each (`--json`: an `items` event). AstroGUI's *Choose…* button shows it with tick
  boxes (`info.choose`).
- New `--only ID` (repeatable) on `run` and every stage: a target folder name for all its
  nights, or `TARGET/YYYY-MM-DD` for one night. Exactly what's named is processed (no cross
  product as with `--target` and `--night`).
- A target with only some nights named is **combined from those nights alone**; its
  `session.json` and `integrate.json` list them (`"nights_chosen": true`).
- A combined run only continues in a run folder made from the same nights (before, an integrate
  after a finish-only run wrote into that run's folder), and a finish-only run finishes the
  newest integration made from the target's nights.
- Needs astrocore 0.10.

## 0.12.0 — every run in a stamped folder

- The first run of a night or of `combined` is stamped too: `<night>_processed-<date-time>_v0.12.0`,
  `combined_processed-...` (it used to go in the plain `<night>` / `combined` folder). Plain
  folders from earlier runs are kept and count as the oldest run. `--out DIR` still writes its
  first run to `DIR` as named. Needs astrocore 0.9.

## 0.11.1 — Windows fixes

- Each stack's `maps.npz` is closed as soon as it is read (astrocore 0.8.1's `load_npz`).
  Windows kept the files open, so the end-to-end test couldn't clean up its folder; the same
  could block moving or deleting result folders while deepskyproc was running.
- Plate solving no longer stumbles over ASTAP output in the Windows code page (astrocore 0.8.1).
- Tests: `synthetic_check.py` closes the `maps.npz` files it reads itself (one stayed open
  until the test ended, so Windows couldn't delete the test's folder).
- Needs astrocore 0.8.1. Results are unchanged; a re-run makes `_v0.11.1` folders as usual.

## 0.11.0 — the gear comes from the shared gear file

- **One source of gear**: the pixel size and focal length come only from the shared gear file
  (`_tools\astro_gear.json`, AstroGUI's Gear tab; `ASTRO_GEAR` overrides the path). Each night's
  light groups are matched to a setup (folder override, lens focal length, the camera's default
  setup), or `--gear-setup NAME` names one for the run. The setup gives the plate-solve hints, the
  stack reports' `image_scale_arcsec_px` and `fwhm_arcsec_median` (and `gear_setup`), the FITS
  `FOCALLEN`/`XPIXSZ`/`TELESCOP` keys and the chart's scale. Without a gear file: EXIF and the
  built-in camera list, as before.
- **Removed settings**: `camera.pixel_um` and `platesolve.focal_mm`. In a settings file or `--set`
  they are ignored with one warning ("settings no longer used: the gear comes only from AstroGUI's
  Gear tab").
- **Gear check**, pausing like a review point (exit 3, even without `--review`): after the
  inventory (the frames' EXIF against the setup) and after stacking (each stack plate-solved and
  its image scale compared with the setup's, 10 %, giving the focal length it implies;
  `platesolve.check_stacks`). The message ends with the command to continue (`--from <next stage>`,
  the `--gear-setup` used, `--gear-confirmed`); continuing skips nights and targets already done.
  Recorded in each night's `gear.json` and `session.json`. The finish warns too when its plate
  solve is more than 10 % off.
- New `--gear-setup` and `--gear-confirmed` on `run` and every stage command; `info` lists
  `requires` and the gear options.
- Tests: `tests/gear_check.py`; every test uses its own gear file (`tests/conftest.py`).
- Needs astrocore 0.8.

## 0.10.0 — no more colour blotches in the sky

- **Large colour blotches in the faint sky** (red, green and blue patches a few hundred pixels
  across, as in the 200 mm M42) are faded: `finish.sky_colour` = `compare` (default: the colour all
  nights agree on is kept, colour that changes from night to night is faded), `smooth` (faded where
  the sky has no brightness to carry colour; used for single-night targets), `neutral` (stronger) or
  `keep`. The comparison is measured while integrating (`maps.npz`), so re-run `--from integrate`.
- **Integration no longer copies one night's sky colour onto the others**: each stack's brightness is
  still matched to the reference with a smooth surface, but its colour only with a quadratic
  (`integrate.colour_match`). Before, the combined picture's large-scale colour was the reference
  night's (0.9 correlation on the 200 mm M42), so adding nights didn't even it out.
- **Photometric colour for wide fields**: Gaia is asked for in ~1.25-degree cones (a 200 mm field
  needs ~20), each answered in seconds, instead of one cone the servers took minutes over; the
  wait per request is 120 s.
- Needs astrocore 0.5.

## 0.9.0 — choosing how the pictures look

- **Picture options** (AstroGUI drop-downs, or `--set`), each a quick `--from finish` away:
  - `finish.star_colour`: `measured` (the camera's colours, as before), `true` (each star's
    temperature colour, pale, as in the eye look; the old value `eye` still works) or `white`;
    `finish.star_colour_amount` from 0 (white) to 1.5 (stronger).
  - `finish.star_reduction`: `off`, `light`, `strong` (smaller stars, nebula untouched).
  - `finish.stretch`: `gentle`, `normal`, `strong` (the faint parts' brightness; `gentle` suits short
    total exposures), and `finish.noise_reduction`: `off`, `light`, `normal`, `strong`. The detailed
    settings behind them (`sky_level`, `shadows_mad`, `denoise`, `colour_denoise`) now default to
    "from the preset" and still win when given.
  - `report.json` of each finish lists the options used.
- **Your own processing is left alone**: folders named like "Manual Processing", "Edits", "Exports",
  "Final", "Backup" or "Temp" are not searched for targets (`general.skip_folders`). 0.8 took the DSS
  results in `Manual Processing\M42 …` (JPEG/TIFF) for targets and made a second, partial set of
  combined folders. Two target folders with the same name: the top-level one is used, with a warning.
- **Gaia mirrors**: photometric colour asks VizieR's mirrors (Harvard, Pune, Tokyo) when Strasbourg
  doesn't answer, and stops asking for the rest of the run when none does.
- Needs astrocore 0.4.

## 0.8.0 — photometric colour, charts, more inputs

- **Photometric colour calibration** (`finish.colour = "auto"`, the new default): with ASTAP
  installed, the integration is plate-solved and its stars matched to Gaia DR3; their BP-RP
  colours set the red and blue gains (a blue cluster stays blue). `colour_calibration.jpg`
  shows the fit. Without ASTAP or internet the star balance is used as before, and the log says
  why. New settings: `platesolve.*`, `finish.photometric_min_stars`, `finish.photometric_mag_limit`.
- **Annotated chart** (`chart.jpg`): RA/Dec grid, NGC/IC/Messier objects in the field (bundled
  OpenNGC), north/east, scale bar, field and orientation. The plate solve also goes into
  `linear_calibrated.fits` as WCS keywords.
- **FITS subs, JPEG/TIFF/PNG-only folders and SER/AVI/MP4 video** are read (FITS `IMAGETYP`
  sorts darks/flats/bias, also in the calibration library). New setting `video.seconds_per_frame`.
- Needs astrocore 0.3.

## 0.7.1 — code cleanup

- Needs astrocore 0.2 (one camera table with more precise pixel sizes, e.g. 4000D 4.29 µm; reader
  registry; unused code removed). Results otherwise unchanged.

## 0.7.0 — shared core

- The building blocks moved to **astrocore** (`_tools\astrocore`), shared with cometproc:
  frames, stars, calibrate, calib_library, stack, finish, render, starcolour, inventory,
  sessions, events, exifcache, cameras and the default settings (`astrocore/defaults.py`).
  deepskyproc keeps its command line, settings and integration. Results, calibration masters,
  caches and settings are unchanged; the old module names (`deepskyproc.frames` …) still work.
- Settings now carry a description and, where the values are fixed, the choices (for AstroGUI).

## 0.6.0 — other cameras, other folder layouts, sharing

- **More cameras.** Canon CR3 and other raw files are read without `exifread`
  (a built-in metadata reader for CR3, RAF and TIFF-based raws: CR2, NEF, ARW,
  DNG, PEF, ORF, RW2). `exifread` is still used first when installed.
- **Fujifilm X-Trans.** Non-Bayer sensors are binned 3×3 into an ordinary
  RGGB mosaic (2/3 the size, no colour artefacts, calibration stays exact).
- **Image scale.** A camera table (pixel pitch per model) gives arcseconds
  per pixel and the star size in arcseconds in each stack's `report.json`
  and the log, when the lens or telescope focal length is known.
  `camera.pixel_um` overrides the table (now `null` = look it up).
- **Any folder names.** `general.target_mode = "any"` treats every
  top-level folder with raw files as a target, so libraries that don't use
  catalogue names (M42, NGC 7000 ...) work.
- **Calibration anywhere.** Top-level folders named like Darks, Flats, Bias
  or Calibration are calibration libraries too (`general.calibration_auto_dirs`);
  a calibration folder whose path doesn't say bias/dark/flat is classified from
  its frames instead of being skipped.
- **Small sets.** A target with only a few frames (fewer than
  `general.min_session_files` on every night) is still processed and stacked,
  even from a single frame (`general.small_sets`).
- **Memory-aware workers.** Default worker counts allow for free memory as
  well as CPU cores (fewer workers on small machines instead of running out).
- **Sharing.** MIT licence, `pyproject.toml` (`pip install .` gives a
  `deepskyproc` command), CHANGELOG, a GitHub Actions workflow (`ci/`) testing on
  Windows and Linux.
  The tests no longer need `fork`, so they run on Windows; quick unit checks in
  `tests/unit_check.py`.

## 0.5.0 — colour and noise fixes

- Sky neutralisation on a smoothed copy, repeated after noise reduction
  (fixes a red cast on faint fields such as M45).
- Noise reduction measures the noise per scale and smooths colour linearly at
  low signal, with a large-scale sky colour average and dark-speck fill
  (cleaner M78).
- Row/column banding removal checked against a diagonal null (no false fixes).
- Colour balance remembered per camera + optics (`colour_balance.json`) and
  used for fields with unusual stars.
- Integration: saturation weighting and a wider edge feather (fewer streaks
  and seams at 200 mm).

## 0.4.0 — "eye" star colours

- New `eye` look: stars coloured as the eye would see their temperature
  (blackbody → CIE 1931 → sRGB).

## 0.3.0 — calibration fixes

- Darks with light leaks are rejected; masters need a minimum frame count.
- Dark optimisation: the dark current is fitted to each light (warmer nights).
- Fixed-pattern removal for drifting (undithered) lights (walking noise).
- Flats weighted by optical throughput; background model starts from a banded
  fit.

## 0.2.0 — finishing stage

- Crop, light-pollution gradient removal, camera colour matrix, star white
  balance, chromatic aberration correction, noise reduction and stretched
  looks (natural, HDR core, enhanced).

## 0.1.0

- Inventory, calibration, stacking and HDR integration of every night of every
  target in a photo library.
