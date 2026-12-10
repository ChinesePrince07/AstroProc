# Deep-sky processing (deepskyproc)

Deep-sky processing turns a library of nebula, galaxy and star-cluster photos into finished pictures.
It finds every target in your photo library, splits its frames into nights, sorts and grades them,
picks calibration frames, and stacks each night. Then it combines all the nights of a target into one
image and finishes it: crop, gradient removal, colour calibration, noise reduction and stretched
pictures. It also keeps the linear files, for your own processing in Siril, PixInsight or GraXpert.
It is for anyone who photographs the deep sky with a camera on a lens or a telescope.

How each step works, with its sources and the tests that check it, is in
[How deep-sky processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Put each target's frames in a folder named after it,** starting with a catalogue designation, such
  as `M42 - Great Orion Nebula` or `NGC 7000`, anywhere in your photo library.
  [Library folders](../docs/LIBRARY.md#deep-sky-objects) gives the rules, and where darks, flats and
  bias frames go.
- **Describe your gear** in AstroProc's **Gear** tab: the camera, the telescope or lens, and any
  reducer or Barlow lens, as a setup. Deep-sky processing takes the pixel size and the focal length
  from there [1].
- **For photometric colour and a sky chart,** install [ASTAP](https://www.hnsky.org/astap.htm) with a
  star database. Without it, colour comes from the stars' average (see [Colour](#colour)).

## Quick start

**In AstroProc:** pick **Deep-sky processing** on the left. Keep **All stages** and **Pause at the review
points** on, and press **Run now**. The run pauses after sorting the frames and again after stacking,
so that you can check them (see [Review points](#review-points)); press **Continue** each time.

**From the command line**, in the `_tools/deepskyproc` folder:

| System | First the sorting, then the rest |
|---|---|
| Windows | `.venv\Scripts\python.exe -m deepskyproc run --root "D:\Astrophotography" --review`, then the command the pause prints |
| macOS and Linux | `.venv/bin/python -m deepskyproc run --root /data/astro --review`, then the command the pause prints |

**When it has worked**, each target has a folder under `_processed` with one folder per night and one
for all nights together, such as
`_processed/M42 - Great Orion Nebula/combined_processed-<date and time>_v<version>/telescope/finished/natural.jpg`
[2].

## What it reads

- **Raw files** from any DSLR or mirrorless camera that LibRaw reads: Canon CR2 and CR3, Nikon NEF,
  Sony ARW, Fujifilm RAF, Olympus ORF, Panasonic RW2, Pentax PEF and DNG [3]. Fujifilm's X-Trans
  frames are binned 3 × 3 into an ordinary colour pattern, so their results are two thirds the size
  [4].
- **FITS frames** from astronomy cameras (NINA, SharpCap, ASIAIR, APT). The colour pattern, exposure,
  time, gain, camera and focal length come from the header. `IMAGETYP` says which frames are darks,
  flats or bias when no folder name does [3][5].
- **JPEG, TIFF and PNG photos** in a target folder that holds no raw files, as from a phone, turned back
  into linear light [3][6].
- **Videos** (SER, AVI, MP4) in a target folder, averaged into frames of `video.seconds_per_frame`
  (10 s) and then processed like FITS frames [7][8].

FITS, JPEG and video frames carry no camera colour matrix, so their colour comes from the stars
[9].

## Targets and nights

- **Targets** are folders whose names start with a catalogue designation: M, NGC, IC, Sh2, B, LDN,
  LBN, vdB, Mel, Cr, Abell, Arp, UGC, PGC or Caldwell. Planet, Moon, Sun, comet and eclipse folders
  are left alone [10].
- **Other folder names:** add them to `general.target_include`, or set `general.target_mode` to `any`
  to make every top-level folder with raw files a target [10][11].
- **Your own processing is never read:** folders with "manual", "process", "edit", "export", "final" or
  "backup" in their name, and `Temp`, are skipped (`general.skip_folders`). If two target folders
  share a name, the one nearest the top of the library is used, and the log says which was left out
  [10][12].
- **Nights** come from each frame's time, whatever folders the frames are in. A frame taken before noon
  belongs to the night that began the evening before [13].
- **Small sets:** a target with fewer than 5 frames a night is still processed, even from one frame
  (`general.small_sets`) [14].

To process only some targets or nights, `deepskyproc list --root DIR` shows what a run would process,
and `--only "M42 - Great Orion Nebula/2025-01-03"` (repeatable) picks exactly those. A target with only
some of its nights named is combined from those nights alone [15]. In AstroProc, **Choose…** next
to the folder does the same with tick boxes.

## What it does

A run has five **stages**:

1. **Inventory** sorts every frame into lights, darks, flats and bias by its folder name or its own
   content, grades the lights, rejects the poor ones, and plans each light group's calibration
   [16].
2. **Calibrate** builds the master bias, dark and flat frames [16].
3. **Stack** aligns and stacks each light group of each night [16].
4. **Integrate** combines all nights of a target, per optics. Mixing exposure lengths gives a
   high-dynamic-range result [16].
5. **Finish** crops, removes the gradient, calibrates the colour, reduces the noise and makes the
   stretched pictures [16].

## Review points

With **Pause at the review points** on, the run stops twice.

**After the inventory**, in each night's folder:

- `contact_sheets/` shows every frame with its time, exposure, star size and star count, and the
  rejected frames with the reason in red.
- In `manifest.csv`, change a frame's `cls` column to `light`, `reject`, `skip`, `bias`, `dark` or
  `flat` to correct it.
- In `calibration_plan.csv`, change a light group's `bias`, `dark` or `flat` to another set's id (from
  `calibration_sets.json` or the `flat_alternatives` column), or to `none`.

Hand edits in both files survive later inventories [17].

**After stacking**, look at each `stacks/<group>/preview.jpg`. To leave a stack out of the combined
image, set `use` to `no` in `stacks/stacks.csv` [18].

Then press **Continue**, or run the command the pause printed.

## Your gear

Each night's light groups are matched to a gear setup. With `--gear-setup` left on `auto`, the match is,
in order [19]:

- the setup you assigned to the folder in the Gear tab;
- a lens setup whose focal length agrees with the EXIF one;
- a telescope setup whose focal length, with or without its reducer or Barlow lens, agrees with a FITS
  header's `FOCALLEN`;
- for frames with no focal length (a DSLR on a telescope), the camera's locked setup, or its only
  telescope setup;
- with several setups and none locked, the one whose image scale best fits the stack's plate solve,
  within 35 %.

The gear is checked, and the run **pauses** even without review points when it disagrees [20]:

- **After the inventory:** a different camera; a lens focal length that isn't the setup's; a FITS focal
  length that fits no setup; frames no setup matches.
- **After stacking**, with ASTAP: each stack is plate-solved and its image scale compared with the
  setup's. More than 10 % off pauses, with the focal length the measurement points to, such as "about
  1250 mm" [21].

At a gear pause, fix the setup in the Gear tab and run again, or continue with the command it prints,
which ends in `--gear-confirmed` [20]. Each frame's own focal length, from how much its stars
had to be scaled, goes in `stacks/focal_lengths.csv`; a change of more than 1 % over the night gives a
warning [22].

With no gear setups at all, the focal length comes from EXIF and the pixel size from the built-in
camera list, and nothing pauses [23].

## What it makes

Each night's folder, `_processed/<target>/<date>_processed-<date and time>_v<version>/`, holds [2]:

| File | What it is |
|---|---|
| `manifest.csv` | One row per frame: its measurements, class, grade and notes. You can edit it. |
| `calibration_plan.csv` | Each light group's bias, dark and flat. You can edit it. |
| `contact_sheets/` | Thumbnails of every frame, by class |
| `session_health.md` | What happened during the night, as a timeline |
| `capture_advice.md` | What to change next time: sub length, dithering, sampling |
| `stacks/<group>/stack_float32.tif`, `stack.fits` | Each light group's linear stack |
| `stacks/<group>/preview.jpg` | A first look at the stack |
| `stacks/stacks.csv` | One row per stack; set `use` to `no` to leave one out |

The combined folder, `_processed/<target>/combined_processed-<date and time>_v<version>/<optics>/`,
holds [2]:

| File | What it is |
|---|---|
| `combined_float32.tif`, `combined.fits` | All nights combined, linear |
| `contribution.jpg` | Which night's stack dominates where |
| `finished/natural.jpg`, `hdr.jpg`, `enhanced.jpg` | The finished pictures, and 16-bit TIFF copies |
| `finished/linear_calibrated_float32.tif`, `.fits` | Cropped, gradient removed, colour calibrated and noise reduced, still linear: start here to finish by hand |
| `finished/chart.jpg` | With a plate solve: a sky grid and the catalogued objects in the field |
| `finished/colour_calibration.jpg` | With photometric colour: each matched star's measured against expected colour |

The stack and combined previews are only a first look; the `finished` pictures are the result.

**Every run writes a new folder,** stamped with its date, time and version, and earlier results are
never overwritten [24]. A run that starts at a later stage (`--from stack`) reuses the earlier
stages, including your hand edits. `--overwrite` writes into the newest folder instead.

## Choosing how the pictures look

These settings change only the finish, so trying one takes about a minute per target, with nothing
stacked again. Each try goes into a new folder. In AstroProc they are lists in the **Settings** tab; on
the command line use `--set`, as in `--set finish.stretch=gentle` [25]:

| To change | Setting | Choices |
|---|---|---|
| How bright the sky and faint parts are | `finish.stretch` | `gentle` (darker, quieter sky, for short total exposures), `normal`, `strong` (more faint nebulosity) |
| How much noise is smoothed | `finish.noise_reduction` | `off`, `light`, `normal`, `strong` |
| Colour strength of nebula and sky | `finish.saturation` | 1 as calibrated, 1.25 by default, 1.5 vivid |
| Star colours | `finish.star_colour` | `true` (each star's temperature colour, pale as the eye sees it), `measured` (its camera colour), `white` |
| Smaller stars | `finish.star_reduction` | `off`, `light`, `strong` |
| Colour blotches in the faint sky | `finish.sky_colour` | `compare` (keep what the nights agree on), `smooth`, `neutral`, `keep` |
| Which pictures | `finish.looks` | any of `natural`, `hdr`, `enhanced`, `eye` |

The three default pictures are `natural`, with a dark sky and stars in their true colour; `hdr`, with
bright cores compressed so they keep their structure; and `enhanced`, `hdr` with more local contrast and
colour. `eye` is `natural` with every star in its true colour, whatever `finish.star_colour` says
[25].

**GraXpert:** if [GraXpert](https://github.com/Steffenhir/GraXpert) is installed, its background
extraction and noise reduction are used instead of the built-in ones (`finish.engine` on `auto`). Any
GraXpert failure falls back to the built-in methods, with a warning [26].

## Colour

With ASTAP installed and an internet connection the first time a field is used, the picture is
plate-solved and its stars' colours are matched to the Gaia catalogue, so a blue cluster stays blue
[27]. Without it, the average star on dark sky is made white; a field of unusual stars uses the
balance the same camera and optics gave on other targets [28]. `finish.colour` on `photometric`
warns when the photometric colour can't be done; `matrix` always uses the stars' average.

## Reports about the night

After stacking, three reports sit beside `manifest.csv`. They change no result [29]:

- **Session health** tells the night as a timeline: cloud or haze, trailing, soft stars, a brightening
  sky, cooling optics, focus drift, gaps, and drift without dithering.
- **Capture advice** says which sub length would lift the sky well above the camera's read noise,
  whether and how far to dither, and whether the stars are under- or oversampled.
- **Optics history** adds one row per light group and night to
  `_processed/_calibration/optics_history.csv`, and flags a setup whose stars have grown, turned less
  round or become fewer since its earlier nights. AstroProc's Results tab draws it.

## Better data at the telescope

The tool repairs a lot, but these help most at capture [30]:

- **Dither:** move the mount 10 to 30 px between exposures in a random direction, and at least 3 star
  widths. It turns the sensor's fixed pattern into noise that stacking averages away [31].
- **Expose the sky well above the read noise.** The capture advice measures this for each night and
  says which sub length would do [29].
- **Darks:** 15 or more, at about the same temperature, with the optics covered light-tight. Library darks
  at another temperature work too, because each light's dark current is fitted [32].
- **Flats every session,** without moving the camera, focus or filter between the lights and the flats:
  dust moves, and a flat from another night leaves dust shadows [30].

## Time and memory

Every frame is read three times while stacking. Each stacking worker needs memory in proportion to the
camera's pixel count, and the default number of workers allows for the memory free when stacking
starts; `--workers` sets it by hand [33]. When even one worker wouldn't fit, each light group is
stacked in bands of rows, which gives the same result and takes longer; the log says so [34].

## Other commands

- **`list`** shows what a run would process, for picking with `--only`.
- **`inventory`**, **`calibrate`**, **`stack`**, **`integrate`** and **`finish`** run one stage.
- **`init-config FILE`** writes every setting to a file you can edit and pass with `--config FILE`.
- **`info`** describes the tool as JSON, for AstroProc.

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root ROOT` | Photo library (target folders are found automatically) or one target folder |
| `--target TARGET` | Process only this target folder (repeatable) |
| `--night YYYY-MM-DD` | Process only this night (repeatable) |
| `--only ID` | Process exactly this: a target folder name, or TARGET/YYYY-MM-DD for one of its nights; a target with only some nights named is combined from those alone (repeatable; see the list command) |
| `--out OUT` | Results folder for a single night (default <library>/_processed/<object>/<date>) |
| `--config CONFIG` | JSON settings file |
| `--workers WORKERS` | Parallel processes |
| `--json` | JSON-lines events on stdout |
| `--overwrite` | Write into the newest existing output folder instead of creating a new one |
| `--set SECTION.KEY=VALUE` | Change one setting, e.g. --set stack.clip_sigma=2.5 (repeatable; the value is JSON, else text) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = the one matching each light group's camera, lens and folder |
| `--gear-confirmed` | Carry on when the frames or the measured image scale disagree with the gear setup |
| `--review` | Pause at the review points (after the inventory, after stacking) |
| `--from {inventory,calibrate,stack,integrate,finish}` | First stage to run (e.g. resume after a review) |
<!-- options run: end -->

## Settings

Every setting, written from the tool's own `info`. Change one for a single run with
`--set SECTION.KEY=VALUE`, or keep a set in a file made by `init-config`:

<!-- settings: start -->
**`general`**

| Setting | Default | What it does |
|---|---|---|
| `general.workers` | `0` | 0 = CPU count - 1 |
| `general.review` | `false` | Pause at the review points (same as `run --review`) |
| `general.review_points` | `["inventory", "stack"]` | Where a review pauses: after sorting, after stacking |
| `general.output_dirname` | `"_processed"` | Shared output folder in the library (as planetproc/eclipseproc) |
| `general.combined_dirname` | `"combined"` | <library>\_processed\<object>\combined\<optics>\ (all nights together) |
| `general.target_match` | `["^(M\|NGC\|IC\|Sh2-?\|C\|B\|LDN\|LBN\|vdB\|Mel\|Cr\|Abell\|Arp\|UGC\|PGC\|Caldwell)\\s?-?\\d+\\b"]` | Folder names that are targets (regular expressions, case-insensitive): a catalogue designation at the start, e.g. M42, NGC 7000, IC 434, Sh2-155 |
| `general.target_mode` | `"catalogue"` | "catalogue": target folders are named by a catalogue designation (target_match); "any": every top-level library folder with raw files is a target. Choices: `"catalogue"`, `"any"`. |
| `general.target_include` | `[]` | Extra folder names to treat as targets, e.g. ["Night Sky"] |
| `general.target_exclude` | `["^C\\s?\\d{4}", "comet", "eclipse", "lunar", "moon", "jupiter", "saturn", "mars", "venus", "planet", "sun\\b"]` | Folder names that are never targets, even when they match (regular expressions, case-insensitive): comets, eclipses, the Moon, the planets and the Sun, which have tools of their own |
| `general.skip_folders` | `["manual", "process", "\\bedit", "export", "\\bfinal", "backup", "^te?mp$"]` | Folders never searched for targets (regular expressions): your own processing and exports, e.g. a DSS result in a "Manual Processing" folder |
| `general.calibration_dirs` | `["Cameras"]` | Calibration library folders under the library (Bias/Darks/Flats/Dark Flats) |
| `general.calibration_auto_dirs` | `true` | Top-level library folders named like Darks/Flats/Bias/Calibration are calibration libraries too |
| `general.min_session_files` | `5` | A night needs at least this many raw files |
| `general.small_sets` | `true` | A target with no night that big is still processed (stacked from even 1 frame) |
| `general.night_split_hour` | `12` | Camera-clock hour where one night ends and the next begins |
| `general.telescope_label` | `"telescope"` | Optics name for frames with no lens focal length in EXIF |

**`inventory`**

| Setting | Default | What it does |
|---|---|---|
| `inventory.folder_hints` | `true` | Trust "bias"/"dark"/"flat" in folder names |
| `inventory.bias_max_exposure` | `0.001` | Dark-looking frames this short (s) are bias |
| `inventory.min_stars` | `12` | A light frame shows at least this many stars ... |
| `inventory.star_sigma` | `5.0` | Star detection threshold (x background noise) |
| `inventory.flat_min_snr` | `5.0` | Starless frame with signal >= 5x its noise and ... |
| `inventory.flat_max_exposure` | `5.0` | ... exposure up to 5 s is a flat |
| `inventory.light_min_structure` | `15.0` | ...or at least 3 stars plus bright structure 15x the noise (short exposures of a nebula core) |
| `inventory.exposure_tolerance` | `0.15` | Exposures within +/-15% are stacked together |
| `inventory.contact_sheets` | `true` | Write contact sheets (a thumbnail of every frame with its class) for the review after the inventory |
| `inventory.reject_fwhm_ratio` | `1.5` | Star size above 1.5x the group median: soft (focus, seeing, shake) |
| `inventory.reject_elongation` | `1.6` | Star elongation (major/minor axis) above this: trailing or wind |
| `inventory.reject_elongation_ratio` | `1.3` | ...or 1.3x the group median, whichever is larger |
| `inventory.reject_star_ratio` | `0.5` | Fewer than half the group's median star count: cloud, haze, dew |
| `inventory.reject_background_ratio` | `2.5` | Sky 2.5x brighter than the group median: twilight, Moon, cloud glow |
| `inventory.flat_check` | `true` | Rank candidate flats by how well they explain the lights' vignetting |
| `inventory.flat_check_frames` | `5` | Frames read per candidate flat for that check |
| `inventory.dark_max_lit_adu` | `0.3` | A 'dark' this much brighter (ADU) in the middle than in the corners caught light (cover leak, cloud): rejected, not used as a dark |

**`calibrate`**

| Setting | Default | What it does |
|---|---|---|
| `calibrate.clip_sigma` | `3.0` | Sigma clipping when combining frames |
| `calibrate.max_frames` | `64` | Use at most this many frames per master (evenly spaced) |
| `calibrate.dark_exposure_tolerance` | `0.15` | A dark matches a light within +/-15% exposure |
| `calibrate.scale_darks` | `true` | No matching dark: bias + dark current scaled from the nearest exposure |
| `calibrate.min_dark_frames` | `5` | A matching dark set with fewer frames loses to a larger set scaled |
| `calibrate.dark_optimise` | `true` | Fit the dark current to each light (temperature changes, library darks) |
| `calibrate.flat_min_level` | `0.1` | Flat below this fraction of its peak = outside the image circle |
| `calibrate.hot_sigma` | `8.0` | Hot pixels: this many robust sigmas above the master dark's median |
| `calibrate.hot_from_lights` | `true` | No dark at all: find hot pixels from the median of the lights |
| `calibrate.share_library_masters` | `true` | Masters from the calibration library are built once and shared |
| `calibrate.workers` | `0` | 0 = min(4, CPU count - 1); each worker holds ~0.5 GB |

**`stack`**

| Setting | Default | What it does |
|---|---|---|
| `stack.bands` | `"auto"` | Stack in bands of rows so a large sensor fits in memory: "auto" (only when one worker wouldn't fit whole), or a number (1 = the whole frame at once) |
| `stack.min_frames` | `5` | Light groups with fewer frames are not stacked |
| `stack.max_stars` | `150` | Stars used for registration |
| `stack.match_tol_px` | `2.0` | Star match tolerance after alignment (full-res px) |
| `stack.min_matches` | `8` | Matched stars needed to accept a frame's alignment |
| `stack.clip_sigma` | `3.0` | Outlier rejection (satellites, planes, hot pixels, cosmic rays) |
| `stack.min_clip_frames` | `5` | Rejection only where at least this many frames cover a pixel |
| `stack.interpolation` | `"lanczos"` | "lanczos", "cubic" or "linear" (resampling when aligning). Choices: `"lanczos"`, `"cubic"`, `"linear"`. |
| `stack.saturation_level` | `0.85` | Raw level (fraction of clipping) treated as saturated |
| `stack.normalise` | `"stars"` | "stars" (matched star fluxes) or "background" (noise scale). Choices: `"stars"`, `"background"`. |
| `stack.weights` | `"noise"` | "noise" (1/noise^2 after normalisation) or "equal". Choices: `"noise"`, `"equal"`. |
| `stack.pattern_removal` | `true` | Measure the fixed sensor pattern from the lights and remove it (stops 'walking noise' streaks when frames drift without dithering) |
| `stack.pattern_frames` | `24` | Frames used to measure it (memory: ~16 MB each) |
| `stack.pattern_min_frames` | `10` | Smaller stacks skip it |
| `stack.deband_frames` | `true` | Remove each frame's row banding (DSLR read-out) before stacking; only frames whose rows clearly differ more than noise are changed |
| `stack.trails` | `"mask"` | Satellite and plane trails: "mask" (found in each frame and left out of it before stacking), "report" (found and reported; the clipping alone removes them), "off". Choices: `"mask"`, `"report"`, `"off"`. |
| `stack.trail_sigma` | `2.5` | Trail pixels: this many x the noise of the slightly smoothed frame |
| `stack.trail_min_length` | `0.08` | Shortest trail, as a share of the frame's shorter side |
| `stack.outputs` | `{"tiff16": true, "float32": true, "fits": true}` | The preview JPEGs are always written |
| `stack.jpeg_quality` | `95` | JPEG quality of the stack's preview pictures (1-100) |
| `stack.workers` | `0` | 0 = from free memory (about 145 bytes per sensor pixel each), at most 3 |

**`integrate`**

| Setting | Default | What it does |
|---|---|---|
| `integrate.min_star_matches` | `8` | Matched stars to align a stack to the reference |
| `integrate.gradient_match` | `"smooth"` | Matching each stack's sky brightness to the reference: "smooth" surface, "quadratic", "plane", "offset". Choices: `"smooth"`, `"quadratic"`, `"plane"`, `"offset"`. |
| `integrate.colour_match` | `"quadratic"` | Matching each stack's sky colour to the reference (same choices; "smooth" would copy the reference night's large colour blotches onto every stack). Choices: `"quadratic"`, `"smooth"`, `"plane"`, `"offset"`. |
| `integrate.colour_vignetting` | `true` | Even out each stack's colour from the middle of the field to its edge (a flat that doesn't quite match leaves pink or blue corners) |
| `integrate.saturation_feather_px` | `6` | Soft hand-over where a long exposure saturates (HDR) |
| `integrate.edge_feather_px` | `null` | Each stack's weight fades in over this distance from the edge of its field (None = 8% of the width) |
| `integrate.outputs` | `{"tiff16": true, "float32": true, "fits": true}` | The preview JPEGs are always written |
| `integrate.jpeg_quality` | `95` | JPEG quality of the integration's preview pictures (1-100) |

**`finish`**

| Setting | Default | What it does |
|---|---|---|
| `finish.engine` | `"auto"` | "auto" (GraXpert when installed, else built in), "builtin", "graxpert". Choices: `"auto"`, `"builtin"`, `"graxpert"`. |
| `finish.graxpert_path` | `null` | GraXpert executable; None = look in _tools\\GraXpert, Program Files, PATH |
| `finish.graxpert_smoothing` | `0.1` | GraXpert background extraction smoothing (0..1) |
| `finish.graxpert_denoise_strength` | `0.5` | GraXpert AI denoising strength (0..1) |
| `finish.crop` | `"auto"` | "auto" = largest rectangle with data everywhere, "none". Choices: `"auto"`, `"none"`. |
| `finish.crop_min_depth` | `0.3` | ...and at least this fraction of the full integration (when a weight map exists) |
| `finish.crop_margin` | `0.01` | Trim this fraction more on each side |
| `finish.background_degree` | `3` | Built-in sky model: polynomial degree (1 plane .. 4); higher follows more, but can eat faint nebulosity that fills the frame |
| `finish.background_cells` | `32` | Sky sampled in about this many cells across |
| `finish.background_colour_detail` | `true` | Also remove a colour tint the polynomial can't follow (along an edge, in a corner); the sky's brightness and the nebula's colour are left alone |
| `finish.deband` | `true` | Remove row/column banding (Canon read-out pattern) when it stands out |
| `finish.align_colours` | `true` | Correct colour fringes on stars (a lens's lateral chromatic aberration) |
| `finish.colour` | `"auto"` | "auto": star colours matched to Gaia when the picture can be plate-solved (ASTAP installed, Gaia reachable or cached), else the star balance; "photometric": the same, warning when it can't; "matrix": camera colour matrix + star balance; "none". Choices: `"auto"`, `"photometric"`, `"matrix"`, `"none"`. |
| `finish.photometric_min_stars` | `20` | Photometric colour needs at least this many stars matched to Gaia |
| `finish.photometric_mag_limit` | `null` | Faintest Gaia stars downloaded (G); None = from the field size |
| `finish.chart` | `true` | Chart.jpg (with a plate solve): RA/Dec grid, NGC/IC/Messier objects, N/E |
| `finish.chart_max_labels` | `40` | Label at most this many objects (Messier and named ones first) |
| `finish.star_white_balance` | `"auto"` | Make the average star white (also removes a filter's tint): "auto" (the image's stars, unless few or unusual -- then the balance this camera and optics gave on other targets), "image", "equipment", "none". Choices: `"auto"`, `"image"`, `"equipment"`, `"none"`. |
| `finish.balance_min_stars` | `40` | Fewer stars than this: the image's own balance isn't trusted (auto) |
| `finish.balance_tolerance` | `1.3` | Own balance differs from the equipment's by more than this factor (auto) |
| `finish.noise_reduction` | `"normal"` | Noise reduction: "off", "light", "normal" or "strong" (sets denoise and colour_denoise below, unless those are given). Choices: `"off"`, `"light"`, `"normal"`, `"strong"`. |
| `finish.denoise` | `null` | Detailed: luminance noise reduction (0 = off, 1 = normal, 2 = strong); None = from noise_reduction |
| `finish.colour_denoise` | `null` | Detailed: colour-noise reduction (1.5 = normal); None = from noise_reduction |
| `finish.looks` | `["natural", "hdr", "enhanced"]` | Also "eye": as natural, stars always in their true colour |
| `finish.star_colour` | `"true"` | Star colours in natural/hdr/enhanced: "true" (from each star's temperature: pale, as the eye sees them), "measured" (each star's average camera colour, vivid) or "white". Choices: `"measured"`, `"true"`, `"white"`. |
| `finish.star_colour_amount` | `1.0` | How much star colour (0 = white, 1 = as chosen above, 1.5 = stronger) |
| `finish.star_saturation` | `1.0` | Colour strength of the stars (1 = as painted above; the nebula's is saturation) |
| `finish.star_reduction` | `"off"` | Make stars smaller so the nebula stands out: "off", "light" or "strong". Choices: `"off"`, `"light"`, `"strong"`. |
| `finish.eye_reference_k` | `5800` | A star this hot is white: in the eye look (the median star) and in photometric colour (Sun-like); lower = warmer stars |
| `finish.eye_colour_scale` | `1.0` | Eye: spread of temperatures (1 = as measured; <1 calmer, >1 stronger) |
| `finish.sky_colour` | `"compare"` | Large colour blotches in the faint sky: "compare" (keep the colour the nights agree on, fade the rest), "smooth" (fade colour where the sky has no brightness to carry it), "neutral" (stronger: only bright nebula keeps its colour) or "keep" (leave as stacked). Choices: `"compare"`, `"smooth"`, `"neutral"`, `"keep"`. |
| `finish.stretch` | `"normal"` | Brightness of the faint parts: "gentle" (darker sky, quieter -- for short total exposures), "normal" or "strong" (sets sky_level and shadows_mad below). Choices: `"gentle"`, `"normal"`, `"strong"`. |
| `finish.sky_level` | `null` | Detailed: brightness of the sky in the pictures (0..1; normal 0.07, about 18 of 255); None = from stretch |
| `finish.stretch_level` | `null` | Detailed: how far the faint parts are lifted: the sky's level before it is darkened to sky_level (normal 0.15); None = from stretch |
| `finish.shadows_mad` | `null` | Detailed: black point this many noise levels below the sky (normal 2.8); None = from stretch |
| `finish.background_smoothing` | `1.0` | Clean sky in the pictures: where there is only sky (no nebula, galaxy or star), brightness and colour are averaged out (0 = off, 1 = normal, 2 = wider) |
| `finish.sky_smoothing_px` | `12` | ...over about this many pixels |
| `finish.sky_grain` | `0.25` | ...keeping this much of the sky's own texture (0 = perfectly smooth) |
| `finish.saturation` | `1.25` | Colour strength (1 = as calibrated, 1.25 normal, 1.5 vivid) |
| `finish.hdr_scale` | `0.02` | Hdr: size of the brightness 'base' that is compressed (fraction of width) |
| `finish.hdr_strength` | `0.6` | Hdr: how much brighter-than-usual regions are compressed (0..1) |
| `finish.enhance_contrast` | `0.6` | Enhanced: local contrast |
| `finish.enhance_scale_px` | `12` | Enhanced: scale of that contrast (px) |
| `finish.enhance_saturation` | `1.35` | Enhanced: extra colour on top of saturation |
| `finish.tiff16` | `true` | Also write each finished picture as a 16-bit TIFF beside its JPEG |
| `finish.jpeg_quality` | `95` | JPEG quality of the finished pictures (1-100) |

**`platesolve`**

| Setting | Default | What it does |
|---|---|---|
| `platesolve.enabled` | `"auto"` | "auto" = when ASTAP is installed; True = warn if it isn't; False = never. Choices: `"auto"`, `true`, `false`. |
| `platesolve.astap_path` | `null` | Astap_cli / astap executable; None = look in the usual places |
| `platesolve.database` | `null` | ASTAP star database, e.g. "d50"; None = ASTAP's own choice |
| `platesolve.radius_deg` | `15` | Search radius around the object the folder is named after |
| `platesolve.timeout_s` | `180` | Give ASTAP this long (s) |
| `platesolve.check_stacks` | `true` | Plate-solve each stack and check its image scale against the gear setup's |

**`video`**

| Setting | Default | What it does |
|---|---|---|
| `video.seconds_per_frame` | `10.0` | SER/AVI/MP4: average this much video into one frame |

**`render`**

| Setting | Default | What it does |
|---|---|---|
| `render.gradient_degree` | `1` | Previews only: sky gradient removed (0 = none, 1 = plane, 2 = quadratic) |
| `render.stf_target` | `0.2` | Previews: the sky background is stretched to this level |
| `render.stf_shadows_mad` | `2.8` | Previews: black point this many MADs below the background |
| `render.hdr_strength` | `600.0` | HDR preview: asinh softening (higher = more compression of bright cores) |
| `render.colour_saturation` | `1.3` | Previews: colour boost after stretching |
<!-- settings: end -->

## Limits

- **Mosaics** of several pointings aren't assembled: every night of a target is aligned to one
  reference stack, and astrocore's mosaic code serves the Sun and Moon tools for now [35][36].
- **Photometric colour** needs ASTAP, a star database and, the first time a field is used, the
  internet. Gaia answers are cached [27].
- **The fixed sensor pattern** is measured only when the frames moved on the sensor by at least 20 px
  or 4 star widths, whichever is larger; dither to give it room [37].

## References

1. Code: [`deepskyproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/deepskyproc/gearcheck.py). Test: [`deepskyproc/tests/gear_check.py, the old settings ignored`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/gear_check.py#L174).
2. Code: [`deepskyproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/deepskyproc/cli.py#L1-L31) and [`astrocore/stack.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stack.py#L37-L45). Test: [`deepskyproc/tests/synthetic_check.py, the combined folder`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L481).
3. Code: [`astrocore/readers.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/readers.py) and [`astrocore/frames.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/frames.py).
4. Test: [`deepskyproc/tests/unit_check.py, X-Trans binning`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/unit_check.py#L53-L64).
5. Test: [`deepskyproc/tests/inputs_check.py, a FITS target`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/inputs_check.py#L106-L123).
6. Test: [`deepskyproc/tests/inputs_check.py, a JPEG-only folder`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/inputs_check.py#L138-L139).
7. Code: [`astrocore/readers.py, extract_video`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/readers.py#L293) and [`the default`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/defaults.py#L187).
8. Test: [`deepskyproc/tests/inputs_check.py, a SER video`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/inputs_check.py#L143-L148).
9. Test: [`deepskyproc/tests/inputs_check.py, no camera matrix for FITS`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/inputs_check.py#L132-L133).
10. Code: [`astrocore/sessions.py, is_target_name`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/sessions.py#L93) and [`find_targets`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/sessions.py#L177); the defaults in [`astrocore/defaults.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/defaults.py#L19).
11. Test: [`deepskyproc/tests/unit_check.py, any mode`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/unit_check.py#L115) and [`synthetic_check.py, a 3-frame target in any mode`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L743).
12. Test: [`deepskyproc/tests/unit_check.py, two folders with one name`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/unit_check.py#L111) and [`none in Manual Processing`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/unit_check.py#L103).
13. Code: [`astrocore/frames.py, night_of`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/frames.py#L68). Test: [`synthetic_check.py, frames after midnight`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L315).
14. Code: [`astrocore/sessions.py, small sets`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/sessions.py#L286-L288). Test: [`synthetic_check.py, a 3-frame target`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L743).
15. Test: [`deepskyproc/tests/synthetic_check.py, some nights chosen`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L676-L677).
16. Code: [`deepskyproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/deepskyproc/cli.py#L1-L31). Test: [`synthetic_check.py, the stages`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L800).
17. Code: [`astrocore/inventory.py, load_overrides`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/inventory.py#L171) and [`load_plan_overrides`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/inventory.py#L341). Test: [`synthetic_check.py, a hand edit kept`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L720-L721).
18. Code: [`astrocore/stack.py, load_use_flags`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stack.py#L1088).
19. Code: [`deepskyproc/gearcheck.py, prepare`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/deepskyproc/gearcheck.py#L74) and [`astrocore/gearframes.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/gearframes.py). Tests: [`deepskyproc/tests/gear_check.py, matching`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/gear_check.py#L104-L108).
20. Test: [`deepskyproc/tests/gear_check.py, a wrong setup pauses`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/gear_check.py#L219-L223).
21. Code: [`deepskyproc/gearcheck.py, scale_check`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/deepskyproc/gearcheck.py#L125). Test: [`deepskyproc/tests/gear_check.py, a scale 20 % off`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/gear_check.py#L256-L258).
22. Code: [`deepskyproc/gearcheck.py, frame_focal`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/deepskyproc/gearcheck.py#L211). Test: [`deepskyproc/tests/gear_check.py, focal lengths`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/gear_check.py#L150-L154).
23. Test: [`deepskyproc/tests/gear_check.py, no setups`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/gear_check.py#L163).
24. Test: [`deepskyproc/tests/synthetic_check.py, a re-run in a new folder`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L635).
25. Code: [`astrocore/finish.py, the presets`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L1120) and [`resolve_options`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L1129). Tests: [`astrocore/tests/test_finish_options.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_finish_options.py).
26. Code: [`astrocore/finish.py, find_graxpert`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L354) and [`run_graxpert`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L377).
27. Code: [`astrocore/photocolour.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/photocolour.py) and [`astrocore/gaia.py, fetch_catalog`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/gaia.py#L97). Tests: [`astrocore/tests/test_photometric_finish.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_photometric_finish.py).
28. Code: [`astrocore/finish.py, choose_balance`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/finish.py#L653). Test: [`deepskyproc/tests/synthetic_check.py, the balance`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L788-L790).
29. Code: [`astrocore/health.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/health.py), [`astrocore/advisor.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/advisor.py) and [`astrocore/history.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/history.py). Test: [`synthetic_check.py, the reports`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L443-L444).
30. R. Berry and J. Burnell (2005), *The Handbook of Astronomical Image Processing*, 2nd edition, Willmann-Bell, ISBN 978-0-943396-82-8.
31. Code: [`astrocore/advisor.py, the dither advice`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/advisor.py#L65-L67).
32. Code: [`astrocore/calibrate.py, fit_dark`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/calibrate.py#L465). Test: [`synthetic_check.py, the dark current fitted to a warmer night`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/tests/synthetic_check.py#L471-L473).
33. Code: [`astrocore/stack.py, STACK_MEMORY`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stack.py#L751) and [`astrocore/resources.py, stack_plan`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/resources.py#L149).
34. Test: [`astrocore/tests/test_stack_bands.py, test_deepsky_bands_equal_the_whole_frame`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/tests/test_stack_bands.py#L61).
35. Code: [`deepskyproc/integrate.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/deepskyproc/deepskyproc/integrate.py#L1-L31).
36. Code: [`astrocore/mosaic.py`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/mosaic.py#L1-L4).
37. Code: [`astrocore/stack.py, the movement needed`](https://github.com/mayersjd/AstroProc/blob/9fbb4d0d11ed259ec01095940d77b627f7d341df/_tools/astrocore/astrocore/stack.py#L828).
