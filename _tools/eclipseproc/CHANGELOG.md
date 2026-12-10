# Changelog

The versions before 0.15.0 are not listed here.

## 1.0.5

- A paused run's resume command (after a review or a gear check) now starts with the Python that runs eclipseproc, for example `.venv\Scripts\python.exe -m eclipseproc run ...`, so it can be pasted as printed. Before, it started with a bare `eclipseproc`, which the one-click setup does not install. Needs astrocore 1.1.8.

## 1.0.4

- **Fix** ([#98](https://github.com/mayersjd/AstroProc/issues/98)): `info` now lists the `session_start` and
`session_done` events a run sends, as the pipeline interface asks. Results are unchanged.

## 1.0.3

- **Fix** ([#17](https://github.com/mayersjd/AstroProc/issues/17)): bright corona signal survives Moon retries. A failed fit keeps its work luminance as float32, so calibrated values above float16's 65,504 limit stay finite when it is retried from a neighbouring frame. Retries also no longer round to half precision, so an alignment can change where that rounding affected the fit. Successful fits no longer keep work images they don't need.

## 1.0.2

- **Fix** ([#15](https://github.com/mayersjd/AstroProc/issues/15), with astrocore 1.1.3): a later stage run with `--overwrite` into the newest run folder (`run --from calibrate --overwrite`, `timelapse --overwrite`) no longer crashes with `SameFileError` while reusing the earlier stages. Needs astrocore 1.1.3. Results are unchanged.

## 1.0.1

- **Phase composite: no smeared phases from sparse shooting.** When no frame was within `composite.stack_window_s` of a phase's time (a short burst, or one frame, every few minutes), the phase stacked the three nearest frames even when they were minutes apart; the Moon had moved between them, so its crescent smeared, its edge wasn't found ("Moon edge fit disagrees with the ephemeris"), and the camera clock and angle came out wrong (on the new sample eclipse, a burst of two every 10 minutes: the clock 49 s off and the angle fit 74 deg off; now 4 s and 0.3 deg). Such a phase now stacks only frames within twice the window of the nearest one (its burst, or that frame alone), and a burst that two phase times share makes one phase, not two. Results change only where a phase stacked frames more than a minute apart: `composite_check` and `annular_check` (frames every few seconds) are byte for byte as before; in `timelapse_check` (40 s bursts every 5 minutes) one phase stacked two frames of one burst with a frame 4.3 minutes later, and now leaves that frame out, so the camera clock found moves by 1.2 s and the timelapse's times with it. New `phase_groups_check`.

## 1.0.0

- **1.0**: The first public release. Needs astrocore 1.0; its own number readers (`_f` in `calibrate`, `hdr` and `composite`, `gearcheck._num`) are astrocore's `values`. No change in any result.

## 0.19.10

- **Long stage functions split**: `run_timelapse`, `run_composite`, `run_hdr`, `run_lunar_composite`, `run_ring` and `run_lunar` each call their numbered steps, now functions of their own. Nothing in any result changes.
- **Tests:** the HDR, phase-composite, timelapse, annular and lunar checks take `--keep DIR` (for `dev/compare_runs.py check`).

## 0.19.9

- **Near copies through astrocore**: the sigma-clipped masters (`calibrate.combine`), `manifest.csv` (`inventory.write_manifest`), reusing earlier stages (`sessions.reuse_earlier_stages`) and the half-resolution RGB (`imaging.superpixel_rgb`) are astrocore's. Kept as eclipseproc's own: `demosaic_bilinear` (scipy's borders, which differ from OpenCV's in the last bits), the contact sheets and `session.json` (their own layout and key order). Every result is unchanged. Needs astrocore 0.54.

## 0.19.8

- **Command-line pieces through astrocore**: its parser from astrocore's `clitools`; `main` shorter (the gear check again at a later stage, and the end of the run, are their own functions). The options, their `--help` text and every result are unchanged. Needs astrocore 0.50.

## 0.19.7

- **The gear check through astrocore**: `gearcheck.prepare` and `summary` are astrocore's `gearframes.prepare` and `summary` (shared with cometproc). `gear.json` and the messages are unchanged. Needs astrocore 0.49.

## 0.19.6

- **The same result every run with several workers**: the inventory's frames and the calibration masters (and their warnings) are listed in their own order, not the order the workers finish. One worker: unchanged.

## 0.19.5

- **Capture advice: what to change next time** (astrocore 0.46's `advisor`, as in every tool). After the inventory, `capture_advice.md` and `.json` beside `manifest.csv`: the partial phases' exposure (frames that clipped the Sun, or the Sun's brightest part low on the histogram, with the stops to add) and the totality bracket (its span in stops against the corona's 12 or so, the longest frame, the shortest one clipping the prominences). Nothing in any result changes. Needs astrocore 0.46.

## 0.19.4

- **Session health report** (astrocore 0.44's `health`): after the inventory, `session_health.md` and `.json` beside the manifest: cloud passing (the Sun dimming for its exposure in the filtered partial phases) and gaps of 20 minutes or more, in the log and the stage's outputs. Results unchanged. Needs astrocore 0.44.

## 0.19.3

- **Calibration check of the flats** (astrocore 0.43's `calcheck`): the calibrate stage checks each master flat a light group uses, its dust spots (named by where they are) and its date against the lights' (`calibration\plan.json`'s `calibration_check`, and the log); a flat from another day that carries dust is a warning. Results unchanged. Needs astrocore 0.43.

## 0.19.2

- The warning about old gear settings lists them as its items, one per line in AstroProc's log, and names AstroProc's Gear tab. Needs astrocore 0.41.

## 0.19.1

- Fix: a site where the frames' eclipse couldn't have been seen (frames total or annular, the site partial or no eclipse there; usually home, with the trip to the eclipse not set) no longer drives the composite. Its clock fit, contacts, Moon positions and sky orientation put a corona frame in as a partial phase (rings), spaced the phases on the wrong times and left some Moons unfound. The site is now set aside with a warning (`report.json`'s `site_ignored`) and the composite and timelapse go on as with no site: camera times, the camera's view, no sky layout.

## 0.19.0

- `--site-name NAME`: use that saved site (from AstroProc's Site tab) for the run, over the locked site and the frames GPS matching; setting `general.site_name`. An unknown name stops the run listing the saved sites. Needs astrocore 0.39.

## 0.18.0

- Several saved sites (needs astrocore 0.38). When the settings' site is one of the saved sites, the frames' GPS picks the nearest saved site within 25 km (by name, with its own height and time zone); a locked site is always used, and a warning says so when the GPS is elsewhere. No saved site near: the first is used, with a warning to add the place in the Site tab. A site in the run's own settings is unchanged. `session.json`'s `site` says `"from": "saved site: NAME"`.

## 0.17.7

- Fix: a totality shot from a place the settings' site isn't (home site, trip to the eclipse) was reclassified as partial and the totality stage skipped. Now 5 or more corona (or ring-of-fire) frames outweigh the site's ephemeris: the frames win, with a warning that the site is probably wrong. A few stray frames still lose to the site.

## 0.17.6

- `--set` is parsed by `astrocore.settings.apply_sets`, shared by every tool; needs astrocore 0.37. Unchanged for users.

## 0.17.5

- Settings are merged and written by astrocore.settings, not a copy of it. Settings, init-config files and the settings list are unchanged.

## 0.17.4

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.17.3

- Four helpers are astrocore's own instead of copies: `sessions.date_from_name`, `inventory.load_overrides`, `imaging.block_mean` and the demosaic's channel masks. Results unchanged; `info` still starts without numpy.

## 0.17.2

- Unused code removed: `frames.cfa_channel_masks`, `render.nconv_blur`, `timelapse._affine_inv`, and an always-1.0 expression in `align.py`. Results unchanged.

## 0.17.1

- The camera's "default" setup is now **locked** (astrocore 0.35): wording, `gear.json` (`how`: "camera locked") and tests.

## 0.17.0

- **The eclipse's measured image scale chooses the setup when no default is ticked**. A
  session from a camera with two or more telescope setups and none its default no longer pauses
  after the inventory with "no gear setup matches them". The Moon's (or the Sun's) radius gives the
  scale, and the nearest setup is used when it is clearly the nearest (within 35 %), recorded in
  `gear.json` (`how` "camera, then the image scale", `scale_pick` with the measured scale and the
  runner-up): after the inventory for a solar eclipse, after stage 3 (hdr) for a lunar one (by the
  group of frames with the most Moons). Two setups that fit about equally, none that fits, or no
  measurement pause there and list the setups with their scales. Sessions that match a default, a
  folder or a lens setup give the same results as before. Needs astrocore 0.33.

## 0.16.12

- **The gear check's steps are astrocore's** (`astrocore.gearframes`, shared by deepskyproc,
  cometproc and eclipseproc): matching the frames to a setup, what disagrees with their EXIF, the setup
  record, the no-setup fallback, the image-scale check, the focal-length drift and `gear.json`. The tool
  keeps how it measures its image scale. Records and messages unchanged, except: one frame now reads "1 frame is", not "1 frame are"; a zoom lens (or the
  EXIF focal length with no setup) is set to the median frame's focal length, each frame counted. `gear.json` is
  written with astrocore's strict JSON writer. Needs astrocore 0.31.

## 0.16.11
- No site in its own settings: the site from the **shared site file** (`astro_site.json`,
  AstroProc's Site tab, astrocore 0.27's `astrocore.site`). A site in its settings profile, or
  given for one run, still wins. The shipped `eclipseproc_settings.json` says so, and leaves
  `general.timezone` unset so the shared site's time zone is used. Needs astrocore 0.27.

## 0.16.10
- **One flat scale for both greens**: a flat's colours are normalised by astrocore's
  `calibrate.flat_normaliser`, the two greens sharing one scale, as deepskyproc, cometproc and
  astrocore's video flats do. Before, each green had its own, which erased a sensor's difference
  between its greens from the flat and left it in the lights (synthetic, a second green 2 %
  brighter: 1.020 then, 1.000 now; `calibration_check` checks it).
- On the 2024 eclipse the change is small: the ISO 100 flats' greens differ by 0.09 %, so the
  calibrated greens move by +0.08 % (first) and -0.06 % (second); the other colours are unchanged.
  The Sun frames' own green difference (the second 1.2-1.6 % below the first, not in the flats:
  most likely the orange Sun's crosstalk, not the sensor's gain) is untouched by either scaling.
- Run the calibrate stage again to use it: a later stage that reuses an earlier run's calibration
  keeps that run's masters.

## 0.16.9
- **On astrocore's basics** (astrocore 0.16), outputs unchanged:
  - disc and limb finding (`disks.py`) moved to astrocore, for solarproc and lunarproc too;
  - `--json` events are astrocore's reporter (strict JSON: a NaN is written as null);
  - archival run folders (stamping, choosing the folder, finding earlier stages' results) are
    astrocore's, with eclipseproc's own stages;
  - the image writers (16-bit TIFF, JPEG, float TIFF) are astrocore's;
  - frames are read with astrocore's readers: the EXIF (with the GPS position), the raw mosaic and
    the half-resolution image built from it. Checked on four of the 2024 eclipse's raw frames
    (1/4000 s, 1 s, a filler frame, a dark): EXIF, images, saturation masks and each frame's
    measurements identical. Canon CR3 and Fuji X-Trans raws now read too, as astrocore reads them
    (not yet tried on an eclipse);
  - worker pools are astrocore's (`workers.pool`), with eclipseproc's test hook.
- **Stays in eclipseproc for now:** finding eclipse sessions, each frame's analysis, and
  calibration. Calibration differs from astrocore's in one way that changes results: eclipseproc
  scales a flat's two green channels separately, astrocore together. Which to keep is a decision
  for the shared video flats (roadmap).

## 0.16.8
- **The ephemeris is astrocore's** (`astrocore.sunmoon`, astrocore 0.15): `ephem.py` moved there
  unchanged and is gone from eclipseproc. With ΔT held at 69.2 s every function gives exactly the
  same answers as before.
- **ΔT for the eclipse's date** instead of a fixed 69.2 s (right for 2024 only): measured values
  from 1900 to now, published expressions outside. For 2024-04-08 it is 69.16 s, so the contact
  times move by 0.05 s; for an eclipse decades away from 2024 they would have been off by seconds
  to minutes before.
- **Tests:** the annular check measures the Moon's direction in the timelapse only where the Moon's
  centre is at least 0.3 of the Sun's radius from the Sun's. Near greatest eclipse a thin crescent
  pins the Moon's centre to a few pixels across its path: with the new ΔT one such frame of the
  partial-only eclipse measured 4.5 deg off (limit 2.5) although it rendered the same as before
  (largest difference 35 levels on 32 pixels). Now 0.9 deg at most.

## 0.16.7
- **Focal length per frame** (`focal_lengths.csv` in the session folder: frame, class, time, body,
  radius, the limb's arc and scatter, apparent radius, image scale, focal length). A solar
  eclipse's from the Sun's radius in each partial, contact or annular frame (measured while the
  inventory reads the frame, about 0.45 s each); a lunar eclipse's from the Moon's radius in each
  frame (stage 3), after the composite, which finds the camera clock: the Moon's apparent size is
  worked out from the site at each frame's time (it grows by up to 1.7 % as the Moon climbs). A
  summary (`frame_focal`) in `gear.json` and `session.json`; a change of more than 1 % over the
  session (5th to 95th percentile) is a warning, not a pause (`gearcheck.FOCAL_DRIFT_TOLERANCE`).
- **The limb, precisely** (`disks.limb_circle`). `fit_discs` finds the disc by thresholding the
  whole frame at one level, so on a soft, limb-darkened limb its radius moves with the exposure
  and the haze: on 20 of the 2024 eclipse's frames it scattered by ±3 % (1/400 s frames larger
  than 1/640 s ones). Now the limb is where the brightness is half-way between the disc just inside
  and the sky just outside, in each 5° wedge (rays averaged), and a circle through those points
  gives the radius. A frame counts when that was found over 180° of the limb or more (a deep
  crescent's cusps pull it out) with its points within 0.4 % of the circle (haze), and for the Moon
  nothing saturated (a bracket's long exposure blooms the limb): the 2024 frames that count agree to
  0.35 %, against 6.9 % before. The inventory's image scale (when it comes from the Sun) is the
  median of these too.
- The lunar report keeps each frame's measured Moon radius (`frame_radii`).
- Tests: new `tests/frame_focal_check.py`; both synthetic eclipses can change focal length partway
  (`focal_step`).

## 0.16.6
- Frames from another day in an eclipse's folder. The inventory took the eclipse to last from the
  folder's first light frame to its last, so with Sun frames from a week later in the folder, the
  darks shot after the eclipse (at the partial frames' exposure) counted as taken during it and
  became "faint" partial frames, and the week-later frames themselves were partial phases. Now
  the light frames are split into outings (more than 12 hours apart, `inventory.OUTING_GAP_H`);
  the eclipse's outing is the one at an eclipse (from the camera date, any time zone), else the
  one with corona or ring-of-fire frames, else the biggest; light frames from the others become
  `other` (left out of every stage, with a note and a warning; give one a class by hand to use
  it). Calibration frames from other days are kept. Solar and lunar.
- Frames in a `darks`, `flats` or `bias` folder are never turned into eclipse frames by when they
  were taken. Before, only those whose pixels disagreed with the folder (and so carried the
  "class from folder name" note) were protected; a dark in a darks folder could still become a
  faint partial.
- Tests: new `tests/mixed_dates_check.py` (fails on 0.16.5: 8 darks became partial frames).

## 0.16.5
- Mirroring check. The composite fits the camera's angle both mirrored and not, as before, and now
  records how clearly one wins (`camera_angle.mirroring` in `composite/report.json`, and the log).
  The eclipse decides when the wrong fit is at least 3 times and 2 degrees worse
  (`composite.MIRROR_RATIO`, `MIRROR_MIN_DEG`): a partial-only eclipse, the edge of the path, and
  nearly every lunar eclipse (Earth's shadow). A central total or annular eclipse can't tell (the
  Moon crosses near the Sun's centre, nearly a straight line, and a mirrored line looks like a
  turned one: the real 2024 eclipse frames fit within 0.3 degrees either way). Then the
  gear setup's Mirrored box decides, instead of the slightly better fit (still used with no setup).
- Gear check after stage 4 (composite): clearly mirrored pictures on a setup not ticked Mirrored
  pause (exit 3, `review_needed`, continued with `--from timelapse ... --gear-confirmed`); clearly
  unmirrored ones on a setup ticked Mirrored only warn. Recorded in `gear.json` (`mirroring`) and
  `session.json`.
- A run that starts at a later stage (`--from ...`) now always checks the gear file as it is then,
  so a setup fixed in the Gear tab counts (before, it re-checked only when `--gear-setup` changed).
  Disagreements confirmed in an earlier run stay confirmed.
- Tests: new `tests/mirror_check.py`; both synthetic eclipses can be shot mirrored
  (`eclipse_sim.Sim(mirrored=True)`, `lunar_sim.LunarSim(mirrored=True)`).

## 0.16.4
- The observing site from the frames' own GPS (phones, cameras with GPS): when no site is set,
  the session's frames give it (the median of a sample), and the run says so. When a site is set
  and the GPS is more than 25 km from it, the settings' site is kept and the run warns, with the
  distance. `general.site_from_gps`: `auto` (default), `prefer` (the GPS wins), `off`. Each
  session's `session.json` records the site used and where it came from (new `site.py`).
- `frames.read_exif` reads the GPS position; the frame records keep only their own fields (a
  camera that recorded GPS would otherwise have stopped the inventory).
- New test `tests/site_gps_check.py`.

## 0.16.3
- Solar eclipse sessions are found by their frames' dates too, not only by "eclipse" in the
  folder name: any folder whose frames were taken during a solar eclipse (seen anywhere on Earth,
  from the ephemeris; within 17 h, since the camera's time zone isn't known yet) and show the Sun,
  a bright disc, ring or crescent on a dark sky. A folder whose path says sun, solar or eclipse
  needs only the dates. Ordinary daylight photos and night-sky frames from the eclipse day are
  left alone. `general.solar_by_date` (on) turns it off.
- A folder found by its frames' dates (solar or lunar) may keep them in subfolders named like a
  session's parts (lights, darks, flats, bias ...), which then belong to it.
- New `ephem.solar_eclipse`: whether, and when, a solar eclipse happens anywhere on Earth (no site
  needed). New test `tests/solar_date_check.py`.

## 0.16.2
- New `list` command (every solar and lunar eclipse a run would process, with the newest run
  folder of each; `--json`: an `items` event) and `--only ID` (repeatable):
  `"Solar Eclipse/2024-04-08"` (the results folder's name), or `"Lunar Eclipse"` for every one
  of a kind. AstroGUI's *Choose…* button uses them (`info.choose`).

## 0.16.1
- The tests run on Windows: `run_all_tests` no longer skips eclipseproc there. Their stand-in raw
  readers, and the tables of synthetic frames they read, reach every worker process
  (`tests/_spawn.py`, `ECLIPSEPROC_TEST_READERS`); workers start fresh on every system, as on
  Windows (`ECLIPSEPROC_TEST_START=fork` for the old way). Noise seeds come from `zlib.crc32`
  instead of `hash()` (which differs between processes). Video, GIF and CSV files the tests read
  are closed before their temporary folders are deleted (Windows can't delete an open file), and
  a manifest path is no longer split on `/`.
- Every stage makes its worker pools in one place, `eclipseproc.workers.pool`, whose workers run
  a set-up step as they start (the tests' readers). Results are unchanged.

## 0.16.0
- The gear comes only from the shared gear file (`_tools\astro_gear.json`, AstroGUI's Gear tab),
  read through astrocore 0.7 or later (`astrocore.gear`; `info.requires`). The setting
  `camera.pixel_um` is gone; an older settings file that still has it, or any camera/optics
  section, is ignored with one warning.
- `--gear-setup SETUP` (default `auto`: matched per session by folder, lens focal length or the
  camera's default setup) and `--gear-confirmed` on `run` and every stage command.
- Gear check, recorded in each session's `gear.json` (and under `gear` in `session.json`):
  - right after the inventory: the frames' EXIF (camera model, lens focal length) against the
    setup, and the image scale measured from the eclipse against the setup's: the Moon's radius
    during totality or annularity, else the Sun's fitted in partial phases;
  - lunar eclipses, after stage 3 (hdr): the Moon's radius for each lens or telescope used.
  More than 10 % apart pauses like a review (exit 3, `review_needed` ending with the command that
  continues: `--from <next stage>`, the `--gear-setup` used, `--gear-confirmed`), and the message
  gives the effective focal length the measurement implies. Continuing skips finished sessions and
  carries on in the same run folder. An older run folder is checked from its summary's Moon radius
  when a later stage is run on it. With no gear file or no setups the run carries on from EXIF and
  the built-in camera list, and says so.
- `inventory.moon_sd_arcmin` is gone too: the Moon's and the Sun's apparent sizes come from the
  ephemeris (at the site if set, else geocentric). `summary.json` `plate_scale` holds the measured
  scale (`arcsec_per_px`, `measured_from`, `body`) and, after the gear check, the implied focal length.
- The frames' EXIF lens focal length is read (`focal_mm` in manifest.csv).
- Partial-only eclipses: the Sun's radius measured in the inventory also seeds the composite's
  disc fit (it was a guess from the frame height).
- Tests: new `tests/gear_check.py`; every test points `ASTRO_GEAR` at a file of its own
  (`tests/_testenv.py`, and `tests/conftest.py` for pytest), so the gear file on the computer never
  changes the results.

## 0.15.2
- Every run writes its own folder stamped with the date and version, the first run too:
  `2024-04-08_processed-<date-time>_v0.15.2` (it used to go in the plain `2024-04-08` folder,
  which still counts as the oldest run). `--out DIR` still writes its first run to `DIR` as
  named. Results are unchanged.

## 0.15.1
- A lunar moment's stored radiance (`lunar.load_store`) is closed as soon as it is read. numpy
  keeps an `.npz` file open until it is garbage-collected, and Windows can't move or delete an
  open file. Results are unchanged.
