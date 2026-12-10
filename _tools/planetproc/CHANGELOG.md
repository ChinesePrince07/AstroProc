# planetproc changelog

## 1.2.5

- The setting `stack.sigma_clip` is gone: the stacker keeps each alignment point's best frames and never read it, so changing it did nothing. A settings file or `--set` that still has it loads as before, with a warning that it is no longer used.

## 1.2.4

- Every setting now has a line of help, so the Settings tab's About column explains them all. Before, 30 had none, including `general.targets`, `burst.*`, `stack.min_frames`, `stack.local_align`, the timelapse settings, and the known cameras and planets. `stack.sigma_clip` is marked as not used (#147).

## 1.2.3

- `list` on a library with nothing to process now says so, and what it looks for, as `scan` does: "no planetary captures found under ... (folders named after a planet: ...)". It also emits a warning event with `--json`. Before, it printed only `Running: list` and exited 1.

## 1.2.2

- A paused run's resume command now starts with the Python that runs planetproc, for example `.venv\Scripts\python.exe -m planetproc run ...`, so it can be pasted as printed. Before, it started with a bare `planetproc`, which the one-click setup does not install. Needs astrocore 1.1.8.

## 1.2.1

- **Fix** ([#99](https://github.com/mayersjd/AstroProc/issues/99)): the capture workers start through astrocore's
`workers.pool()`, so on Windows (where workers are spawned) they read captures with the same readers as the main
process, as the other tools' workers do since [#91](https://github.com/mayersjd/AstroProc/issues/91). Needs
astrocore 1.1.5, now checked when planetproc starts. Results are unchanged.

## 1.2.0

- **Derotation and the rotation timelapse**: when a planet's night has stacks further apart than the combined results can use, a new result, `combined_<HHMM>-<HHMM>_derotated`, turns every stack (any image scale, within 30 degrees of the planet's rotation) back to the time of the finest image scale's stack nearest the middle of the night, as WinJUPOS does: each point of the disc taken on the planet's globe (its flattening, the axis's tilt from the ephemeris) and turned back about its axis, the limb darkening moved with it. The axis's direction comes from the disc's outline (Jupiter, Saturn's rings) and from the stacks themselves (which end is north; Mars's whole direction). The derotated stacks combine detail size by detail size as across image scales. Beside it, `timelapse.gif` and `timelapse/frame_NNN.png`: the planet turning, a frame every 3 degrees, each the nearby stacks derotated to its time and combined, all finished alike. `report.json` has `derotated` and `timelapse`; `index.html` links the timelapse. Settings under `derotate` (off with `--set derotate.enabled=false`). Any planet with a rotation period: Jupiter, Saturn and Mars in practice. Needs Pillow (for the GIF). The captures' own and the other combined results are unchanged.

## 1.1.0

- **Combined across image scales (Barlows)**: when a night's stacks of a planet come at two or more image scales (no Barlow, 2x, 3x), a new result beside the others, `combined_<HHMM>-<HHMM>_scales`, combines them on the finest scale's grid: each stack resampled by the planet's measured disc size, lined up and matched in brightness, then combined detail size by detail size, each weighted by its own signal over noise there. The fine detail comes from the Barlow stacks, and the coarser ones lower the noise at the sizes they share. A stack taken minutes away counts less at fine detail (the planet turned), and one that turned more than `combine.scales_max_rotation_blur` (3) blurs is left out. `report.json` has `combined_scales` (each stack's factor, alignment, brightness, rotation and weights). Off with `--set combine.across_scales=false`. The captures' own and the one-scale combined results are unchanged. Needs astrocore 1.1.

## 1.0.0

- **1.0**: The first public release. Needs astrocore 1.0. No change in any result.

## 0.9.34

- **No program build of its own**: `planetproc.spec` is removed (AstroProc runs planetproc from source; `planetproc_main.py` stays as a script entry point). The README's examples (captures, gear) are generic.

## 0.9.33

- **The finish split**: `post.process` (232 lines) calls its steps (the look, the background and dispersion, the white balance, how much to sharpen), now functions of their own. Nothing in any result changes.

## 0.9.32

- **The planets' numbers through astrocore**: the sizes, poles, Horizons ids and the built-in ephemeris are astrocore's `planets` (`ephem` keeps `angular_diameter` and the same names). Every result is unchanged. Needs astrocore 0.55.

## 0.9.31 (2026-12-01)

- **On the shared lucky-imaging pieces**: planning the captures, the gear checks, the gear-pause file, the health report, the capture advice, the resume command and releasing a frameset are astrocore's `lucky.disctool` / `disccli` (as solarproc's and lunarproc's), through planetproc's own `SPEC`. Results and events unchanged. Needs astrocore 0.52.
- **The resume command keeps `--set`**: continuing after the review or a gear pause used to lose the settings changed on the first command line.
- **Tests under pytest**: `run_all_tests.py` runs the unit tests with pytest (one step, and the combined results in the full run) instead of nine scripts; the sample-Jupiter test skips through pytest when there is no sample library.

## 0.9.30 (2026-12-01)

- **Command-line pieces through astrocore**: the old-settings warning from astrocore's `clitools`. The options, their `--help` text and every result are unchanged. Needs astrocore 0.50.

## 0.9.29 (2026-11-28)

- **The same result every run with several workers**: with `--workers 2` or more, the captures' results, pictures and folders are listed in the planned order, not the order the workers finish (the stacks themselves were already independent per capture). The live events still come as each capture finishes. One worker: unchanged.

## 0.9.28 (2026-11-27)

- **Capture advice: what to change next time** (astrocore 0.46's `advisor`, as in every tool): each capture's folder gains `capture_advice.md` and `.json` (and `report.json` `capture_advice`): the f-ratio against the pixel size (3-5x the pixel size in um samples best: f/11-f/19 for 3.75 um pixels; needs the optic's aperture in the gear file) and against the blur the stack measured, clipping or a dim disc, long single frames, few frames, the frame rate, and the capture's length against the rotation limit ("the capture ran 3 min, but Jupiter turns enough to smear detail beyond 75 s at this scale"). The things to change go in the log. Nothing in any result changes. Needs astrocore 0.46.

## 0.9.27 (2026-11-27)

- **Session health report** (astrocore 0.44's `health`): each capture's folder gains `session_health.md` and `.json` (and `report.json` `session_health`): cloud passing, frames where the planet was lost, the seeing worsening or changing steadily through the capture, drift across the frame and jumps, in m:ss from the first frame. In the log. Results unchanged. Needs astrocore 0.44.

## 0.9.26 (2026-11-27)

- **Calibration check of the flat** (astrocore 0.43's `calcheck`): a capture's `report.json` `flat` gains `check`, the flat's dust spots (named by where they are) and its session; a flat from another session that carries dust is a warning (in the capture's warnings), since dust moves when the camera comes off. Results unchanged. Needs astrocore 0.43.

## 0.9.25 (2026-11-24)

- Two warnings list their points as items, one per line in AstroProc's log: the old gear settings (and AstroProc's Gear tab named), and the settings at which `fit` ran into its limit. Needs astrocore 0.41.

## 0.9.24 (2026-11-19)

- Its modules use `astrocore.lucky` directly: `planetproc.imgutil`, `planetproc.align` and `planetproc.sources`, which only re-exported astrocore's modules under their old names, are gone, and `catalog.refresh_versions` is astrocore's. Results unchanged.

## 0.9.23 (2026-11-19)

- `--set` is parsed by `astrocore.settings.apply_sets`, shared by every tool; needs astrocore 0.37. Unchanged for users.

## 0.9.22 (2026-11-19)

- Finds astrocore with the same `_find_astrocore` as every other tool and checks its version with `astrocore.require`: needs astrocore 0.36 (`info`, pyproject and README agree). Results unchanged.

## 0.9.21 (2026-11-19)

- A camera's "default" setup is now **locked** (astrocore 0.35): the Gear tab's *Lock to this camera*, recorded
  as "camera locked" in `gear.json`. Nothing else changes: a locked setup, a folder assignment and
  `--gear-setup` are never overruled, and the hold message says to unlock the setup so the image scale
  chooses. Needs astrocore 0.35.

## 0.9.20 (2026-11-19)

- **A ticked default is never overruled**. From 0.9.2 the planet's disc could replace the
  camera's default setup with another that fitted better (recorded as "camera default, then the
  image scale"). Now the default stands, as in the other tools: a planet that doesn't fit it holds
  the capture, and the message says to choose a setup for the run or untick the default so the
  image scale chooses (0.9.19). **Results can change:** captures whose disc matched another setup
  better than the ticked default used to run with that setup; now they are held. Untick the
  default (or assign their folders a setup) to get the old choice. Needs astrocore 0.34. Test:
  `test_planet_gear.py`.

## 0.9.19 (2026-11-19)

- **The planet's disc chooses the setup when no default is ticked**. A camera with two or
  more telescope setups and none its default used to hold every capture at the header check ("no
  gear setup matches it"). Such a capture now goes on to the disc check, where the measured image
  scale chooses the nearest setup when it is clearly the nearest (within 35 %); `gear` records it
  (`how` "camera, then the image scale", `scale_pick` with the measured scale and the runner-up) and
  the log says how to settle it for good. Two setups that fit about equally, none that fits, or a
  disc that can't be measured hold the capture as before, with the setups and their scales listed.
  Captures that match a default, a folder or a lens setup give the same results as before. Needs
  astrocore 0.33. Test: `test_planet_gear.py`.

## 0.9.18 (2026-11-19)

- **Flats**: a flat of the capture's session (same camera, frame size and depth), less its
  flat-dark or bias, divides every frame of a raw capture; `report.json` records it (`flat`).
  `calibration.use_flats` (on) and `calibration.flat_max_days` (0: same session only). Test:
  `test_planet_flats.py` (a dust shadow under the planet, 0.40 deep without the flat, a quarter of
  that with it).
- **The scan and calibration are astrocore's**: `catalog.scan` is `astrocore.lucky.captures.scan`
  with planetproc's planet and camera profiles on top, and `calibration.py` keeps the old names over
  `astrocore.lucky.calib`; `exif.py` (a minimal JPEG reader) is gone, astrocore's EXIF reader is used.
  New with them: camera raw (CR2, CR3, NEF ...) and FITS bursts are found, and calibration captures
  are also told by FITS IMAGETYP and more folder names (biases, flat darks ...). A master dark is now
  combined with astrocore's clipped mean (a new name in `_calibration`, built again once). Needs
  astrocore 0.30. On the sample library the stack and finish are unchanged byte for byte.

## 0.9.17 (2026-11-19)

- **The gear header check is astrocore's**: which setup a capture gets, what disagrees with its
  headers (camera model, lens focal length), the choice among a camera's setups by the measured scale,
  and the catalogue's column and log lines are `astrocore.lucky.gearcheck`, shared with solarproc and
  lunarproc. `gearcheck.py` keeps measuring the planet's disc. Images, stacks and verdicts are
  unchanged; the `gear` record in `report.json` and `session.json` gains the setup's `filters`,
  `wheel`, `light`, `solar_filter` and `tracking`, and a setup with a filter wheel now uses the
  capture's filter (as in solarproc and lunarproc).

## 0.9.16 (2026-11-19)

- **Event reporting and run folders are astrocore's**: `events.py` and `runs.py` now only keep
  the old names over `astrocore.lucky.events` and `astrocore.lucky.runs` (astrocore 0.29, which
  solarproc and lunarproc share). Needs astrocore 0.29. Outputs unchanged: a run on the sample
  library gives the same files, reports, `session.json` and `--json` events as 0.9.15.

## 0.9.15 (2026-11-18)

- **The scan skips every folder whose name starts with `_`** (`_processed`, `_tools`, `_reference`,
  `_plans`...), besides `general.skip_dirs`. Since 0.9.13 the Hubble OPAL maps in
  `<library>\_reference\opal\` were catalogued as four burst captures, and the Jupiter one
  (3600x1800) failed with "object too large for a planet", ending the run `failed (exit 4)`. The same
  fix is in astrocore 0.26.3 (`lucky.captures`), so solarproc and lunarproc skip them too.
  Test: `tests/test_scan_underscore_dirs.py`.

## 0.9.14 (2026-11-18)

- **Fix: the faithful finish no longer crashes on a disc under 12 px**. `post.process` measures
  no signed distance for such a disc (`sd` is `None`); `_faithful_sharpen` skipped the halo step but
  still called `disc_window(sd, ...)`, which raised a `TypeError` and failed the capture (a small
  phone-video Jupiter). It now returns early with "the disc is too small to measure its detail", as it
  does for a disc whose usable area is under 12 px. New test: a disc of about 8 px through the
  faithful finish.

## 0.9.13 (2026-11-17)

- **The frame sources moved to astrocore** (`astrocore.lucky.sources`, astrocore 0.24), so solarproc
  and lunarproc read captures the same way; `planetproc.sources` keeps every old name. Results
  unchanged (the 71 tests and the synthetic check pass as before). One difference: FITS files that
  the burst search already found (`.fit`, `.fits` beside a planet's videos) used to be reported
  "unreadable burst", because OpenCV cannot read FITS; they now open. Camera raw files are still not
  searched for: the search keeps its extensions until planetproc is changed to take them. Needs
  astrocore 0.24.

## 0.9.12 (2026-11-17)

- **The sharpening and restoration moved to astrocore** (`astrocore.lucky.sharpen` and `restore`,
  astrocore 0.18), so solarproc and lunarproc will share them; results unchanged (both finishes, with
  the blur from the planets' balance, the limb and the spectrum, the halo, mono and colour stacks,
  and a real capture, compared byte for byte). What stays here: the planets'
  albedos and true colour, their balance of scales from Hubble, the hand-made references, the look
  fit and the finish itself (`post.process`). `post` and `faithful` keep their old names for the
  moved parts. Needs astrocore 0.18.

## 0.9.11 (2026-11-17)

- **The stacker moved to astrocore** (`astrocore.lucky`, astrocore 0.17), so solarproc and
  lunarproc will share it; results unchanged (every output of eleven stacking paths, with and without
  alignment points, the split alignment, drizzle, mono and colour captures, a dark and hot pixels,
  the rotation limit and pooled captures, compared byte for byte, and a real capture). What stays
  here: finding and cropping the planet frame by frame (`stack.extract`) and the rotation limit.
  `planetproc.align`, `imgutil` and `stack` keep their old names for the moved parts; the stacker's
  own settings (`SPLIT_ALIGN` and the like) are set on `astrocore.lucky.stack`. Needs astrocore 0.17.

## 0.9.10 (2026-11-17)

- **More frames when the seeing is even.** `stack.keep_fraction` "auto" still sets each point's share
  by the frame count (50 % under 300 frames, 35 % under 1000, 25 % above), and now raises it to 50 %
  when the seeing was even through the capture: the frames' grades spread little (their 90th
  percentile within 12 % of their 10th; back to the frame count's share at 16 %, linearly between).
  Real raw videos spread 1.06-1.09 and keep 50 % now; two colour AVIs spread 1.14 (42 %) and 1.16 (25 %). Settled with the truth test
  calibrated to those captures, with the frame-to-frame seeing as even as the real grades show
  (three seeds each): any share from 25 to 80 % held the planet equally well in the faithful finish
  (within +-0.01, less than seed to seed), 10 % worse by 0.02-0.04 and 100 % slightly worse; more
  frames give a smoother stack, as AutoStakkert's results show. With seeing that comes
  and goes (frame-to-frame r0 spread 0.3) 25 % was best, so uneven captures keep it.
- `stack.keep_fraction` (and `--keep`) take a percentage too: 0.5, 50 and "50%" are the same. The
  report gives `keep_fraction`, `keep_how` ("auto" or "set") and `grade_spread`.

## 0.9.9 (2026-11-15)

- **scipy is a requirement** (`requirements.txt`, `pyproject.toml`): the faithful finish's halo fit and
  limb fit (0.9.0) use it, and planetproc's own environment didn't have it, so its faithful finish's
  tests failed there (CI installs every tool's requirements together, where deepskyproc brings it). Run `setup_env.bat` again (or AstroGUI's "Set up environment...") to install it.
- **The truth test calibrated to a capture** (`tools/truth_calibrate.py`; README, "The truth test
  calibrated to a capture"): a capture is measured from its split stack (shift noise, the points'
  own motion, blur against the Hubble curve, signal-to-noise per frame kept), the simulation is
  fitted to it on a grid of r0, light per frame and the ground layer's share, and at the match
  global alignment, alignment points and the split are compared against the answer, three seeds.
  `truth_test.detail_error`: the 4-20 px error as one number.
- **Are alignment points worth it on 60-80 px discs? Slightly, yes.** Measured on seven real SER captures, the seeing was mostly at the ground (85 % in the match) and the points moved
  only 0.015-0.024 px rms on their own (noise 0.017-0.07 px per half). At the calibrated seeing of two of them alignment points still beat global alignment, by 0.007 +-
  0.006 and 0.006 +- 0.003 in detail error (3 %), from choosing frames point by point; the split
  cost 0.007 and 0.017. So alignment points stay on from 60 px and the split off. (A cheaper check,
  how much the points' sharpness rankings agree with each other beyond the whole disc's, could not
  tell seeing that differs across the disc from seeing that doesn't: 0.08-0.12 with one screen,
  0.12-0.17 with two.)

## 0.9.8 (2026-11-15)

- **Alignment points without the bias, as a setting** (`stack.split_alignment`, off by default). On
  Bayer frames the 2x2 blocks are split like a chessboard, and each half is stacked (sample by
  sample) with the whole-disc shift, each point's shift and the choice of frames measured on the
  other half: no frame's noise moves itself, so nothing is aligned onto the reference's detail and
  the half-stacks' difference is the stack's noise (truth test, noise-free twins: true noise within
  0.83-1.10 of the noise image at 3-7 px, against up to 2.6 with plain alignment points; the
  per-point shifts alone left 1.5, the whole-disc shift and the choice of frames the rest). No
  noise floor is needed then. The cost: shifts measured on half the light are less precise, the
  stack a little softer; the faithful finish's 4-20 px error, against points with the noise floor:
  0.404 / 0.391, 0.413 / 0.400, 0.302 / 0.292, 0.152 / 0.146, 0.350 / 0.312 (five simulated
  captures; global alignment 0.405, 0.398, 0.312, 0.144, 0.372). Finer half-images (fills of 0.35-0.8
  blocks) changed nothing; placing each Bayer sample on its own costs nothing. So the noise floor
  (0.9.6) stays the default, and the split is there for anyone who wants a stack with no noise
  aligned into it. The sensor's fixed pattern is stacked sample by sample too (with the split,
  the halves' different shifts spread it: a quarter as strong at 3 px drift).
- **Modelling the seeing doesn't win the split's precision back** (tested). With the
  split each shift is measured twice on independent light, so the seeing's own motion and the
  measurement's noise can be told apart for each capture (`split_shrink` in the report). On a real capture (19 frames/s, 10 ms): the whole disc moves 0.69 px rms (noise 0.17 px per
  half), each alignment point 0.04 px rms on its own (noise 0.06 px per half), and the motion
  hardly carries from one frame to the next (correlation +0.12 for the disc and +0.24 for the
  points at one frame, about 0 from two on) or from one point to its neighbour beyond the points'
  own blending (+0.34 at 12 px, +0.08 at 24 px). So a model across the frames has little to work
  with at this frame rate (it might at 100+ frames/s), and one across the disc is what the points'
  blending already does. Taking each shift towards its mean by the Wiener factor (seeing / (seeing +
  noise)) made all five simulated captures slightly worse (0.002-0.014 more error); it stays
  available (`stack.SPLIT_SHRINK`), off. Colour AVIs (debayered by the camera software): the split, which needs the raw Bayer pattern, doesn't apply to them.
- **The truth test's seeing differs across the disc** (`--layer-km`, default 1.5; `--r0` default
  0.015): half the turbulence at the ground, half in a layer above, through which each part of the
  disc looks through a different patch; PSFs on a 3 x 3 grid over the disc, blended. With one
  screen for the whole disc (0.9.5) alignment points could only undo a made-up warping, and their
  per-point choice of frames had nothing to choose between. With it, alignment points beat global
  alignment on a poor night (4-20 px error 0.292 against 0.312) and match it elsewhere.
  `--align split` runs the split.

## 0.9.7 (2026-11-15)

- **True colour in the reference style too.** The disc's median colour is now set to the planet's
  true colour in sunlight (its published albedos at a colour camera's blue, green and red, as the
  faithful finish has since 0.9.0), not to the hand results' (whose blue zones are a processing
  tint). R:G:B: Jupiter 0.995:1:0.888 (was 1.019:1:0.922), Saturn 1.09:1:0.793 (was 1.20:1:0.77,
  so visibly less orange), Mars 1.31:1:0.68 (was 1.40:1:0.72); planets without published colours
  keep their profile's. `post.white_balance` "reference" gives the hand results' colour as before;
  `wb_target` and `wb_from` in the report say which was used.

## 0.9.6 (2026-11-15)

- **Alignment points' false texture: the noise image gets a floor.** Each frame's shift at an
  alignment point is measured on its own noisy patch, so noise that happens to look like the
  reference's detail is moved onto it, in every frame alike: both half-stacks hold it, their
  difference (the noise image) misses it, and the faithful finish sharpened it into a fine mottling.
  Found with the truth test: each simulated frame's noise-free twin stacked with the noisy frames'
  very shifts, choices and weights gives the stack's true noise, up to 2.6x the noise image at 3-6 px
  with points (global alignment: about right). Replaying noise-free shifts removed it; noise-free
  frame choices did not. Now the frames are also stacked aligned whole and the noise image raised,
  scale by scale on the disc, to at least that stack's half-difference (`stack.noise_floor` /
  `NOISE_FLOOR`; `noise_floor_gain` in the report). In the mottled case (80 px) the faithful
  finish's error at 5-7 px fell from 1.10 to 0.74 (global alignment 0.80) and its 4-20 px detail
  error was the lowest of all (0.31; global 0.37); at 70 px and on a good night it is the same as
  global alignment, within 0.01. Stacking takes about 10 % longer with points.
- Tried and not taken: measuring the points' shifts with no whitening, on smoothed patches, weighted
  by signal-to-noise, or shrunk towards the whole disc's: each helped one capture and hurt another.

## 0.9.5 (2026-11-15)

- **A truth test** (`tools/truth_test.py`): a planet from Hubble's OPAL maps filmed through a
  simulated telescope, atmosphere and colour camera, run through the pipeline and compared with the
  answer, scale by scale (see README, "The truth test").
- **The faithful finish reads the Hubble curve at the disc's true size.** The disc is measured where
  its brightness falls to half, which limb darkening puts 14 % inside Jupiter's edge (3-8 % for the
  others; Saturn's extent is its rings', 2.27 times the globe); the curve is per true diameter, so
  0.9.4 restored detail at 6-10 px up to 1.4x too far. `faithful.true_diameter` (`EXTENT_RATIO`, from
  the OPAL renders; `faithful.diameter_px` in the report).
- **Each colour's own blur is off** (`post.FAITHFUL_CHANNEL_BLUR`): measured against the brightness's
  curve, it misjudged the colours (Jupiter's red has less fine detail than its brightness) and added
  error in every case tested. Each colour's diffraction limit and dispersion smear stay.
- Tested and kept: the local Wiener (without it, more of the 8-20 px detail but noise at the finest
  scales), where restoration eases off (SNR 0.5, response 0.3 there), the telescope as the target
  (without it, 1.2-1.9x too much detail at 4-6 px on a good night).
- Found: alignment points can leave a fine mottling in both half-stacks alike (80 px disc), which the
  noise image misses and the faithful finish sharpens. Not from the reference frame's noise (a 4x
  larger reference changed nothing). Queued.

## 0.9.4 (2026-11-15)

- **Alignment points from 60 px discs** (was 90): each part of the disc is aligned on its own, which
  undoes the seeing's warping. On real 60-80 px Jupiters (stacked both ways) the stack's noise at the finest scales fell 1.3-2.4x and its
  detail at 5-9 px rose about 10 %; the reference style looks the same or better. The faithful
  finish shows more fine texture with them: more of it may be real detail, as the noise
  is lower, but a test against a known answer would settle it (queued).

## 0.9.3 (2026-11-15)

Faithful finish:
- **The Hubble curve of the capture's year.** Each capture uses that year's OPAL curve when there is
  one within a year (Jupiter 2016-2025, Saturn 2018-2025, Uranus 2015-2025, Neptune 2016-2025), else
  the mean (`faithful.BALANCE_YEARS`, `balance_year` in the report). Years differ by up to 2x at fine
  scales.
- **Noise weighed where it is.** The Wiener factor now acts per band of scales and per place
  (`faithful.local_wiener`): bright zones keep their detail, dark belts and the limb's glow, where
  the noise wins, are smoothed. Before, one factor per scale for the whole disc.
- **Each colour's own blur, diffraction limit and dispersion.** The colour is restored with each
  channel's own blur (from its own spectrum against the Hubble curve: blue is blurrier), its own
  diffraction limit (by wavelength), and the smear the atmosphere's dispersion leaves inside the
  channel undone along its direction (from the measured red-blue offset; none with a corrector).
  Restoring each channel whole on its own was tried: it brought out colour noise.
- **The target is the telescope.** Restoration goes to the telescope's own diffraction-limited
  response, not beyond it: with the right image scale, a Saturn capture was over-sharpened with a
  dark ring around the rings (gains up to 30 near the diffraction cut-off).

## 0.9.2 (2026-11-15)

- **The planet's size picks the setup.** With no setup assigned to a capture's folder or named for
  the run, the camera's default was used for every capture, so a library with nights at the
  telescope's own focal length, with a 2x and with a 3x Barlow was checked (and finished) as if all
  were the default's: real Jupiter captures ran as "Mak + barlow 2x" though
  they measure 1100-1540 mm (no Barlow). Now the camera's telescope setup whose image scale is
  nearest the measured one is used, when it is within 35 % (`how`: *camera default, then the image
  scale*; `matched_first`: the default). The faithful finish then gets the right aperture and scale.

## 0.9.1 (2026-11-15)

- **The sensor's fixed pattern is counted as noise.** A sensor's fixed pattern (the same few units in
  the same pixels in every frame) lands in both half-stacks alike, so their difference, the noise
  image, missed it. Extraction now measures it from the sky around the planet (up to 400 frames
  through the capture; each pixel's mean over the frames in which the planet wasn't on it, less its
  neighbourhood's, per colour of the Bayer pattern); where the planet sat in every frame, values
  drawn from the measured ones stand in. Its stack, aligned like the frames, is added to the noise
  image (`stack.fixed_pattern_in_noise` in the report: its size against the half-stacks'
  difference). Not done when a dark is used (the dark takes it out) or for colour (video) frames. On
  synthetic captures it brings the noise image from 7x too small to within 5 % of the truth.
- On real captures it is small: 0.19, 0.13 and 0.06 of the noise (up to 4 % of its power). The grainiest one's grain came from the 1.5x sampling (0.8.1 fixed
  it): at the camera's resolution its faithful finish is clean.

## 0.9.0 (2026-11-15)

- **A faithful finish** (`post.style` = `faithful`; the default stays `reference`): the most the
  data supports, from measurements alone, for anyone's telescope and any planet. Noise per scale
  from the half-stacks (raised by the noise both share), the telescope's diffraction limit
  (aperture and image scale), the blur and the planet's published colour (albedos, Mallama et al.
  2017); a Wiener restoration that eases off where the noise is twice the signal; the scattered
  glow around the planet taken out; linear brightness, no black point. The blur, by planet: from
  Hubble's OPAL maps (Jupiter, Uranus, Neptune; Saturn's globe), the limb (Saturn, first), Mars's
  albedo map; none for Venus and Mercury. See the README's *The faithful finish*. Checked on two Jupiters and a Saturn against hand-made results.
- `tools/opal_maps.py`, `tools/opal_balance.py`: the curves remade from OPAL (and Mars's map).
- `ephem.POLES`, `ephem.sub_earth_latitude` for every planet.
- Tried and dropped along the way (details in the PR): the limb's Gaussian width as the blur (limb
  darkening widens it many times), the limb fit for Jupiter (can't tell limb darkening from blur),
  the seeing from the frames' spectral ratio (single 10 ms frames through 90 mm are too noisy),
  Hubble's press portraits (2-3x more fine detail than OPAL: sharpened for publication).

## 0.8.3 (2026-11-14)

- **The noise image is kept.** Every result (single captures and combined ones) now has
  `noise_linear.tif` beside `stack_linear.tif`: the difference of the two half-stacks, from which
  the finish measures the noise at each scale, in the same units as the stack (32-bit float, as it
  is signed). `report.json` names the files and the image scale (`linear`).
- **`planetproc post` finishes a result again as the run did.** Given a result's
  `stack_linear.tif`, it uses the `noise_linear.tif`, image scale, planet (unless `--planet` says
  otherwise) and lossy flag beside it, so a new finish needs no new stacking. Other stacks (an
  AutoStakkert TIF) are finished as before.

## 0.8.2 (2026-11-14)

- **A Saturn reference.** Built in from a hand-made AutoStakkert + RegiStax 6 result of a phone video through a Maksutov: strength 0.82, cut 0.69, black point
  0.45, colour x1.21 (fitted to 10 % of the result's contrast; 24 % unfitted). Saturn no longer
  borrows Jupiter's values, and gets the per-capture fit and the grain limit.
- **References made from lossy captures.** `planetproc fit --lossy` marks a pair as from a phone or
  other compressed video; such a reference is used as it is on lossy captures, instead of a quarter
  of its sharpening (the rule for a reference made from raw video). The Saturn reference is one.
- **Saturn's black point at most 0.2** (`planets.<name>.max_black`, a new optional setting). The
  hand result was cut at 0.45, which erased the fainter rings of two of the captures; 0.2 keeps them on all four Saturn captures tried.

## 0.8.1 (2026-11-14)

- **No more mottling: stacks at the camera's own resolution.** Compared with hand-made AutoStakkert + RegiStax results, every planetproc Jupiter had a blotchy texture a few pixels
  across, single and combined alike. Stacking the same captures again showed where it came from: not the frame count (all 998 frames of one mottled as much as 349), not the finish's settings (no per-capture fit, strength x0.7: no change), not
  the Bayer drizzle itself (debayered first, then x1.5: just as mottled), but the 1.5x sampling: at
  the camera's own resolution the finish keeps the belts and the Great Red Spot without the
  mottling. The reference's sharpening is fitted to stacks at the camera's resolution (three of its
  four pairs); at 1.5x its blur measure is relatively smaller, so the same filter reaches finer
  scales, where there is noise and no detail. `stack.drizzle` "auto" now means 1 (it was 1.5 for
  raw colour video with 150 frames or more); 1.5 and 2 remain as settings.
- The pictures are two thirds as wide in pixels as before (the planet at the camera's sampling).

## 0.8.0 (2026-11-14)

- **Combined results.** A night's captures of one planet, taken minutes apart with the same camera
  and image scale, are also stacked together: their frames are pooled (`stack.Pool`), the best
  chosen across all of them (each capture's grades divided by its own median, so a noisier or
  brighter capture isn't favoured), aligned and stacked, each with its own capture's dark. The
  result goes beside the captures' own, in `combined_<first>-<last>_processed-<stamp>_v<version>`
  (UTC start times), and has `combined` in `report.json`. Frames come from a window short enough
  that the planet turns by at most `combine.max_rotation_blur` (0.5) times the stacks' measured
  blur; overexposed captures, another image scale (a Barlow, more than 4 % larger), another frame
  format, and gaps of over 20 minutes are left out. No result when all the frames chosen come from
  one capture. New settings section `combine` (`enabled`, `max_rotation_blur`, `max_gap_min`,
  `max_scale_difference`); new `combine.py`; `tests/test_combine.py`.
- On real captures: a pair 595 frames together (317 + 278), and a pair 4.7 minutes apart (the window left out the captures either side).
- A combined result carries its first capture's whole gear record (a trimmed one failed the first
  Windows run with `KeyError: 'how'` once a gear setup matched), and a failure while combining
  is now a warning: the captures' own results are already done, so the run doesn't fail.
- The capture's outputs are written by one function (`pipeline.write_outputs`) for single and
  combined results; raw AVIs (no frame times) get theirs from the start time and duration.

## 0.7.1 (2026-11-13)

- **No grainier than the reference.** On the first full run of 0.7.0, three Jupiters (one at 3x) came out speckled: their noise is mostly shared
  by both half-stacks (the sensor's pattern on a planet that hardly moved), so the half-stack noise
  image, and with it the noise limit, saw too little of it. The finished picture's grain is now
  measured directly, as a new look number, `grain` (contrast at D/160 to D/80, finer than the
  telescope resolves, against the belts'), and held to 1.25 times the reference's; `fine` is held
  to the reference's. To get there the noise limit is tightened (by up to 64 times), so the
  frequencies nearest the noise lose their boost first and the belts keep theirs; if the noise
  estimate cannot do it (a stack without a noise image), the filter's cut-off is lowered, to no
  less than 0.6 of its value. Captures within the limits are finished exactly as in 0.7.0.
  `report.json` records it under `post.grain`.
- The built-in Jupiter reference carries a `grain` target (0.18); `planetproc fit` measures it for
  references of your own (discs of 60 px and more).

## 0.7.0 (2026-11-12)

- **The finish is steered by hand-made results (a reference).** Comparing unsharpened AutoStakkert
  stacks with the RegiStax results made from them showed the hand processing is one linear filter,
  T(f) = (1 + s (2 pi sigma f)^2) exp(-(f sigma / c)^2) with sigma the stack's blur, applied to
  brightness and colour, plus a black point and a linear stretch. This replaces the Richardson-Lucy
  + wavelet sharpening, which stayed soft, beige and low in contrast. The built-in reference is
  four Jupiters (a 90 mm Maksutov and a colour planetary camera).
- **Per-capture fit** (`post.adapt`, default 0.5): each capture of the reference's planet gets the
  strength with which *its* stack reaches the reference's fine-to-coarse contrast and the black
  point with which its belts reach the reference's contrast (numbers in disc units, `look.py`),
  within 0.5 to 1.6 times the reference's strength. On the four reference pairs the difference
  from the hand-made pictures is 34 % of their contrast (41 % with each left out of the reference
  in turn), against 38 % for 0.6. `report.json` records the fit.
- **`planetproc fit STACK RESULT --planet NAME`** makes a reference of your own: it regresses the
  finish's settings on a stack and the picture made from it by hand, measures that picture's look,
  colour and brightness, and writes (or adds the pair to) a reference file for `post.reference`.
- **Kept away from RegiStax's artefacts:** the boost is scaled per frequency by the signal-to-noise
  measured from the half-stacks (noisy stacks are sharpened less, not grainier); outside the limb
  the result is held within the stack's nearby values (no halo; the bright rim and dark moat on
  phone captures and the dark ring inside Saturn's rings are gone); the colour boost fades out at
  the limb; phone video gets a quarter of the sharpening and an overexposed disc a third.
- White balance: the disc's colour comes from the reference for its planet (Jupiter); Saturn's
  `wb_target` is the colour of the hand result (`[1.12, 1, 0.86]`). Results had been near-white;
  the disc's middle is now put at the reference's brightness.
- **Colour alignment fixed for small discs in big frames** (drizzled Mars, AutoStakkert stacks):
  the correlation is done on the planet's box and checked against the colour discs' centres; when
  they disagree the centres are used (it had shifted red and blue the same way by 3 px, giving a
  green and red Mars).
- Settings: new `post.reference` and `post.adapt`; `post.sharpen` is `auto` or `none` (`both`,
  `wavelet` and `deconv` in older settings files are read as `auto`); `post.saturation` defaults
  to 1 (an older file's 1.15 still applies: 15 % more colour); `info.settings` carry `help` and
  `choices`, and a setting with choices refuses other values (exit 2).
- `post` on a blank image no longer fails.

## 0.6.0 (2026-11-12)

- New `list` command: every planet, date folder and capture a run would process, with the newest
  result of each and those set to `process = no` (`--json`: an `items` event). Nothing is
  written (the catalogue isn't saved).
- New `--only ID` (repeatable) on `run` and `process`: a planet (`Jupiter`), a date folder
  (`Jupiter/2025-01-10`) or a capture id. A capture named exactly is processed even if
  `catalog.csv` says `process = no`. An id that names nothing: exit 2. Kept in the resume
  command of a pause.
- `info.choose` (AstroGUI's *Choose…* button) and `info.extra_commands` for `list`, `file` and
  `post` (`file` and `post` no longer ask AstroGUI for a folder).

## 0.5.0 (2026-11-12)

- **Every run processes the captures again**, like the other tools: each selected capture goes
  into a new stamped folder (`<capture>_processed-<YYYYMMDD-HHMM>_v0.5.0`) and earlier results
  are kept. Before, a capture that already had a result was skipped unless you gave
  `--reprocess`.
- New `--skip-done`: leave out captures that already have a result (the old default).
  `--reprocess` is still accepted (it's now the default) but no longer listed.
- Folders are never written over: a folder with leftover files of an unfinished run (no
  `report.json`) is left as it is and the run makes a new folder; only an empty folder is used
  again. (Before, such a folder was written into.)
- Continuing after a gear pause still processes only the captures it held back.
- The review message after the scan says how many captures will be processed again.

## 0.4.0 (2026-11-12)

- Every run of a capture writes its own folder stamped with the processing date and time and the
  version, the first run too: `<capture>_processed-<YYYYMMDD-HHMM>_v0.4.0` (it used to go in the
  plain `<capture>` folder; such folders are kept and count as the oldest run). `--out DIR` and
  `file --out DIR` still write their first run to `DIR` as named; `file` without `--out` stamps
  `planetproc_<name>` too.

## 0.3.0 (2026-11-05)

- **Gear only from the shared gear file** (astrocore 0.7 `astrocore.gear`, AstroGUI's Gear tab).
  The `pixel_um` of `cameras` entries is gone from the settings; older settings files that still
  have it (or other gear keys) load, the keys are ignored, and the run warns once: "settings no
  longer used: the gear comes only from AstroGUI's Gear tab".
- `--gear-setup SETUP` (default `auto`) and `--gear-confirmed` on `run`, `scan` and `process`
  (`file` takes `--gear-setup`). `auto` matches per capture: folder override, else a lens setup
  for a burst's EXIF focal length, else the camera's default setup.
- **Gear check**, pausing like a review point (exit 3, `review_needed` whose message ends with the
  resume command with `--from process`, the `--gear-setup` used and `--gear-confirmed`), even
  without `--review`:
  - after the scan: the camera model from the SER/AVI header, SharpCap settings or EXIF against the
    setup's; a burst's EXIF lens focal length against a lens setup; in `auto`, captures no setup
    matches;
  - after extraction: the planet's measured disc in pixels against the size expected from the
    setup's image scale and the planet's angular diameter on that date (JPL Horizons via
    `astrocore.horizons`, cached; a built-in Keplerian ephemeris offline, within 0.5 % of
    Horizons). The disc is measured by fitting a limb-darkened disc blurred by the seeing to the
    best frames (about 1 % on synthetic discs of 20-200 px; a brightness threshold over-measures
    small soft discs). Saturn is measured by its ring span, or its polar extent when the rings are within
    10° of edge-on. More than 10 % off holds the capture back and gives the implied effective
    focal length (206.265 × pixel µm / measured scale).
  Captures held back write nothing. Continuing with `--gear-confirmed` processes only the held
  captures, also after `--reprocess`/`--overwrite` (`_processed\_calibration\planetproc\gear_pause.json`).
- The check is recorded in `session.json` and `report.json` (`gear`) and in `catalog.csv`
  (`gear_setup`, `gear_check`); the catalogue also keeps `camera_model` and a burst's
  `lens_focal_mm`.
- No gear file or no setups: carries on with the built-in camera list, says so, doesn't pause; the
  measured image scale is still recorded.
- Mirrored setups (a star diagonal) are flipped back.
- New setting `general.use_horizons` (default true).
- Requires astrocore >= 0.7 (found next to planetproc in `_tools`, or `ASTROCORE_PATH`); `info`
  lists it under `requires`. New `pyproject.toml`; the PyInstaller spec bundles astrocore's gear
  and Horizons modules.
- Tests: `tests/test_gear.py` (pytest, or run directly) with an autouse `ASTRO_GEAR` fixture in
  `tests/conftest.py`; `tests/synthetic_check.py` gained the gear pause/resume checks.

## 0.2.0

- Follows the shared astro-pipeline interface for AstroGUI: `info`, stages `scan` and `process`
  with a review point after the scan, strict JSON events, exit codes, archival run folders
  (`--reprocess`, `--overwrite`), `session.json`, `catalog.csv` edits kept across scans, `--workers`.

## 0.1.0

- First version: catalogue, calibration, planet tracking, frame grading, sub-pixel and local
  alignment, Bayer drizzle, noise-aware wavelet/RL sharpening, gallery, AutoStakkert hand-off.
