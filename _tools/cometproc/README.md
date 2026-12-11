# Comet processing (cometproc)

Comet processing turns a night of comet photos into finished pictures. It finds every comet folder in
your photo library, splits its frames into nights, sorts and grades them by the comet itself, and
calibrates them. Then it stacks every night twice: on the stars, with the comet left out, and on the
comet, with the stars left out. The finished pictures put the two together: a composite, the comet
without stars, a high-dynamic-range (HDR) version, coma structure images, a sky chart and a motion
animation. With a plate solve and the internet, it also measures the comet's magnitude and dust, and
draws a light curve across nights. It is for anyone who photographs comets with a camera on a lens or a
telescope.

How each step works, with its sources and the tests that check it, is in
[How comet processing works](HOW-IT-WORKS.md). The words used here are in the
[glossary](../docs/GLOSSARY.md).

## Before you start

- **Install AstroProc** and let it set up its tools ([Install](../docs/INSTALL.md)).
- **Put each comet's frames in a folder named after it,** starting with its designation, such as
  `C2020 F3 NEOWISE`, `C-2023 A3 Tsuchinshan-ATLAS` or `12P Pons-Brooks`, or with "comet" in the name.
  [Library folders](../docs/LIBRARY.md#comets) gives the rules.
- **Describe your gear** in AstroProc's **Gear** tab, and **set your site** in its **Site** tab. The pixel
  size, focal length and mirroring come only from the Gear tab [1].
- **For the sky checks and the science,** install [ASTAP](https://www.hnsky.org/astap.htm) with a star
  database (D50 suits most comet fields), and have the internet the first time each night is processed,
  for JPL Horizons and Gaia.

## Quick start

**In AstroProc:** pick **Comet processing** on the left, keep **All stages** and **Pause at the review
points** on, and press **Run now**. The run pauses after sorting and again after finding the comet (see
[Review points](#review-points)); press **Continue** each time.

**From the command line**, in the `_tools/cometproc` folder:

| System | Command |
|---|---|
| Windows | `.venv\Scripts\python.exe -m cometproc run --root "D:\Astrophotography" --review` |
| macOS and Linux | `.venv/bin/python -m cometproc run --root /data/astro --review` |

Then run the command each pause prints.

**When it has worked**, each night has a folder such as
`_processed/C2020 F3 NEOWISE/2020-07-15_processed-<date and time>_v<version>/finished/composite.jpg`
[2].

## What it reads

- **Raw files** from any DSLR or mirrorless camera that LibRaw reads, as deep-sky processing does
  [3].
- **FITS frames** from astronomy cameras (NINA, SharpCap, ASIAIR, KStars), colour or mono. `IMAGETYP`
  sorts darks, flats and bias; `DATE-OBS` is taken as UTC [3].
- **Videos** (SER, AVI, MP4, MOV), averaged into one frame every `video.seconds_per_frame` (5 s)
  [3].
- **JPEG, TIFF and PNG photos** in a folder with no raw files, turned back into linear light. Expect less
  than from raw files, since these were already processed in the camera [3].

**The comet's designation** for JPL Horizons comes from the folder name: `C2020 F3 NEOWISE` becomes
`C/2020 F3` [4]. `--designation "C/2020 F3"` overrides it.

**Settings kept with the photos:** a `cometproc.json` in a comet folder applies to that folder only, so
one tool serves different cameras and observers [5]. Any setting works there except the gear.
For example:

```json
{"ephemeris": {"designation": "C/2023 A3"},
 "site": {"timezone": "Europe/London"}}
```

The order is: defaults, then `--config`, then the folder's `cometproc.json`, then the command line.

## Site and clock

- **The site** comes from AstroProc's Site tab, `--site LAT,LON` (west negative), `--site-name NAME`, or
  the camera's GPS when none is set [6].
- **The camera clock** is taken as this computer's time zone unless `site.timezone` says otherwise, such
  as `"America/New_York"` or `"UTC-5"`. `site.clock_offset_s` corrects a clock that was off. With ASTAP
  and Horizons, the run measures the clock's error from the comet's position and reports it [7].
- **JPL Horizons** is asked once per night; its answer is kept in
  `_processed/_calibration/cometproc/horizons/` [8].

## Your gear

Each night is matched to a gear setup, in this order:

- a folder assigned to it in the Gear tab;
- a lens setup for the EXIF focal length;
- a telescope setup whose focal length agrees with a FITS `FOCALLEN`;
- the camera's locked setup, or its only telescope setup. With several and none locked, the image scale measured
while finding the comet chooses, within 35 % [9][10].

The run **pauses** when the gear and the frames disagree [10]:

- **After sorting:** another camera, a lens focal length that isn't the setup's, a FITS focal length that
  fits no setup, or frames no setup matches.
- **After finding the comet:** the image scale, from the plate solve or from the comet's motion against
  Horizons, more than 10 % off the setup's. The message gives the focal length it implies, such as
  "about 800 mm".

**Continue** carries on with the setup (`--gear-confirmed`); or fix the setup and run again. Each frame's
own focal length, from how much its stars had to be scaled, goes in `focal_lengths.csv`, and a change of
more than 1 % over the night gives a warning [11].

## What it does

A run has five **stages** [12]:

1. **Inventory** sorts every frame, finds the comet in it, grades it, and plans the calibration. A frame
   whose only bright object is a star, from aiming at a bright star or losing the comet, is rejected.
2. **Calibrate** builds the master bias, dark and flat frames, as deep-sky processing does.
3. **Locate** finds the comet and the stars in every frame, aligns every frame twice, on the stars and on
   the comet, and checks against JPL Horizons and the plate solve.
4. **Stack** makes the star stack and the comet stack.
5. **Finish** puts them together and makes the pictures and the science.

## Review points

With **Pause at the review points** on, the run stops twice.

**After the inventory**, in the night's folder:

- `contact_sheets/` shows every frame, and `reject.jpg` the rejected ones.
- In `manifest.csv`, change a frame's `cls` to `light`, `reject` or `skip` to correct it.
- `comet.csv` lists each frame's comet: its position, size, elongation and saturated pixels.

Frames whose stars trailed but whose comet is fine stay lights, for the comet stack only.

**After locate**, look at `track.jpg`: the reference frame with where the comet sat against the stars in
every frame (green: aligned on the stars; orange: placed from the comet's path) and the fitted path.
`track.csv` lists each frame's method, matched stars and weight.

Then press **Continue**, or run the command the pause printed [13].

## What it makes

Each night's folder, `_processed/<comet>/<date>_processed-<date and time>_v<version>/`, holds [2]:

| File | What it is |
|---|---|
| `finished/composite.jpg` | Sharp stars and a sharp comet together |
| `finished/comet.jpg` | The comet without stars |
| `finished/hdr.jpg` | The bright coma compressed, so it keeps its structure |
| `finished/composite_chart.jpg` | North, east, the comet's motion and the direction of the Sun |
| `finished/structure_ls.jpg`, `structure_rho.jpg`, `structure_radial.jpg` | The coma's structure, three ways |
| `finished/tail.jpg`, `tail_sun_right.jpg` | The faint tail, as is and turned so the direction away from the Sun points right |
| `finished/animation.gif`, `.mp4` | The comet moving against the stars |
| `finished/tail_series.gif`, `tail_changes.gif` | The tail through the night, and its changes |
| `finished/tail_model.jpg` | Dust-tail lines over the composite (with Horizons) |
| `finished/science.txt`, `photometry_comet.csv` | Magnitudes and Afρ (with a plate solve and Gaia) |
| `finished/*_linear_float32.tif` | The comet, the stars and the composite, linear, for your own processing |
| `track.jpg`, `track.csv`, `locate.json` | Where the comet was in every frame, and how each was aligned |
| `gear.json`, `focal_lengths.csv` | The gear check and each frame's focal length |
| `session_health.md`, `capture_advice.md` | What happened during the night; what to change next time |

**Every run writes a new folder,** stamped with its date, time and version, and earlier results are never
overwritten [14]. `--from finish` finishes again with other settings, reusing the stacks.

## The light curve across nights

Each night is stacked on its own, since the comet changes, but its magnitudes and Afρ can be followed
from night to night. `cometproc lightcurve --root DIR` (AstroProc: **Other** → **Light curve across
nights**) takes each night's newest results and writes
`_processed/<comet>/lightcurve_processed-<date and time>_v<version>/` with `lightcurve.png`, `.csv`,
`.txt` and `.json` [15]. A `run` makes it by itself once 2 or more nights have magnitudes
(`lightcurve.min_nights`). Nights without magnitudes are listed with the reason.

## Choosing how the pictures look

These settings change only the finish, so try them with `--from finish`. On the command line use `--set`,
as in `--set finish.ls_angle_deg=12`; in AstroProc they are in the **Settings** tab:

| To change | Setting |
|---|---|
| Which structure images | `finish.structure` (any of `ls`, `rho`, `radial`) |
| The Larson–Sekanina rotation | `finish.ls_angle_deg` |
| How far the tail is smoothed, and how far it is lifted | `tail.max_smooth_px`, `tail.noise_steps` |
| The tail series' window | `stack.tail_series_min` (minutes; the night must be twice as long) |
| Photometry apertures | `science.aperture_arcsec`, `science.aperture_km` |
| The dust-tail model's grain sizes and dates | `science.betas`, `science.tail_days`, `science.synchrone_days` |

## Better data at the telescope

- **Short exposures help twice:** the comet trails less against the stars, and its centre doesn't
  saturate. A few exposures at a quarter to a half of your normal one fill in a saturated centre, which
  the stack does by itself. The capture advice says how long a sub keeps the inner coma sharp [16].
- **Take darks and flats the same night.**
- **Check that the comet is in the frame:** near a bright star or planet it is easy to frame the bright
  object instead.
- **Keep the comet in about the same place and re-centre in steps:** each run of frames between
  re-centrings is joined to the others through the stars [17].

## Time and memory

The number of stacking workers follows the free memory, and `--workers N` overrides it. When even one
worker wouldn't fit with the whole frame, the stack is made in bands of rows, which gives the same result
and takes longer [18].

## Other commands

- **`list`** shows every comet folder and night a run would process; `--only "C2020 F3 NEOWISE/2020-07-15"`
  (repeatable) picks them. In AstroProc, **Choose…** next to the folder does the same.
- **`inventory`**, **`calibrate`**, **`locate`**, **`stack`** and **`finish`** run one stage.
- **`lightcurve`** makes the light curve of each comet across its processed nights.
- **`init-config FILE`** writes every setting to a file you can edit and pass with `--config FILE`.
- **`info`** describes the tool as JSON, for AstroProc.

Planning a night before you shoot is in the planner, [astroplan](../astroplan/README.md).

## Options

The options of `run`, written from the tool's own help:

<!-- options run: start -->
| Option | What it does |
|---|---|
| `--root ROOT` | Photo library or one comet folder |
| `--target TARGET` | Only this comet folder |
| `--night YYYY-MM-DD` | Only this night |
| `--only ID` | Process exactly this: a comet folder name, or FOLDER/YYYY-MM-DD for one of its nights (repeatable; see the list command) |
| `--out OUT` | Results folder for a single night |
| `--config CONFIG` | JSON settings file |
| `--workers WORKERS` | Parallel processes |
| `--json` | JSON-lines events on stdout |
| `--overwrite` | Write into the newest existing output folder instead of creating a new one |
| `--site LAT,LON[,ELEV_M]` | Observing site for JPL Horizons |
| `--site-name NAME` | Use this saved site (a name from AstroProc's Site tab) for this run, over the locked one |
| `--designation DESIGNATION` | The comet, e.g. "C/2022 E3" |
| `--set SECTION.KEY=VALUE` | Change one setting (repeatable; the value is JSON, else text) |
| `--gear-setup SETUP` | The gear setup from the shared gear file (AstroProc's Gear tab); auto = the one matching each night's camera, lens and folder |
| `--gear-confirmed` | Carry on when the frames or the measured image scale disagree with the gear setup |
| `--review` | Pause after the inventory and after locate |
| `--from {inventory,calibrate,locate,stack,finish}` | First stage to run |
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
| `general.review_points` | `["inventory", "locate"]` | After sorting; after finding the comet and the stars |
| `general.output_dirname` | `"_processed"` | Shared output folder in the library |
| `general.target_match` | `["^[CPDXIA]\\s?[/_-]?\\s?\\d{4}\\s?[A-Z]{1,2}\\d{0,3}\\b", "^\\d{1,4}[PDI]\\b", "\\bcomet\\b"]` | Folder names that are comets (regular expressions) |
| `general.target_include` | `[]` | Extra folder names to treat as comets |
| `general.target_exclude` | `["eclipse", "lunar", "moon", "jupiter", "saturn", "mars", "venus"]` | Folder names that never are, even if they match |
| `general.calibration_dirs` | `["Cameras"]` | Calibration library folders under the library |
| `general.min_session_files` | `5` | A night needs at least this many raw files |
| `general.night_split_hour` | `12` | Camera-clock hour where one night ends and the next begins |
| `general.telescope_label` | `"telescope"` | Optics name for frames with no lens focal length in EXIF |

**`site`**

| Setting | Default | What it does |
|---|---|---|
| `site.latitude` | `null` | Observing site (degrees north), for JPL Horizons; None = Earth's centre |
| `site.name` | `""` | A saved site (AstroProc's Site tab) to use for this run; "" = automatic |
| `site.longitude` | `null` | Degrees east (west is negative) |
| `site.elevation_m` | `0.0` | Height above sea level (m) |
| `site.timezone` | `"local"` | The camera clock's time zone: "local" (this computer's), an IANA name such as "America/New_York", or a fixed offset such as "UTC-5" |
| `site.clock_offset_s` | `0.0` | Add this to the camera clock (if it was fast or slow) |

**`video`**

| Setting | Default | What it does |
|---|---|---|
| `video.seconds_per_frame` | `5.0` | SER/AVI/MP4: average this much video into one frame (comets are faint) |

**`inventory`**

| Setting | Default | What it does |
|---|---|---|
| `inventory.folder_hints` | `true` | Trust "bias"/"dark"/"flat" in folder names |
| `inventory.bias_max_exposure` | `0.001` | Dark-looking frames this short (s) are bias |
| `inventory.min_stars` | `3` | Few stars are normal at long focal lengths: the comet makes a light |
| `inventory.star_sigma` | `5.0` | Star detection threshold (x background noise) |
| `inventory.flat_min_snr` | `5.0` | Starless frame with signal >= 5x its noise and ... |
| `inventory.flat_max_exposure` | `5.0` | ... exposure up to 5 s is a flat |
| `inventory.light_min_structure` | `15.0` | ...or at least 3 stars plus bright structure 15x the noise (short exposures of a nebula core) |
| `inventory.exposure_tolerance` | `0.15` | Exposures within +/-15% are stacked together |
| `inventory.contact_sheets` | `true` | Contact sheets of the frames after the inventory |
| `inventory.reject_fwhm_ratio` | `1.5` | Star size above 1.5x the group median: soft (focus, seeing, shake) |
| `inventory.reject_elongation` | `1.6` | Star elongation (major/minor axis) above this: trailing or wind |
| `inventory.reject_elongation_ratio` | `1.3` | ...or 1.3x the group median, whichever is larger |
| `inventory.reject_star_ratio` | `0.5` | Fewer than half the group's median star count: cloud, haze, dew |
| `inventory.reject_background_ratio` | `2.5` | Sky 2.5x brighter than the group median: twilight, Moon, cloud glow |
| `inventory.flat_check` | `true` | Rank candidate flats by how well they explain the lights' vignetting |
| `inventory.flat_check_frames` | `5` | Frames read per candidate flat for that check |
| `inventory.dark_max_lit_adu` | `0.3` | A 'dark' this much brighter (ADU) in the middle than in the corners caught light (cover leak, cloud): rejected, not used as a dark |
| `inventory.comet_min_snr` | `8.0` | A light needs the comet at least this far above the noise (smoothed) |
| `inventory.star_slope` | `-2.2` | An object whose brightness falls off faster than r^-2.2 outside its core is a star's glare, not a coma (a coma: about r^-1) |
| `inventory.reject_nucleus_fwhm_ratio` | `1.6` | Comet's central condensation this much wider than the night's median: soft |
| `inventory.reject_nucleus_elongation` | `1.5` | ... or this elongated (trailing: tracking, wind) ... |
| `inventory.reject_nucleus_elongation_ratio` | `1.25` | ... or this much more elongated than the night's median |
| `inventory.reject_comet_flux_ratio` | `0.5` | Comet fainter than this fraction of the night's median: cloud, haze, dew |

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

**`tail`**

| Setting | Default | What it does |
|---|---|---|
| `tail.enabled` | `true` | Make the tail pictures |
| `tail.sharp_radius` | `1.0` | No smoothing within this many coma radii |
| `tail.max_smooth_px` | `12` | Smoothing (Gaussian sigma, px) far from the coma |
| `tail.noise_steps` | `3.0` | Log stretch: the curve's first "unit" is this many times the sky noise (smaller: fainter tail shown, more noise) |
| `tail.sun_right` | `true` | Also turn the picture so the tail (away from the Sun) points right |
| `tail.change_sigma` | `4` | Tail_changes: full black/white at this many times the typical change |

**`science`**

| Setting | Default | What it does |
|---|---|---|
| `science.enabled` | `true` | Make the science outputs |
| `science.photometry` | `true` | V magnitudes against Gaia DR3 (needs a plate solve: ASTAP) |
| `science.mag_limit` | `15.5` | Catalog stars down to this G magnitude |
| `science.aperture_arcsec` | `[10, 20, 40, 80]` | Photometry apertures (radius, arcsec) |
| `science.aperture_km` | `[5000, 10000, 20000, 50000]` | Apertures fixed at the comet (for Afρ) |
| `science.tail_model` | `true` | Syndynes and synchrones from Horizons' orbit vectors |
| `science.betas` | `[0.01, 0.03, 0.1, 0.3, 1.0]` | Syndynes: grain sizes as beta = radiation pressure / gravity (big grains: small beta) |
| `science.synchrone_days` | `[1, 2, 5, 10, 20, 40]` | Synchrones: dust released this many days before the picture |
| `science.tail_days` | `60` | Dust-tail model: how far back to follow released dust (days) |

**`lightcurve`**

| Setting | Default | What it does |
|---|---|---|
| `lightcurve.enabled` | `true` | After a run that finished nights: a light curve of each comet with 2+ nights |
| `lightcurve.min_nights` | `2` | ... with magnitudes (the lightcurve command makes one from any number) |
| `lightcurve.fit_min_nights` | `3` | Fit both H and n with this many nights spread in distance from the Sun |
| `lightcurve.n_fixed` | `4.0` | Otherwise n is held at this (the average comet), and only H is fitted |
| `lightcurve.afrho_aperture_km` | `10000` | The Afρ plotted (one of science.aperture_km) |

**`platesolve`**

| Setting | Default | What it does |
|---|---|---|
| `platesolve.enabled` | `"auto"` | "auto" = when ASTAP is installed; True = warn if it isn't; False = never. Choices: `"auto"`, `true`, `false`. |
| `platesolve.astap_path` | `null` | Astap_cli / astap executable; None = look in the usual places |
| `platesolve.database` | `null` | ASTAP star database, e.g. "d50"; None = ASTAP's own choice |
| `platesolve.radius_deg` | `10` | Search radius around the comet's position (blind without Horizons) |
| `platesolve.timeout_s` | `180` | Give ASTAP this long per frame (s) |
| `platesolve.max_offset_arcmin` | `3` | Bright object further than this from the ephemeris: not the comet |
| `platesolve.frames` | `"auto"` | Which frames to solve: "auto" (the reference, frames not aligned on the stars, and sample_frames others), "all", or "off" (the reference only). Choices: `"auto"`, `"all"`, `"off"`. |
| `platesolve.sample_frames` | `6` | Frames to solve besides the reference and those not aligned on the stars |
| `platesolve.max_clock_error_h` | `14` | A common offset along the comet's path up to this is a camera clock error |
| `platesolve.max_star_sky_px` | `3.0` | Star alignment this far (half-res px) from the plate solve: use the solve |

**`ephemeris`**

| Setting | Default | What it does |
|---|---|---|
| `ephemeris.enabled` | `true` | Ask JPL Horizons for the comet's position and motion (needs internet) |
| `ephemeris.designation` | `null` | E.g. "C/2022 E3"; None = from the folder name |
| `ephemeris.step_min` | `5` | Ephemeris step |
| `ephemeris.timeout_s` | `30` | Wait this long for JPL Horizons (s) |

**`locate`**

| Setting | Default | What it does |
|---|---|---|
| `locate.star_sigma` | `5.0` | Star detection threshold (x background noise) |
| `locate.star_min_peak` | `5.0` | ... and peak at least this many times the pixel noise |
| `locate.max_stars` | `150` | Stars used for registration |
| `locate.max_motion_px_min` | `20.0` | Fastest motion of the comet against the stars expected (full-res px per minute): sets how far apart in time frames can be matched with the comet as a guide |
| `locate.min_matches` | `4` | Matched stars to accept a frame's star alignment |
| `locate.min_matches_guided` | `3` | ... when the comet's position guides the search (few chance matches) |
| `locate.match_tol_px` | `3.0` | Star match tolerance (half-resolution px; trailed stars are loose) |
| `locate.chance_alpha` | `0.01` | A star match must beat what two unrelated fields would share by chance over the search with this probability (0 = off: any match of min_matches stars is taken) |
| `locate.max_rotation_deg_per_hour` | `20.0` | How fast the field may turn (a mount that doesn't track, alt-az) |
| `locate.track_degree` | `2` | Comet path against the stars: polynomial in time (1 = straight, steady) |
| `locate.track_reject_px` | `3.0` | A frame whose comet sits this far off the path (full-res px) has a wrong star alignment: replaced by the path |
| `locate.align_on` | `"nucleus"` | Comet stack: "nucleus" (each frame's measured centre) or "track" (the path). Choices: `"nucleus"`, `"track"`. |

**`stack`**

| Setting | Default | What it does |
|---|---|---|
| `stack.bands` | `"auto"` | Stack in bands of rows so a large sensor fits in memory: "auto" (only when one worker wouldn't fit whole), or a number (1 = the whole frame at once) |
| `stack.min_frames` | `3` | Fewer usable lights: nothing is stacked |
| `stack.clip_sigma` | `3.0` | Outlier rejection (stars in the comet stack, satellites, hot pixels) |
| `stack.min_clip_frames` | `5` | Rejection only where at least this many frames cover a pixel |
| `stack.interpolation` | `"lanczos"` | "lanczos", "cubic" or "linear". Choices: `"lanczos"`, `"cubic"`, `"linear"`. |
| `stack.saturation_level` | `0.85` | Raw level (fraction of clipping) treated as saturated |
| `stack.weights` | `"noise"` | "noise" (1/noise^2 after normalisation) or "equal". Choices: `"noise"`, `"equal"`. |
| `stack.comet_mask_scale` | `1.5` | Star stack: each frame's comet is left out to this x the radius of its bright coma (where one frame shows it at 5x its noise) |
| `stack.star_mask_sigma` | `4.0` | Comet stack: stars found in the star stack above this many x its noise ... |
| `stack.star_mask_px` | `6` | Comet stack: stars (from the star stack) left out, grown by this many px |
| `stack.pattern_removal` | `true` | Measure the fixed sensor pattern from the lights and remove it |
| `stack.pattern_frames` | `24` | Frames used to measure it (memory: ~16 MB each) |
| `stack.pattern_min_frames` | `10` | Smaller stacks skip it |
| `stack.animation` | `true` | Also stack short runs of frames for the motion animation |
| `stack.animation_frames` | `30` | About this many animation frames |
| `stack.animation_scale` | `0.25` | Their resolution (fraction of full; memory: ~0.2 GB per worker at 0.25) |
| `stack.workers` | `0` | 0 = min(3, CPU count - 1), fewer if memory is short (~145 B per pixel each) |
| `stack.tail_series` | `true` | Comet-aligned stacks over time windows (changes in the tail) |
| `stack.tail_series_min` | `20` | Window length; needs a night at least twice as long |
| `stack.tail_series_scale` | `0.5` | Their resolution (fraction of full) |
| `stack.sum_precision` | `"auto"` | "double", "single" (less memory), or "auto": single only when memory is short. Choices: `"auto"`, `"double"`, `"single"`. |
| `stack.trails` | `"mask"` | Satellite and plane trails: "mask" (found in each frame while locating and left out of it in both stacks), "report" (found and reported; the clipping alone removes them), "off". A streak through the comet's coma is never one: the comet's own tail and motion are left alone. Choices: `"mask"`, `"report"`, `"off"`. |
| `stack.trail_sigma` | `2.5` | Trail pixels: this many x the noise of the slightly smoothed frame |
| `stack.trail_min_length` | `0.08` | Shortest trail, as a share of the frame's shorter side |

**`finish`**

| Setting | Default | What it does |
|---|---|---|
| `finish.crop` | `"auto"` | "auto" = largest rectangle around the comet with data everywhere, "none". Choices: `"auto"`, `"none"`. |
| `finish.crop_min_depth` | `0.5` | ... where at least this fraction of the frames contributed |
| `finish.background_degree` | `2` | Sky model polynomial degree (1 plane .. 4) |
| `finish.background_cells` | `32` | Sky sampled in about this many cells across |
| `finish.coma_exclude_scale` | `3.0` | The sky model ignores this x the coma radius around the comet |
| `finish.colour` | `"matrix"` | "matrix" (camera colour matrix + star balance) or "none". Choices: `"matrix"`, `"none"`. |
| `finish.star_white_balance` | `true` | Make the average star white (also removes a filter's tint) |
| `finish.denoise` | `1.0` | Luminance noise reduction (0 = off) |
| `finish.colour_denoise` | `1.5` | Detailed: colour-noise reduction (1.5 = normal); None = from noise_reduction |
| `finish.sky_level` | `0.12` | Median brightness (mostly sky) in the pictures (0..1) |
| `finish.shadows_mad` | `2.8` | Black point this many MADs below the median |
| `finish.saturation` | `1.3` | Colour strength (1 = as calibrated, 1.25 normal, 1.5 vivid) |
| `finish.hdr_scale` | `0.01` | Hdr look: size of the compressed brightness base (fraction of width) |
| `finish.hdr_strength` | `0.6` | Hdr: how much brighter-than-usual regions are compressed (0..1) |
| `finish.stars` | `1.0` | Brightness of the star layer in the composite (0 = comet only) |
| `finish.looks` | `["composite", "comet", "hdr"]` | Composite: sharp stars + sharp comet; comet: stars removed; hdr: composite with the bright coma compressed |
| `finish.structure` | `["ls", "rho", "radial"]` | Ls: Larson-Sekanina rotational gradient; rho: 1/rho normalised (coma flattened); radial: divided by the mean profile |
| `finish.ls_angle_deg` | `8.0` | Larson-Sekanina rotation |
| `finish.ls_shift_px` | `0.0` | ... and radial shift |
| `finish.annotate` | `true` | Add a small chart: north/east (from Horizons), direction of motion, Sun |
| `finish.animation` | `true` | Motion animation (needs the stack stage's animation frames) |
| `finish.animation_fps` | `8` | Frames per second of the animations |
| `finish.animation_width` | `960` | GIF width (MP4 keeps the stacked resolution, up to 1920) |
| `finish.tiff16` | `true` | Also write 16-bit TIFFs of the pictures |
| `finish.jpeg_quality` | `95` | JPEG quality (1-100) |
<!-- settings: end -->

## Limits

- **Real comets:** the tool is checked on synthetic nights and on frames of a bright star; no real comet
  night is among its tests yet. Please report what you see on real data.
- **Telling a comet from a star** uses the shape of its brightness profile. A very condensed comet can
  look star-like, and a planet with a big glare comet-like; set the class by hand in `manifest.csv`
  [19].
- **Without ASTAP,** north and the image scale come from the comet's motion, so it must move a few pixels
  at least, and the image is taken as not mirrored unless the gear setup says so [20].
- **With very few stars** some frames can't be aligned on the stars. They still go into the comet stack,
  aligned on the comet, but not into the star stack [21].
- **Magnitudes** from a DSLR's green channel are close to, but not, Johnson V: expect about 0.1 to
  0.2 mag.

## References

1. Code: [`cometproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/gearcheck.py). Test: [`cometproc/tests/test_gear_match.py, test_old_gear_settings_ignored`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_gear_match.py#L103).
2. Code: [`cometproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/cli.py#L1-L31) and [`cometproc/stack.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/stack.py#L1-L31). Test: [`cometproc/tests/synthetic_check.py, the finished files`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L490-L491).
3. Code: [`astrocore/readers.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/readers.py) and [`astrocore/frames.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/frames.py).
4. Test: [`cometproc/tests/synthetic_check.py, designations from folder names`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L526).
5. Code: [`cometproc/cli.py, FOLDER_CONFIG`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/cli.py#L159) and [`the order`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/cli.py#L128).
6. Code: [`cometproc/skygeom.py, site_and_clock`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/skygeom.py#L65).
7. Code: [`cometproc/skycheck.py, consensus`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/skycheck.py#L52). Test: [`cometproc/tests/test_skycheck.py, test_clock_error_is_not_a_wrong_object`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_skycheck.py#L144).
8. J. D. Giorgini et al. (1996), "JPL's On-Line Solar System Data Service", [NASA Technical Reports Server 20060036597](https://ntrs.nasa.gov/citations/20060036597). Code: [`cometproc/ephem.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/ephem.py).
9. Code: [`cometproc/gearcheck.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/gearcheck.py) and [`astrocore/gearframes.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/gearframes.py).
10. Tests: [`cometproc/tests/test_gear_match.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_gear_match.py).
11. Test: [`cometproc/tests/test_night.py, test_frame_focal_csv_and_drift`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_night.py#L234).
12. Code: [`cometproc/cli.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/cli.py#L1-L31).
13. Test: [`cometproc/tests/synthetic_check.py, the pause after sorting`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L320) and [`after locate`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L343).
14. Test: [`cometproc/tests/synthetic_check.py, a stamped run folder`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L326-L327).
15. Code: [`cometproc/lightcurve.py, build`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/lightcurve.py#L315). Test: [`cometproc/tests/test_lightcurve.py, test_build_writes_outputs_in_a_stamped_folder`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_lightcurve.py#L126).
16. Code: [`astrocore/advisor.py`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/astrocore/astrocore/advisor.py). Test: [`cometproc/tests/synthetic_check.py, the capture advice`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/synthetic_check.py#L347-L348).
17. Test: [`cometproc/tests/test_night.py, test_one_star_system_across_the_recentring`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_night.py#L115).
18. Test: [`cometproc/tests/test_stack_bands.py, test_bands_equal_the_whole_frame`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/tests/test_stack_bands.py#L55).
19. Code: [`cometproc/comet.py, detect`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/comet.py#L148).
20. Code: [`cometproc/skygeom.py, sky_geometry`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/skygeom.py#L148).
21. Code: [`cometproc/register.py, fit_track`](https://github.com/mayersjd/AstroProc/blob/601a016bc7e0d2b69117aef06df535a31534b205/_tools/cometproc/cometproc/register.py#L216).
