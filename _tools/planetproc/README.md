# planetproc — automated planetary processing

Hands-off lucky-imaging pipeline for planetary videos and image bursts (Jupiter, Saturn, Mars and
any other planet). Point it at your photo library and it catalogues, calibrates, stacks and
sharpens every capture, and writes a browsable gallery. Originals are never modified and earlier
results are never overwritten.

planetproc follows the shared tool interface (`astro-pipeline-interface.md`), so **AstroProc** runs
it like the other tools: stages, review checkpoint, settings and options all come from the tool.
Your gear (camera, telescope, Barlow, reducer, diagonal) comes from the shared gear file that
AstroProc's **Gear** tab edits, and planetproc checks it against every capture (see *Gear*).

## Setup (Windows, once)

Run `setup.bat` (`setup.command` or `./setup.sh` on macOS and Linux) in the AstroProc folder. It makes
planetproc's own Python environment (`.venv`) and installs `requirements.txt` (numpy,
opencv-python-headless, scipy, Pillow). In AstroProc, **Set up environment…** does the same for this tool alone.

planetproc also needs **astrocore 1.1.5 or newer** next to it in `_tools` (`_tools\astrocore`), for the
stacker and sharpening (`astrocore.lucky`), the shared gear file, JPL Horizons and its worker processes;
what those need is already in planetproc's `requirements.txt`. (`ASTROCORE_PATH` can point elsewhere.)

## Running it

- **AstroProc**: pick planetproc, the library folder, and Run. With *pause at review points* on, it
  stops after the scan so you can check `catalog.csv`, then **Continue**.
- **Command line** (from this folder):

```bat
.venv\Scripts\python.exe -m planetproc run --root D:\Astrophotography --review
.venv\Scripts\python.exe -m planetproc run --root D:\Astrophotography --from process
```

Results: `D:\Astrophotography\_processed\index.html`.

## Stages and the review checkpoint

| stage | what it does | output |
|---|---|---|
| `scan` | finds every planetary capture and calibration file | `_processed\catalog.csv`, `catalog.json` |
| `process` | per capture: darks and flats, planet tracking/crop, frame grading, alignment, stacking, sharpening | `_processed\<Planet>\<date>\<capture>_processed-<date-time>_v<version>\` |

`run --review` pauses after `scan`. In `catalog.csv` you can:

- set **`process`** to `no` for a capture to leave out (it stays out on later runs too);
- correct its **`planet`** (sets white balance and rotation limit);
- see **`results`** (how many finished runs it has) and **`latest`** (the newest result folder).

Then continue with `run --from process` (the pause message gives the exact command). Later scans
keep these edits.

## Gear

The gear file (`_tools\astro_gear.json`, or the file in `ASTRO_GEAR`, which AstroProc sets) is the
**only** source of pixel size, focal length and mirroring; planetproc has no settings of its own for
them. Set it up in AstroProc's **Gear** tab: your cameras (e.g. ZWO ASI462MC), telescopes, Barlows and
reducers, and setups built from them, e.g. *SCT 2000 + ASI462MC + Barlow 2x*.

- `--gear-setup NAME` uses that setup for every capture. `auto` (the default) picks per capture: a
  setup assigned to the capture's folder (or a folder above it) in the Gear tab, else — for image
  bursts with an EXIF focal length — the lens setup with that focal length, else the camera's
  **default** setup. Planetary videos have no EXIF focal length. When the camera has several
  telescope setups (no Barlow, 2x, 3x) and **none is locked** or assigned to the
  folder, the planet's measured size chooses (0.9.19): the nearest setup within 35 % (a Barlow's power depends on its spacing, a Maksutov's focal length on
  its focus), recorded as *camera, then the image scale* with the runner-up in `scale_pick`; two
  that fit about equally take the nearest, a disc that can't be measured takes the first setup
  listed in the Gear tab (both said in the log and in `scale_pick`), and none that fits holds
  it, listing the setups. A locked setup (the Gear tab's *Lock to this camera*, called the camera's default before 0.9.21), a folder
  assignment and `--gear-setup` are never overruled (since 0.9.20; from 0.9.2 to 0.9.19 the scale could
  replace a ticked default): when the planet doesn't fit the locked setup the capture is held, and the
  message says to unlock it to let the scale choose.
- **Gear check.** Two things are compared, and a capture that disagrees is held back (nothing is
  written for it) and the run **pauses** (exit 3) even without `--review`:
  1. after the scan, the capture's camera (SER/AVI header, SharpCap `CameraSettings.txt`, EXIF)
     with the setup's camera; a burst's EXIF lens focal length with a lens setup's; in `auto`, a
     capture no setup matches (a phone, or a camera not in the gear file);
  2. after the frames are extracted, the planet's disc in pixels with the size the setup's image
     scale gives for the planet's angular diameter that night (JPL Horizons, cached in
     `_processed\_calibration\planetproc\horizons`; a built-in ephemeris when offline). Jupiter,
     Mars and the others: the equatorial diameter, from a fit of a limb-darkened disc blurred by
     the seeing to the best frames (so a small, soft Mars isn't over-measured); Saturn: the ring
     span (the polar extent when the rings are nearly edge-on). Overexposed discs aren't measured. More than 10 % off pauses with the effective focal length the
     measurement implies, e.g. *about 2500 mm, not 1250 mm (a Barlow missing from the setup?)*.
  The pause message ends with the command that continues: `--from process`, the `--gear-setup`
  used and `--gear-confirmed`. AstroProc's **Continue** runs it. Captures that finished in the
  paused run are not processed again. Or fix the gear and run again.
- With **no gear file or no setups**, planetproc carries on as before (pixel size from the built-in
  camera list), says so, and still records the measured image scale; it doesn't pause.
- The check is recorded in each result's `session.json` and `report.json` (`"gear"`: setup, how it
  was matched, pixel size, focal length, expected and measured image scale, planet diameter and
  ephemeris, implied focal length, mismatches, confirmed) and in `catalog.csv` (`gear_setup`,
  `gear_check`).
- A setup that mirrors the image (a star diagonal, or marked mirrored) is flipped back.
- The `file` command takes `--gear-setup` too; it records the check and warns, but never pauses.

Settings files from planetproc 0.2 may still give cameras a `pixel_um`: it is ignored, with one
warning ("settings no longer used: the gear comes only from AstroProc's Gear tab").

## Every run in its own folder; nothing is overwritten

- Each run of a capture writes a new folder stamped with the processing date/time and the
  version, the first run too: `<capture>_processed-<YYYYMMDD-HHMM>_v<version>`. A plain
  `<capture>` folder holds a result from before 0.4 and counts as the oldest run.
  `--out DIR` writes the first run to `DIR` as named.
- By default every run processes all the selected captures, each into a new stamped folder
  (like the other tools); earlier results are kept. With many captures that takes a while:
  pick some with `--planet`, `--match` or `--kind`, or add **`--skip-done`** to leave out
  captures that already have a result (the default before 0.5). `--reprocess`, which asked for
  this before 0.5, is still accepted.
- `--overwrite`: write into the capture's newest result folder instead.
- A folder is never written over: an unfinished run's leftover files (no `report.json`) stay as
  they are and the next run makes a new folder; only an empty folder is used again.
- Each result folder has `session.json`: source, date, planet, tool version, stages run, what was
  reused (catalogue, calibration masters) and the settings that differed from the defaults.
- `index.html` shows each capture once (its newest result) with links to the earlier runs;
  `catalog.csv` counts them.

## Commands

| command | what it does |
|---|---|
| `info` | describe the tool as JSON (stages, review points, settings) — used by AstroProc |
| `init-config FILE` | write every setting with its default (edit, then pass with `--config`) |
| `scan --root DIR` | stage 1: catalogue |
| `process --root DIR` | stage 2: process (scans first if there is no catalogue yet) |
| `run --root DIR` | both stages; `--review` pauses after the scan, `--from process` resumes |
| `list --root DIR` | what a run would process (planets, date folders, captures, newest results), for `--only`; writes nothing |
| `file FILE [FILE ...]` | one capture (or several images as one burst); output in `planetproc_<name>` next to it |
| `post FILE --planet NAME` | automatic sharpening/colour for an existing stack (e.g. AutoStakkert output) |

Shared options (run and stages): `--root DIR` (the library, or a planet folder inside it),
`--out DIR` (results folder for a single capture), `--output-dir DIR`, `--config FILE`,
`--json`, `--workers N`, `--set SECTION.KEY=VALUE` (repeatable), `--skip-done`, `--overwrite`,
`--gear-setup SETUP` (default `auto`), `--gear-confirmed`.

Filters: `--planet NAME` (repeatable), `--kind ser|avi|mp4|mov|burst` (repeatable),
`--match TEXT`, `--limit N`, `--only ID` (repeatable: a planet, a date folder such as
`Jupiter/2025-01-10`, or a capture id; a capture named exactly is processed even if
`catalog.csv` says `process = no`). `planetproc list --root DIR` shows every planet, date folder
and capture with its newest result; AstroProc's **Choose…** does this with tick boxes. Processing: `--backend builtin|autostakkert`,
`--sharpen auto|none`, `--strength X`, `--drizzle auto|1|1.5|2`,
`--keep SHARE|auto` (0.5, 50 or 50%), `--keep-work`.

Exit codes: 0 ok · 1 nothing to process · 2 bad arguments or config (or astrocore missing) ·
3 paused for review or by the gear check · 4 a capture failed.

### Events (`--json`)

One JSON object per line on stdout (human text goes to stderr): `run_start`, then `scan`'s
`stage_start` / `progress` / `stage_done`, then per capture `session_start` → `stage_start`
(`process`) → `progress` … → `stage_done` (with `outputs.images`: final.png, preview.jpg,
quality.png) → `capture_done` → `session_done`; `review_needed`, `run_done`, `error`, `message`.
`session` is the capture id, e.g. `Jupiter/2025-01-10/2025-01-10-0300_0_`. A capture held back by
the gear check ends with `capture_done` status `gear_check` and `session_done` status `paused`;
`stage_done.summary` carries `gear_setup` and `gear_check`.

## Settings

`init-config planetproc.json` writes them all; `planetproc.example.json` is a copy. Sections:
`general` (library, output folder, planet names, skipped folders (plus any folder starting with `_`), workers, review), `burst`,
`detect`, `calibration`, `stack`, `post`, `autostakkert`, and two open sections whose keys are
names: `cameras` (how to recognise a camera and the colour pattern of raw AVIs that don't say:
`{"match": [...], "bayer": "RGGB"}`; its pixel size is in the gear file) and `planets`
(`rotation_period_h`, `wb_target`). `general.use_horizons` (default true) asks JPL Horizons for the
planets' sizes; false uses the built-in ephemeris only. Unknown keys are errors; keys starting with `_` are
comments. Config files from planetproc 0.1 (top-level `root`, `targets` …) still load.

## Sharpening and colour: steered by hand-made results

The finish is made to look like pictures someone made by hand. Those pictures are a **reference**;
the built-in one is four Jupiter captures processed by hand with AutoStakkert + RegiStax 6 (a 90 mm
Maksutov and a colour planetary camera). You can make your own (below).

### What a hand-made result amounts to

Comparing each unsharpened stack with its RegiStax result showed that the hand processing is one
linear filter plus a black point. Every spatial frequency `f` (cycles per pixel) is multiplied by

    T(f) = (1 + s · (2π·σ·f)²) · exp(−(f·σ / c)²)

with σ the blur of the stack (measured on its limb): detail about 1.3 σ across is boosted about ten
times, larger scales are left alone, anything finer than the blur let through is removed. Colour
(each channel minus the brightness) is filtered the same way, a little more strongly, which is where
the orange belts and bluish-white zones come from. Then a share of the disc's brightness is taken
off everything (the black point: the limb darkens, belts gain contrast) and the stretch is linear.
A reference stores `s` (strength), `c` (cut), the colour strength, the black point, the disc's
colour and its brightness.

### The per-capture fit

A reference also stores what its pictures **look** like, in numbers that do not depend on the
capture: the contrast of fine structure relative to the belts' own contrast, and the belts'
contrast, with scales in fractions of the disc's diameter (`look.py`). The four reference Jupiters
agree in these to within a few per cent, although each stack needed different settings to get there.

So each capture of the reference's planet is fitted on its own: planetproc solves for the strength
with which *this* stack reaches the reference's fine-to-coarse contrast, and for the black point
with which its belts reach the reference's contrast. A blurrier stack gets more, a stack that is
already crisp (or noisy: noise counts as fine structure) gets less. `post.adapt` says how far to go
from the reference's own values towards the solved ones (default 0.5; 0 = off, 1 = fully), and the
strength never leaves 0.5 to 1.6 times the reference's. `report.json` records it under `post.fit`
(target, what the stack had, what was reached, the strength solved and used).

How well it works, measured on the four reference pairs as the difference from the hand-made
picture in per cent of its contrast (no scaling allowed):

| | all four in the reference | each left out in turn |
|---|---|---|
| the reference's values alone | 36 % | 44 % |
| with the per-capture fit at 0.5 | 34 % | 41 % |
| with the per-capture fit at 1 | 33 % | 40 % |

(planetproc 0.6 and the first 0.7 filter: 38 %; each pair's own best fit: 17 to 28 %.) The fit
helps a little and never hurt on average; four pictures from one telescope are a thin guide, which
is why the default goes half way.

**Saturn** has a reference of its own since 0.8.2: one pair, a hand-made AutoStakkert + RegiStax
result of a phone video through the same telescope, fitted to 10 % of the
result's contrast (24 % unfitted). Made from a lossy capture, it is used as it is on phone and other
compressed captures (no quarter-strength rule) and as it is on raw ones. Its black point (0.45 in
the hand result) is held to Saturn's `max_black` (0.2), which keeps the rings of fainter
captures. Mars and the other planets still get Jupiter's values.

Limits of the fit: it applies to the reference's planet only (other planets get the reference's
values as they are: their markings differ, so the numbers do not carry over); the look carries the
resolution of the telescope the reference was made with; a disc under 36 px cannot be measured.

### Kept away from the artefacts

* **Noise limit.** The boost is scaled, per frequency, by how far the disc's signal stands above the
  noise there (noise from the two half-stacks). A noisy stack is sharpened less instead of turning
  grainy.
* **Grain limit.** That noise image misses noise both half-stacks share (the sensor's fixed pattern
  on a planet that hardly moved), so for the reference's planet the finished picture's grain is also
  measured directly (`grain` in `look.py`: contrast finer than the telescope resolves, against the
  belts') and held to 1.25 times the reference's, by tightening the noise limit and, if that is not
  enough, lowering the filter's cut-off. `report.json` shows it under `post.grain`.
* **No halo outside the limb, no coloured rim.** Outside the limb the result is held within the
  values the stack has nearby, and the colour boost fades out at the limb. (Inside the limb a
  slight bright rim remains, as in the hand results.)
* **Phone video and other lossy sources** get a quarter of the sharpening and are never sharpened
  more than the reference (compression leaves edges that ring), and a flat-topped, **overexposed**
  disc a third.

### Your own reference: `planetproc fit`

    planetproc fit STACK RESULT --planet Jupiter [--name "C8, ASI462, by hand"] [--out FILE] [--lossy]

`STACK` is an unsharpened stack and `RESULT` the picture you made of it by hand, at the same scale
and orientation (a crop is fine; not resized, rotated or mirrored). planetproc finds, by a bounded
search on the pixels, the strength, cut, colour strength and black point with which its own finish
comes closest to your picture, measures your picture's look, colour and brightness, and writes
`planetproc_reference_<planet>.json` next to the result. Run it again with another pair and that
pair is added and the reference averaged. It reports how close it got; a warning says when your
picture was made in a way the finish cannot follow.

Use a reference with `--set post.reference=FILE`, or `"reference"` under `"post"` in a settings
file. `post.reference`: `auto` (the built-in one), a file, or `none` (the plain filter, no fit).

### Settings

`post.reference`, `post.adapt` (above); `post.sharpen_strength` (`--strength`; 1 = like the
reference), `post.denoise` (how strict the noise limit is), `post.saturation`,
`post.white_balance` (`planet`: the disc's median colour set to the planet's true colour, from
its published albedos (Mallama et al. 2017) at a colour camera's blue, green and red, as in the
faithful finish (0.9.7; `planets.<name>.wb_target` for a planet not in that table); `reference`: the
reference's, from the hand results, as before 0.9.7; `gray`; `none`), `post.gamma` (1 = linear),
`post.sharpen` (`auto` or `none`).

`planetproc post <stack> --planet Jupiter` finishes an existing stack without stacking again. A
planetproc result's own `stack_linear.tif` is finished as the run did: with the `noise_linear.tif`,
image scale and planet beside it (0.8.3 on; `--planet` can be left out). Another stack (an
AutoStakkert TIF) has no noise image, so the noise limit only sees noise up to the finest scales;
lower `--strength` if it comes out grainy.

## The faithful finish (`post.style` = `faithful`)

An alternative to the reference style: the most the data supports, measured, with no taste added,
for you to adjust afterwards (contrast, black point, colour). Set it with
`--set post.style=faithful` or in AstroProc's settings; `planetproc post` on a result's
`stack_linear.tif` (0.8.3 on, with its noise image) finishes an earlier run again this way.

It is built from four measurements (`faithful.py`):

- **Noise at each scale and place**, from the half-stacks' difference (`noise_linear.tif`), with the
  sensor's fixed pattern added (0.9.1: measured from the sky around the planet, as both half-stacks
  hold it alike) and raised by any other noise both halves share (measured where the telescope
  resolves nothing). Restoration stops where
  the noise wins (a Wiener filter, weighed band by band where the noise is: bright zones keep
  their detail, dark belts are smoothed), easing off where the noise is twice the signal. The
  restoration goes to the telescope's own diffraction-limited response, not beyond it.
- **The telescope's resolution limit**: the aperture (from the gear setup) and the measured image
  scale give the diffraction cut-off; nothing finer is restored. The report gives the finest detail
  the data support beside it, in arcseconds.
- **The blur**, by planet:
  - Jupiter, Saturn (globe), Uranus and Neptune: how far the stack falls below the planet's own
    balance of detail across scales (the capture's own year's when there is one within a year),
    measured on Hubble's OPAL maps (Jupiter 2016-2025, Saturn
    2018-2025, Uranus 2015-2025, Neptune 2016-2025; each year drawn as seen from Earth at 12 central
    meridians, limb darkening put back). Years differ by up to about 2x at fine scales, so the
    restoration's strength there is uncertain by about that much.
  - Saturn first from its limb (`limbfit.py`): a limb-darkened, flattened globe, blurred, fitted where
    the rings leave the limb clear; its rings and globe edge are sharp, known edges. With the rings
    nearly edge-on (tilt under 4 degrees) it takes the OPAL balance instead.
  - Mars: its balance from its albedo map (MGS TES, USGS), as it has a phase (the terminator is no
    edge to fit).
  - Venus and Mercury: none can be measured (no detail in visible light, a phase, small and low):
    the noise is suppressed but nothing is restored.
- **Each colour on its own**: its own diffraction limit and the smear the atmosphere's dispersion
  leaves inside it, undone along its direction (none with a corrector). Each colour's own blur
  (`post.FAITHFUL_CHANNEL_BLUR`) is off: the truth test (below) showed it adds error, as a colour's
  balance of detail differs from the brightness's.
- **The planet's colour**: its published albedos (Mallama et al. 2017) at the middle of a colour
  camera's blue, green and red set the disc's colour, as in sunlight.

Also: the glow the atmosphere scatters around the planet (measured in the sky beyond the limb) is
taken out of the sky and the disc (`report.json`: `faithful.halo.share`); the brightness is linear,
the planet's brightest just below white, with no black point. Discs too small to measure are left as
stacked.

What it does not do: guess. A capture whose noise the half-stacks miss (fixed-pattern noise when the
planet barely moves) comes out grainy; the reference style's grain limit isn't
applied here.

The curves are remade with `tools/opal_maps.py` (downloads the OPAL maps, about 750 MB, and bins
them) and `tools/opal_balance.py` (draws the planets and measures them; Mars's albedo map is fetched
by it). This work used data acquired from the NASA/ESA HST Space Telescope, associated with OPAL
program (PI: Simon, GO13937), and archived by the Space Telescope Science Institute, which is
operated by the Association of Universities for Research in Astronomy, Inc., under NASA contract
NAS 5-26555. All maps are available at http://dx.doi.org/10.17909/T9G593. Mars: MGS TES bolometric
albedo map, USGS Astrogeology Science Center.

### The truth test: the finishes against a known answer

`tools/truth_test.py` films a planet whose every detail is known: drawn from its OPAL maps as the
camera would see it, through a simulated telescope (aperture, central obstruction, each colour's
diffraction) and atmosphere (Kolmogorov seeing that varies frame to frame, image motion, the disc
warping), onto a Bayer sensor with photon and read noise, written as a SER video. It runs through
extraction, stacking (global alignment and alignment points) and both finishes, and compares each
result ring by ring of spatial frequency with the answer (the planet through a perfect telescope of
that aperture): how much of the answer's detail it holds (transfer) and how much else (error).

    python tools/truth_test.py <OPAL maps folder> --year 2022 --disc-px 70 --arcsec-px 0.70 --r0 0.015 --peak-e 150

The seeing differs across the disc (0.9.8): half the turbulence at the ground, half in a layer
1.5 km up (`--layer-km`), which each part of the disc sees through a different patch, so one part is
sharp while another is blurred and each moves on its own, as through real seeing. `--r0` 0.015 m and
`--peak-e` 150 make stacks like a real capture of an average night (same detail and signal-to-noise
per scale); 0.025 and 400 a good night. `--layer-km 0` puts the whole disc through one phase screen, as
the 0.9.5 results below were made (with `--r0 0.011 --warp 0.4`). `--align` takes global, points and
split (alignment points with `stack.split_alignment`). Rings beyond the telescope's cut-off hold nothing of the
answer, so their error there means nothing. What it found (0.9.5, Jupiter, five views, two nights'
seeing, both alignments, against 0.9.4):
- the faithful finish holds 60-85 % of the answer's detail at 8-20 px (the stack 40-70 %), 0.9.4
  60-140 %: it read the Hubble curve at the half-brightness extent, 14 % smaller than the disc
  (limb darkening), and restored the 6-10 px scales up to 1.4x too far. Fixed (`faithful.true_diameter`);
  error at 6-10 px fell from 0.08-0.24 to 0.03 on a good night;
- each colour's own blur added error everywhere (now off); the local Wiener and where restoration
  eases off are about right (other settings were no better);
- the reference style exaggerates 10-20 px detail 1.5-1.8x and sets its own black point: a look, not
  the answer, as meant;
- alignment points: as good as global alignment at 70 px, but in a case at 80 px (0.55"/px) they
  left a fine mottling in both half-stacks alike, which the noise image missed and the faithful
  finish sharpened: texture that is not on the planet. Found and fixed in 0.9.6 (the noise floor,
  under "Align & stack").

### The truth test calibrated to a capture

`tools/truth_calibrate.py` (0.9.9) makes the truth test look like one real capture and asks it how
to stack that capture. The capture is stacked with the split (raw Bayer frames only), which
measures every shift twice on independent light: from it the shift noise of the disc and of the
alignment points, the points' own motion, the stack's blur against the planet's Hubble curve at
0.07 and 0.11 cycles/px and its signal-to-noise per frame. Captures like it (the same disc, image
scale, planet and year) are simulated over a grid of r0, the light per frame and the turbulence's
share at the ground, measured the same way, and the nearest is the match; there, with three seeds
and the capture's frame count, global alignment, alignment points and the split each go through
the faithful finish against the answer.

    python tools/truth_calibrate.py measure <capture.ser> --planet Jupiter --time 2025-01-10T03:00 --out m.json
    python tools/truth_calibrate.py <OPAL maps folder> m.json --out <folder>

(the first where the capture is, the second anywhere; or both at once with the capture in place
of m.json). About an hour on two cores. On two real captures:

| capture | match | global | alignment points | split |
|---|---|---|---|---|
| A (70 px, 0.70"/px) | r0 13 mm, 400 e-, 85 % at the ground | 0.234 | 0.227 (-0.007 +- 0.006) | 0.241 |
| B (73 px, 0.51"/px) | r0 15 mm, 400 e-, 85 % at the ground | 0.213 | 0.207 (-0.006 +- 0.003) | 0.229 |

(detail error at 4-20 px, mean of three seeds; in brackets against global, seed by seed). The
seeing on those nights was mostly at the ground: the points barely move on their own (0.02 px rms,
against 0.03 px with half of it 1.5 km up), but the sharpness still differs from point to point, so
their choice of frames, point by point, wins a little. The split's half-light shifts cost more than
that.

## Combined results: a night's captures stacked together

When a night has two or more captures of the same planet taken minutes apart with the same camera
and image scale, planetproc also stacks their frames together, as if they were one long capture,
and writes the result beside the captures' own:

    _processed\Jupiter\2025-01-10\combined_0255-0305_processed-<stamp>_v<version>\

(`combined_<first start>-<last start>`, UTC.) The best frames are chosen across all the captures
(each capture's grades are divided by its own median first, so a noisier or brighter capture
isn't favoured), aligned to one reference and stacked; each frame keeps its own capture's dark.
More frames means less noise, so the combined picture is the least grainy one of the night.

- **The planet's rotation** limits it: Jupiter's features near the centre of the disc move about
  0.2-0.3" a minute. The frames used come from a window short enough that the centre of the
  disc moves by no more than `combine.max_rotation_blur` (0.5) times the blur measured in the
  captures' stacks; the window with the best frames is used. For a 90 mm telescope on Jupiter
  that is 3-5 minutes; captures further apart are combined by derotation (below).
- **Left out**: overexposed captures (nothing to add), captures at another image scale (a Barlow:
  the planet more than 4 % larger), frames of another colour pattern or bit depth, captures that
  start more than 20 minutes after the one before. The log says which and why.
- When all the frames chosen come from one capture, no combined result is written (that
  capture's own result is it).
- `report.json` has `combined`: each capture's id, its frames and how many were used, and the
  rotation window allowed. `index.html` shows the combined result as a card of its own.
- Only captures processed in the same run are combined (with `--skip-done`, or `--only` naming one
  capture, there is nothing to combine). Turn it off with `--set combine.enabled=false`.

### Across image scales: no Barlow, 2x, 3x

A Barlow changes the image scale, so its frames can't be pooled with the others; their stacks can.
When a night's stacks of a planet come at two or more image scales, planetproc also writes one result
that combines them, beside the others:

    _processed\Jupiter\2025-01-10\combined_0255-0310_scales_processed-<stamp>_v<version>\

- **The stacks**: each capture's, with a one-scale combined result (above) in place of the captures
  it pooled. Overexposed captures are left out; colour and mono stacks are not mixed. Captures more
  than 20 minutes after the one before start a new group, whatever the camera.
- **One grid**: the finest image scale is the target (its least noisy stack). Each other stack is
  resampled to it by the ratio of the planet's measured disc sizes, about the disc's centre, then lined
  up by a small rotation and shift, and scaled to its brightness (each colour, compared after both are
  blurred to the softer stack's detail).
- **Detail size by detail size**: each spatial frequency of the result is a weighted mean of the
  stacks', each weighted by its own signal over its noise there (measured from the stack and its noise
  image), and nothing finer than a stack's own pixels held. So the fine detail comes from the Barlow
  stacks that have it, and the coarser stacks lower the noise at the sizes they share. The noise images
  are combined the same way, so the finish treats the result like any stack. The shared method is
  astrocore's `scales`.
- **The planet's rotation**: a stack taken minutes from the target's has its details moved; that
  counts against it as a blur (its fine detail weighs less the further they moved), and stacks whose
  details moved more than `combine.scales_max_rotation_blur` (3) times the target's blur, at the disc's
  centre, are left out. The derotated result (below) uses them.
- `report.json` has `combined_scales`: the target, and for each stack its disc size, resampling
  factor, the turn and brightness factor that lined it up, how far the planet turned since the target
  and its mean weight at coarse and at fine detail (`share_coarse`, `share_fine`). Turn it off with
  `--set combine.across_scales=false`.

## Derotation and the rotation timelapse

A planet turns while you photograph it (Jupiter 36 degrees an hour, Saturn 34, Mars 15), so the
combined results above only use stacks a few minutes apart. Derotation (as WinJUPOS does it) moves
each stack's details back to where they were at one time, so a whole night's stacks combine:

    _processed\Jupiter\2025-01-10\combined_0255-0350_derotated_processed-<stamp>_v<version>\
        final.png ...           the night's stacks derotated to one time and combined
        timelapse.gif           the planet turning (frame_NNN.png in timelapse\)

- **The stacks**: as for the result across image scales (each capture's, a one-scale combined
  result in place of its captures, every image scale), within `derotate.max_turn_deg` (30 degrees:
  Jupiter 50 minutes, Mars 2 hours) of the target's time. The target is the finest image scale's stack
  nearest the middle of the night; the result is the planet at its time.
- **The globe**: every point of the disc is a point on the planet's globe (its flattening, and the
  tilt of its axis towards us from the ephemeris), turned about the axis by the rotation between the
  stack's time and the target's (`planets.<name>.rotation_period_h`; Jupiter's System II), and looked
  up where it was. The limb darkening (fitted to the target, mu^k) is moved back with it, so the disc's
  brightness stays where it belongs. Outside the globe (the sky, Saturn's rings beyond it) nothing
  moves. Any planet with a rotation period works: Jupiter, Saturn and Mars in practice.
- **The axis's direction** in the picture: on a flattened planet (Jupiter, Saturn's rings) the outline
  gives its line, and the stacks say which end is north; on a round one (Mars) the stacks alone: the
  direction that lines their derotated details up best on the target. When no direction does better
  than leaving the stacks as they are (a featureless disc), no derotated result is written and the log
  says why.
- **Combining**: each stack is aligned once more after derotating (a small turn and shift), matched
  in brightness, and combined detail size by detail size like the result across image scales. Near
  its own limb (and beyond it, where the far side has turned into view) a stack has nothing; there the
  others' mean fills in. What derotation leaves of a turn counts as a tenth of it (`derotate.residual`),
  as a blur against that stack's fine detail.
- **The timelapse**: a frame every `derotate.timelapse_step_deg` (3) degrees from the first stack's
  time to the last (at most `timelapse_max_frames`, 60), each the stacks within 30 degrees of it
  derotated to its time and combined, all finished with the derotated result's own finish (so they don't
  flicker) and cropped alike, at `timelapse_fps` (8) frames a second.
- **When**: when a planet's night has two or more stacks further apart than the other combined
  results allow (one turned more than `derotate.min_turn_blur`, 1, blurs at the disc's centre). Off
  with `--set derotate.enabled=false`; no timelapse with `--set derotate.timelapse=false`.
- `report.json` has `derotated` (the target and its time, the axis's direction and how well it fitted,
  its tilt, the limb darkening, and each stack's turn and weights) and `timelapse` (frames, the turn
  between them). `index.html` links the timelapse from the result's card.

## What it handles

* **SER** (SharpCap/FireCapture, mono/Bayer/RGB, 8/16-bit, per-frame timestamps)
* **Raw AVI** (SharpCap RAW8 Y800/pal8 — read directly, Bayer mosaic preserved)
* **Compressed video** (phone/DSLR MP4/MOV via FFmpeg in OpenCV)
* **Still bursts** (JPG/PNG/TIF taken seconds apart are grouped into one capture)
* Planet from folder/file name; date from the folder names (else the capture time); camera from
  the SER header, SharpCap `CameraSettings.txt`, or EXIF (`camera_model` in the catalogue is the
  name the gear file is matched with).
* PIPP/AutoStakkert/RegiStax outputs and duplicate AVI transcodes are ignored automatically.

## Pipeline (per capture)

1. **Calibrate** — master dark (same camera, gain, exposure ±15%) or bias from `Cameras\…`,
   cached in `_processed\_calibration`. Hot-pixel map from the dark, or from a temporal median of
   the lights when no dark matches. A **flat** (since 0.9.18) of the same camera, frame size and
   session (a `flats` folder, or SharpCap's FrameType=Flat; `calibration.flat_max_days` allows another
   session), less its flat-dark or bias, divides every frame of a raw capture (SER, raw AVI, camera
   raw, FITS); `report.json` says which (`flat`). Off with `calibration.use_flats: false`. A planet
   usually moves enough on the sensor that dust averages out; a flat matters with good tracking and at
   long focal ratios. The calibration is astrocore's (`astrocore.lucky.calib`), shared with solarproc
   and lunarproc. **Calibration check** (since 0.9.26, astrocore's `calcheck`): the flat's own dust
   spots, named by where they are ("top-left"), and its session go into `report.json`'s `flat.check`;
   a flat from another session that carries dust is a warning, since dust moves when the camera
   comes off. A planet's video gives no sky to check the flat against, so only the flat is checked.
2. **Extract** — detect the planet in every frame, keep a centred crop (Bayer phase preserved) in a
   temp file, grade each frame by normalised gradient energy, measure clipping.
3. **Rotation limit** — from the planet's rotation period, disc size and frame timestamps, frames
   are restricted to the window where rotation smear stays under 0.8 px.
4. **Align & stack** — reference from the best frames; sub-pixel registration (upsampled-DFT
   cross-correlation, ~0.03 px); for discs of 60 px and more (0.9.4; was 90) a grid of alignment points with
   per-point frame ranking and a smooth warp field. Each point keeps a share of the frames
   (`stack.keep_fraction`, 0.9.10): automatically 25-50 % by the frame count, raised to 50 % when the
   seeing was even through the capture (the frames' grades spread little: their 90th percentile
   within 12 % of their 10th, as on typical raw videos; 25-35 % again by 16 %), or a share or
   percentage you set (0.6, 60 or "60%"; `--keep 60`). The report gives `keep_fraction`, `keep_how`
   and `grade_spread`. The stack is at the camera's own resolution;
   Bayer drizzle (×1.5 or ×2, `stack.drizzle`) is a setting, no longer automatic since 0.8.1: the
   finish's sharpening, fitted to stacks at the camera's resolution, brought out mottling at ×1.5.
   Two independent half-stacks give a noise image of the result. With alignment points that image
   gets a floor (0.9.6): each frame's shift at a point is measured on its own noisy patch, so noise
   that happens to look like the reference's detail is moved onto it, alike in every frame and so in
   both half-stacks (the "Einstein from noise" effect of cryo-electron microscopy). Their difference
   misses it; on simulated captures (the truth test, with each frame's noise-free twin stacked the
   same way) the stack's true noise at 3-6 px was up to 2.6x the estimate, and the faithful finish
   sharpened it into a mottling. The same frames are also stacked aligned whole (their shift
   measured on the whole disc: far less of it), and the noise image is raised, scale by scale on
   the disc, to at least that stack's half-difference (`stack.noise_floor_gain` in the report:
   about 1.2 there). Measuring the points' shifts differently (no whitening, smoothed patches, a
   signal-to-noise weighting, shrunk shifts) helped in one capture and hurt in another.
   `stack.split_alignment` (0.9.8, off by default) removes the bias at its source on Bayer frames:
   the 2x2 blocks are split like a chessboard and each half is stacked with the shifts (the whole
   disc's and each point's) and the choice of frames measured on the other half, so no frame's noise
   moves itself. The noise image is then honest (in the truth test the stack's true noise matched it
   within 0.83-1.10 at every scale from 3 to 7 px, against up to 2.6x without), but the shifts,
   measured on half the light, are less precise: the stack is a little softer and the faithful
   finish's error 0.01-0.03 higher than with the noise floor (5 simulated captures). Placing each
   Bayer sample on its own (as the split must) costs nothing; the half-light shifts do. With the
   split the report also gives how far the seeing moved the disc and each point against the
   measurement's noise (`stack.split_shrink`): on a real capture the points moved only 0.04 px rms
   on their own, less than the 0.06 px noise of one half's measurement, and frame to frame almost
   independently at 19 frames/s, so no model of the seeing won the precision back. The split needs
   raw Bayer frames (SER or raw AVI); colour AVIs debayered by the capture software can't use it.
5. **Post** — background, RGB channel alignment (atmospheric dispersion; checked against the
   colour discs' centres), white balance, the reference's sharpening fitted to this capture, with
   its noise limit (see *Sharpening and colour* above), black point, linear stretch.

Per capture: `final.png`, `final.tif` (16-bit), `stack_linear.tif` (unsharpened, for your own
processing / WinJUPOS), `noise_linear.tif` (the half-stacks' difference in the same units, 32-bit
float: the noise the finish measures), `preview.jpg` (best frame | stack | final), `quality.png`, `report.json`
(every number and decision), `session.json`, `session_health.md` / `.json` and `capture_advice.md` / `.json`.

**Session health report** (since 0.9.27, astrocore 0.44's `health`, as in every tool): what
happened during the capture, as a timeline in m:ss from its first frame, from each frame's grade,
brightness, position in the frame and whether the planet was found: *cloud passing* (the planet
dimming 30 % or more for a stretch), frames where the planet was *lost*, the *seeing* worsening
for a while (the grades 25 % down) or *changing steadily* through the capture, the planet
*drifting* a tenth of the frame or more (tracking, polar alignment), and *jumps* (the mount
nudged). In `session_health.md`, `session_health.json` and `report.json`'s `session_health`, and
the log. It only reports. Not yet for combined results.

**Capture advice** (since 0.9.28, astrocore 0.46's `advisor`, as in every tool): what to change
next time, in `capture_advice.md`, `capture_advice.json`, `report.json`'s `capture_advice` and
the log:

- *the image scale*: the effective f-ratio (the gear setup's focal length, or the one the disc
  measured, over the optic's aperture) against the pixel size. 3 to 5 times the pixel size in
  micrometres samples best: f/11 to f/19 for 3.75 um pixels, so a 90 mm Maksutov's own f/14 is well
  matched and a 2x Barlow (f/28) is oversampled ("about 0.55x the focal length does as well: a
  weaker Barlow, or none"). When the stack's own blur spans more than 6 px, the seeing set the
  detail that night, and it says what f-ratio would have held the same detail with brighter
  frames. Needs the optic's aperture in the Gear tab;
- *exposure*: more than 1 % of the disc clipped, the planet low on the histogram (under 25 % of
  full scale; judged for 8-bit captures and camera raws only, as a 16-bit file may hold 12-bit
  data), single frames longer than 20 ms (the seeing blurs them: 5-15 ms with more gain);
- *frames*: under 200 frames in the stack, and a frame rate under half of what the exposure
  allows (a smaller region of interest, 8-bit capture);
- *the capture's length* against the rotation limit: a capture that ran past it ("only the best
  75 s were used: captures of about 60 s, several, to combine, use every frame") or used under
  half of it.

Advice only: no result changes. astroplan's framing preview warns about the f-ratio before
shooting, with the same rule.

## Automatic safeguards

* Frames with abnormal size/brightness or poor correlation with a median template (dropped or
  corrupted frames, clouds, partial frames) are rejected before grading.
* The detector follows the brightest *compact* object, removes sky gradients (twilight), and ignores
  eyepiece field stops in afocal phone shots.
* Sharpening is reduced on noisy stacks (per frequency), on discs hardly larger than the seeing
  blur, on overexposed discs and on 8-bit lossy sources (phone video, JPG).
* Temp crops go to the system temp folder; the run stops cleanly if there is not enough space.

## AutoStakkert backend

`--backend autostakkert` writes a centred, calibrated, best-first SER to
`<capture>\for_autostakkert\` (what PIPP used to do). Set `"autostakkert": {"exe": "C:\\…\\AutoStakkert.exe"}`
in a config to launch it with that file; afterwards run `planetproc post <AS output.tif> --planet X`.

## Tests and building an exe

- `python tests/synthetic_check.py [path\to\_tools\astrogui]`: builds a small synthetic library and
  checks info, help, bad config, review pause/resume, catalog.csv edits, stamped run folders,
  `--skip-done`, leftover files left alone, `--overwrite`, `--workers`, `--out`, `file`, `post`,
  strict JSON events, and the gear check (pause after the scan, scale pause with the implied
  focal length, continuing with `--gear-confirmed` without redoing what finished); with the AstroProc path it also probes planetproc
  the way AstroProc does.
- `python tests/test_reference.py` (or pytest): the look's numbers (the same at any sampling and
  brightness), `fit` recovering how a result was made, a shifted crop aligned and a resized picture
  refused, references combined and read back, the per-capture fit giving a blurrier stack more and
  a crisp one less within its limits, other planets and lossy sources, the `fit` command.
- `python tests/test_post.py` (or pytest): the finish on synthetic planets: the filter's shape, no
  halo outside the limb, more detail, less sharpening on noisy, lossy and overexposed stacks,
  brightness, colour alignment (and its fall-back to the discs' centres), Saturn's rings, mono,
  tiny and empty images.
- `python tests/test_combine.py` (or pytest): grouping captures by night, camera, gap and image
  scale; pooled frames padded with the Bayer phase kept; a run with three captures (one without
  frame times) and one through a Barlow writes one combined result that uses frames of all three,
  and one across image scales; a 1x and a 2x night combined across scales on the 2x grid, with the
  1x stack adding nothing finer than its pixels. astrocore's `tests/test_scales.py` checks the method
  against a known answer: a fine noisy and a coarse clean stack combine nearer the truth than either.
- `python -m pytest tests/test_derotate.py`: a textured, limb-darkened globe rendered at several times
  (the known answer): a stack 14 degrees later derotated back matches the truth, the limb darkening's
  exponent is measured, the axis is found (Jupiter from the outline and the stacks, a tilted round
  Mars-like globe from the stacks alone), three noisy stacks derotated and combined come nearer the
  truth than one alone and than combining them without derotation; and a run over 30 minutes writes the
  derotated result and a seven-frame timelapse.
- `python tests/test_planet_gear.py` (or pytest): the ephemeris against Horizons values, the disc
  measurement, matching captures to setups, the settings rule.
- `python -m pytest tests` runs all of the unit tests above at once (the synthetic check is a script
  of its own). They use their own gear and site files (`tests/conftest.py` sets `ASTRO_GEAR` and
  `ASTRO_SITE`) and never reach the internet, so your real files never change their results.
- `run_all_tests.py` in `_tools` runs them (with pytest) and the synthetic check, with the other
  tools' tests.

## Limitations (current version)

* Overexposed captures (clipped discs, common with phone auto-exposure) are flagged and only
  lightly sharpened — the detail is not in the data.
* The built-in references are four Jupiters from a colour planetary camera and one phone-video Saturn,
  all through a 90 mm Maksutov; other planets and telescopes get their values scaled to their own blur, which is
  untested against hand-made results (make a reference of your own with `planetproc fit`; add
  `--lossy` when the stack is from a phone or other compressed video).
* Derotation works on one night at a time (Mars across nights is planned). A round planet's axis is
  found from the stacks alone, so it needs features that turn (a quiet Mars may give no derotated
  result); a gibbous Mars's phase pulls the measured disc centre a little; Saturn's rings in front of
  the globe are turned with it. A mirror image (a star diagonal) not marked as mirrored in the gear
  setup gets the axis's tilt the wrong way round, which matters little except for a tilted Mars.
* White-balance targets per planet are approximate "natural colour" ratios; set
  `"post": {"white_balance": "none"}` to keep camera colour.
