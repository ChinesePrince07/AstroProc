# Changelog

## 1.1.11

- `stack.outputs` and `integrate.outputs` in the shared defaults no longer have a `jpeg` switch, which nothing read: the preview JPEGs are always written.

## 1.1.10

- `list` on a library with nothing to process now says so, and what it looks for, as `scan` does: "no Sun captures found under ... (folders named Sun, Solar, ...)". It also emits a warning event with `--json`. Before, solarproc and lunarproc printed only `Running: list` and exited 1.

## 1.1.9

- Capture advice names a planet the way a sentence does: "but Jupiter turns", not "but the Jupiter turns". The Sun and the Moon keep "the".

## 1.1.8

- A paused run's resume command now starts with the Python that runs the tool, for example `.venv\Scripts\python.exe -m planetproc run ...`, so it can be pasted as printed. Before, it started with a bare `planetproc`, which the one-click setup doesn't install. This covers planetproc, solarproc and lunarproc. The new `clitools.command()` gives the other tools the same start.

## 1.1.7

- **Fix** ([#97](https://github.com/mayersjd/AstroProc/issues/97)): a capture program's settings file (SharpCap,
FireCapture and the like) is read the same on every system: as UTF-8, with a byte-order mark dropped, or else as
Windows-1252. Before, Windows read it as Windows-1252 and other systems as UTF-8, and a byte-order mark hid
the camera name on the first line. Results change only where such a file has a byte-order mark or non-ASCII text.

## 1.1.6

- **Fix** ([#96](https://github.com/mayersjd/AstroProc/issues/96)): a raw AVI that can't be read as raw frames (a
compressed AVI, an unsupported bit depth) no longer leaves its file open while it is read again as a video,
which on Windows blocks moving or deleting it. Results are unchanged.

## 1.1.5

- **Fix** ([#91](https://github.com/mayersjd/AstroProc/issues/91)): FITS, JPEG/TIFF/PNG and video frames are read
in worker processes on Windows too. A spawned worker (always on Windows) started without the readers that
`readers.install()` registers, so inventory marked every FITS frame as unreadable ("File format not
recognized"), and a deep-sky night of FITS frames, such as the sample library, found no lights.
`readers.install()` is now noted with the new `frames.note_installer()`, and `workers.pool()` runs the noted
set-ups in every worker; the inventory, calibration and stacking pools now use `workers.pool()`. Results on
Linux and macOS (where workers are forked) are unchanged.

## 1.1.4

- **Fix** ([#46](https://github.com/mayersjd/AstroProc/issues/46)): `require()` now checks the patch number as well as the major and minor numbers, so a tool requiring astrocore 1.1.1 rejects 1.1.0. Two-part versions such as 1.1 still mean 1.1.0. Image-processing results are unchanged.

## 1.1.3

- **Fix** ([#15](https://github.com/mayersjd/AstroProc/issues/15)): reusing earlier stages into the folder they came from (`sessions.reuse_earlier_stages`, as eclipseproc's and deepskyproc's later stages with `--overwrite` do) no longer raises `SameFileError` when copying `manifest.csv` onto itself. A file that is already the destination is left as it is. Nothing changes when the folders differ.

## 1.1.2

- **Fix** ([#55](https://github.com/mayersjd/AstroProc/issues/55)): FITS frames from an astronomy camera on a telescope now match your telescope setup. The `FOCALLEN` that NINA, ASIAIR, SharpCap and APT write is the telescope's focal length, but `gear.match` took any focal length for a lens's and looked only at lens setups, so nothing matched and the gear check paused (*"no gear setup matches them"*, or with `--gear-setup`, *"a lens focal length of 550 mm in EXIF, but … is a telescope setup"*). Now a focal length that fits no lens setup matches a telescope setup whose focal length fits it within 5 %: its effective one (with the reducer or Barlow) first, else the telescope's own; two or more fitting only by the telescope's own are left to the image scale (`BY_SCALE`), unless one is locked. A focal length that fits nothing still matches nothing, even with a locked setup (it may be a lens's). New `gear.scope_fits`, `gear.scope_focal_mismatch` and `gear.BY_FOCAL` (`how` = "telescope focal length"). The gear checks (`gearframes.disagreements`, `lucky.gearcheck`) no longer flag a focal length that fits the telescope setup, and say *"a focal length of 600 mm in their headers, but '…' is a telescope setup of 800 mm, 1250 mm without its accessories"* when it doesn't. Results change for FITS frames that carry a focal length: deepskyproc, cometproc, and planetproc, solarproc and lunarproc on FITS captures now take the telescope setup's pixel size and focal length instead of pausing or falling back to the header's. EXIF from DSLRs and lenses is matched as before.

## 1.1.1

- **Fix** ([#13](https://github.com/mayersjd/AstroProc/issues/13)): the Sun and Moon tools' eclipse handoff (`lucky.disctool.eclipse_of`) no longer goes by the saved site alone. The frames' EXIF GPS is the place when they recorded one (`gps_of`), and an eclipse seen there within 17 h also counts (a camera clock in another zone); a capture in a folder named for an eclipse of the tool's body (`named_for_eclipse`) counts within 17 h of one anywhere. New `sunmoon.eclipse_near` (an eclipse within some hours of a time, anywhere on Earth) and `disctool.eclipse_name`/`eclipse_window` (no more "solar solar eclipse"; a window over two days shows its dates). Results change only for captures taken during an eclipse.

## 1.1.0

- **Stacks at different image scales combined** (`scales`): a disc's centre, size and angle (`disc`), resampling by the ratio of measured image scales (`scale_matrix`, `warp`), a small rotation and shift to line stacks up (`register`), brightness matching (`match_gain`), and combining detail size by detail size (`radial_power`, `frequency_weights`, `combine`): each spatial frequency of the result is a mean of the stacks' weighted by their own signal over noise there, with nothing finer than a stack's own pixels and a planet's rotation counted as a blur. planetproc's combining across Barlows uses it; deepskyproc's combining across focal lengths is meant to. Nothing else changes.

## 1.0.1

- **Fix**: tzdata is a requirement, so named time zones (`site.to_utc`, the optics history's local times) work on Windows, which has no time-zone database of its own.

## 1.0.0

- **1.0**: The first public release. Every tool now asks for astrocore 1.0 or newer. No change in any result.

## 0.55.1

- **Long functions split**: `lucky.stack.stack` (383 lines), `finish.finish_one` (338) and `stack.stack_group` (273) call their steps, now functions of their own. Nothing in any result changes.

## 0.55.0

- **Shared ephemerides**: a new `planets` module holds the planets' sizes, poles, Horizons ids, JPL's approximate elements and the built-in positions (`builtin`, `geocentric`, `sub_earth_latitude`, `saturn_ring_tilt`), from planetproc (astroplan's elements table is the same one). `site.fixed_zone` reads 'UTC' and 'UTC+/-H[:MM]' zones and `site.to_utc` turns a camera clock into UTC (from cometproc; astroplan uses the first). `frames.gps_from_tags(rounded=False)` gives the position as recorded (cometproc's). Nothing in any result changes.

## 0.54.0

- **eclipseproc's near copies on astrocore's**: `calibrate.combine` takes a tool's own frame reader (`read`) and can return the first frame's whole layout info (`full_meta`); `inventory.write_manifest` takes the tool's own frame record (`frame_class`); `sessions.reuse_earlier_stages` takes a tool's own record files (`files`), inventory check (`has_inventory`) and later stages' results (`resolvers`). Nothing in any result changes.

## 0.53.0

- **cometproc's inventory and fixed pattern on astrocore's**: the inventory's steps are functions of their own, which deepskyproc's `run_inventory` and cometproc's both use: `pair_jpegs`, `measure_all` (the workers' results in the files' order), `class_hint`, `hand_classes`, `plan_calibration` (with `min_frames` and `hand_flat_alternatives`, which cometproc leaves off), `plan_warnings`, `write_records`, `counts_and_span`, `time_span`, `plan_summary`. `stack.measure_pattern` takes a tool's own frame loading (`load`), alignment (`matrix`) and float16 handling (`overflow_nan`). Nothing in any result changes.

## 0.52.0

- **planetproc on the shared lucky-imaging pieces**: `lucky.disctool.DiscTool` serves planetproc too (its `finish`, `site_of` and `targets_of` are optional, as planetproc processes captures its own way) and gains three hooks: `scale_from` (what the image scale is measured from, in the no-setups note), `frame_times` (each frame's time for the health report of a capture without them) and `advice_target` (what the capture advice names). `plan_captures` keeps a capture's own fixed output folder unstamped (`fixed_out`). `disccli.resume_command` takes a tool's own options (`lists` before `--only`, `values` after `--match`). solarproc's and lunarproc's results and events are unchanged.

## 0.51.0

- **One event reporter**: `lucky.events.Reporter` is a subclass of `events.Reporter`, keeping only what is that family's own (`session_start`/`session_done` name the session in their own fields, progress with an unknown total and no console line, stripped messages, its console lines, strict JSON through `dumps`); `emit`, `say`, `warning`, `stage_done`, `review_needed`, `run_done` and `error` are one copy. `events.Reporter` takes `quiet` too (a keyword, last). Every event and console line unchanged, for both families. A progress event with no total no longer fails in `events.Reporter`.

## 0.50.0

- **Shared command-line pieces**, new module `clitools` (standard library only): the options every frame tool has (`add_output_args`: --out, --config, --workers, --json, --overwrite; `add_set_arg`, `add_gear_args`, `add_site_name_arg`, `add_list_parser`), and the steps every `main` takes (`info_or_init`, `settings_or_error`, `root_or_error`, `warn_ignored`, `paused`, `failed`). deepskyproc, cometproc and eclipseproc build their parsers from them (the `--help` text is unchanged), and planetproc and astroplan use the parts they share. Nothing in any result changes.

## 0.49.0

- **One gear check for a night's or session's frames**: `gearframes.prepare` (the setup chosen, matched or still to be chosen by the image scale, or none; the record written to `gear.json`) and `gearframes.summary` (the one-line report), which cometproc's and eclipseproc's `gearcheck` had as near copies; `with_camera` gives eclipseproc's record (the camera named, `measured`, `mirrored` unknown until known). `lucky.gearcheck.summary` is `gearframes.summary` with the filters and the flip. Records and messages unchanged.

## 0.48.0

- **The Sun and Moon tools' settings shared**, new module `lucky.discconfig` (standard library only): `check` (the allowed values, the finishing numbers that must be 0 or more or within 0-1, a tool's own checks, the site's latitude and longitude together), `load_config` (defaults < file < overrides, the shared site file filling an empty site), `non_defaults`, `site_of` and `targets_of`. solarproc's and lunarproc's `config.py` keep their DEFAULTS, CHOICES and own checks and call these. Nothing in any result changes.

## 0.47.1

- **The same result every run with several workers**. `stack.two_pass` adds each band's chunk sums in chunk order (new `stack.in_order`), not in the order the workers finish: floating-point sums depend on the order, so two runs with 2+ workers could differ in the last bits (up to about 0.002 in a synthetic float stack). The sensor-pattern frames are summed in their fixed order, and the inventory's frames and the stack's measurements are kept in the frames' order. With one worker nothing changes (the sample library byte for byte). Several workers can still differ from one worker, as the frames are split into chunks by the worker count.

## 0.47.0

- **Optics and sky history across nights** (roadmap, *The whole suite*), new module `history`. One CSV for the library, `<library>\_processed\_calibration\optics_history.csv` (`path`, `processed_dir`), one row per session and light group: `night`, `start`, `end`, `tool`, `version`, `target`, `group`, `setup` (else `camera` and `focal_mm` name it: `setup_of`), `iso`, `exposure_s`, `frames`, the accepted lights' medians `fwhm_px`, `fwhm_arcsec` and `scale_arcsec_px` (the stack's or locate's measured scale, else gear.json's measured, else expected), `elongation`, `stars`, `sky`, and from the shared site file (`site.get`) the target's median `altitude_deg` (a comet's solved field centre from `locate.json`, else `skycat.find` on the target name), `moon_illumination`, `moon_altitude_deg`, `moon_separation_deg` (`sky_at`, with `sunmoon`; local frame times read in the site's zone, else the computer's), `site`, `run`, `updated`. `night_rows` (groups with at least 3 accepted lights), `read`, `write` (atomic; unknown columns kept), `upsert` (a re-run of a night replaces its row: key `tool`, `target`, `night`, `group`). `nights`: one entry per night (its light groups' star size, elongation, altitude and Moon weighted by frames; star count, sky and exposure from its largest group). `drift`: a setup's newest 2 nights against its earlier ones (at least 2): star size up 25 % (a warning: focus, collimation, spacing, or poor seeing) or down 20 % (info), elongation at least 1.3 and 0.15 above (a warning: tilt, collimation, tracking), half the stars at the same exposure (info: dew, haze, a brighter sky), else steady; a target 15° lower than before and a bright Moon are noted. Star size in arcseconds when every session has them, else pixels. `summary` per setup for AstroProc's chart. `night`: rows added, `optics_history.json` and `.md` in the run folder, the warnings and the rest in the log; never fails a run. The module's top level is standard library only (AstroProc loads it from the file).
- Tests: `test_history.py`. Nothing in any result changes.

## 0.46.0

- **The capture advisor: what to change next time, from your own frames**, new module `advisor`, for every processing tool and astroplan. Rule-based from the numbers the tools already measure; advice only, nothing in any result changes. `night_report` (deepskyproc after stacking, cometproc after locate), per light group: the **sub length** against the read noise, from each calibrated frame's noise (the stack's `noise_norm / k`, locate's `noise`) and the group's master bias (else dark) in `calibration.json` (`pixel_noise`, with the master's own noise, over the flat's typical level): the sky's noise variance against the read noise's, the share of noise read noise adds, and the sub length that lifts the sky to 10x the read noise's variance (`SWAMP`; under 3x is read-noise limited; over 30x sky-limited, shorter subs cost nothing), rounded to a usual length, capped so the sky stays under 15 % of full scale and at 8x at once, with what the same hours would gain (under 15 %: worth knowing, not a change); a note when the stars are already elongated (tracking); **dithering** from the registration (as `health`'s drift): not dithered, too little, or enough, with an amount (at least 10 px and 3 star widths, at most 30); **sampling** from the measured star size against the image scale (under 1.5 px, over 4 px), with the reducer or Barlow factor; **cometproc**: the longest sub before the comet's motion smears its coma (half a star width), which also caps the sub length. `capture_advice` (planetproc, solarproc, lunarproc): the **f-ratio** against the pixel size (`lucky_sampling`: 3-5x the pixel size in um; a 3.75 um camera f/11-f/19), the stack's blur against it (the seeing set the detail: a lower f-ratio would hold it), a whole disc a Barlow would no longer fit (a mosaic or close-ups instead), clipping, a dim disc (8-bit captures and camera raws: a 16-bit file's full scale isn't known), long single frames (over 20 ms), few frames, the frame rate, and the capture's length against the planet's rotation limit. `eclipse_advice` (eclipseproc): the partial phases' exposure (clipped or dim) and the totality bracket's span (under 8 stops, the longest under 1 s, the shortest clipped). `sampling` and `lucky_sampling` are shared with astroplan. `write` (capture_advice.json and .md), `log`, `night`, `capture`, `eclipse` (never fail a run).
- `lucky.disctool`: each capture's folder gains `capture_advice.md` / `.json` and `report.json` `capture_advice` (solarproc, lunarproc).
- Tests: `test_advisor.py`.

## 0.45.0

- **Satellite and plane trails: found, reported, masked before stacking**, new module `trails`. `detect`: straight streaks in a frame's half-resolution luminance: the smooth sky taken away, a light smoothing, stars (compact blobs above 5x the noise) taken out, a probabilistic Hough search for lines of at least `MIN_LENGTH` (0.08) of the frame's shorter side, collinear pieces joined; each line refitted from where its light lies across it, then checked along its whole run across the frame against the sky beside it: brighter on 75 % of its run and 8x what noise gives (a row of stars is not), and at least 10x longer than wide (a nebula's core or a bright star is not). Ends, angle, width, reach of its light and brightness; lines through `protect` circles left alone. `drop_fixed`: a streak at the same place in 2 more frames (1 below 5 frames), on the sky through each frame's transform or on the sensor, is a feature (a diffraction spike, a nebula's edge, a bad column). `mask` (each trail as wide as its light reaches plus 2 px, ends carried as far), `summary`, `message`, `thumb`, `contact_sheet` (`trails.jpg`, each trail drawn in red on its frame).
- `stack`: `measure` searches each frame (`trail_opts`); `stack_group` drops the fixed streaks and, with the new setting `stack.trails` = `mask` (default; `report`, `off`), leaves each frame's trail pixels out of that frame in both passes (`trail_rows`, shared with cometproc), so a stack below `stack.min_clip_frames` (no clipping) or several trails over the same sky can't leak into the result. Masked pixels don't count as saturated. `report.json` gains `trails` (per frame, counts, `masked_fraction`, the ones ignored as fixed), each frame's `trails`, `maps.npz` a `trails` map (the share of values masked) when there were some, `trails.jpg`, and the log one line ("1 of 11 frames carried satellite or plane trails; 0.25 % of pixel values masked before stacking; no frame discarded"); with `report` and too few frames to clip, a warning. New settings `stack.trail_sigma` (2.5) and `stack.trail_min_length` (0.08). `trail_options`, `trail_mode`, `_find_trails` for cometproc.
- A stack with no trails is unchanged to the bit (deepskyproc's synthetic nights compared with 0.44: every stack, map and finished picture without a trail identical).
- Tests: `test_trails.py`.

## 0.44.0

- **The session health report: the night (or capture) as a timeline**, new module `health`, for every processing tool. Rule-based from the numbers each frame already has; it only reports. `night_report`: a night's lights per light group from `manifest.csv` (the 'darks' that caught light left out): cloud or haze (the star count 40 % down with the sky 1.5x up, or the stars dimmed 30 %), fewer stars with the sky unchanged, trailing (elongation above the grading limit), soft stars (1.5x), the sky brightening (dawn, Moon, twilight), the optics cooling (star size falling 20 % or more over at least 10 minutes, then settling), focus drift (20 % up steadily over an hour or more) and gaps (5 minutes, and 5x the usual cadence); after registration (deepskyproc's `stacks\<group>\report.json` frames, cometproc's `locate.json`) also drift in one direction without dithering, frames that hardly moved, dithering, jumps and meridian flips, and the stars dimming. Events need 3 frames in a row after a running median, so one bad frame stays the inventory's reject. `capture_report` (a lucky-imaging FrameSet): cloud passing, frames where the target was lost, the seeing worsening for a while or changing steadily, drift across the frame and jumps, in m:ss. `eclipse_report`: cloud from the Sun's brightness per second of exposure in the filtered partial phases, and gaps of 20 minutes or more (no drift: the manifest's bright-region centre moves with the crescent). Findings in `calcheck`'s format plus `start`, `end`, `t_start`, `t_end`, `frames`; `write` puts them in `session_health.json` and `session_health.md`; `log`; `night` never fails a run.
- `lucky.disctool`: each capture's `report.json` gains `session_health` and its folder `session_health.md` / `.json` (solarproc, lunarproc).
- Tests: `test_health.py`. Nothing in any result changes.

## 0.43.0

- **The calibration check: dust and flats against the lights**, new module `calcheck`, for every tool that uses flats. One findings format (`kind`, `level` warning or info, `group`, `message`, `items`, the numbers behind it). `plan_check`: the chosen flat's age against the lights (a library flat over 30 days away is a warning), a flat that fits the lights' vignetting no better than none, and a flat that fits clearly better (5 % or more) than the one picked. `residual_check` / `stack_check`: dust shadows the flat doesn't cover and bright spots where the flat carries dust the lights no longer have, from the stack's fixed sensor pattern (1.2 % deep and 5x the local noise at least, a radius of at least 1/300 of the frame), named by where they are ("top-left"), with the flat, its age and a better-fitting flat, and `calibration_check.jpg`; bright extended objects in the stack, grown by the frames' drift, are left out (`bright_mask`: a registration error on a nebula's core looked like a shadow in the synthetic night). `flat_check`: a master flat's own dust spots (against a smooth model of its vignetting, a polynomial in logarithms) and its age, a warning when it is from another session and carries dust. `lucky.flats.check` for the video flats.
- `inventory`: `summary.json` gains `calibration_check` (`inventory.calibration_check`, shared with cometproc's inventory); a flat-age warning joins the warnings; the readable summary lists the information findings.
- `stack`: each stack's `report.json` and `stacks\summary.json` gain `calibration_check`; the check runs after stacking (the pattern read back from `pattern.npy`), so the stack's bright objects can be left out. `stack_group(..., night_out=)`.
- `lucky.disctool`: a capture's `report.json` `flat` gains `check`; a dusty flat from another session is a warning (solarproc, lunarproc).
- Tests: `test_calcheck.py`. Nothing in any result changes: the check only reports.

## 0.42.0

- **`skyimage` asks NASA's SkyView first; CDS's hips2fits is the backup.** hips2fits answered every request with a 404 "page unavailable" (from more than one network, November 2026), so each framing preview waited on two failing servers before SkyView. `get()` now tries the services in `order()`: SkyView, then hips2fits; hips2fits first only for a survey only it has, asked for by name (Pan-STARRS colour). `fallback=False` asks only the first. Either service's cached image is used. Tests: `test_skyimage.py`.
- **`horizons.DISC_QUANTITIES` adds 14 (sub-observer point) and 17 (north pole angle)**, for astroplan's drawn planets: the pole's position angle and, for Saturn, the rings' opening.

## 0.41.0

- **Warnings can carry their items**. `events.Reporter.warning(text, items=None)` and `lucky.events.Reporter.warning(...)`: the `message` event gains an optional `items` list of strings, and the readable output prints each item on its own `  - item` line under the warning. AstroProc shows them as sub-bullets. Without `items`, nothing changes. Tests: `test_events.py`.

## 0.40.0

- **`skyimage` falls back to NASA's SkyView when hips2fits gives no image**. CDS's hips2fits answered 404 (and its mirror timed out) from more than one network in November 2026, so the framing preview had no picture. Now `get()` asks SkyView (no key) for the same field: gnomonic, north up, east left, `Size` the image's side. Colour is merged here from single-band requests fetched at once: DSS2 red and blue plates with green made from both (as CDS's DSS2 colour) for fields up to 8°, Mellinger R, G and B for wider ones (DSS2 is too slow there: about 36 s a band at 8°). Each channel is balanced on its own sky. A reply that isn't the requested size (SkyView's "no data" picture) is refused. Cached beside the hips2fits images under its own key and found again offline; `SkyImage.service` names who cut it out, and the credit leaves out CDS. `get(..., fallback=False)` keeps the old behaviour. Tests: `test_skyimage.py`.

## 0.39.2

- **Sky images download on a Windows Python that can't verify CDS's certificate**. `skyimage` failed with `CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate` and the framing chart had no image. On a certificate error only, the same request is retried with the operating system's verifier (`truststore`, which fetches a missing intermediate certificate as a browser does) and then with `certifi`'s bundle; verification is never switched off. If none works, `skyimage.CertificateProblem` says what to do (run setup again, or set `SSL_CERT_FILE`). The "not downloaded" note gives each server's reason without urllib's wrapper text. Tests: `test_skyimage.py`.

## 0.39.1

- **When the image scale can't choose among a camera's setups, the run no longer stops**. With two or more telescope setups and none locked, the measured scale chooses. Before, two setups that fit about equally, or a scale that couldn't be measured (no plate solve, a disc too small or too little of the limb in frame), held the run. Now:
  - two that fit about equally: `gear.pick_by_scale` takes the nearest (the first listed when the scales are equal); `ScalePick.ok` is true, `ScalePick.tied` says it was a tie, and the log line ("taken on a tie") and `scale_pick` (`tied`) say so;
  - no measurement: `gearframes.pending_message` and `lucky.gearcheck.pending` take the first of the camera's setups in the Gear tab's order (`how` = `gear.BY_FIRST_LISTED`, `scale_pick.first_listed`, a note saying why) and return `None`, no longer a pause message (new `gear.first_listed`);
  - unchanged: none within 35 % still holds the run, and a locked setup, a folder, a lens match or a setup named for the run is never overruled by the scale (a mismatch with it still pauses).
  Applies to deepskyproc, cometproc and eclipseproc (`gearframes`) and planetproc, solarproc and lunarproc (`lucky.gearcheck`). Tests: `test_gear_by_scale.py`.

## 0.39.0

- `site.fill(..., name=)` and `site.by_name`: a saved site picked for one run (the tools' `--site-name`) wins over the lock and over a site already in the settings; an unknown name raises `ValueError` listing the saved ones. `discargs` (solarproc, lunarproc) gains `--site-name`.

## 0.38.0

- `astrocore.site` holds several named sites: `load_all`, `save_all`, `choose` (the locked site, else the saved site nearest a position within `MATCH_KM`, else the first), `default_site`, `distance_km`. The file is version 2 (`sites` and `locked`); a one-site version 1 file still loads. `load`, `get`, `fill` and `save` work as before on one site: the locked one, else the first.

## 0.37.0

- `settings.apply_sets`: the tools' `--set SECTION.KEY=VALUE` parsing, which all seven repeated.
- New `lucky.discargs`: the Sun and Moon tools' argument parser, settings from the arguments and `main`, which solarproc and lunarproc repeated (standard library only). Each tool keeps its `info` and its finishing options; help texts unchanged.

## 0.36.0

- `astrocore.require(tool, minimum)`: the one astrocore version check every tool makes, with one message saying what to do. New `tests/test_bootstrap.py` keeps every tool's `_find_astrocore` identical.

## 0.35.2

- `lucky.events` is solarproc's and lunarproc's event module too: `clean` writes dates and times as ISO 8601 (as their copies did) and `Reporter.info` takes any text. planetproc's events and records unchanged.

## 0.35.1

- Unused code removed: `choose.unknown_ids`, `finish.block_median`, `finish._reference_raw`, `lucky.gearcheck.resolve_setup`, `starcolour.eye_star_colours` (nothing called them). Results unchanged.

## 0.35.0

- **The camera's "default" setup is now "locked".** Leave a camera's setups unlocked and the tools match every capture themselves (folder, lens focal length, the camera's only telescope setup, else the image scale); lock one to force it for that camera. Same behaviour as before, new name. The gear file's setup key is `locked` (was `default`): `gear.load` and `gear.save` turn an
  old `"default": true` into `"locked": true`, so existing files keep working and are rewritten on
  the next save. `Setup.default` is now `Setup.locked`; `match()` reports `how` = `gear.LOCKED`
  (`"camera locked"`, was `"camera default"`; records written earlier keep the old text); a camera
  with two locked setups is a validation error as two defaults were. `lucky.gearcheck.default_hint`
  is now `locked_hint` and tells the user to unlock the setup. Tests: `test_gear.py`.

## 0.34.0

- **A ticked default is never overruled by the image scale** (item 4, now for the
  lucky-imaging tools too). `lucky.gearcheck` no longer replaces a camera's default setup with
  another of its setups that fits the measured disc better (the pick among a default's
  "alternatives", from planetproc 0.9.2). This is how the frame tools already worked. The
  setup stands, a disc that doesn't fit it is a mismatch, and the message (`default_hint`) says to
  choose a setup for the run or untick the default so the scale chooses. Applies to planetproc,
  solarproc and lunarproc. Removed: `BY_SCALE_FROM`, `_pick_by_scale`, the `alternatives` and
  `matched_first` record keys. Test: `test_gear_by_scale.py`.

## 0.33.0

- **The image scale chooses among a camera's telescope setups**. A camera with two or more
  telescope setups and none ticked as its default (a Mak with and without a reducer) used to match
  nothing, and every tool paused. `gear.match` now returns a `Match` with no setup yet, `how`
  `gear.BY_SCALE` ("camera, setup chosen by the image scale") and the camera's telescope setups as
  `candidates` (`Match.by_scale`). A folder assignment, a lens focal length and a ticked default
  still win; the scale only decides when they don't.
- **`gear.pick_by_scale(candidates, measured)`**: the nearest setup on a log scale, used when it is
  within `PICK_TOLERANCE` (35 %) **and** nearer than the next by `PICK_MARGIN` (10 %); otherwise
  nothing is chosen and `ScalePick.why` says why (two fit about equally, none fits, no scales).
  `pick_record` (what `gear.json` keeps as `"scale_pick"`: chosen, the measured scale, the runner-up,
  every candidate's scale), `chosen_text` and `unsettled_text` (the log line and the pause
  message, each saying how to settle it for good: a folder or a default in the Gear tab).
- **`gearframes`** (deepskyproc, cometproc, eclipseproc): `match_frames` returns a fourth value, the
  candidates (`[]` when a setup matched). `pending_fields`, `is_pending`, `scale_hint` (the
  candidates' middle scale, for a plate solve), `settle` and `pending_message`. `scale_check`
  settles a pending entry first; a chosen setup within 35 % of its nominal scale isn't a mismatch
  (as planetproc's). Records of runs with a setup are unchanged.
- **`lucky.gearcheck`** (planetproc, solarproc, lunarproc): `check_capture` keeps a candidate
  capture (`"candidates"`, no mismatch at the header check); `disc_check` lets the disc choose
  (`settle_by_scale`), or returns the pause message when it can't or the disc couldn't be measured
  (`pending`). The pick among a default's alternatives (planetproc 0.8) is unchanged, now on
  `pick_by_scale`. `status`/`summary` say a setup is still to be chosen.
- Test: `test_gear_by_scale.py` (one camera, Mak and Mak + reducer: each scale chooses its setup,
  binned too; a scale between them or far from both pauses; a default, a folder or a setup named
  for the run is not overruled).

## 0.32.0

- **`astrocore.skyimage`: colour sky images for framing**. A square, north-up, east-left
  gnomonic image around a position from CDS's hips2fits service (no key; its two servers tried in
  turn): Pan-STARRS DR1 colour for small fields north of −30°, DSS2 colour for most, Mellinger's
  panorama for wide fields (`choose`). Fields are rounded up a ladder of 2^(1/4) steps so near-equal
  fields share one download; images are cached with their request and credit; offline only the
  cache is used. A page instead of an image is refused. `tangent` / `untangent` convert between
  RA/Dec and the tangent plane. Test: `test_skyimage.py` (a stand-in server).

## 0.31.0

- **`astrocore.gearframes`: one gear check for the frame tools**. deepskyproc's, cometproc's
  and eclipseproc's `gearcheck.py` did the same steps; they are here once (load the gear file, the
  setup named for the run, matching the frames, what disagrees with their EXIF, a zoom set to the
  frames' median, the setup record, the no-setup fallback, the image-scale check, the drift of the
  focal length, `gear.json`). Each tool keeps how it measures its scale. The lucky-imaging tools'
  per-capture check stays `lucky.gearcheck`. Test: `test_gearframes.py`.

## 0.30.0

- **`lucky.captures` for planetproc too**: `video_record` also gives `fps` and `colour_space`,
  and a phone or camera video's camera from a still of the same name beside it; `exif_meta` is public
  (the old `_exif_meta` name stays). planetproc's scan and calibration now use `captures` and `calib`.

## 0.29.0

- **`lucky.events`: the lucky-imaging tools' event reporting**, planetproc's `events.py` made
  general (a `Reporter` per tool, `quiet` for worker processes, strict JSON, atomic `write_json`).
  `lucky.runs` uses it, and `plan_run_folder` accepts "new" as the old name of "skip_done".

## 0.28.0

- **One camera table: `astrocore.cameras` is gone**. Its pixel-pitch and sensor-size table
  duplicated the gear database (`data/gear_db.json`), which is now the only camera list; no tool read
  the old table's sizes any more. `workers_for` (the rough worker count for steps not yet measured)
  moved to `astrocore.resources`; `available_memory_gb` and `image_scale` went, as nothing used them
  (`resources.available_ram` and the gear file's image scale do the same). `deepskyproc.cameras` is no
  longer an alias.

## 0.27.0

- **`astrocore.site`: the shared site file**. One observing site for every tool,
  `astro_site.json` in the tools folder (or `ASTRO_SITE`), next to the gear file; not in the
  repository (`.gitignore`), with `astro_site.example.json` beside it. `load`, `save` (atomic),
  `validate` (latitude and longitude together and in range, a height on Earth), `get` (None with no
  file or no position; a broken file raises, naming it), `fill` (a tool's settings section, whatever
  its keys are called, filled only when it has no site of its own; its own time zone kept) and
  `describe`. Standard library only, so AstroProc loads it from the file, as it does `gear.py`.

## 0.26.3

- **`lucky.captures.scan` skips every folder whose name starts with `_`** (`_processed`, `_tools`,
  `_reference`, `_plans`...), whatever `skip_dirs` says. Since 0.24 a folder of still images is
  grouped into a burst capture, so the Hubble OPAL maps in `<library>/_reference/opal/` were read as
  captures. Applies to solarproc, lunarproc and cometproc's scans too. Test: `test_scan_underscore_dirs.py`.

## 0.26.2

Fix: a placeholder focal length with no lens. Nothing else changes.

- **A placeholder focal length with no lens is not a lens**: a camera with a telescope on a
  T-ring still writes a FocalLength (a Canon EOS DSLR writes 50), with an empty `LensModel` and an
  all-zero `LensSpecification`. `read_exif` read it as a 50 mm lens, so the 2024 eclipse frames
  (the Moon 1017 px across, where 50 mm gives 56 px) matched no gear setup and the gear check
  paused. `focal_mm` is now left out when the file has a LensModel or LensSpecification tag and
  both are empty (`frames.lens_reported`), in both readers (exifread and astrocore's own); a file
  with neither tag (older bodies, phones) keeps its FocalLength, as nothing says it has no lens.
  A named lens or a non-zero specification is unchanged. Every tool reads focal length through
  here, so eclipseproc, deepskyproc and cometproc get it at once.

## 0.26.1

Fix: float16 overflow in the sensor-pattern step. Nothing else changes.

- **`stack.measure_pattern`:** the step keeps each frame and its residual as float16 to save
  memory, but calibrated values go past float16's largest value (65504) in the brightest pixels (a
  star divided by a vignetted flat, as with a Trapezium-bright frame at ISO 3200). A plain cast
  turned them into `inf`, then NaN, which fed into the sky and the median (the "overflow encountered
  in cast", "invalid value encountered in subtract" and "All-NaN slice" warnings, 27 per run). Now
  `stack.to_f16` finds the values that don't fit (beyond ±`F16_LIMIT`, 60000, or not finite); in
  `pattern_frame` those pixels are left out of the frame's usable-pixel mask (a star, not the
  sensor), and in the residuals they are NaN, which `fixed_pattern` already skips. `pattern.npy` is
  clipped to the same range before it is saved. `fixed_pattern` no longer warns about pixels that are
  unusable in every frame (they stay 0).
- Tests: `tests/test_pattern_float16.py` (values above 65504 in `to_f16`, `pattern_frame` with and
  without the flat's mask, and a whole `measure_pattern` run on frames with stars far beyond float16:
  the warm pixel is found, no warnings, no holes or spikes around the stars).

## 0.26.0

The Moon (with lunarproc 0.1): solarproc's pipeline made general so both Sun and Moon tools run
on one copy, and what lunarproc needs that others can use (colour, LRGB, the Moon's orientation).
Nothing existing changes its results: solarproc's synthetic check gives the same 42 outputs byte for
byte (every picture, stack, report and session file), and the whole astrocore suite passes.

- **`lucky.disctool`:** solarproc 0.1's `pipeline.py` made general: a tool describes itself with a
  `DiscTool` (its name and version, the body, its results folder, its settings helpers and its finish)
  and runs the scan (catalogue, eclipses, mosaics and, when the tool asks for them, colour sets) and
  process stages (calibrate, extract, the gear check from the disc, stack, mirroring; mosaics and
  colour sets after their members) here. Pieces of a finish both tools use: `write_linear`,
  `light_path`, `rotation` (with the body's axis, the drift's own-motion offset and a fallback for
  north), `north`. A mosaic now takes its gear from the first panel whose disc was measured (one with
  no lit limb can't pick the setup); with the Sun's panels that is the first one, as before.
- **`lucky.disccli`:** solarproc 0.1's commands made general (`list`, `scan`/`process`/`run` with
  the review and gear pauses, `file`, `--only` selecting mosaics and colour sets with their members).
  Each tool keeps its own parser, `info` and settings.
- **`lucky.lrgb`:** colour from a mono camera. `channel_of` (a filter's name as R, G, B, L or IR),
  `colour_sets` and `set_id` (R, G and B captures, with L or IR, one after another with the same camera
  and size), `register` (turned and shifted onto the luminance or green as mosaics' panels are, then
  `local_flow`: what is left taken out by a smoothed optical flow; synthetic: 0.3-0.6 px left to
  under 0.1 px), `balance` and `combine` (RGB balanced on the target; with L, its detail and RGB's
  colour from RGB smoothed 1.5 px).
- **`lucky.colour`:** a colour stack's colour: `align_channels` (red and blue onto green),
  `white_balance`, `chroma_ratios`, `smooth_chroma`, `saturate`, `colour_noise`, and `mineral` (all of
  them in turn: the "mineral Moon").
- **`lucky.sharpen.sharpen_disc`:** solarproc's sharpening made general (the edge to measure on,
  a part left out, `where`: only the edge inside a region, for the Moon's lit limb);
  `estimate_psf_sigma(where=)`. **`lucky.orient.rotate_crop`:** solarproc's turn and crop.
- **`lucky.orient`:** `drift_offset_deg` (how far a body's own motion turns its drift from due
  west: about a degree for the Moon) and `north_from_bright_limb` (north from where the Moon's lit
  side lies against the bright limb's position angle; within 3 deg on synthetic Moons).
- **`lucky.lightpath`:** `guess(body="moon")` names deep red "red" and violet "blue" (a red or
  IR-pass, or a blue filter); `choose` notes a white-light setup against a red or blue picture.
- **`lucky.captures`:** a video's filter from its settings file (`Filter=`, FireCapture's and
  SharpCap's) or a colour filter in its name (`filter_from_name`: `Moon_221015_R`, `jup_IR685`);
  `sources.settings_summary` reads `filter`.
- **`disks.lit_share`:** the lit share of a whole disc (a low threshold, so the dim ground near the
  terminator counts: within 0.01 of the ephemeris on synthetic Moons, where fit_limb's lit_fraction
  reads 0.6 for 0.76).
- **`lucky.synthetic.moon`:** a synthetic Moon at any phase: maria and highlands, craters whose
  shading grows towards the terminator (Lommel-Seeliger), optionally coloured; `capture` takes a BGR
  truth (colour, or a Bayer mosaic of it).
- `tests/test_lucky_moon.py` (28 tests).

## 0.25.0

What solarproc needs, and lunarproc after it: the "still for the tools" parts of the Sun and
Moon groundwork. All new code; nothing existing changes its results (planetproc's synthetic check
and tests, and the whole astrocore suite, pass as before).

- **`lucky.captures`:** finding and grouping the lucky-imaging tools' captures under folders a
  target names (`scan`): videos (a SER preferred over an AVI or MP4 of the same name, SharpCap's and
  FireCapture's settings read), bursts of JPEG/TIFF/PNG, camera raw or FITS files (same size,
  exposure, filter and frame type, within `burst_gap_s`; singles optional), FITS cubes; calibration
  by a folder name on the path, SharpCap's FrameType or IMAGETYP (`cal_type` dark, bias, flat,
  darkflat), for `calib.find_dark` and `flats.match`; each capture probed for a whole disc or a
  close-up (`frame_kind`). `mosaic_groups` and `mosaic_id`: close-ups one after another with the
  same camera, size and filter. The catalogue files (`save_catalog`, `load_catalog`: catalog.json,
  and catalog.csv whose `process = no` later scans keep).
- **`lucky.calib`:** `find_dark` (camera, size, depth, gain, nearest exposure, else a bias; raw data
  only: SER, raw AVI, camera raw, FITS), `build_master` (a calibration capture's sigma-clipped mean,
  cached as .npy), `hot_pixel_map` and `median_of_frames` (planetproc's, made general), `build_flat`
  (flats.match's choice, less its flat-dark or bias, cached): the video flats of 0.21, now read.
- **`lucky.stack.extract_disc`:** Stage A for a whole disc of the Sun or the Moon at any phase: its
  radius and its centre's offset from the lit part's centroid measured on frames spread through the
  capture (`disks.fit_limb`), then the disc followed frame by frame, a square crop kept with its
  Bayer phase, frames graded on the texture inside the limb; `mask_fn` blanks part of each crop (the
  Moon in an eclipse). **`FrameSet.disc_radius`:** such a disc is centred on its limb and its
  alignment points kept inside it (a planet's threshold mask finds nothing on a disc that fills the
  crop); `None` (planetproc's planets) changes nothing.
- **`lucky.gearcheck`:** planetproc's header check made general (`check_capture`: the setup, a wheel
  filter picked by the capture's FILTER, what disagrees), and `disc_check`: the Sun's or the Moon's
  measured radius against the ephemeris and the setup's image scale (10 %; the implied focal length;
  among the camera's setups the one the scale fits).
- **`lucky.orient`:** `drift_direction` (the disc's drift, fitted in time), `north_from_drift`,
  `north_from_camera`, `body_rotation` (the Sun's P or the Moon's axis), `rotate` (canvas grown).
- **`lucky.lightpath`:** `guess` (deep red is H-alpha, violet Ca-K, near neutral white light; mono
  can't tell) and `choose` (the setup's filter first; a disagreement reported).
- **`lucky.runs`:** capture run folders and session.json (planetproc's `runs.py` made general).
- **`lucky.synthetic`:** synthetic Sun captures (limb darkening, granulation, spots, faculae; seeing,
  warp, jitter, drift, noise; mono, colour or Bayer) for tests and checks.
- **`sunmoon.eclipse_at`:** the solar eclipse a time falls in (with a site: first to last contact
  there; without: within 3.5 h of greatest eclipse anywhere), or the lunar one (P1 to P4).
- **`disks.moon_mask`** and **`circle_mask`:** where the Moon covers the Sun; **`limb_darkening(mask=)`**
  leaves pixels out of the fit.
- `tests/test_lucky_sun.py` (13 tests).

## 0.24.0

More inputs for the lucky-imaging tools, groundwork for solarproc and lunarproc. The frame
sources move out of planetproc into `astrocore.lucky.sources`, and camera raw files and FITS join them.

- **Moved from planetproc 0.9.12, unchanged:** `SerSource`, `RawAviSource`, `VideoSource` (phone, DSLR
  and mirrorless movies), `ImageSequenceSource` (JPEG/TIFF/PNG), `open_source`, and the helpers
  `filename_time`, `mp4_creation_time`, `read_sharpcap_settings`, `settings_summary`, `parse_iso_utc`,
  `write_ser`, `imwrite`. Same interface as before (`n_frames`, `width`, `height`, `bayer`, `channels`,
  `max_value`, `timestamps()`, `iter_frames()`, `close()`). One change: `parse_iso_utc` now pads or
  cuts a time's fraction of a second to six digits first, as Python 3.10 reads only three or six.
- **`RawSource`:** camera raw files (CR2, CR3, NEF, ARW, DNG, ORF, RW2, RAF, PEF), one or a burst, read
  through `frames.read_mosaic` (so a reader registered there works too). Frames are the Bayer mosaic
  as 16-bit integers with each colour's black level taken off, so 0 is black and `max_value` is the
  white level less the black; X-Trans comes out binned to an RGGB mosaic, as everywhere in astrocore.
  Times are the EXIF times (the camera's clock, read in this computer's zone) or else the filename's.
  Frames of another size are skipped.
- **`FitsSource`:** FITS from astro cameras, one file, a folder's files or a multi-frame cube. Mono
  frames stay mono (the `FILTER` header is kept: solar and narrowband cameras are mostly mono); a Bayer
  pattern comes from `BAYERPAT` with `XBAYROFF`/`YBAYROFF`, and `ROWORDER` BOTTOM-UP is read as flipped;
  three planes are colour (returned as BGR like every colour source). Integer data keep their values
  (BZERO 32768 gives 0..65535), 8-bit stays 8-bit, floating-point data are rounded and clipped to
  0..65535. Times are `DATE-OBS` (UTC); a cube's frames are spread from `DATE-OBS` to `DATE-END`, and
  have none without it. Cubes are read frame by frame, never whole.
- **`open_source`** chooses by extension: a list of files of one kind is a sequence (images, raw files
  or FITS files), a list of one video is that video, a list of mixed kinds is refused with a message.
  `.fit` and `.fits` files used to be sent to OpenCV, which cannot read them; they now open here.
- **`describe(src)`:** what a source knows about its capture (kind, size, Bayer pattern, start time and,
  for raw and FITS, camera, exposure, gain or ISO, filter, frame type, focal length), for the gear
  match and the report. `local_time_to_unix` turns an EXIF time into UNIX seconds.
- `STILL_EXTS`, `FITS_EXTS`, `RAW_EXTS` name the three families; `IMAGE_EXTS` keeps its planetproc 0.9
  meaning (stills and `.fit`/`.fits`).
- `tests/test_lucky_sources.py` (13 tests); the whole astrocore suite passes (185).

## 0.23.0

Filters, a filter wheel and an ADC in the shared gear file, for solarproc and lunarproc. The
file side only: AstroGUI's Gear tab does not edit them yet, and no tool uses them yet. The file
version stays 1: files without `filters` load as before, and an older astrocore reading a newer file
keeps the part it does not know.

- **`filters`**, a part of the gear file beside cameras, optics, accessories and mounts. A filter has
  a `kind` (`white-light`, `continuum`, `h-alpha`, `ca-k`, `nd`, `polarizer`, `ir-pass`, `uv-pass`,
  `uv-ir-cut`, `colour`, `narrowband`, `light-pollution`, `other`), an optional `medium` (film,
  glass, herschel wedge, etalon, interference), a `band` (L, R, G, B), a centre and bandwidth in nm
  or a `range_nm` (`[shortest, null]` = everything above), an optical density `od` or a
  `transmission`, `position` (front of the aperture or rear), `fits` names to match a FILTER header,
  and `mirrors` (a Herschel wedge used as a diagonal).
- **Setups** list the filters always in the light path (`filters`) and the ones on a filter wheel
  (`wheel`, one chosen per capture). `Setup` works out `light` (`h-alpha`, `ca-k`, `white-light`,
  `narrowband`, `ir-pass`, `uv-pass`, `colour` or None), `solar_filter`, `continuum`, `band`,
  `transmission` (od or transmission of every filter that gives one, multiplied), `bandpass_nm` (the
  overlap of the filters' bands) and `adc`. `with_wheel_filter(text)` returns a copy of the setup with
  the wheel filter that a frame's FILTER header names (name, `fits` name or colour band, case and
  punctuation ignored; one match only). `describe()` and `to_dict()` (so each night's `gear.json`)
  carry the filters, `light`, `solar_filter`, `adc` and `transmission`.
- **Accessory kinds** `adc`, `filter_wheel` and `extension` join reducer, barlow, teleconverter,
  flattener, corrector and diagonal.
- **Helpers**: `check_filter`, `filter_od`, `filter_transmission`, `filter_centre_nm` (the line a
  `h-alpha` or `ca-k` filter names when it gives no centre), `filter_band_nm`, `filter_matches`.
- **Validation** of filters (kind, medium, band, centre, bandwidth, od, transmission, range, and od
  and transmission that disagree), of the filters named in a setup, and of a filter both fixed and
  on the wheel.
- **The built-in list** has a `filters` section: Baader AstroSolar film OD 5.0 and 3.8, Baader Solar
  Continuum (1.25" and 2"), a Lunt Herschel wedge, DayStar Quark (Chromosphere), Antlia Ca-K 3 nm,
  Baader UV/IR-cut and CMOS R, G, B, Baader IR-pass 685 nm, Baader Moon & Skyglow, Optolong L-Pro,
  a Baader ND 0.9 and polariser, and a ZWO ADC among the accessories, each with the page its numbers
  came from.
- `tests/test_gear_filters.py` (10 tests); the whole astrocore suite passes (172).

## 0.22.0

Mosaics, for solarproc and lunarproc (and deep-sky mosaics later): `astrocore.mosaic`, a module
of its own (deep-sky panels aren't lucky imaging). Nothing else changes.

- **`find_pairs`**: every pair of panels registered with no hints needed.
  - A coarse search (the longest side at 512 px): the panels' detail band-passed, bright features
    squeezed (asinh beyond 6 spreads, so one bright star or the limb doesn't outweigh the rest), and
    a zero-padded correlation with no window, because the overlap is at the panels' edges, where a
    window would take it away. The best 8 peaks are checked by their normalised correlation on the
    overlap.
  - Refined at full resolution, shift and rotation, by Gauss-Newton on the overlap.
  - A pair counts above `MIN_OVERLAP` (3 % of the smaller panel) and `MIN_NCC` (0.3).
  - Optional rough positions (`hints`, `hint_tol`): each pair is searched only near where they put
    it. Needed for repetitive texture: on a synthetic grating every pair lands periods off without
    them, and within 0.35 px with hints 8 px off.
- **`solve_poses`**: every panel's angle, then its place, from all pairs at once (weighted least
  squares, the first panel of the largest joined group fixed). Each pair's misfit is kept; a pair
  that disagrees (above 1.5 px and three times the median) is dropped while the group stays joined.
  A panel joined to no other is left out, with the reason.
- **`match_brightness`**: a gain and an offset per panel and colour (`gain_offset`), plus a gradient
  (`gradient`), or nothing (`none`), fitted on every overlap at once, one panel kept as it is.
  Three robust passes; samples above `saturation` left out; a light pull towards "unchanged"
  settles what the overlaps can't.
- **`blend`**: `multiband` (default: each pixel's own panel at the fine scales, a Laplacian pyramid
  blending the coarse ones widely, panels filled past their edges by push-pull so no black is
  pulled in) or `feather` (weights rising with the distance to each panel's edge). Both use each
  panel's weight map.
- **`seam_report`**: each overlap's brightness step (share of the mosaic's range) before and after
  matching, flagged above `SEAM_WARN` (1 %).
- **`check_disc`** and **`expected_radius_px`**: `disks.fit_limb` on the result against the radius
  `sunmoon` and the image scale give, and how much of the disc is covered.
- **`assemble`** runs them all and returns a `Mosaic`: the image (0 where not covered), the
  covered mask, how many panels cover each pixel, each panel's pose, and a plain-JSON report.
- Synthetic results (`tests/test_mosaic.py`), panels with their own small rotation (up to 0.6
  deg), sub-pixel shifts, gain, offset, gradient and noise:
  - a cratered Moon in 3x3 panels of 200 px: each panel within 0.25 px of the truth (0.08 px with
    1000-px panels), seams from up to 18 % of the range to 0.05 %, the disc's radius within 0.07 %,
    the result against the truth 0.004 rms (noise 0.003) against 0.031 without matching;
  - a close-up of surface texture with no limb, a sparse star field, shifts only, colour panels
    with weight maps, masks, a panel that overlaps nothing, a disagreeing pair, hints;
  - 9 panels of 1000x1000 px in about 8 s.
- **Left for the tools**: deciding which captures are the panels of one mosaic (a folder, a
  capture name, the planner's grid), and the image scale from the gear for the disc check.

## 0.21.0

Flats for video, for solarproc and lunarproc (and planetproc when it wants them). With no flat,
nothing changes: a FrameSet without one is prepared exactly as before (planetproc's synthetic
check passes).

- **`lucky.flats`**:
  - `combine_frames`: a calibration video's sigma-clipped mean (two passes).
  - `master_flat`: the flat less its flat-dark (else a bias, else the black level), each Bayer
    colour scaled to 1 at its 95th percentile, **the two greens sharing one scale** (astrocore's
    `calibrate.flat_normaliser`), a colour video's frames per colour. The field beyond a filter's
    or a reducer's image circle (below 5 % of the scale) is left as it is. It reports the offset
    used, the unusable share, the vignette's depth, and the greens' ratio as the flat saw it.
  - `match`: the flat for a capture from the tools' catalog records (camera, frame size, bit
    depth), its session first (within 12 hours, else the same date), another session only within
    `max_days` (0 by default) and with a note; the flat-dark at the flat's gain and exposure (a dark
    flat, then a dark), else a bias, else the black level, with a note.
  - `attach`: gives a FrameSet (or a Pool's members) its flat, and the pedestal to take off first
    when the frames have no dark.
- **`FrameSet.flat` and `pedestal`**: `stack.prepare` divides each frame by its crop of the flat
  after the dark; kept by `save_frameset` and `load_frameset`. Debayered as the frames without a
  flat are (a flat of ones changes nothing), 8-bit frames in 16 bits so the division's fractions
  aren't lost.
- **Why one scale for both greens**: a synthetic sensor whose second green reads 2 % brighter,
  with a ringed, off-centre vignette and dust: after its flat, G2/G1 = 1.000 (one scale) against
  1.020 (one each). One each helps only when the flat's green difference isn't the lights' (it
  comes from the light's colour, not the sensor's gain). eclipseproc keeps its own for now.
- Tests (`tests/test_lucky_flats.py`): vignetting, dust and rings taken out of a uniform light
  (10 % spread to 0.3 % in each colour), the greens' difference corrected and not with a scale
  each, debayered frames, the flat-dark's part, the field beyond a filter, a close-up stacked with
  and without its flat (error 0.006 against 0.029), saving and loading, and the matching rules.

## 0.20.0

Discs beyond eclipses, for solarproc and lunarproc: one disc's limb, the Sun or the Moon at
any phase, whole, an arc, or larger than the frame, and the Sun's limb darkening. The eclipse fits
are unchanged (`fit_discs` and `limb_circle`'s defaults give the same answers as before), so
eclipseproc's results don't move.

- **`disks.fit_limb`**: one disc with no eclipsing Moon.
  - The sky and the disc's levels come from the frame's darkest and brightest parts. The eclipse
    fit takes the sky from the frame's border, which a disc larger than the frame fills ("no lit
    disc found").
  - The radius may be up to three times the frame, and the centre off it.
  - The circle is found with the whole lit region inside it, then made precise by `limb_circle`
    with new options: only the directions whose limb is lit (not the terminator's dim side, nor
    `LIMB_GUARD` directions beside them: the cusps) and in the frame, at least
    `LIMB_WEDGES_ON_ARC` of them over the arc, and the disc's level taken just inside the limb.
  - Returns the centre, radius, the limb's span, whether the whole disc is in the frame, and the
    lit fraction.
  - On synthetic frames:
    - Suns (whole, an arc with the centre off the frame, larger than the frame) within 0.3 %.
    - Moons (full to a crescent, Lommel-Seeliger lit, brightest at the limb) within 0.5 %.
    - The eclipse fit, on the same crescent, reads 1.5 % large and calls the terminator an
      eclipsing Moon.
- **`limb_circle(in_frame=, lit_share=, guard=, at_edge=)`**: the options above, off by default.
- **`disks.limb_darkening`**: the quadratic law I(mu) = I0 (1 - a (1 - mu) - b (1 - mu)^2) fitted
  to the disc's ring medians (sunspots don't move it), from a whole disc or an arc: a and b within
  0.02 on synthetic Suns. **`disks.flatten_limb`** divides it out (the sky left as it is): flat
  within 0.6 %.
- Tests: new `tests/test_disks.py`.

## 0.19.0

Alignment on surface detail, for solarproc and lunarproc: close-ups of the Sun or Moon with no
whole disc in them. Nothing changes for a disc: planetproc's stacks byte for byte as before (mono,
Bayer, the split alignment, drizzle).

- **`lucky.align`**: `highpass(img, sigma)`, and `Registrar(highpass=)` / `register(highpass=)`,
  which correlate the images with their scales above sigma removed. On a close-up under a ringed,
  off-centre vignette they lock onto the texture to a tenth of a pixel. (The partial whitening alone
  already keeps a plain correlation off the vignette, 0.07 against 0.05 px; where the high-pass
  matters is in choosing the alignment points.)
- **Surface mode in `lucky.stack`** (`FrameSet.surface`, kept by `save_frameset`; a `Pool` won't mix
  close-ups and discs): the frames registered on their high-passed texture
  (`SURFACE_HIGHPASS_PX`), the reference not centred on a disc, the brightness check alone in the
  sanity checks (a close-up has no disc size, and its texture moves), alignment points on by default
  over the frame (a border aside, `SURFACE_BORDER`), sized by the crop (`SURFACE_AP_DIV`), wherever
  the high-passed texture has at least `SURFACE_AP_CONTRAST` of the median patch's (a close-up has
  no sky to measure noise on). The report says `surface` and `uncovered_border_px`, how far in
  from the edge the seeing kept some frames' content out.
- **`lucky.stack.extract_surface`**: Stage A for a close-up, with nothing to find: every frame's
  central square (or a given size) with its Bayer phase, graded by `surface_quality` (the high-passed
  texture's gradient energy over the level squared).
- **`lucky.imgutil.frame_kind`**: "disc" when the whole target is in the frame (its border is sky
  nearly all the way round), else "surface" (all surface, an arc of the limb, a terminator).
- Tests: synthetic close-ups (band-limited texture with dark spots, a ringed vignette fixed to the
  sensor, whole-frame jitter, a seeing warp that changes frame to frame, varying blur and noise):
  the stack 0.4-0.6x its best frame's error, the alignment points 0.75-0.90x whole-frame alignment's
  over six seeds; Bayer close-ups through the debayered and split paths.
- Known limit: crops are square (the frame's central square), as the stacker's are.

## 0.18.0

The rest of planetproc's lucky-imaging core: its sharpening and restoration (planetproc 0.9.12 uses
them), results unchanged (both of its finishes compared byte for byte on synthetic and real stacks).

- **`lucky.sharpen`** (from planetproc's `post`): the blur measured across the limb
  (`estimate_psf_sigma`), the target's region and the signed distance to its limb, the radial
  filter, the sharpening transfer and its signal-to-noise weights, and the limb hold.
- **`lucky.restore`** (from planetproc's `faithful`): the diffraction limit, signal-to-noise per
  scale, the blur from the stack's own spectrum, the scattered-light halo, the disc's spectrum, the
  supported cut-off and the target response, the Wiener transfer and its local weights, dispersion
  smear and the resolution report.
- **`lucky.align.rgb_shift`**: the offset of one colour channel against another (dispersion),
  checked against the channels' centroids.

## 0.17.0

Groundwork for solarproc and lunarproc: planetproc's stacker moved here (planetproc 0.9.11 uses it),
its results unchanged (every output of eleven stacking paths compared byte for byte).

- **`lucky`, the lucky-imaging core.** `lucky.align`: sub-pixel registration (`Registrar`,
  `translate`, `register`). `lucky.imgutil`: debayering, luminance, robust noise, gradient energy,
  the target mask (`disc_mask`) and hot-pixel repair. `lucky.stack`: `FrameSet` and `Pool`
  (several captures as one, saved and loaded with `save_frameset`/`load_frameset`), `prepare`
  (dark and hot pixels), the sensor's fixed pattern (`fixed_pattern`, `fpn_frame`), the keep share
  (`keep_share`, `grade_spread`), and `stack`: frame grading and preselection, the reference,
  alignment points with their warp field, the split alignment, Bayer drizzle, the half-stack noise
  image and its noise floor. `stack(fs, settings, window=None, ...)` takes the stack settings and
  an optional time window (planetproc's rotation limit); finding and cropping the target frame by
  frame stays with each tool.

## 0.16.0

Groundwork for solarproc and lunarproc: eclipseproc's general parts moved here (eclipseproc 0.16.9
uses them), outputs unchanged.

- **`disks`** (from eclipseproc, unchanged): the Sun's and the Moon's discs in a frame (the lit
  region, both limbs by RANSAC and least squares, crescents and partial phases) and `limb_circle`,
  the limb to a fraction of a percent.
- **`workers.pool`**: a process pool whose workers first run a tool's set-up functions (its
  test-reader hook, say), so a stage behaves alike whether workers fork (Linux) or start fresh
  (Windows).
- **Run folders for any tool's stages**: `sessions.has_outputs(folder, stage, markers)` takes a
  tool's own stage markers (one file, or one of several), and `resolve_output` is the public name
  for finding a stage's results in a run folder or the earlier run it reused.
- **The camera's GPS position**: `frames.read_exif(path, gps=True)` adds `"gps"` (`lat`, `lon`,
  `h`) when the file records it (`gps_from_tags`, from eclipseproc). Off by default, so other
  tools' metadata is unchanged.

## 0.15.0

- **`sunmoon`: the Sun and the Moon, shared.** eclipseproc's offline ephemeris (`ephem.py`: the
  Sun and Moon seen from a site, solar and lunar eclipses with their contacts, Earth's shadow)
  moved here unchanged; eclipseproc now uses this copy. Checked: with ΔT held at eclipseproc's
  69.2 s, 3,660 calls of every function eclipseproc uses (random times 1990-2040 and sites,
  real eclipses) give exactly the same answers as the old file.
- **ΔT for any date** (`delta_t(year)`) instead of a fixed 69.2 s: measured values from 1900 to
  2026, Espenak & Meeus's expressions before, their 2015-3000 expression after (joined to the last
  measured value, the gap fading out over a century). For the 2024 eclipse it is 69.16 s, which
  moves its contact times by 0.05 s. `DELTA_T_FIXED` sets a value for checks.
- **The Sun's disc** (`sun_disc`): the axis's position angle P, B0, the Carrington longitude L0
  and rotation number (`carrington_start`, `carrington_rotation`), the apparent radius (from a
  site when given). Meeus ch. 29.
- **The Moon's disc** (`moon_disc`): phase angle, illuminated fraction, waxing or waning, the
  bright limb's position angle (ch. 48); libration in longitude and latitude, optical and
  physical, the axis's position angle and the Sun's selenographic colongitude and latitude
  (ch. 53); the apparent radius. Geocentric: from a site the libration differs by up to about a
  degree.
- **Checked against Meeus's worked examples** (25.b, 29.a, 47.a, 48.a, 53.a; all to their printed
  digits but the Sun's RA/Dec, within 0.5"), the Moon's four phases in January 2024, the Sun's P
  and B0 through a year, and the start of Carrington rotations against L0 (two independent
  formulas, within 0.01 deg). `tests/test_sunmoon.py`.
- **JPL Horizons as a cross-check** (`disc(body, t, ...)`): asks Horizons (geocentric; quantities
  10, 13, 14, 15, 17, 24) and, when it answers, gives its values with the built-in ones and the
  differences beside them; cached like the other Horizons answers; the built-in values when it
  doesn't. `horizons.parse` reads the sub-observer and sub-solar points and the pole's position
  angle (`obs_sub_lon/lat`, `sun_sub_lon/lat`, `np_ang`). Tested with a stand-in answer only:
  neither the cloud workspace nor the PC's bridge reaches JPL, so the first real answer is the
  check of the column names and of the longitudes being east-positive, as assumed.

## 0.14.2

- **Neutral names.** astrocore no longer names deepskyproc where it means any tool. The leftover
  `DEEPSKYPROC_TEST_READERS` fallback is gone (no test used it; `ASTROCORE_TEST_READERS` is the
  hook). GraXpert's temporary folders are `astrocore_gx_…`, and the docs call the shared
  calibration folder `<SHARED_CALIBRATION_DIR>`. `SHARED_CALIBRATION_DIR` itself stays
  `deepskyproc` on purpose, so calibration masters and colour balances written before are still
  found. History notes (what deepskyproc did before a version) are kept. Results unchanged.

## 0.14.1

- **Stand-in programs for tests on every system** (`astrocore.standin.make_program`): a Python
  script a tool starts as if it were a real program. On Linux and macOS the script itself (a #!
  line, executable); on Windows a `.py` beside a `.cmd` that runs it with the test's Python. The
  stand-in ASTAPs now use it, so the plate-solve tests run on Windows too: `test_platesolve`'s
  solve test (skipped there before) and cometproc's end-to-end test (plate solving was off there).
  No change to what the tools do.

## 0.14.0

- **Stacking in bands of rows, shared** (from cometproc 0.18), so a large sensor's stack fits in
  memory. `stack.band_rows`, `stack.warp_rows` and `stack.mask_rows` (exactly the rows of the whole
  warp: OpenCV's Lanczos warp gives the same pixels for a band; masks and linear/cubic warps are
  warped whole and sliced), `stack.add_sums` (a worker's sums added in place) and `stack.two_pass`
  (both passes, band by band, for any tool's own `accumulate`). `resources.band_memory`,
  `plan_bands`, `band_workers` and `stack_plan` choose the bands and workers from a tool's
  measured memory model; whole frames, with `plan()`'s workers, whenever one worker fits.
- **deepskyproc's stack uses them** (`accumulate` takes `rows`; `stack_group` runs `two_pass`).
  New setting `stack.bands` ("auto"). Measured with made-up 12-megapixel frames: a worker needs
  about 62 + 82/bands bytes per pixel, the main process the larger of about 108 and
  28 + 120/bands (`stack.STACK_MEMORY`). Results identical: deepskyproc's synthetic nights at 1 and
  3 bands, with one worker, give byte-identical stacks and finished pictures.
- **Stacking workers from the measured memory:** `stack_group` chose its workers with
  `cameras.workers_for(1.2, 3)`, which assumes an 8-megapixel camera; it now uses
  `resources.plan` (about 145 bytes per pixel), as cometproc does. With an 18-megapixel camera on
  a PC with little free memory that means fewer workers, so no swapping.
- **Less memory in any case:** a frame's arrays are released before the next is read; workers'
  sums are added in place; the maps and report numbers are taken before the pictures are written,
  and released. deepskyproc's main process at the whole frame went from about 178 to 148 bytes per
  pixel.
- New `tests/test_stack_bands.py`.

## 0.13.0

- `stack.deband_rows(img, mask)` and the new setting `stack.deband_frames` (on): each calibrated
  frame's row banding (a DSLR's read-out; every row has its own offset, which also drifts along
  the row) is removed before the frame is measured, used for the fixed-pattern estimate and
  stacked. Per colour plane, the frame minus its smooth sky (stars left out) is averaged over each
  eighth of every row, blended along the row; only the row-to-row part is removed (slow changes
  down the frame are sky or flat). A frame is changed only when its rows differ clearly more than
  their noise allows (1.5x). Undithered frames that drifted along the rows otherwise stack their
  banding into streaks the finish can only partly remove. About 1 s per 24 MP frame per pass.
  Report: `frame_banding` (frames measured / debanded, median ratio) and `banding` per frame.

## 0.12.0

- `finish.deband(..., local=True)`: banding whose level changes along the line (a DSLR's rows
  drifting from one side to the other; undithered frames that drifted along the rows keep it in
  the stack) is measured in windows of ~1/16 of the line and removed while it stands out from the
  same measurement along the diagonals. Report: `banding.rows_local`. On the M45 telescope stack
  (83 x 3 s, drifted 690 px along the rows) the rows' leftover level fell from 4.5x to 2.9x the
  noise (a whole-row offset alone: 4.5x, from 6.8x).
- `stars.detect(..., noise_in_valid=False)`: with `noise_in_valid=True` the noise is measured
  inside `valid` only. With less than half the image usable, the zeros outside made the noise
  look like nothing and no star was found.
- New default setting `integrate.colour_vignetting` (deepskyproc).

## 0.11.0 — a cleaner, darker finish

- `finish.clean_background`: a clean sky for the pictures (not the linear files). Where there is
  only sky -- no nebula, galaxy or star, judged on an ~8 px starless average against the sky's
  noise -- brightness and colour become their local average over `sky_smoothing_px` (12), averaged
  over sky only, keeping `sky_grain` (0.25) of the texture; dark specks there are filled; small
  stars' colour is averaged over ~2 px (no red/blue fringes). `background_smoothing` (1; 0 = off).
  Report: `sky_cleanup`.
- `finish.darken_sky` and new stretch presets: the stretch lifts the faint parts as before
  (`stretch_level`, normal 0.15), then a monotonic curve takes the sky down to `sky_level`
  (normal 0.07, about 18 of 255; gentle 0.05, strong 0.09) while signal just above it keeps its
  brightness difference. New setting `stretch_level`.
- Stars: `star_colour` default `"true"` (each star its black-body colour, pale); `"measured"` at
  amount 1 now repaints each star in its own average colour too. Recoloured stars get
  `star_saturation` (1) instead of the picture's saturation boost, and their cores still fade
  to white in the highlights (half as fast). Default `looks` drop `eye` (natural is now the same).
- `background_builtin(..., colour_detail=True)` (`finish.background_colour_detail`, on): a colour
  tint the polynomial can't follow along an edge or in a corner is taken from the sky cells'
  leftover colour (cells near the edge that are a little bright count too), averaged over ~1.5
  cells, and removed as colour only. Report: `background.colour_detail`.
- Colour balance: stars inside a bright nebula no longer count (dark-sky stars are used when there
  are 10); `choose_balance(..., dark_stars=)` judges "few" by them. `ColourBook` trusts a balance
  only with 40 dark-sky stars (`dark_stars` in new rows; rows from before need 150 stars), and
  `camera_reference` offers the balance the same camera gave with its other optics when this
  optics has none -- on the M42 telescope stack the 72 stars, most inside the nebula, had asked
  for red x0.54 blue x0.86 (a teal core; and through the Pleiades, cyan stars).
  `star_balance_ex` also returns the dark-sky count.

## 0.10.0

- New `choose` module for the list command and `--only` (AstroGUI's Choose... button):
  `parse_only` ("Target" or "Target/YYYY-MM-DD", `;`-separated lists), `session_items` (the
  `items` of target/night sessions, with the newest run folder per night), `emit_items`.
- `sessions.resolve_sessions(only=...)`: exactly the targets and nights named. A target with
  some nights named gets a combined unit of those nights alone (`Combined.chosen`; its
  `session.json` says `"nights_chosen": true`). An id that names nothing is a ValueError.
- `sessions.newest_integrated(base, nights=)`: the newest integration made from those nights.

## 0.9.0

- `sessions.plan_run_folder`: every run gets its own folder stamped with the processing date and
  time and the version, `<base>_processed-YYYYMMDD-HHMM_v<version>`, the first run too (it used
  to go in the plain `<base>` folder). A plain folder from before still counts as the oldest run,
  and a run that only adds missing stages still continues in the newest folder. New arguments:
  `stamp_first=False` for a folder named with `--out` (its first run writes there as named), and
  `outputs=` for a tool's own stage markers (cometproc uses it instead of its own copy).
- `sessions.stamped_folder(base, version)`: a new stamped folder name next to `base`.
- `Session.fixed_out` / `Combined.fixed_out`: set when `--out` named the folder.

## 0.8.1

- Windows fixes, found by the first full test run on Windows:
  - `platesolve`: ASTAP's output is read as UTF-8 with undecodable bytes replaced. Windows
    can send text in its own code page, and reading it as strict UTF-8 crashed the reader, so a
    plate solve could fail for no good reason.
  - `render.load_npz(path)`: reads every array of an `.npz` file and closes it at once (`.files`
    works as with numpy's NpzFile). numpy's `np.load()` keeps an `.npz` open until it is
    garbage-collected, and Windows can't move or delete an open file. `finish` uses it for the
    integration's `maps.npz`.

## 0.8.0

- `stack.run_stack(..., gear=)` / `stack_group(..., gear_info=)`: the pixel size and focal length
  of each light group's gear setup (deepskyproc's gear check) for the report's image scale and
  FWHM in arcseconds and the FITS `FOCALLEN`/`XPIXSZ`/`TELESCOP` keys; the report adds
  `gear_setup` and `gear_source`, the result `image_scale_arcsec_px`. Without gear: the EXIF focal
  length and the built-in camera list (`gear.database_camera`).
- `finish`: the plate-solve hint is only the reference stack's image scale; the
  `camera.pixel_um` / `platesolve.focal_mm` settings are gone. `plate_solve` in `finish.json`
  adds `hint_off`, and a scale more than 10 % off the hint is warned about (`gear_warning`) with
  the focal length it implies.
- `defaults`: no `camera` section and no `platesolve.focal_mm`; new `platesolve.check_stacks`.
- `sessions.write_session_info(..., gear=)` keeps the gear check in `session.json`; a new run
  folder copies `gear.json` with the inventory's files.

## 0.7.0

- `gear`: one gear file for every tool, `astro_gear.json` in the tools folder (or `ASTRO_GEAR`),
  edited in AstroGUI's Gear tab. Your cameras, telescopes and lenses, accessories (reducers,
  Barlows, flatteners, diagonals: a focal-length factor, and whether they mirror the image) and
  mounts; named setups built from them; folders whose captures always use one setup.
  `resolve()` works out a setup's focal length, f-ratio, image scale and field; `match(gear,
  exif_camera, exif_focal_mm, folder)` finds the setup that took a capture: a folder override,
  else a lens setup whose focal length agrees with EXIF (5 %, or inside a zoom's range), else, for
  frames with no EXIF focal length (a telescope on a T-ring), the camera's default setup.
- `data/gear_db.json`: built-in list of popular gear — 149 cameras (DSLR, mirrorless, ZWO, QHY,
  Player One), 66 telescopes and lenses, 19 accessories, 19 mounts. Every entry names the spec page
  its numbers came from; 85 cameras carried over from the 0.6 camera table are marked
  `"verified": false` until they are checked.
- `cameras` is unchanged; tools that don't use the gear file behave as before.

## 0.6.0

- `horizons`: the JPL Horizons client (observer tables, state vectors, interpolation, sky motion,
  comet designations from folder names), moved from cometproc so astroplan and cometproc share one
  copy. `query()` takes any Horizons COMMAND (`comet_command`, `small_body_command` build them) and a
  `quantities` list (`DISC_QUANTITIES` adds illuminated fraction, angular diameter and phase angle
  for planets, the Moon and asteroids); `parse()` also reads `ang_diam` and `illum`. Requests and
  cache files are the same as cometproc 0.8's, so its cached answers are still found.

## 0.5.0

- `skycolour`: large colour blotches in the faint sky. `AgreementMap` collects each stack's
  large-scale colour (stars made white with `star_white`) while integrating and says how much of
  it the stacks agree on; `apply(x, valid, mode, agreement)` fades the rest (modes compare, smooth,
  neutral, keep), changing only the large-scale colour, not brightness or fine detail. The finish
  runs it after noise reduction (`finish.sky_colour`, default "compare"; `finish_one(...,
  sky_agreement=)` and `run_finish` read it from the integration's `maps.npz`).
- New default settings: `finish.sky_colour`, `integrate.colour_match` ("quadratic").
- `gaia.fetch_catalog` asks wide fields in 1.25-degree cones (`TILE_DEG`), merges them (each star
  once) and caches the whole answer; read timeout 120 s.

## 0.4.0

- `finish.resolve_options`: easy choices for the finish — `stretch` (gentle/normal/strong) and
  `noise_reduction` (off/light/normal/strong) fill `sky_level`, `shadows_mad`, `denoise` and
  `colour_denoise` unless those are given; `star_colour` (measured/true/white, "eye" = true),
  `star_colour_amount`, `star_reduction` (off/light/strong). The finish report lists them under `options`.
- `starcolour.recolour_stars(mode, amount)`: stars in their measured, true (black-body) or white
  colour at any strength, from one star measurement (`eye_star_colours` is mode "true").
  `star_mask` and `reduce_stars` (morphological star reduction inside each star's disc).
- `sessions`: `general.skip_folders` (folders never searched for targets: your own processing and
  exports); `resolve_sessions(..., warn=)` keeps one target per folder name (the top-most) and warns.
- `gaia.fetch_catalog` tries VizieR's mirrors in turn, and gives up quickly for the rest of a run once
  none answered.
- New default settings: `general.skip_folders`, `finish.noise_reduction`, `finish.stretch`,
  `finish.star_colour_amount`, `finish.star_reduction`; `finish.denoise`, `colour_denoise`, `sky_level`
  and `shadows_mad` default to None (= from the preset).

## 0.3.0

- `photocolour`: colour calibration from Gaia star colours (`gaia.teff_from_bprp`, black body
  colours in linear sRGB, robust red/blue gains, `colour_calibration.jpg`). Used by finish when
  `finish.colour` is "auto" or "photometric".
- `gaia`: the Gaia DR3 (VizieR) download and cache, moved from cometproc.
- `skycat`: NGC/IC/Messier objects from a bundled copy of OpenNGC (CC BY-SA 4.0, see
  `data/OPENNGC-LICENSE.txt`): `find(name)` for a folder's object, `in_field(wcs, shape)`.
- `chart`: annotated charts of plate-solved pictures; `wcs_header` for FITS.
- `platesolve.solve_picture`: solve a stack or finished picture (hinted, then blind).
- `finish.star_photometry` (the star balance's measurements, now reusable).
- Frame types declared by the file (FITS `IMAGETYP`) go through the reader registry
  (`register_reader(..., frame_type=)`, `frames.declared_frame_type`) and are used by the
  inventory and the calibration library scan.
- Video: a group of frames now spans from the first frame's start to the last frame's end
  (it used to leave out the last frame's length, so groups were one frame too long).
- New default settings: `platesolve`, `video`, `finish.colour` "auto", `finish.chart`.

## 0.2.0
- **Reader registry** instead of replacing functions: `frames.register_reader(exts, mosaic, exif)`
  and `sessions.register_file_source(fn)`. `readers.install()` registers FITS, JPEG/TIFF/PNG and
  video; `frames.FRAME_EXTS` is every extension read as a frame (raw + registered).
  `frames.read_raw_mosaic` / `read_raw_exif` are the camera-raw readers.
- **One camera table**: cometproc's more precise pixel sizes merged in (4000D 4.29 µm, 2000D 3.72,
  6D 6.54 …), plus sensor sizes for every camera (`cameras.sensor_mm`) and common ZWO cameras.
  Lookups ignore case and a trailing "Pro".
- **One memory reader**: `cameras.available_memory_gb` uses `resources.available_ram`, which also
  reads macOS's free memory.
- No more hard-coded "deepskyproc" inside: tools call `astrocore.set_program(name)` for the
  default reporter and FITS `PROGRAM` key; the test hook is `ASTROCORE_TEST_READERS` (the old
  name still works). The shared calibration folder keeps its name
  (`_processed\_calibration\deepskyproc`, `astrocore.SHARED_CALIBRATION_DIR`) so existing masters are found.
- Unused imports and variables removed.

## 0.1.0
- First version: the building blocks of deepskyproc 0.6 (frames, stars, calibrate,
  calib_library, inventory, stack, finish, starcolour, render, sessions, events, exifcache,
  cameras, default settings) and of cometproc 0.7 (readers for FITS/JPEG/video, ASTAP plate
  solving, memory planning), moved unchanged. New: `settings` (config merging and setting
  descriptions with help and choices, for AstroGUI).
