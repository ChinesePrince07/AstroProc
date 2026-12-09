# AstroProc roadmap

What could come next for the suite and for each tool. Nothing here is promised or scheduled; each
tool's `CHANGELOG.md` says what has been done.

Status words: **queued** (agreed, waiting its turn), **idea** (suggested, not yet agreed), **ask**
(needs a decision first). Ideas carry a tag, `idea (tier N, effort X)`. **Tier 1**: builds on
measurements and code the tools already have; the first candidates to become *queued*. **Tier 2**: a
good fit, but needs new data, a new view or a new module. **Tier 3**: hard, niche, or waiting on
something. **Effort**: S (one pull request), M (a few), L (a new module).

**This file and GitHub issues.** This file says *what and why*: direction, ideas not yet chosen, and
what is not planned. GitHub Issues hold *state and discussion*: bugs, and each agreed item as one
issue per pull request, closed by it ("Closes #n"). When an idea is chosen, open an enhancement issue
for it (labels `enhancement` and the tool's name, with the scope in a few lines) and note the issue
here; do not repeat the status in both places. See [`CONTRIBUTING.md`](../CONTRIBUTING.md).

**Real data wanted.** Every tool is tested on synthetic data with known answers; real frames from
cameras and telescopes the maintainer doesn't own are the most useful contribution, and several items
below wait for them (comets, narrowband, smart telescopes, H-alpha Sun, the first real Moon and Sun
captures). How to share them: #31.

## Where to start

The current direction is a suite that is easy to try and to contribute to. Best first; each is described
in the section named.

1. **A docs site** (#33) **and a first-run tour** (*Ideas pool*).
2. **The results gallery** (#80), **files opened inside the window** (#81), **presets and the compare
   view** (*AstroProc*, *The whole suite*).
3. **Better deep-sky data handling**, from a comparison with other programs (2026-12): drizzle,
   deconvolution and the frame browser (*deepskyproc*), then frame weights and more rejection methods.

After those, the tier 1 ideas first: the field-fill rating as a filter, and your horizon and several sites
(*astroplan*).

## The whole suite

- **idea (tier 1, effort S-M): a horizon for each site.** Extends the shared site file: named sites,
  each with a horizon profile (an azimuth and altitude table, imported from the plain-text formats
  other planners write, or edited in the site editor), used by astroplan (see there). Local only.
- **idea (tier 1, effort S): XISF read and write.** PixInsight's native format: lights saved by
  PixInsight-based workflows load, and linear results open there with their metadata. Check the licence
  of any Python reader before adding one, and credit it in `DATA-CREDITS.md`.
- **idea (tier 2, effort M): a Python interface for scripts.** A documented entry point over the
  commands (`astrocore.api`, with the `info` and `--json` events as its types), as Siril's Python
  scripting offers, so people can chain tools and their own steps without parsing output. The reverse of
  *plugins* in the *Ideas pool*: that is outside tools in AstroProc, this is AstroProc inside other
  code.
- **idea (tier 3, effort S): signed macOS and Windows downloads.** The release downloads are unsigned, so
  Windows warns and macOS needs the quarantine mark cleared by hand (see *Getting started*). Signing and
  notarizing need paid developer certificates; an Intel macOS build needs a second runner.
- **idea (tier 1, effort S-M): presets and recipes, with compare.** Each run already keeps its options
  in `report.json`, a stamped folder and `compare.jpg`, and `--config` files exist. Missing: naming it.
  Save a run's finish options as a named preset, apply it to another target, export or import it as one
  small file; the built-in `stretch`, `noise_reduction` and star-colour choices ship as the first
  presets. The compare view (two runs of one target, a before/after slider) is in *AstroProc*. Results
  are unchanged.
- **ask (effort M): default processing settings, by target, by gear setup, or both?** Suggestion: both,
  as layers, each overriding the one before: tool defaults, then your own defaults, then the **gear
  setup**, then the **target**, then the run's command line. Gear holds what depends on the equipment
  (noise reduction, star reduction, the stretch for short exposures); the target holds what is a matter
  of taste for that object (saturation, how bright the sky is). Targets already have a per-folder
  settings file (`cometproc.json`); the gear layer would sit in the gear file. Every `report.json`
  already lists the options a run used; it should also say which layer each came from, so a result can
  be reproduced. A preset (above) is a saved set of options that a layer can point to; the **finishing
  view** (see *AstroProc*) is where a preset for the finish would be made.
- **gear and site files backed up before each save** (#29). The Gear and Site tabs
  keep the last few copies of `astro_gear.json` and `astro_site.json` (dated, in a `_backup` folder
  beside them), so a bad edit can be undone.
- **idea (tier 2, effort M): a library overview.** Which folders have never been processed, which were
  last processed by an older tool version (every run is stamped with its version), and a **Process what
  is new** button that queues them. Reads `_processed` and the catalogues; changes nothing.
- **idea (tier 2, effort S): disk use by target.** `_processed` only grows, since runs are never
  overwritten. A view of how much space each target and tool takes, with an option to zip older runs of
  a target into one archive file. Nothing is ever deleted by the tools.
- **idea (tier 1, effort S): a settings comparison between two runs.** Which options differ between two
  runs of one target, from the options each `report.json` already lists. Pairs with the compare view and
  with presets.
- **idea (tier 2, effort S-M): export for posting.** A JPEG sized for sharing plus a caption written from
  the run (gear, total exposure, dates, tool versions), with the site and any place left out by default.
- **idea (tier 2, effort S-M): FITS output with plate-solve coordinates.** Linear stacks written as FITS
  with the solved WCS in the header, so they open in Siril, PixInsight or GraXpert already placed on the
  sky. First check what the tools write today.
- **Later, for finished features:**
  - Optics history: rows for the lucky-imaging tools (the stack's measured blur and seeing per capture)
    and eclipseproc; the session health findings and the capture advice in each row; the drift's
    direction for elongation; a "since this date" marker when a setup was changed on purpose
    (re-collimated, new spacer); the history feeding astroplan's site conditions and deepskyproc's
    field flatness map.
  - Capture advisor: the read noise for a night with no bias or dark at its ISO (from another night's
    bias, or the camera's published figure); a DSLR's best ISO from its read noise; the session health
    findings turned into advice; the lucky-imaging rules confirmed by planetproc's simulator; combined
    planet results; the advice shown in AstroProc's Results tab.
  - Bug-report bundle: a button for an older run's folder in the Results tab, the **Check setup**
    report in the zip, and the planner's `plan.json` and `session.json`.
  - Adjustable columns: reorder or hide columns, a "reset columns" menu entry.
  - Framing picture: zoom and pan inside the picture, a pop-out window, the splitter's position
    remembered.
  - Check setup: fix buttons (set up an environment from the window), a check of the free memory, ASTAP
    paths set only in an AstroProc settings profile.

## astrocore

- **idea (tier 3, effort L): narrowband and mono cameras.** Filters are in the gear file and the Gear
  tab, and the LRGB combine exists (`astrocore.lucky.lrgb`). Missing: a channels stage (Ha, OIII, SII as
  mono stacks with their own calibration), palettes, and star colours restored from Gaia so the stars do
  not go magenta. Waits for real narrowband data.
- **idea (tier 3, effort L): live incremental stacking.** The stacks take two or three passes with
  leave-one-out clipping; an incremental stack needs a different algorithm and gives a worse result.
  The watch folder in *AstroProc* gets most of the benefit.
- **idea (tier 2, effort M): guiding gear.** Guide scopes, off-axis guiders and guide cameras as gear
  parts, so a setup can say what guides it and astroplan can rank mounts by guide scale against the
  imaging scale.
- **idea (tier 2, effort M): cooling and sensor mode.** A cooled camera's set point, gain and offset,
  and mono or colour, kept with the camera in the setup. deepskyproc would use them to match calibration
  frames (darks at the same temperature, gain and offset) and to warn when they do not match.
- **idea (tier 2, effort M): optical-train spacing check.** Adapters, extension tubes, T-rings, filter
  wheels and the reducer's `backfocus_mm` add up to the real back focus. Warn in the Gear tab and in
  astroplan when the sum is off the reducer's value (EdgeHD 146 mm, most refractor reducers 55 mm).
  Needs the spacing parts as accessories first.
- **idea (tier 3, effort S): focusers and rotators** as accessories; a rotator matters for alt-az mounts
  and for astroplan's framing angle.
- **idea (tier 3, effort M): Hyperstar and RASA.** f/2 systems do not fit the single focal-length factor
  (they replace the secondary and change the aperture and obstruction). Give them their own accessory
  kind or optic variant so field of view, sampling and exposure estimates come out right.
- **idea (tier 3, effort S): camera lenses with aperture.** Wide-field lens entries with the f-number and
  the usable focal range, checked against their sources the same way as the telescopes.
- **idea (tier 3, effort M): dedicated H-alpha solar scopes** (Lunt, Coronado) with their etalon
  (bandwidth, tuning, blocking filter) as one gear part, once solarproc handles H-alpha.
- **idea (tier 3, effort S): finish verifying the gear database.** Still unverified from a page that
  states the numbers: Baader CMOS R/G/B/L ranges, Moon & Skyglow, the Polarization filter, Optolong
  L-Pro, the Sky-Watcher and ZWO mount payloads; the back focus for the Evostar 120/150ED and Evolux 62ED
  reducers.
- **Later, for finished features:**
  - Trail report and healing: the trails marked on the inventory's contact sheets, `trails.jpg` shown in
    AstroProc's Results tab, the session health report listing the frames with trails, curved or dashed
    trails, and eclipseproc's and the lucky-imaging tools' frames searched too.
  - Calibration check: the lights side for the lucky-imaging tools and eclipseproc (today only their
    flat is checked), the spots marked on the contact sheets, a solar filter's rings told apart from dust
    in a solar flat, and `calibration_check.jpg` shown in the Results tab.
  - The limits of the trail search, the calibration check, the session health report and the capture
    advisor (`trails.MIN_Z`, `calcheck.DUST_DEPTH`, `astrocore.health`, `astrocore.advisor`) tuned on more
    real nights as they come in.

## deepskyproc

- **idea (tier 2, effort M): result diagnostics, "why does my image look like this?"** (also cometproc).
  Rules over the finish report and the linear image: black point clipped, a gradient left, banding left,
  a colour cast in the sky, bloated stars. Each finding names the `finish.*` setting to change and offers
  a finish-only re-run. Same findings format as the session health report.
- **idea (tier 2, effort M-L): finish like this reference.** planetproc's `fit` makes the finish follow
  references from hand-processed pairs. For deep-sky: fit the existing `finish.*` options (stretch,
  saturation, sky level, star colour amount, noise) to a hand-processed picture of the same target,
  then finish new targets in that style, from statistics only: no generative recolouring, and the linear
  data stay untouched.
- **idea (tier 2, effort S-M): field flatness map (tilt and back focus).** From a stack's star list: star
  size and elongation per zone as a heat map, with the direction of the tilt. State only the pattern
  ("top-left stars 30 % larger: tilt, or spacing too short"); which screw to turn cannot be read reliably
  from one frame. Also a tile of the four corners and the centre at full size, as PixInsight's
  AberrationInspector shows.
- **idea (tier 2, effort M): known objects in your picture** (also cometproc). After a plate solve, label
  known asteroids and comets (astroplan's JPL orbit lists, marked approximate), named stars, and more
  catalogues than NGC, IC and Messier (Sharpless, LDN, Barnard, Abell; each needs a licence check like
  OpenNGC's), written into `report.json` so AstroProc can show details on click.
- **idea (tier 2, effort M-L): fields and focal lengths combined, as modes of integrate.** Integrate already
  aligns a target's stacks with rotation, shift and scale (the telescope with and without the reducer),
  matches their brightness and fades in each field's edge, but only within one optics group. The same
  stage, across optics and fields, in three modes:
  - **one scale**: every stack resampled to one image scale (the finest the data support, or one chosen)
    and combined as today, across optics groups (a 200 mm lens night with telescope nights);
  - **inset**: the widest field is the base, and deeper or sharper stacks are blended in where they cover
    it, brightness and gradients matched, with a soft edge;
  - **mosaic**: panels registered on their overlaps, brightness and gradients matched, seams blended with multi-band blending (as APP does, so no seam is
    left at any scale), and
    the panels' flats checked for mismatch before blending.

  One stage rather than a separate tool, since the three share calibration, stacking, registration and
  matching. `astrocore.scales` (from planetproc's combining across image scales) resamples stacks by their
  measured image scale and weights them detail size by detail size; `astrocore.mosaic` registers panels today. The mosaic planner is
  in *astroplan*. **ask:** whether inset keeps the base's scale or resamples it finer, and the default mode.
- **idea (tier 2, effort M): smart-telescope data (Seestar, DWARF and the like).** Registration already
  allows field rotation, the finish crops to the depth-aware field, and FITS subs are read. Missing: gear
  database entries for these instruments, their FITS header quirks, field-rotation edges checked on real
  frames, and short-sub defaults. Needs a few real nights.
- **idea (tier 2, effort M): projects and return reminders** (with astroplan and AstroProc). A small
  project file per target with a goal in hours; progress from what `_processed` holds; astroplan says
  when a target you started comes back into a good window. Hours per filter wait for the tools to read
  the filters.
- **idea (tier 1, effort M): drizzle for deep-sky**, for undersampled DSLR and lens fields (promoted
  from the *Ideas pool*: PixInsight, Siril, APP and DeepSkyStacker all have it). Bayer drizzle, which
  uses the sub-pixel shifts of dithered frames and the camera's colour filter pattern, keeps the colour
  planes apart and weights each pixel by its coverage. planetproc already has Bayer drizzle for planets
  (`stack.drizzle`) and registration already measures sub-pixel shifts. Needs dithered frames; the
  report says when a night was not dithered enough. Pairs with *fields and focal lengths combined*
  below.
- **idea (tier 1, effort M): deep-sky deconvolution** (promoted from the *Ideas pool*: PixInsight,
  Siril, StarTools and ImPPG have it), with the star shape measured in the stack. Richardson-Lucy or
  similar with regularization against ringing, on the linear stack and before noise reduction, with a
  protected star mask. `astrocore.lucky.restore` already holds a deconvolution for planets; the new part
  is a PSF from the stack's own stars, and one that varies across the field when the *field flatness
  map* shows it must.
- **idea (tier 1, effort M): a frame browser (blink)** (promoted from the *Ideas pool*: PixInsight,
  Siril and Seti Astro Suite have one). Step through subs with their grades and the reason a frame was
  rejected, and override the automatic accept or reject; the override is kept in `manifest.csv` for
  re-runs.
- **idea (tier 1, effort S-M): subframe weighting by star quality.** Weight each frame by its star size
  (FWHM), roundness, star count and signal-to-noise as well as 1/noise², with the weights and the
  formula in `report.json`. PixInsight (SubframeSelector, WBPP), Siril, APP and DeepSkyStacker do this.
  The inventory already measures every one of these numbers; the stack uses only the noise today.
  Results change: say so in the changelog. Code in astrocore; cometproc could use it.
- **idea (tier 1, effort S): more rejection methods.** Winsorized sigma clipping, linear-fit clipping
  (for large stacks) and generalized extreme studentized deviate (ESD, for small ones), picked by frame
  count when `stack.rejection` is `auto`. The stacks use leave-one-out sigma clipping with Student-t
  limits today. In PixInsight, Siril and DeepSkyStacker.
- **idea (tier 2, effort M): local normalization per frame.** Match each frame's local brightness and
  gradient to a reference before stacking, so a gradient that moves during the night (the Moon rising,
  twilight) averages out instead of leaving a trace. PixInsight LocalNormalization and APP's local
  normalization correction. `integrate.gradient_match` does this between stacks only.
- **idea (tier 2, effort M): lens and field distortion in registration.** Fit a SIP polynomial to the
  plate solve and use it when aligning, so wide lenses and big fields line up to the edges. Siril 1.4
  and APP do this. The WCS is already written into the FITS output; needed by *fields and focal lengths
  combined* (one scale and mosaic) below.
- **idea (tier 1, effort S): a bad-pixel map beyond hot pixels.** Cold pixels, dead columns and rows
  from the darks, kept per camera and reused on a night with no darks. PixInsight CosmeticCorrection and
  APP's bad pixel mapping. Hot pixels come from the dark (or the lights) today. Pairs with *sensor
  history* in the *Ideas pool*.
- **idea (tier 2, effort S-M): dark scaling.** Scale a master dark when the exposure or temperature does
  not match, with the amp glow handled apart (PixInsight, DeepSkyStacker, Siril). Needs the camera's
  temperature coefficient; pairs with *cooling and sensor mode* in *astrocore*.
- **idea (tier 2, effort M): a synthetic flat when there are no flats.** A vignetting model fitted to
  the lights' sky, labelled approximate in the report and the Results tab (APP's artificial flats,
  StarTools Wipe). The flat check already fits the lights' vignetting.
- **idea (tier 2, effort M): spectrophotometric colour (SPCC style).** Replace today's Gaia colour fit
  with one that uses the camera's sensitivity curve and the filter's passband from the gear file (plus
  an atmosphere term for low targets), so a narrow filter or a modified camera gets a true colour
  balance. PixInsight SPCC and, since 1.4, Siril's. Needs sensitivity curves for the gear database
  entries, with sources noted like the rest of it.
- **idea (tier 2, effort M): gradient correction against a reference survey.** Fit the gradient against
  a survey image of the same field (hips2fits, which astroplan already uses), so an extended nebula
  keeps its outer glow where a polynomial would remove it. PixInsight MultiscaleGradientCorrection with
  its MARS survey data. Optional and cached; offline, the polynomial fit stays.
- **idea (tier 1, effort S): more stretches.** Generalized hyperbolic stretch (GHS) and a
  colour-preserving arcsinh stretch as `finish.stretch` choices (Siril, PixInsight, Seti Astro Suite),
  with the report naming the parameters.
- **idea (tier 2, effort M): a noise map steering the noise reduction.** Two half-stacks give a noise
  map of the result (planetproc already does this); the finish then removes noise only where the signal
  is weak, after the stretch and local contrast have changed it. This is what StarTools' Tracking does,
  without tracking every edit. Results change; compare with a fixed-strength run on the synthetic
  nights.
- **idea (tier 1, effort S-M): StarNet as an optional engine,** used for starless and stars-only layers
  when it is installed and found, the way GraXpert is used for gradients and noise today
  (`finish.engine`). Without it, the classic method from *starless and stars-only layers* in the *Ideas
  pool*. Nothing bundled. In Siril, Seti Astro Suite and PixInsight.
- **idea (tier 2, effort M): dual-band colour-camera data.** Ha and OIII channels extracted from a
  colour camera shot through a dual-band filter (named in the gear file), a HOO or similar palette, and
  the stars' colour kept natural. Siril, APP and Seti Astro Suite do this. Testable on synthetic data,
  unlike full mono narrowband (*narrowband and mono cameras* in *astrocore*, which waits for real data).
- **Later, for finished features:** the session health report's elongation direction (the inventory
  measures no angle yet), a timeline chart (`session_health.jpg`), the findings shown in AstroProc's
  Results tab, a roll-up of a planet night's captures and of combined results, and eclipseproc's drift
  measured from the disc's centre.

## cometproc

Every comet feature has been checked on synthetic nights only; crops of real frames of a bright star
serve as regression data for telling a comet from a star.

- **queued: the first real comet night.** A full run with ASTAP and internet (Horizons, Gaia): the first
  real check of locate, the sky checks, the science outputs, the tail tools and the light curve.
- **idea: more trailed stars told from a coma.** The check is set low so no comet is lost; trailed stars
  whose light across the trail is 0.34–0.45 of the average around them still pass (4 of 6 in synthetic
  trials). Comparing with the frame's other stars (their size and trail) would catch more; it needs the
  measure step to pass the stars to the comet detector.
- **idea (tier 2, effort S-M): click to seed the comet.** A very condensed comet can look star-like and
  needs classes set by hand (see *Limitations* in its README). In a track view, click the nucleus in two
  or three frames and locate takes it as the starting position.
- **idea (tier 3, effort L): moving-object discovery and variable-star work.** Finding uncatalogued
  movers, brightness changes of variables or supernovae, a Minor Planet Center report. The aperture
  photometry and Gaia zero point here do the hard part, but reports need astrometry good enough for the
  MPC and an observatory code.
- **idea: one `accumulate` for deepskyproc's and cometproc's stacks.** The two per-frame loops share the
  band driver (`two_pass`) but differ in the comet and star exclusions, the animation sums, the
  throughput map and single-precision sums; one loop with options would replace two.
- Also shared with deepskyproc: result diagnostics and known objects in the picture (see *deepskyproc*).

## planetproc

- **idea: OPAL curves per filter** for mono cameras with colour or IR filters, and Mars's curve from a
  colour map rather than its bolometric albedo.
- **queued: no grain limit on overexposed captures.** On flat, saturated phone discs the limit lowers
  the cut-off and softens the limb slightly; skip it there, as the per-capture fit already is.
- **queued: overexposed captures.** A disc saturated in the video has no detail to recover and comes out
  flat, some with a coloured ring where the channels clip at different radii. Say so plainly in the report
  and the index, leave the ring's colour alone (or grey it), and consider skipping such captures when a
  better one of the same night exists.
- **queued: AutoStakkert stacks without a noise image** (`planetproc file` on a finished stack) rely on
  the cut-off alone and can stay grainy; estimate the noise from the stack.
- **queued: a slight bright rim inside the limb** on some results; and RGB alignment falls back to the
  discs' centroids on smooth phone discs (shifts of a pixel or two that may not be real).
- **queued: measured focal length per frame** (per capture or video segment), from the planet's disc size
  against its ephemeris diameter, as deepskyproc and eclipseproc do: a CSV and a warning above 1 % change
  in a session.
- **idea: the truth test's calibration grid** extended to finer r0 below 13 mm, for captures blurrier
  than any point of today's grid.
- **queued: Mars across nights.** Derotation combines a night's stacks; Mars turns only 15 degrees an
  hour, so a face is seen again about 37 minutes later each night, and stacks of several nights could be
  derotated together (by longitude, with the disc's size and phase changing between nights).
- **idea (tier 2, effort S-M): derotation's edges.** The axis of a round planet (Mars) is found from the
  stacks only, and its gibbous phase biases the disc's centre; Saturn's rings in front of the globe are
  turned with it. The ephemeris's pole angle and the camera's angle (where known), the terminator, and
  the rings' own ellipse would each make these sure.
- **idea: find the planet from the image or the capture time**, not only from folder names.
- **idea: the truth test picks each capture's settings.** Simulate a capture matched to this one (its
  image scale, measured seeing, signal-to-noise per scale, frame count) and choose by trying them against
  the known answer: the share of frames kept, alignment points or not, how far the faithful finish
  restores.
- **idea: the capture advice from the simulator.** The rule-based capture advice exists
  (`astrocore.advisor`); confirm and refine its rules with the truth test's simulator for a given setup,
  and choose gain and frame count by trial against the known answer.
- **idea: Saturn's rings and the atmosphere's dispersion in the truth test**, the two parts of the
  faithful finish it hasn't checked (the limb fit with rings; the dispersion smear correction).
- **queued (tier 2, effort S): use the setup's ADC.** Read `adc` from the run's gear setup: with one, the
  colours' separation the stacker measures is expected to be small, and a large one is flagged (ADC off
  or set wrongly); without one, the dispersion smear left to undo is taken from the target's altitude.
- **idea: show what's trustworthy.** In the index and report: the finest scale the data support for each
  result (the faithful finish's supported cut-off) and a map of where the noise wins, so "is this detail
  real?" has an answer on the page.
- **idea: the faithful finish as the default**, or both styles written side by side.
- **idea: moons and shadows labelled.** Jupiter's moons and their shadow transits from the ephemeris, as
  an overlay; also a check of the image's orientation.
- **idea (tier 1, effort S): stacks at several keep percentages in one run.** Write the best 10, 25 and
  50 % (or the chosen set) as separate stacks and finishes, with a contact sheet, so the choice can be
  seen. AutoStakkert! offers this. The share kept is a setting today.
- **idea (tier 1, effort S): central meridian longitudes in the report.** CM in System I and II for
  Jupiter, the sub-Earth longitude for Mars and Saturn, from the ephemeris, in `report.json`, the index
  and the derotation's labels. WinJUPOS reports them; astrocore's ephemerides already have the pole and
  the rotation.
- **idea (tier 1, effort S): export the best frames cropped and centred** as a smaller SER (also
  solarproc and lunarproc), for stacking in other programs. PIPP does this; planetproc's frame
  extraction and centring already exist.
- **idea (tier 2, effort M): derotation of the video frames before stacking,** so a long capture stacks
  without smear (and an alt-az mount's field rotation is removed the same way), not only a night's
  stacks as today. WinJUPOS derotates videos.
- **idea (tier 2, effort S-M): a WinJUPOS export.** The fitted disc outline, orientation and capture
  time written in WinJUPOS's image-measurement form, so a result can go straight into its maps and the
  JUPOS database. Check the file format's licence and documentation first.
- **Later, for finished features:** a **Mars** reference and more pairs for the others, from other
  cameras and telescopes; colour noise limited the same way as brightness noise, and the sensor's
  sensitivity pattern (flat field), which the sky can't show; the alignment points' bias left out of the
  stack, not only left unsharpened; modelling the seeing for the split's shifts, tried again on captures
  at 100+ frames/s.

## eclipseproc

The 2024-04-08 total eclipse is the real-data check; lunar, annular and partial-only eclipses are
synthetic only so far.

- **more input formats** (#34). CR3, NEF and ARW raws checked on real frames (the reader recognises them); JPEG/TIFF-only sets; FITS from mono astro
  cameras (often with a solar filter).
- **queued: untracked (tripod) sequences.** The Sun drifts across the frame and turns between frames.
- **queued: short lenses and small discs** (the Sun and Moon only tens of pixels across).
- **queued: lunar Earth's-shadow composite** (phases placed so the umbra's outline shows).
- **queued: lunar model-rendered smooth timelapse** (the shadow drawn moving between moments).
- **idea: the timelapse's totality step split further** (`timelapse._totality_frames`, about 160 lines,
  is one large `if`).
- **Later, for finished features:** the rest of its calibration on astrocore (masters per ISO, its own
  calibrator) and its session finding (eclipse-specific).

## Sun and Moon: shared groundwork

- Libration and colongitude seen from a site (geocentric today; up to about a degree different).
- Surface alignment of crops other than the frame's central square.
- The gear check comparing the setup's filter against the image in every tool (solarproc and lunarproc
  do).

## solarproc

The Sun through any solar filter, full disc or close-up, results in `_processed\Sun\<date>\…`. Checked
on synthetic captures only so far.

- **H-alpha and Ca-K** (#36). Separate stretches for the disc and the prominences (a limb mask, the
  prominence layer from the same stack or a second, longer capture), colourised (or not) and an inverted
  view; uneven H-alpha fields (the etalon's sweet spot) corrected with the flats.
- **queued: a finish others can teach**, as planetproc's `fit`: references made from hand-processed
  pairs, one per filter kind.
- **queued: sunspot report.** Groups and spots counted (a relative sunspot number), their heliographic
  positions from P, B0 and L0, and labelled pictures.
- **queued: time-lapse within a session.** Prominences and active regions change in minutes, so short
  stacks in sequence, aligned and animated; across days, the Sun's rotation.
- **Later:** the Moon's disc masked on close-ups too when eclipse frames are processed.

## lunarproc

The Moon, any phase, full disc or close-up, results in `_processed\Moon\<date>\…`. Checked on synthetic
captures only so far.

- **queued: a finish others can teach**, as planetproc's `fit`.
- **queued: labels.** The named features near the terminator from a small bundled catalogue, and an
  optional labelled picture (the report gives the colongitude and libration to place them).
- **queued: earthshine.** Bracketed exposures of a crescent merged (HDR, as eclipseproc's corona), so the
  earthlit part and the sunlit crescent show together.
- **idea: a lunation sequence.** Captures from several nights aligned for libration and shown as the
  phases across a month.
- **idea: planning in astroplan.** When a chosen feature is on the terminator (colongitude), and the best
  libration for limb features.

## astroplan

- **the field-fill rating as a filter** (#28) in the Planner tab ("fits", "needs a
  mosaic: N panels", "too small"), from the existing rating.
- **idea (tier 1, effort S-M): your horizon** (trees, houses). From the shared site file's sites (see
  *The whole suite*): `plan` and `sky` grey out the hours a horizon profile blocks.
- **idea (tier 2, effort M): site conditions: weather, measured sky brightness, Bortle.** (a) A cloud,
  humidity, dew point and seeing forecast in the Planner tab from a free online forecast; optional and
  cached, so offline still works. (b) Sky brightness in magnitudes per square arcsecond, measured from
  plate-solved stacks with the Gaia zero point, logged per site: a Bortle class without a
  light-pollution map. (c) The expected star size for a night from the optics history against the
  forecast.
- **idea (tier 2, effort S-M): highlights calendar.** A look ahead of 30 to 60 days (`astroplan
  highlights`, a view in the Planner tab): close pairs of the Moon and planets, oppositions, greatest
  elongations, bright comets, meteor peaks, each with "Plan this". Satellite passes need orbital
  elements from CelesTrak: optional, later.
- **idea: faint near-Earth asteroids on close passes** (from JPL's close-approach list), which the
  `catalogs.asteroid_max_h` cut leaves out of `sky` today; and comet magnitudes from recent observations
  instead of the published magnitude law.
- **Later, for finished features:** progress by stage with a Cancel button in the Planner's busy bar;
  tonight's Great Red Spot (the map's is older), the planets' moons, and maps for Pluto and the
  asteroids (still a dot).

## AstroProc (the GUI)

- **a results gallery** (#80). Every tool's results in one place: deep-sky, comet, planetary,
  eclipse and planner. Each session shows once (its newest run folder) with a cover picture, and its
  earlier runs are a click away. The cover is the user's choice (kept in AstroProc's settings), else the
  tool's own choice, else a rule for each tool.
  - **idea (tier 1, effort S): each tool names its cover picture** on disk when a run ends, so the
    gallery doesn't have to guess (an interface change; a minor version for each tool).
- **open result files inside the window** (#81): one viewer window with a tab for each file. It has a
  JSON tree, an editable CSV table (review files such as `manifest.csv`, with a backup and read-only while
  a run writes), Markdown and logs, TIFF and FITS with a stretch, and GIF and MP4. It replaces opening
  them in other programs.
- **idea (tier 1, effort S-M): compare view in the results gallery.** Two runs of one target side by
  side, with a before/after slider; builds on the gallery and on presets (see *The whole suite*).
- **idea (effort M): a once-over of the settings screen.** Plain names, one line of help each, the common
  settings first and the rest under "Advanced", presets where several settings are linked.
- **idea (effort S): default setup names from the imaging train.** A setup with no name gets one built
  from its parts (for example "SCT 2000 mm / L-Pro / reducer x0.63 / camera"), updated as parts change
  and editable by hand; a typed name is never overwritten. A rename must update the folder assignments
  with it. **ask:** the order of the parts.
- **idea (tier 1, effort S-M): command console under the log.** A one-line input that understands
  AstroProc and tool commands only (not a general shell), for example `cometproc run --target "C/2020 F3"
  --from stack`. Enter adds the run to the queue, Shift+Enter runs it now, so every typed run goes through
  the queue. The command is parsed into the same `Job` the Run tab builds, from the tools' own `info` and
  `--help`. Also: history, tab-completion, and a few helper commands (`queue`, `continue`, `cancel`,
  `tools`, `help <tool>`). **Not planned:** an embedded general terminal (no terminal widget in PySide6,
  and a shell can start runs the queue doesn't know about).
- **idea (tier 2, effort M): watch folder and unattended runs.** AstroProc watches the folder a capture
  program (N.I.N.A., ASIAIR, SharpCap) writes to, runs the inventory on new frames as they land so bad
  ones show with their reasons by morning, and can run the whole pipeline when frames stop arriving.
- **idea (tier 2, effort M): optional local AI layer.** Off by default. The tools stay deterministic:
  their structured findings are the interface, and a model you already run locally (Ollama, or any
  OpenAI-compatible local server; nothing bundled, nothing sent online) only phrases them, answers "why"
  questions about a run, or turns "warmer stars, darker sky" into `finish.*` settings shown before they
  are applied. Numbers always come from the tools; no step depends on it; tests use a stand-in server.
- **idea (tier 1, effort S): retire gear setups.** A **Retired** tick on a gear setup (and on a camera,
  telescope, filter or accessory) that takes it off the pick lists but keeps it in the gear file: old
  results still name it, and a folder assigned to it still shows it. Automatic matching skips retired
  setups unless a folder is assigned to one or `--gear-setup NAME` names it.
- **idea: greying that depends on a setting.** A setting that does nothing because of another one stays
  usable today: a tool's `info` doesn't say which settings depend on which. A `depends_on` in the
  settings `info` reports would let the Settings tab grey the row with the reason.
- **idea (tier 2, effort L): a finishing view with live edits and finishing templates.** Pick a result,
  change colour, contrast and sharpening with sliders while the picture updates live (from a reduced
  copy of the linear stack, through the same finish code the tool uses), then save the settings as a
  template (a *preset*) and apply it to other results. **Save** writes a full-resolution finish into a
  new stamped folder, the original untouched. **ask:** which edits first, whether the preview must be
  exact, and whether it starts with deep-sky only. For planets the same view could hold RegiStax-style
  wavelet layer sliders over a stack.
- **idea (tier 2, effort S): a notice when a long run ends, and time estimates.** A desktop notification
  when a queued run finishes, pauses for review or fails, and an estimate in the Queue from earlier runs
  of the same tool on similar frame counts.
- **Later, for finished features:** a **Warnings only** filter (or a count-and-jump link) for the log, the
  same bullets for the Results tab's gear warnings and the gear-check pause message; icons for the tabs
  and buttons, a light theme; a search across all documents in the Help tab.

## Clean-up and optimization (whole suite)

What more than one tool needs goes into astrocore, with each tool keeping only what's its own. Each
item is its own pull request, with outputs checked byte for byte before and after
(`dev/compare_runs.py`) where the results should not change.

- **queued: worker counts from measured memory everywhere.** The stacks plan with
  `resources.stack_plan`; calibration and the inventory and stack measure steps still use a rough rule
  that assumes an 8-megapixel camera. Measure them as the stacks were.
- **queued: the rest of a run on large sensors.** With the stacks in bands, the main process's peak is
  the previews (`render.previews`, about 80 bytes per pixel on top of the stack);
  `calibrate.hot_from_lights` (no darks) holds 15 full frames at once. deepskyproc's integration across
  nights and its finish, cometproc's finish and eclipseproc's composites aren't measured on large frames
  yet.
- **idea: one gear-check record format** for both tool families, so AstroProc needs one reader.
- **idea (tier 2, effort M): a small test set from real data.** A few real frames (cropped eclipse raws,
  a cropped planet SER, a handful of deep-sky subs), each checked against saved numbers (star size,
  sharpness, background level) within a tolerance, so a change that passes the synthetic tests but hurts
  real results shows. **ask:** which frames, and where they may be stored.

## Ideas pool

One line each and not yet sorted: none is chosen. When one is picked, move it to its tool's section with
a fuller description (and, when it becomes *queued*, its issue). A few may partly exist already.

**Small (effort S)**

- **keep the computer awake during a run** (#26) (the system's sleep-prevention call),
  so an overnight queue does not stall.
- **idea (tier 1, effort S): resume the queue at the next start** after quitting mid-run (quitting already
  asks first).
- **drag and drop a folder** (#27) onto AstroProc to queue it.
- **recent and favourite folders** (#30) in the Choose… dialog, and recent targets in the Planner.
- **idea (tier 1, effort S): settings search**, changed values in bold, and a per-setting reset to the default.
- **idea (tier 1, effort S): more keyboard help**: a shortcut for Continue, and a shortcut list in the user
  guide (Run, Queue and the tabs have shortcuts).
- **idea (tier 1, effort S): run notes**, a free-text note on a run, kept in `report.json` and shown in Results.
- **idea (tier 1, effort S): keepers**, star a result and filter the Results tab by stars.
- **idea (tier 1, effort S): Copy path** buttons on results and logs, Open folder wherever it is still
  missing, and copying a result picture to the clipboard.
- **idea (tier 1, effort S): a space check before a run**, from the output size of earlier runs.
- **idea (tier 2, effort S): an update notice** when `main` has moved on, with a button that pulls and runs
  setup, and a "What's new" page from the changelogs.
- **idea (tier 1, effort S): an untracked-exposure calculator** in astroplan (the 500 and NPF rules) for the
  gear file's lenses and cameras.
- **idea (tier 2, effort S): a red night mode** for the window, for using the Planner at the telescope.
- **idea (tier 1, effort S-M): a camera clock check**: the EXIF times against the Sun's, Moon's or a planet's
  measured position, warning when the clock is off and offering the offset (`--clock-offset`).
- **idea (tier 1, effort S): a duplicate-run guard**, warning when the same inputs, settings and versions have
  already been run.
- **idea (tier 1, effort S): why a frame was rejected**, on hover over its thumbnail in the contact sheet.
- **idea (tier 1, effort S): export and import one tool's settings** as a file.
- **idea (tier 1, effort S): CPU and memory use** in the status bar during a run.
- **idea (tier 2, effort S): printable shooting plans**, the eclipse and target plans as a one-page checklist or PDF.
- **idea (tier 1, effort S): schema checks for hand-edited JSON**: the gear, site and settings files
  checked field by field, naming the bad entry (a file that won't parse is already reported).
- **idea (tier 1, effort S): a time limit per stage**: a step running far longer than its usual time is
  flagged (or stopped), so a hung run doesn't block the queue.
- **idea (tier 1, effort S): what changed after an update**: the sample library run again and the outputs
  that moved shown, before real data meets the new version.
- **idea (tier 2, effort S-M): a first-run tour**, a short walkthrough in the window for new users.

**Medium (effort M)**

- **idea (tier 2, effort M): a calibration library manager**: master darks, flats and bias with age, ISO,
  temperature and where each was used, stale ones flagged; DSLR darks matched by the EXIF sensor temperature.
- **idea (tier 1, effort S-M): a flats checker**: under- or over-exposed flats against a target level, with
  a suggested exposure.
- **idea (tier 2, effort M): annotated export**: the plate-solved picture with a coordinate grid, compass,
  scale bar and title.
- **idea (tier 2, effort M): an HDR core for deep-sky**: short subs blended into a burnt-out core (M 42's Trapezium).
- **idea (tier 2, effort M): starless and stars-only layers** as extra outputs for editing elsewhere, by
  classic methods (no machine learning).
- **idea (tier 2, effort M): background extraction preview** with sample points to move by hand.
- **idea (tier 1, effort S-M): the same target across years**, results side by side by date.
- **idea (tier 2, effort M): an observing log**: a journal per night built from the runs (targets, gear,
  hours, conditions) and your notes, exportable.
- **idea (tier 1, effort M): focus and temperature trend**: star size against time and the EXIF temperature,
  suggesting how often to refocus.
- **idea (tier 2, effort M): a collimation check** from a defocused star's rings.
- **idea (tier 2, effort S-M): sensor history**: hot-pixel counts per camera over the years.
- **idea (tier 2, effort S-M): a seeing log for planets**: the measured r0 per capture over nights.
- **idea (tier 1, effort S-M): gear suggested from EXIF**: an unknown camera or lens offered as new gear and a setup.
- **idea (tier 2, effort M): a library tidy helper**: folder names that match the naming rules suggested
  with a preview; nothing moves without confirmation.
- **idea (tier 2, effort M): prepare for a trip**: sky images, ephemerides, maps and orbit lists fetched
  ahead, so astroplan works offline, and what needs the network marked.
- **idea (tier 2, effort S-M): an ASTAP star database manager**: the right catalogue for the gear's fields.
- **idea (tier 2, effort M): ISS and satellite transits of the Sun and Moon** in astroplan, from CelesTrak.
- **idea (tier 2, effort M): lunar occultations and conjunction framing** (two bodies in one field) in astroplan.
- **idea (tier 2, effort M): eclipse trip planning**: the path and local times for coming eclipses, beyond `shoot`.
- **idea (tier 1, effort M): pause and resume a running job**, reorder the queue, and start at a set time.
- **idea (tier 1, effort S-M): stage timings per run**, so slow steps are easy to see.
- **idea (tier 2, effort M): a shared cache of intermediate results** (calibrated frames, registrations)
  keyed by their inputs, built from `reuse_earlier_stages`.
- **idea (tier 1, effort S-M): an early check for damaged raw and SER files**, before a long run reaches them.
- **idea (tier 2, effort M): colour-managed output**: embedded ICC profiles (sRGB, Display P3, Adobe RGB) and
  16-bit wide-gamut TIFFs.
- **idea (tier 1, effort S-M): processing history in XMP** in the finished JPEG and TIFF.
- **idea (tier 2, effort S-M): print and wallpaper export**: sized for a print at a chosen DPI with output
  sharpening, and phone and desktop crops.
- **idea (tier 1, effort M): a stage gallery**: a before and after picture for each stage of a run, with a
  line on what it did.
- **idea (tier 2, effort M): accessibility**: colour-blind-safe palettes and screen-reader labels.

**Large (effort L)**

- **idea (tier 3, effort L): a wide-field and nightscape tool**: Milky Way landscapes with the sky and
  foreground stacked apart, star trails and timelapse frames.
- **idea (tier 3, effort M-L): meteor detection** in wide-field sequences (builds on the trail search, `astrocore.trails`).
- **idea (tier 3, effort L): planet maps**: cylindrical maps of Jupiter and Mars from derotated captures, and
  turning globes (from planetproc's derotation).
- **idea (tier 3, effort M-L): science extras**: sunspot tracking across days (the Sun's rotation), lunar
  crater depths from shadow lengths, exoplanet transits, double-star measurement.
- **idea (tier 3, effort L): a spectroscopy tool**: star spectra from a slitless grating, calibrated in
  wavelength, with lines named.
- **idea (tier 3, effort L): GPU acceleration** (CuPy or OpenCL) for stacking and registration, with a benchmark.
- **idea (tier 2, effort L): plugins**: AstroProc finds outside tools that follow the interface spec in a plugins folder.
- **idea (tier 3, effort L): a local web view**: run progress, results and the Planner on a phone over the
  home network, with optional phone alerts (ntfy).
- **idea (tier 3, effort L): translations** of the window and the docs.
- **idea (tier 3, effort L): processing on a second computer**: queue from one, run headless on another.
- **idea (tier 3, effort M): what would my gear capture?** A simulated result in the framing preview, at the
  setup's resolution, seeing and noise.
- **idea (tier 3, effort M-L): workflow files**: plan, process, finish with a template and export, saved and run again.
- **idea (tier 3, effort M): combining data shared by file** from other users of one target, with their gear records.

**Code and project**

- **idea (tier 1, effort S): lock files** (`uv lock`) so every `.venv` can be rebuilt the same.
- **idea (tier 2, effort M): type checking** (pyright or mypy), one tool at a time.
- **idea (tier 2, effort S-M): coverage reports and fuzz tests** of the file readers with damaged files.
- **idea (tier 2, effort M): speed benchmarks** that flag a slower stack or finish.
- **idea (tier 1, effort S): crash capture**: a stack trace saved with the run and shown in AstroProc.
- **idea (tier 2, effort M): screenshot tests of the window**: each tab at a few sizes and UI scales, against
  saved pictures.
- **a docs site** (#33) on GitHub Pages (MkDocs) from the READMEs and the user guide.
- **idea (tier 2, effort S): checksums for downloaded and bundled data** (maps, catalogues).
- **idea (tier 3, effort M): other ways to install** (pip, winget, Flatpak).
- **idea (tier 2, effort M): synthetic nights beyond deep-sky.** `dev/synthetic_night.py` makes deep-sky
  nights for any gear with known answers ([docs/SYNTHETIC-NIGHT.md](docs/SYNTHETIC-NIGHT.md)); the same for
  planet videos, the Sun and Moon, and comets would let contributors test those tools on gear nobody owns.

## Not planned

Outside what the suite is:

- **Capture control**: automatic framing, guiding, focusing, the plan-to-capture handoff, and switching
  from deep-sky to lucky imaging when the seeing changes mid-session. N.I.N.A., PHD2 and ASIAIR do this,
  and it needs live hardware. The suite reads their output instead (FITS headers; see the watch folder in
  *AstroProc*).
- **Meridian-flip clearance simulation**: needs a 3D model of every mount, tripod, tube and cable setup,
  and a wrong answer can damage equipment. It belongs in the capture software.
- **Dew-heater throttling and power-port control**: hardware control. (A static power-budget or
  cooling-time calculator in the Gear tab is possible but of limited use: tier 3, effort S.)
- **Gear maintenance ledger, cable-routing checklists, desiccant reminders**: not image processing.
- **Storage and NAS handoff, field-drive space alerts**: the operating system's sync tools do this.
- **Online sharing of sites and recipes** (a community database): needs hosting, moderation and privacy
  care. Several local sites and exported presets share by file.
- **Phone-camera horizon mapper**: a separate mobile app. The horizon import in *astroplan* takes standard
  horizon files instead.
- **A vision model grading stretches**: the finishes are measured, and planetproc's truth test checks them
  against a known answer; a model's opinion adds nothing testable.
