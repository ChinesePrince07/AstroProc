# Planetary processing (planetproc)

Planetary processing turns videos and bursts of photos of a planet into one sharp picture each. It
finds every planet capture in your photo library, keeps the sharpest moments the air allowed,
aligns and stacks them, and sharpens the result. It is for anyone who films Jupiter, Saturn, Mars or
another planet through a telescope.

How each step works, with its sources and the tests that check it, is in
[How planetary processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Put your captures in a folder named after the planet**, anywhere in your photo library, such as
  `Jupiter/2026-01-10/`. [Library folders](../docs/LIBRARY.md#planets-the-sun-and-the-moon) gives
  the rules. Darks go in a `Darks` folder near the captures.
- **Describe your gear** in AstroProc's **Gear** tab: the camera, the telescope, and any Barlow lens,
  reducer or star diagonal, as a setup. Planetary processing takes the pixel size and the focal length
  only from there [1].

## Quick start

**In AstroProc:** pick **Planetary processing** on the left. Keep **All stages** and **Pause at the
review points** on, and press **Run now**. The run pauses after the scan so that you can check what it
found (see [Checking the catalogue](#checking-the-catalogue)); then press **Continue**.

**From the command line**, in the `_tools/planetproc` folder:

| System | First the scan, then the rest |
|---|---|
| Windows | `.venv\Scripts\python.exe -m planetproc run --root "D:\Astrophotography" --review`, then the command the pause prints |
| macOS and Linux | `.venv/bin/python -m planetproc run --root /data/astro --review`, then the command the pause prints |

**When it has worked**, each capture has a folder of its own under `_processed`, such as
`_processed/Jupiter/2026-01-10/<capture>_processed-<date and time>_v<version>/`, with `final.png` in
it, and `_processed/index.html` shows every result as a gallery [2].

## What it reads

- **SER videos** from planetary cameras (SharpCap, FireCapture), mono or colour, 8 or 16 bits, with
  a time for each frame [3].
- **Raw AVI videos**, which keep the camera's colour pattern [3].
- **Compressed videos** from phones and cameras: MP4 and MOV [3].
- **Bursts of still photos**: JPEG, PNG or TIFF files taken within 8 seconds of each other, at least 8
  of them, become one capture [4].

It reads the camera's name from the SER header, from SharpCap's `CameraSettings.txt`, or from the
photos' EXIF data [3]. Folders that other programs write, such as PIPP's, AutoStakkert's and
RegiStax's, are skipped [5].

## What it does

A run has two **stages**:

1. **Scan** finds every capture and calibration file and writes the catalogue,
   `_processed/catalog.csv` [6].
2. **Process** works through the captures, one at a time, or several at once with more workers [7]:
   1. **Calibrate:** subtracts a matching dark (or bias) and removes hot pixels; divides by a flat of
      the same camera and session, if there is one [8].
   2. **Find the planet** in every frame, cut out a square around it, and grade each frame's
      sharpness [9].
   3. **Keep within the rotation limit:** a planet turns while you film it. Only the frames from the
      stretch of time in which its turning moves the disc's centre by less than 0.8 pixels are used [10].
   4. **Align and stack:** lines every frame up with the best ones, and for a disc of 60 pixels or more
      also small areas of it separately (alignment points). Each area keeps its sharpest frames [11].
   5. **Finish:** lines up the colours, sets the colour of the planet, and sharpens [12].
   6. **Check the gear:** compares the planet's size in pixels with the size your gear setup predicts
      (see [Your gear](#your-gear)).

When a night has several captures of one planet, it also **combines** them (see
[Combined results](#combined-results)).

## Checking the catalogue

With **Pause at the review points** on, the run stops after the scan. Open `_processed/catalog.csv`
(the Results tab opens the folder) and change two columns if you need to [13]:

- **`process`:** set it to `no` to leave a capture out. It stays out in later runs too.
- **`planet`:** correct the planet, which sets the colour and the rotation limit.

The `results` and `latest` columns say how many runs a capture has had and where the newest one is.
Then press **Continue**. Later scans keep your edits [13].

## Your gear

Planetary processing takes the pixel size and the focal length only from your gear setups. With the
setup left on **Auto**, it picks one for each capture [14]:

- the setup you assigned to the capture's folder in the Gear tab;
- else, for a burst of photos whose EXIF data gives a focal length, the lens setup with that focal length;
- else the setup you locked to the camera;
- else, when the camera has several setups (no Barlow, 2x, 3x), the one whose image scale best fits
  the planet's measured size, within 35 % [15].

It then checks the gear twice, and **pauses** when they disagree, even without review points [16]:

- **After the scan**, the capture's camera against the setup's camera.
- **After the frames are cut out**, the planet's measured diameter in pixels against the size the setup
  predicts for that night. The planet's size comes from JPL Horizons, or a built-in ephemeris when
  offline [17]. More than 10 % off pauses, with the focal length the measurement points to, such as
  "about 2500 mm, not 1250 mm (a Barlow missing from the setup?)" [16].

At a gear pause, fix the setup in the Gear tab and run again, or press **Continue** to use the
setup anyway. Captures that already finished are not processed again [18]. A setup with a star diagonal
mirrors the picture, and the result is flipped back [19].

With no gear setups at all, it carries on with the pixel size of its built-in camera list, and says
so [20].

## What it makes

Each capture's folder holds [2]:

| File | What it is |
|---|---|
| `final.png`, `final.tif` | The finished picture, 8-bit and 16-bit |
| `stack_linear.tif` | The stack before any sharpening or stretching, for your own finishing or for WinJUPOS |
| `noise_linear.tif` | The stack's noise, measured from two half-stacks, in the same units |
| `preview.jpg` | The best single frame, the stack and the finished picture side by side |
| `quality.png` | Each frame's sharpness grade through the capture: the frames used, the ones left out, and the ones rejected as broken [21] |
| `report.json` | Everything measured and decided: the gear, the frames kept, the finish's settings, warnings |
| `session.json` | Where the capture came from, the version, and the settings that differed from the defaults |
| `session_health.md` | What happened during the capture: cloud, the planet lost or drifting, the seeing changing [22] |
| `capture_advice.md` | What to change next time: the focal ratio for your pixel size, exposure, frame count, length [23] |

`_processed/index.html` shows each capture's newest result, with links to its earlier runs [2].
**Every run makes a new folder**; nothing is overwritten unless you ask for `--overwrite` [24].

### Combined results

When a night has two or more captures of one planet, it also writes results that combine them, beside
the captures' own [25]:

- **Pooled frames** (`combined_<first>-<last>`): captures minutes apart, with the same camera and image
  scale, stacked as one long capture. More frames make a less grainy picture.
- **Across image scales** (`…_scales`): captures with and without a Barlow, combined detail size by
  detail size, so the fine detail comes from the Barlow and the rest is less noisy.
- **Derotated** (`…_derotated`): a whole night's stacks, each turned back to one moment, combined;
  with `timelapse.gif`, the planet turning.

[How it works](HOW-IT-WORKS.md#combining-a-nights-captures) explains each, and when it is written.

## The finish

The default finish sharpens the stack to look like pictures someone made by hand with AutoStakkert
and RegiStax: the **reference style** [26]. The alternative, the **faithful finish**, restores as much
detail as the data measurably holds and adds no taste of its own [27]. It is experimental. Choose it
with the setting `post.style` = `faithful`.

- **Less sharpening:** `post.sharpen_strength` (`--strength` on the command line); 1 is like the
  reference.
- **Your own look:** make a reference from one of your stacks and the picture you made of it by hand,
  with the `fit` command (below), then set `post.reference` to the file it writes [28].
- **Phone videos** and other compressed captures are sharpened a quarter as much, and an overexposed
  disc gently, because there is no detail to bring out in either [29].

[How it works](HOW-IT-WORKS.md#the-finish) describes both finishes and their limits.

## Other commands

In AstroProc these are under **Other** on the Run tab.

- **`file`**, *Process one capture file*: one video, or the photos of one burst, from anywhere. The
  results go next to the file [30]. The planet is read from the folder or the file name, or from
  `--planet` [31].
- **`post`**, *Sharpen a stack*: finishes a stack you already have, such as AutoStakkert's, without
  stacking again [32].
- **`fit`**, *Learn a look from a hand-made result*: measures one of your stacks and the picture you
  made of it by hand, and writes a reference file [28].
- **`list`** shows what a run would process, for picking with `--only`; AstroProc's **Choose…** uses it.
- **`--backend autostakkert`** writes centred, calibrated frames for AutoStakkert instead of stacking.
  Then finish AutoStakkert's result with `post` [33].

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root DIR` | Photo library (planet folders are found automatically) or one folder inside it; only ever read (default: general.root in the config) |
| `--out DIR` | Results folder for a single capture (select it with --match); default <library>/_processed/<Planet>/<date>/<capture> |
| `--output-dir DIR` | Shared output folder: a name inside the library or an absolute path (default _processed) |
| `--config FILE` | JSON settings file (see init-config) |
| `--workers N` | Captures processed in parallel (default 1; each needs about 0.5-1.5 GB of memory) |
| `--json` | JSON-lines events on stdout (for AstroProc) |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. --set post.sharpen_strength=1.3 (repeatable; the value is JSON, else text) |
| `--skip-done` | Leave out captures that already have a result (by default every run processes them again into a new <capture>_processed-<YYYYMMDD-HHMM>_v<version> folder) |
| `--overwrite` | Write into the newest existing result folder of a capture instead of a new one |
| `--planet NAME` | Only this planet, e.g. Jupiter (repeatable) |
| `--match TEXT` | Only captures whose id (folder/file name) contains this text, e.g. 2022-10 |
| `--kind KIND` | Only this kind of capture: ser, avi, mp4, mov or burst (repeatable) |
| `--limit N` | Process at most N captures (of those still to do) |
| `--only ID` | Process exactly this: a planet (Jupiter), a date folder (Jupiter/2022-10-20) or a capture (Jupiter/2026-01-10/2026-01-10-0300_0_); a capture named here is processed even if catalog.csv says process = no (repeatable; see the list command) |
| `--backend {builtin,autostakkert}` | Stacking: built in (default), or export centred frames for AutoStakkert |
| `--sharpen {auto,none}` | Auto (default: the sharpening fitted to hand-made RegiStax results) or none |
| `--strength X` | Sharpening strength multiplier (default 1.0) |
| `--drizzle {auto,1,1.5,2}` | Resolution of the stack (default auto: 1, the camera's own; 1.5 and 2 drizzle) |
| `--keep SHARE` | Share of frames stacked per alignment point: a fraction (0.5), a percentage (50 or 50%), or auto (default: by the frame count, more when the seeing was even) |
| `--keep-work` | Keep the temporary frame crops (for debugging) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = per capture: the folder's setup, else the camera's locked setup (default auto) |
| `--gear-confirmed` | Carry on when a capture's camera or the planet's measured size disagrees with the gear setup |
| `--review` | Pause after the scan so you can check catalog.csv (set process = no to leave a capture out, or correct its planet) |
| `--from {scan,process}` | First stage to run (e.g. resume after a review) |
<!-- options run: end -->

The options of `file`:

<!-- options file: start -->
| Option | What it does |
|---|---|
| `FILE` | A SER/AVI/MP4/MOV file, or image files of one burst |
| `--planet NAME` | The planet (default: from the folder or file name) |
| `--out DIR` | Results folder (default: planetproc_<name> next to the file) |
| `--config FILE` | JSON settings file |
| `--json` | JSON-lines events on stdout |
| `--set SECTION.KEY=VALUE` | Change one setting (repeatable; the value is JSON, else text) |
| `--overwrite` | Write into the existing results folder instead of a new stamped one |
| `--backend {builtin,autostakkert}` | Stacking: built in (default), or export centred frames for AutoStakkert |
| `--sharpen {auto,none}` | Auto (default: the sharpening fitted to hand-made RegiStax results) or none |
| `--strength X` | Sharpening strength multiplier (default 1.0) |
| `--drizzle {auto,1,1.5,2}` | Resolution of the stack (default auto: 1, the camera's own; 1.5 and 2 drizzle) |
| `--keep SHARE` | Share of frames stacked per alignment point: a fraction (0.5), a percentage (50 or 50%), or auto (default: by the frame count, more when the seeing was even) |
| `--keep-work` | Keep the temporary frame crops (for debugging) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = per capture: the folder's setup, else the camera's locked setup (default auto) |
<!-- options file: end -->

## Settings

Every setting, with its default, written from the tool itself. Change one with `--set SECTION.KEY=VALUE`,
in a settings file (`init-config FILE` writes one with every default), or in AstroProc's **Settings** tab.

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.root` | `null` | Photo library; normally given with --root |
| `general.output_dir` | `"_processed"` | Shared output folder (name under the library, or an absolute path) |
| `general.targets` | `["Mercury", "Venus", "Mars", "Jupiter", "Saturn", "Uranus", "Neptune"]` | Planet names looked for in folder names (case-insensitive): a capture sits under one of these |
| `general.skip_dirs` | `["_processed", "_tools", "pipp_*", "AS_P*", "logs", "Temp", "RS_*", "WJ_*"]` | Folders never searched for captures (* matches any letters): other programs' outputs |
| `general.calibration_dirs` | `["Cameras"]` | Folders holding darks/bias/flats (searched recursively) |
| `general.work_dir` | `null` | Temp folder for frame crops (default: system temp) |
| `general.workers` | `1` | Captures processed in parallel (each needs ~0.5-1.5 GB RAM) |
| `general.review` | `false` | Pause at the review points (same as `run --review`) |
| `general.review_points` | `["scan"]` | Where a review pauses: after the catalogue is made |
| `general.use_horizons` | `true` | Planet sizes from JPL Horizons (cached); False: the built-in ephemeris |

**`burst`**

| Setting | Default | What it does |
|---|---|---|
| `burst.max_gap_s` | `8.0` | Still files further apart than this start a new capture |
| `burst.min_frames` | `8` | Fewer still files than this in a group are not a capture |

**`detect`**

| Setting | Default | What it does |
|---|---|---|
| `detect.min_diameter_px` | `12` | Smaller blobs are not treated as a planet |
| `detect.dark_capture_snr` | `8.0` | Peak/noise below this -> capture is a dark / empty |

**`calibration`**

| Setting | Default | What it does |
|---|---|---|
| `calibration.use_darks` | `true` | Subtract a dark (or bias) of the same camera, size, gain and exposure |
| `calibration.max_exposure_mismatch` | `0.15` | Relative |
| `calibration.hot_pixel_sigma` | `6.0` | Hot pixels in the dark (or the frames' median) this far above their neighbours |
| `calibration.max_dark_frames` | `200` | Frames combined into a master dark, bias or flat |
| `calibration.use_flats` | `true` | Divide by a flat of the same camera and frame size (raw captures) |
| `calibration.flat_max_days` | `0.0` | A flat from another session up to this many days away (0: same session only) |

**`stack`**

| Setting | Default | What it does |
|---|---|---|
| `stack.backend` | `"builtin"` | 'builtin' \| 'autostakkert'. Choices: `"builtin"`, `"autostakkert"`. |
| `stack.preselect_fraction` | `0.6` | Globally best fraction kept for local ranking |
| `stack.keep_fraction` | `"auto"` | Share of frames each point keeps: 'auto' (by the frame count, more when the seeing was even), or a share (0.5) or percentage (50) to set it |
| `stack.min_frames` | `20` | At least this many frames stacked (of a capture that has them) |
| `stack.max_frames` | `1500` | At most this many frames stacked per alignment point |
| `stack.local_align` | `true` | Alignment points over the disc (true: when the disc is 60 px or more; 'force': always; false: one shift per frame) |
| `stack.split_alignment` | `false` | Alignment points on Bayer frames measured on half the pixels, stacked on the other half: no noise aligned onto itself (an honest noise image), at a little detail (the truth test: 0.01-0.03 more error) |
| `stack.ap_size` | `"auto"` | Alignment-point box size in px, or 'auto' |
| `stack.drizzle` | `"auto"` | 1.0, 1.5, 2.0 or 'auto' (1.0: the camera's own resolution) |
| `stack.max_rotation_smear_px` | `0.8` | Limit capture window so planet rotation blurs < this |
| `stack.reference_frames` | `25` | The best frames averaged into the reference the others are aligned to |

**`combine`**

| Setting | Default | What it does |
|---|---|---|
| `combine.enabled` | `true` | Write a combined result beside the captures' own when two or more fit |
| `combine.max_rotation_blur` | `0.5` | How far the planet may turn across the frames used, in units of the blur (sigma) measured in the stacks: 0.5 costs the finest detail at most a fifth of its contrast, at the disc's centre (Jupiter, 90 mm: 3-5 minutes) |
| `combine.max_gap_min` | `20.0` | Captures starting more than this after the one before aren't grouped |
| `combine.max_scale_difference` | `0.04` | Captures whose planet differs in size by more (a Barlow) are kept apart |
| `combine.across_scales` | `true` | Also combine the stacks at different image scales (Barlows), resampled to the finest and weighted detail size by detail size (combine_scales.py) |
| `combine.scales_max_rotation_blur` | `3.0` | ...leaving out stacks whose details turned more than this many blurs (sigma of the finest stack) from its time; nearer ones count less at fine detail the further they turned |

**`derotate`**

| Setting | Default | What it does |
|---|---|---|
| `derotate.enabled` | `true` | Write a derotated result when stacks are further apart than the combined results allow |
| `derotate.max_turn_deg` | `30.0` | Stacks whose planet turned more than this from the target's time are left out of the derotated result (Jupiter: 50 min; Mars: 2 h) |
| `derotate.min_turn_blur` | `1.0` | ...and none is written when no stack turned more than this many blurs (sigma) at the disc's centre (the other combined results cover it) |
| `derotate.residual` | `0.1` | What derotation leaves of a turn (the globe's shape, the period, the axis), counted as a blur against a stack's fine detail |
| `derotate.timelapse` | `true` | Also a rotation timelapse (timelapse.gif, timelapse/frame_NNN.png) |
| `derotate.timelapse_step_deg` | `3.0` | A frame every this many degrees of the planet's rotation |
| `derotate.timelapse_max_frames` | `60` | At most this many timelapse frames |
| `derotate.timelapse_fps` | `8.0` | Timelapse.gif's frames per second |

**`post`**

| Setting | Default | What it does |
|---|---|---|
| `post.rgb_align` | `true` | Line up red and blue on green (atmospheric dispersion) |
| `post.style` | `"reference"` | 'reference': look like the hand-made results (below) \| 'faithful': the most the data supports, from its measured noise, blur and resolution limit and the planet's true colour (faithful.py), no taste added. Choices: `"reference"`, `"faithful"`. |
| `post.white_balance` | `"planet"` | 'planet' (the disc's colour set to the planet's true colour, from its. Choices: `"planet"`, `"reference"`, `"gray"`, `"none"`. |
| `post.reference` | `"auto"` | The hand-made results to look like: 'auto' (the built-in ones) \| 'none' \| a reference file made with: planetproc fit STACK RESULT |
| `post.adapt` | `0.5` | Per-capture fit: how far each capture's sharpening and contrast move from the reference's towards what makes it look like the reference's results (0 = not at all, 1 = fully) |
| `post.sharpen` | `"auto"` | 'auto' (the reference's sharpening) \| 'none'. Choices: `"auto"`, `"none"`. |
| `post.sharpen_strength` | `1.0` | Multiplier on the sharpening (1 = like the hand results) |
| `post.denoise` | `1.0` | How strictly noisy detail is left unsharpened (higher = smoother) |
| `post.saturation` | `1.0` | Colour: 1 = as sharpened, more = stronger |
| `post.gamma` | `1.0` | 1 = linear like the hand results; more brightens the mid-tones |
| `post.final_scale` | `1.0` | Extra upscale for display output |
| `post.pad_factor` | `1.6` | Final crop = planet extent * pad |

**`autostakkert`**

| Setting | Default | What it does |
|---|---|---|
| `autostakkert.exe` | `null` | Path to AutoStakkert.exe (optional) |
| `autostakkert.wait_for_output_s` | `0` | >0: poll this long for AS!4 output then post-process it |

**`cameras`**

| Setting | Default | What it does |
|---|---|---|
| `cameras.ZWO ASI224MC` | `{"match": ["ASI224"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI462MC` | `{"match": ["ASI462"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI385MC` | `{"match": ["ASI385"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI120MC` | `{"match": ["ASI120"], "bayer": "GRBG"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI290MC` | `{"match": ["ASI290"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI678MC` | `{"match": ["ASI678"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI585MC` | `{"match": ["ASI585"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.ZWO ASI715MC` | `{"match": ["ASI715"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |
| `cameras.Player One Neptune-C II` | `{"match": ["Neptune-C"], "bayer": "RGGB"}` | A known camera: 'match' holds words that name it in a capture's header (SER instrument, the capture settings' Camera); 'bayer' is the colour pattern of its raw AVIs, which don't say. Its pixel size comes from the gear file |

**`planets`**

| Setting | Default | What it does |
|---|---|---|
| `planets.Mercury` | `{"rotation_period_h": 1407.5, "wb_target": [1.05, 1.0, 0.9]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Venus` | `{"rotation_period_h": 96.0, "wb_target": [1.02, 1.0, 0.92]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Mars` | `{"rotation_period_h": 24.623, "wb_target": [1.4, 1.0, 0.72]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Jupiter` | `{"rotation_period_h": 9.925, "wb_target": [1.02, 1.0, 0.95]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Saturn` | `{"rotation_period_h": 10.56, "wb_target": [1.12, 1.0, 0.86], "max_black": 0.2}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Uranus` | `{"rotation_period_h": 17.24, "wb_target": [0.85, 1.0, 1.05]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Neptune` | `{"rotation_period_h": 16.11, "wb_target": [0.75, 0.95, 1.15]}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
| `planets.Unknown` | `{"rotation_period_h": 10.0, "wb_target": null}` | Rotation_period_h, in hours, sets how long a capture can run before the planet's turn smears detail, and drives the combined and derotated results; wb_target is the R:G:B ratio for the disc's median colour, used when the planet has no published true colour (or with white_balance = reference and no reference for this planet); max_black caps the finish's black point as a share of the globe's brightness |
<!-- settings: end -->

## Limits

- An **overexposed** capture, with a clipped disc, is only lightly sharpened: the detail isn't in the
  data [29].
- The built-in references come from a small telescope, 90 mm across [26]. Other telescopes get their
  values scaled to their own blur, which no hand-made result has tested yet. A reference of your own
  (`fit`) is the remedy.
- **Derotation** works one night at a time. A round planet such as Mars needs features that turn, to
  find its axis; a quiet Mars may give no derotated result [34].
- **Colour** comes from each planet's published brightness in blue, green and red [35]. To keep the
  camera's own colour, set `post.white_balance` to `none`.

## References

1. Code: [`astrocore/lucky/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/gearcheck.py). Test: [`planetproc/tests/test_planet_gear.py`, `test_old_gear_settings_are_ignored`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L246).
2. Code: [`planetproc/pipeline.py`, `write_outputs`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/pipeline.py#L203-L206) and [the gallery](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/pipeline.py#L736). Test: [`planetproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/synthetic_check.py).
3. Code: [`astrocore/lucky/captures.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/captures.py) and [`astrocore/lucky/sources.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/sources.py). Test: [`planetproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/synthetic_check.py).
4. [`planetproc/config.py`, `burst`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L39-L40).
5. [`planetproc/config.py`, `skip_dirs`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L28).
6. [`planetproc/catalog.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/catalog.py#L114).
7. [`planetproc/config.py`, `workers`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L32).
8. Code: [`planetproc/calibration.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/calibration.py) and [`astrocore/lucky/calib.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/calib.py). Test: [`planetproc/tests/test_planet_flats.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_flats.py).
9. [`astrocore/lucky/imgutil.py`, `gradient_energy`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/imgutil.py#L46).
10. Code: [`planetproc/stack.py`, `_rotation_window`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/stack.py#L176-L190) and [`stack.max_rotation_smear_px`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L68). Test: [`astrocore/tests/test_lucky.py`, `test_the_time_window_is_the_tools`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_lucky.py#L75).
11. Code: [`astrocore/lucky/stack.py`, alignment points from 60 px](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L651) and [the share of frames kept](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/stack.py#L510-L518). Test: [`planetproc/tests/test_noise.py`, `test_the_share_of_frames_kept`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_noise.py#L160).
12. Code: [`planetproc/post.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py). Test: [`planetproc/tests/test_post.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py).
13. [`planetproc/catalog.py`, your edits](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/catalog.py#L81). Test: [`planetproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/synthetic_check.py).
14. Test: [`planetproc/tests/test_planet_gear.py`, the folder's setup](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L146) and [the locked setup](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L128).
15. Code: [`astrocore/lucky/gearcheck.py`, `PICK_TOLERANCE`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/gearcheck.py#L37). Test: [`test_the_measured_scale_chooses_when_no_setup_is_locked`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L309).
16. Code: [`astrocore/lucky/gearcheck.py`, `SCALE_TOLERANCE` and `disc_check`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/gearcheck.py#L32). Test: [`test_disc_check_ok_and_missing_barlow`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L187).
17. Code: [`planetproc/config.py`, `use_horizons`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/config.py#L35). Tests: [`test_builtin_ephemeris_matches_horizons`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L43) and [`test_angular_diameter_offline_uses_builtin`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L58).
18. Test: [`planetproc/tests/synthetic_check.py`, continuing after a gear pause](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/synthetic_check.py#L296).
19. [`planetproc/pipeline.py`, the flip](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/pipeline.py#L207).
20. Test: [`test_no_gear_file_carries_on`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_planet_gear.py#L170).
21. [`planetproc/report.py`, `quality_plot`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/report.py#L47).
22. Code: [`astrocore/health.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/health.py). Test: [`astrocore/tests/test_health.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_health.py).
23. Code: [`astrocore/advisor.py`, `capture_advice`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/advisor.py#L521). Test: [`astrocore/tests/test_advisor.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/tests/test_advisor.py#L211).
24. Code: [`astrocore/lucky/runs.py`, `plan_run_folder`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/runs.py#L79). Test: [`planetproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/synthetic_check.py).
25. Code: [`planetproc/combine.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/combine.py), [`combine_scales.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/combine_scales.py) and [`planetproc/derotate.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/derotate.py). Tests: [`planetproc/tests/test_combine.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_combine.py) and [`test_derotate.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_derotate.py).
26. Code: [`planetproc/reference.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/reference.py). Test: [`planetproc/tests/test_reference.py`, `test_builtin_reference_and_resolve`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_reference.py#L69).
27. Code: [`planetproc/faithful.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/faithful.py). Test: [`planetproc/tests/test_faithful.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py). Experimental: #134.
28. Code: [`planetproc/reference.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/reference.py). Test: [`test_fit_command_writes_adds_and_refuses`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_reference.py#L206).
29. Code: [`planetproc/post.py`, `LOSSY_STRENGTH`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/post.py#L54). Test: [`test_lossy_and_overexposed_are_sharpened_less`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_post.py#L195).
30. Code: [`astrocore/lucky/disccli.py`, `cmd_file`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/astrocore/astrocore/lucky/disccli.py#L325). Test: [`planetproc/tests/test_sample_jupiter.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_sample_jupiter.py#L31).
31. [`planetproc/cli.py`, `--planet`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/cli.py#L193).
32. Test: [`planetproc/tests/synthetic_check.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/synthetic_check.py#L348).
33. [`planetproc/pipeline.py`, the AutoStakkert hand-off](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/pipeline.py#L278).
34. Code: [`planetproc/derotate.py`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/derotate.py). Test: [`test_the_axis_is_found_from_the_stacks`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_derotate.py#L98).
35. A. Mallama, B. Krobusek and H. Pavlov (2017), "Comprehensive wide-band magnitudes and albedos for the planets, with applications to exo-planets and Planet Nine", *Icarus* 282, 19-33, doi:10.1016/j.icarus.2016.09.023. Code: [`planetproc/faithful.py`, `ALBEDO`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/planetproc/faithful.py#L56). Test: [`test_true_colour_from_the_albedos`](https://github.com/mayersjd/AstroProc/blob/9a64906b39b67907f0dccf765169072ab3e1a46d/_tools/planetproc/tests/test_faithful.py#L18).
