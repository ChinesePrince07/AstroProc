# Changelog

## 0.25.11

- A paused run's resume command (after a review or a gear check) now starts with the Python that runs cometproc, for example `.venv\Scripts\python.exe -m cometproc run ...`, so it can be pasted as printed. Before, it started with a bare `cometproc`, which the one-click setup does not install. Needs astrocore 1.1.8.

## 0.25.10

- **Fix** ([#91](https://github.com/mayersjd/AstroProc/issues/91)): on Windows, FITS and JPEG/TIFF/PNG frames
are read in the measuring workers too (they now start through astrocore's `workers.pool()`). Needs astrocore
1.1.5. Results elsewhere are unchanged.

## 0.25.9

- **Fix** ([#17](https://github.com/mayersjd/AstroProc/issues/17)): bright motion-animation frames stay finite. Animation images are stored as float32, so values above float16's 65,504 limit no longer become infinity and break the colour conversion. This also ends half-precision rounding in every animation, so animation pixels can change. The stored animation frames (in memory until they're saved, and `frames.npz` on disk) take twice the space; the stacking arrays don't change.

## 0.25.8

- **Fix** ([#55](https://github.com/mayersjd/AstroProc/issues/55), with astrocore 1.1.2): FITS frames from an astronomy camera on a telescope now match your telescope setup by the focal length in their header (`FOCALLEN`, with or without the reducer or Barlow), instead of finding no setup and pausing at the gear check. Results change for such nights (the setup's pixel size and focal length are used). No change for DSLR raws.

## 0.25.7

- Needs astrocore 1.0; its own number readers (`night._f`, `skygeom._f`) are astrocore's `values.to_float`. No change in any result. cometproc stays at 0.x until it has been run on real comet frames.

## 0.25.6

- **Long functions split**: `finish.run_finish` (232 lines), `stack.run_stack` (183), `skycheck.sky_checks` (158) and `skygeom.sky_geometry` (157) call their steps, now functions of their own. Nothing in any result changes.

## 0.25.5

- **Time zones and the camera's GPS through astrocore**: `ephem.to_utc` is astrocore's `site.to_utc` and `ephem.gps_from_tags` reads through `frames.gps_from_tags`. Results are unchanged. Needs astrocore 0.55.
- **GPS altitude below sea level**: the camera's recorded altitude reference is now honoured, and a latitude over 90 or a longitude over 180 from damaged tags no longer gives a site.

## 0.25.4

- **The inventory and the fixed pattern through astrocore**: `run_inventory` is astrocore's inventory steps (as deepskyproc's) with the comet's own measurement, classes, grading and comet.csv; `measure_pattern` is astrocore's with each frame's comet left out. Results unchanged (the synthetic check byte for byte). Needs astrocore 0.53.

## 0.25.3

- **Command-line pieces through astrocore**: its parser from astrocore's `clitools`; `main` shorter (the video extraction, the list command, the stages of a night and the end of the run are their own functions). The options, their `--help` text and every result are unchanged. Needs astrocore 0.50.

## 0.25.2

- **The gear check through astrocore**: `gearcheck.prepare` and `summary` are astrocore's `gearframes.prepare` and `summary` (shared with eclipseproc). `gear.json` and the messages are unchanged. Needs astrocore 0.49.

## 0.25.1

- **The same result every run with several workers** (with astrocore 0.47.1): the sensor-pattern frames, the inventory's frames and locate's measurements are taken in the frames' order, not the order the workers finish. Its synthetic check (two workers) now writes the same 96 files every run; before, most of its pictures and stacks changed slightly between runs. One worker: unchanged.

## 0.25.0

- **Optics history across nights** (astrocore 0.47's `history`, as deepskyproc 0.23). After locate, the night's row (median star size in pixels and, with the measured image scale, arcseconds; elongation, star count, sky; the solved field's altitude and the Moon from the shared site file) goes into the library's `_processed\_calibration\optics_history.csv`, shared with deepskyproc, and `optics_history.md` / `.json` beside `manifest.csv` say whether the setup has drifted against its earlier nights. Results unchanged. Needs astrocore 0.47.

## 0.24.0

- **Capture advice: what to change next time** (astrocore 0.46's `advisor`, as deepskyproc 0.22). After locate, `capture_advice.md` and `.json` beside `manifest.csv`: the sub length against the read noise, dithering, the sampling, and the longest sub before the comet's own motion smears its inner coma (half a star width per sub), which also caps the sub length advised. Nothing in any result changes. Needs astrocore 0.46.

## 0.23.0

- **Satellite and plane trails: reported, and masked in both stacks** (astrocore 0.45's `trails`, as deepskyproc 0.21). Locate searches each frame while it measures it; a line through the comet's inner coma (the larger of 10 px, half the bright coma, 3x the half-light radius and 2x the comet's FWHM, at half resolution) is never a trail, so the comet's tail and its motion are left alone; streaks repeated in several frames are features. `locate.json` → `trails` and each frame's `trails`, `trails.jpg`; with `stack.trails` = `mask` (default) each trail is left out of its frame in the star and the comet stack (`report.json` → `trails_masked_fraction`, a `trails` map in `maps.npz`, `stacks.json` → `trails`). New settings `stack.trails`, `stack.trail_sigma`, `stack.trail_min_length`. Stacks without trails are unchanged. Needs astrocore 0.45. Synthetic check: a satellite trail in one frame is found there only (not the comet's tail), masked in both stacks and gone from the star stack.

## 0.22.0

- **Session health report** (astrocore 0.44's `health`, as deepskyproc 0.20): after the inventory, and again after locate (its star alignment and the stars' brightness), `session_health.md` and `.json` in the night's folder: cloud or haze, trailing, soft stars, the sky brightening, the optics cooling, focus drift, gaps, drift without dithering, jumps and meridian flips. In the log and the stages' outputs. Results unchanged. Needs astrocore 0.44.

## 0.21.0

- **Calibration check: dust and flats against the lights** (astrocore 0.43's `calcheck`, as deepskyproc 0.19). The inventory's `summary.json` gains `calibration_check` (each flat's age, fit, and a better-fitting flat); the stack stage checks each group's fixed pattern (measured with the comet left out) for dust the flat missed, away from bright objects in the star stack: `stacks.json`'s `calibration_check`, warnings with one item per spot, `stacks\calibration_check_<group>.jpg`. The inventory's review pause counts the warnings. Results unchanged. Needs astrocore 0.43.

## 0.20.1

- The warning about old gear settings lists them as its items, one per line in AstroProc's log, and names AstroProc's Gear tab. Needs astrocore 0.41.

## 0.20.0

- `--site-name NAME`: use that saved site (from AstroProc's Site tab) for the run, over the locked site; setting `site.name`. An unknown name stops the run listing the saved sites. Needs astrocore 0.39.

## 0.19.4

- `--set` is parsed by `astrocore.settings.apply_sets`, shared by every tool; needs astrocore 0.37. Unchanged for users.

## 0.19.3

- Settings are merged and written by astrocore.settings, not a copy of it. Settings, init-config files and the settings list are unchanged.

## 0.19.2

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.19.1
- The camera's "default" setup is now **locked** (astrocore 0.35): wording, `gear.json` (`how`: "camera locked") and tests.

## 0.19.0
- **The measured image scale chooses the setup when no default is ticked**. A night from a
  camera with two or more telescope setups and none its default no longer pauses after the
  inventory: locate runs with the camera's pixel size (and Mirrored, when the setups agree), and its
  image scale (the plate solve, or the comet's motion and JPL Horizons) chooses the nearest setup
  when it is clearly the nearest (within 35 %), recorded in `gear.json` (`how` "camera, then the
  image scale", `scale_pick`); stack and finish use it. Two setups that fit about equally, none
  that fits, or no measurement pause after locate and list the setups with their scales. Nights
  that match a default, a folder or a lens setup give the same results as before. Needs astrocore
  0.33. Test: `test_gear_match.py`.

## 0.18.3
- **The gear check's steps are astrocore's** (`astrocore.gearframes`, shared by deepskyproc,
  cometproc and eclipseproc): matching the frames to a setup, what disagrees with their EXIF, the setup
  record, the no-setup fallback, the image-scale check, the focal-length drift and `gear.json`. The tool
  keeps how it measures its image scale. Records and messages unchanged, except: one frame now reads "1 frame is", not "1 frame are"; a zoom lens (or the
  EXIF focal length with no setup) is set to the median frame's focal length, each frame counted. Needs astrocore 0.31.

## 0.18.2
- No site in its own settings: the site from the **shared site file** (`astro_site.json`,
  AstroProc's Site tab, astrocore 0.27's `astrocore.site`). A site in its settings profile, or
  given for one run, still wins. The shipped `cometproc_settings.json` says so. Needs astrocore
  0.27.

## Tests only (no new version)
- The end-to-end test's stand-in ASTAP is now started through astrocore 0.14.1's
  `standin.make_program`, so on Windows plate solving is on in the test too: the sky checks, the
  orientation, the plate solve against the gear and the science outputs are checked there as on
  Linux and macOS.
- `tests/test_synthetic.py` loads its `synthetic_check.py` by path under its own name, so a
  `pytest` run from the repository's root (where planetproc has a `synthetic_check` too) uses the
  right one.

## 0.18.1 — the bands from astrocore
- The stack in bands of rows now uses astrocore 0.14's shared pieces (`band_rows`, `warp_rows`,
  `mask_rows`, `add_sums`, `two_pass`, `resources.stack_plan`), which deepskyproc uses too;
  cometproc keeps its own `accumulate` and its measured memory (`stack.STACK_MEMORY`). Results
  unchanged: the synthetic nights, with one worker, at the automatic setting and at 3 bands are
  byte-identical to 0.17.0's.

## 0.18.0 — large sensors: the stack in bands of rows
- **Stacking in bands.** When even one worker wouldn't fit with the frame whole (`stack.bands`
  "auto"; or a number), each band of output rows is stacked on its own, both passes: a worker warps
  and sums only its band (`accumulate`'s `rows`), and the main process puts the bands together. The
  animation sums come from the whole frame with the first band. Results are identical: OpenCV's
  Lanczos warp gives exactly the same pixels for a band of rows; its linear warp (the masks) and
  its linear and cubic image warps round relative to the first row asked for, so those are warped
  whole and the rows taken. Checked on both synthetic nights with 1, 3 and 7 bands (every stack and
  finished picture byte-identical, with one worker), and in `tests/test_stack_bands.py`.
- **Memory, measured** (made-up 12-megapixel frames): a worker needs about 64 + 81/bands bytes per
  pixel (double sums; 64 + 57/bands single), the main process the larger of about 120 and
  32 + 132/bands. `plan_bands` takes the fewest bands with which one worker and the main process fit
  in 85 % of free memory (when nothing fits, the fewest within 5 % of the least); the workers then
  follow the memory at that band size. When one worker fits whole, nothing changes.
- **Less memory in any case:** a frame's arrays are released before the next one is read (two
  frames were held at once); workers' sums are added in place (no third copy); after stacking, the
  maps are saved and released before the pictures are written. The main process at 8 bands went
  from about 153 to 120 bytes per pixel. The numbers are unchanged.
- Each band reads every frame again, so bands take longer; the log says how many are used.

## 0.17.0 — a trailed star isn't a coma
- **A small, elongated halo must be extended across its long axis.** A faint field star trailed in a
  long exposure can fade like a coma along its trail (a real frame, the faint-star test crop: halo out to 12 px,
  slope −1.44) and passed for the comet. For a candidate whose halo reaches less than 20 px and that is
  elongated (1.3 or more), `comet.cross_extent` compares its median profile across the long axis with
  its radial profile at the same radii: about 1 for a coma (0.38 and up for faint, small comets
  with a tail and trailing in synthetic trials), 0.08 for that frame, 0.2–0.45 for synthetic trailed
  stars. Below `CROSS_MIN` (0.3) it is star-like. The limit is low on purpose, so that no comet is
  lost: of 397 synthetic comets none changed; it catches the real faint star and the clearer
  synthetic trailed stars (2 of the 6 that passed before). `cross` is in `detect()`'s candidates.
- Results on the synthetic nights are unchanged (`manifest.csv`, `comet.csv`, `locate.json`,
  `track.csv` identical to 0.16.0, raw and FITS).
- Tests: the expected failure `test_faint_field_star_is_star_like` now passes; a synthetic trailed
  star caught by the new check; small faint comets with a tail (and trailed) checked and kept.

## 0.16.0 — no chance joins of unrelated fields
- **A star match must beat chance.** Frames of an unrelated field (a star used for focusing, half an
  hour before the comet) could be joined to the comet's star system by a chance match of 3–5 stars:
  the comet-guided search widens with the time between frames (up to ±400 px), and between two
  dense fields searched that far some offset always lines up a few stars. Every match `Night.pair`
  accepts (guided, guided with rotations, triangle patterns) must now have at least as many stars
  (within `match_tol_px`) as two unrelated fields would reach by chance only with probability
  `locate.chance_alpha` (0.01; 0 = off) over that search: λ = stars landing in the frame × the
  other frame's star density × πr², the number of independent offsets (and rotations, scales)
  searched, and the Poisson tail (`register.chance_limit`). Sparse fields still join on 3 stars;
  dense fields searched far need about 8–9; a real match of the same field has far more.
- **Fixed: a stale cache in the star matching.** `register.guided_shift` cached each star list's
  FFT by its `id()`, but didn't keep the list: once a night's lists were freed, a later night's
  could get the same ids and be matched against the earlier night's stars (in a test, 191 of 200
  pairs made one after another were aligned wrongly). Only runs that process several nights in one
  go were exposed. The cache now keeps the list with its FFT and checks it on every hit. Found by
  the new tests failing now and then on Python 3.10.
- Results on the synthetic nights are unchanged (`locate.json`, `track.csv`, `focal_lengths.csv`
  identical to 0.15.0, raw and FITS).
- Tests: the strict expected failure `test_unrelated_field_not_joined` now passes, over 8 random
  fields (before: chance joins in 8 of 12 trial fields, now none, and no real pair turned down);
  `chance_limit` against star density and search size.

## 0.15.0 — focal length per frame
- **Each frame's focal length** (`focal_lengths.csv` beside `track.csv`: frame, time, scale to the
  reference, focal length, stars matched, alignment), as deepskyproc 0.16 does for its stacks. locate's alignment
  holds each run of frames at its median scale (smoothed with the rotation), so each star-aligned
  frame's own scale is measured separately (`Night.frame_scales`: a free rotation + scale + shift of
  its stars onto the reference's) and kept in `locate.json` (`scale_to_reference`). The reference's
  focal length is the measured one (plate solve, or the comet's motion and Horizons), else the gear
  setup's. A summary in `gear.json` (`frame_focal`); a change of more than 1 % over the night is a
  warning in the log and `gear.json`'s notes, not a pause.
- Tests: a made-up night whose focal length grows 1.3 % (scales recovered within 0.02 %);
  `focal_lengths.csv` and the drift note; the synthetic night's frames measured at its true scale.

## 0.14.0 — the light curve across nights
- New `lightcurve` command (and AstroGUI *Other* → *Light curve across nights*): each comet's
  newest results of every night (magnitudes, Afρ, r, Δ, phase angle from `science.json` and
  `locate.json`) in `_processed\<comet>\lightcurve_processed-<date-time>_v<version>\`:
  `lightcurve.png` (magnitude and Afρ against date, reduced magnitude against r), `.csv`, `.txt`,
  `.json`. The magnitude law m = H + 5 log Δ + 2.5 n log r is fitted: H and n with 3+ nights spread in
  r, else n held at 4. Nights without magnitudes are listed with the reason.
- After a `run` that finished nights, each of their comets with 2+ nights of magnitudes gets its
  light curve too, as a session of its own ("<comet> light curve").
- New settings: `lightcurve.enabled`, `min_nights`, `fit_min_nights`, `n_fixed`, `afrho_aperture_km`.
- Results folders of deepskyproc's targets in the same `_processed` folder are never taken for
  comets (a comet's night folders have cometproc's `comet.csv`).
- New `tests/test_lightcurve.py`: H and n recovered from made-up nights, n held with two nights,
  the newest run with results used, nights without photometry noted, the command and its events.

## 0.13.2 — locate split up
- `locate.py` (about 780 lines) is split by step, so the alignment steps can be tested on their
  own: `measure.py` (each frame's comet and stars, in worker processes), `night.py` (`Night`: the
  batches, star systems, the comet's system, the sky checks, the path, brightness and transforms,
  one method per step; reads no images), `trackout.py` (`track.csv`, `track.jpg`). `locate.py`
  runs them in order; `run_locate` and `measure_frame` are still importable from it.
- No change to processing: `locate.json` and `track.csv` are byte-identical to 0.13.1's on the
  synthetic nights (raw and FITS).
- New `tests/test_night.py`: the steps on made-up measurements (a drifting, turning mount with a
  re-centring, a starless frame): star alignment within 0.05 px of the truth, one star system
  across the re-centring, the starless frame aligned from the path, the comet's motion, brightness
  scales and weights, the choice of the comet's system. It also records a known weakness as an
  expected failure: frames of an unrelated field (a star used for focusing, 20 minutes earlier)
  can be joined to the comet's by a chance match of a few stars, because the comet-guided search
  looks far between frames far apart in time.

## 0.13.1 — docs
- README brought up to date: run folders are stamped from the first run (the outputs list shows
  `<YYYY-MM-DD>_processed-<date-time>_v<version>` and includes `gear.json` and
  `calibration_sets.json`); where Gaia's answers are cached and what is missing without a plate
  solve or without Gaia; *Limitations* without a stale version number, saying no real comet night
  has been processed yet; the end-to-end test runs on Windows too (plate solving off there); the
  suite's root workflow instead of cometproc's own.
- Removed `cometproc/.github/workflows/tests.yml`, left over from before the suite repository
  (GitHub only runs workflows at the repository root; the root workflow runs cometproc's tests).
- The "`cometproc plan` has moved" message uses a neutral example site and path.
- No change to processing.

## 0.13.0
- New `list` command (every comet folder and its nights, with the newest run folder of each;
  `--json`: an `items` event) and `--only ID` (repeatable): a comet folder name, or
  `FOLDER/YYYY-MM-DD` for one night. AstroGUI's *Choose…* button uses them (`info.choose`).
  Needs astrocore 0.10.

## 0.12.0
- Every run of a night writes its own folder stamped with the date and version, the first run
  too: `2023-02-15_processed-<date-time>_v0.12.0` (it used to go in the plain `2023-02-15`
  folder, which still counts as the oldest run). `--out DIR` still writes its first run to `DIR`
  as named. The rule is astrocore 0.9's `plan_run_folder` (cometproc's own copy is gone); needs
  astrocore 0.9.

## 0.11.1
- Windows fixes, from the first full test run on Windows:
  - `maps.npz`, `star_mask.npz` and the animation and tail `frames.npz` are closed as soon as
    they are read (astrocore 0.8.1's `load_npz`).
  - Plate solving no longer stumbles over ASTAP output in the Windows code page (astrocore 0.8.1).
- Tests: the end-to-end test works on Windows. Its fake raw readers moved to
  `tests/_fake_raw.py` with each frame's metadata in a file beside it, and reach every worker
  through `ASTROCORE_TEST_READERS` (Windows starts workers fresh, so they never saw the readers
  swapped in the test's own process). The same hook registers the FITS readers there, as
  `python -m cometproc` does. Workers now start fresh on every system
  (`COMETPROC_TEST_START=fork` for the old way), and on Windows plate solving is off in the test
  (its stand-in ASTAP is a script Windows can't run).
- Needs astrocore 0.8.1. Results are unchanged.

## 0.11.0
- The gear comes only from the shared gear file (AstroGUI's Gear tab): the `camera` and `optics`
  settings are gone (`camera.pixel_um`, `optics.focal_mm`, `optics.mirrored`, `optics.setup`;
  in older settings files and folder `cometproc.json` files they're ignored with a warning).
- `--gear-setup NAME` (AstroGUI's Run tab; default `auto`) and `--gear-confirmed`.
- Gear check (`gearcheck.py`, `gear.json` per night): after the inventory against the light
  frames' EXIF (camera, lens focal length, telescope vs lens, unmatched frames, frames matching
  different setups), after locate against the measured image scale (plate solve, or the comet's
  motion with Horizons; > 10 % off, with the implied focal length). A disagreement pauses the run
  (exit 3, `review_needed` whose resume command has `--gear-confirmed`) unless confirmed.
  Continuing skips nights that already finished.

## 0.10.0
- Reads your gear from the shared gear file (`astro_gear.json`, AstroGUI's Gear tab; astrocore
  0.7's `gear`). Each night's reference frame is matched to a setup — a folder override, your lens
  setup for the EXIF focal length, or the camera's default telescope setup — for the pixel size,
  focal length (reducers and Barlows included) and mirroring. New setting `optics.setup` ("auto",
  a setup name, or "none"). `camera.pixel_um` and `optics.focal_mm` still win when set. The log
  names the setup; `sky.json` has `gear_setup`.
- Needs astrocore 0.7.

## 0.9.0
- The observing planner moved to its own tool, **astroplan** (`_tools\astroplan`), which plans
  comets as before and also planets, the Moon, asteroids and deep-sky objects, with your gear
  setups ranked for each target. `cometproc plan` is gone (it prints where to find astroplan and
  exits with code 2), and so are `plan_comet.bat` and the `plan.*` settings; a `plan` section in an
  older settings file is ignored. `camera.model` and `camera.sensor_mm` are kept so settings files
  still load, but nothing uses them any more.
- Needs astrocore 0.6: the JPL Horizons client moved there (`cometproc.ephem` keeps its names).
  Requests are unchanged, so cached Horizons answers are still used.

## 0.8.2
- Needs astrocore 0.3: the Gaia download moved there (`cometproc.science` still offers the same
  names). Video frames are grouped one source frame shorter (the group now ends with the last
  frame's exposure), so `video.seconds_per_frame` is met exactly.

## 0.8.1 — code cleanup
- Needs astrocore 0.2. The camera table (pixel and sensor sizes) is astrocore's; cometproc's own
  copies are gone. Its extra readers are registered rather than patched in.
- The locate step is split into one function per step (`_Night` in locate.py); results are
  identical (checked on the synthetic nights).
- Unused imports removed; tests don't open windows.

## 0.8.0
- Built on **astrocore** (`_tools\astrocore`), the code shared with deepskyproc: cometproc no
  longer needs deepskyproc. Its readers (FITS, JPEG, video), plate solving and memory planning
  moved to astrocore too, so other tools can use them. Results, settings and caches unchanged.
- The camera pixel-size lookup falls back to astrocore's larger camera table.

## 0.7.1
- For AstroGUI 0.2: `info` lists `plan` under `extra_commands`, and every setting carries a `help`
  line (from the comments in config.py and deepskyproc's) and, where the values are fixed,
  `choices`.

## 0.7.0
- Tail tools (`tail.*` settings): `tail.jpg` (the comet without stars, smoothed more the further from
  the coma, log stretch that lifts the faint tail), `tail_sun_right.jpg` (turned so the tail, away
  from the Sun, points right), and a comet-aligned time series over `stack.tail_series_min` windows:
  `tail_series.gif/.mp4` and `tail_changes.gif` (each window minus the night's median, in units of
  the local noise: moving ion-tail features show as light/dark pairs).

## 0.6.0
- Science outputs in the finish stage (`science.*` settings):
  - photometry: with a plate solve, stars in the star stack are matched to Gaia DR3 (VizieR, cached),
    giving a V zero point; the comet's V magnitude in apertures fixed in arcseconds and in km at the
    comet, a total-magnitude estimate, `photometry_comet.csv`, `photometry_stars.csv`;
  - Afρ (A'Hearn) in the km apertures, with r, Δ and the phase angle;
  - dust-tail model: syndynes and synchrones from Horizons' orbit vectors, drawn over the composite
    (`tail_model.jpg`); `science.txt` / `science.json` summarise it all.

## 0.5.0
- Per-frame sky checks with ASTAP (optional): the reference, frames not aligned on the stars and a
  sample of the rest are plate solved (`platesolve.frames`). With Horizons, a frame whose tracked
  object isn't the comet is searched again where the comet should be, else left out with the
  reason; a common offset along the comet's path is reported as a camera clock error
  (`site.clock_offset_s`) instead. Frames that share too few stars are aligned through the sky;
  star alignments that disagree with the sky are replaced.

## 0.4.0
- Capture planner: `cometproc plan --designation D` (or `plan_comet.bat`). For each night from
  your site: the dark window and the hours the comet is high enough (with and without the Moon),
  its highest point and direction, brightness, distances, the Moon; your field, how fast the
  comet moves against the stars, the longest exposure before it trails (tracking mount and
  fixed tripod) and how often to re-centre; bright stars and planets nearby, with a warning
  when one could be framed by mistake and the offset from it to the comet. The best nights
  first in plan.txt; plan.csv, plan.json, best_night.png (altitudes), field.png (surroundings).
  Gear from the settings (`camera.model`, `camera.sensor_mm`, `optics.focal_mm`) or
  `--camera`, `--focal-mm`, `--pixel-um`, `--sensor-mm`.

## 0.3.0
- More inputs: FITS subs (colour or mono; IMAGETYP, UTC DATE-OBS, pixel size and site from the
  header), video (SER/AVI/MP4/MOV, averaged into frames every `video.seconds_per_frame`), and
  JPEG/TIFF/PNG from phones or cameras without raw (sRGB curve undone).
- Optional plate solving with ASTAP: image scale, north and mirroring from the reference frame;
  warns when the tracked object isn't where the ephemeris puts the comet, or the comet is
  outside the field; reports the effective focal length. Skipped with a note when ASTAP
  isn't installed.
- Worker counts follow free memory; single-precision sums when memory is short
  (`stack.sum_precision`).
- Comet detection: a faint, small coma-like blob no longer wins over a far brighter star.
- locate.py split: register.py (star matching, path fit) and skygeom.py (Horizons, ASTAP).
- Tests: unit tests, real-frame regression crops, FITS end-to-end run.
- MIT licence.

## 0.2.0
- Tells a comet from a bright star or planet: several bright objects are measured in each frame;
  a coma fades about as 1/r outside its core, a star's glare much faster. Frames with no
  comet-like object are set to reject with the reason (`inventory.star_slope`), and comet.csv
  lists each frame's profile slope and halo colour.
- Settings kept with the photos: `cometproc.json` in a comet folder (designation, site, optics,
  clock, any setting). Precedence: defaults < --config < folder file < command line.
- Observing site from the camera's GPS (EXIF) when none is set.
- Locate warns when the object moves far slower than Horizons says the comet should (needs
  `optics.focal_mm` or a lens focal length, and the camera's pixel size).
- Star mask for the comet stack: higher threshold, no streaks from sensor banding.
- Animation frames at 1/4 resolution (memory).
- Packaging: pyproject.toml (`pip install -e .` gives a `cometproc` command), pytest entry
  point, GitHub Actions workflow.

## 0.1.0
- First version: inventory, calibrate (deepskyproc), locate, stack (star- and comet-aligned),
  finish (composite, starless comet, HDR, Larson-Sekanina / 1/rho / radial, chart, animation).
