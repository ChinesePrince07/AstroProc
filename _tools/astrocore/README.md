# astrocore — the code the astrophotography tools share

astrocore holds the building blocks that **deepskyproc**, **cometproc** and **astroplan** use, so each
one exists once and an improvement reaches both tools. It has no command of its own: the tools
find it beside them in `_tools` and import it.

```
<your AstroProc folder>\_tools\
  astrocore\        (this folder)
  deepskyproc\      cometproc\      astroplan\      (use it)
  astrogui\         (the AstroProc window)
```

No setup is needed: each tool's own `.venv` already has the packages astrocore uses (numpy,
scipy, rawpy, Pillow, OpenCV; exifread optional). A tool looks for astrocore next to its own
folder, then in `ASTROCORE_PATH`, or uses an installed copy (`pip install .\astrocore`).

Tools call `astrocore.require(tool, minimum)` to check the copy they found. The check compares
major, minor and patch numbers: a minimum of `1.1.1` rejects `1.1.0`; `1.1` means `1.1.0`.

## What's in it

| module | what it does | from |
|---|---|---|
| `frames` | camera raw files (rawpy) and their metadata (with the camera's GPS position on request), the 2×2 superpixel, frame measurement (sky, noise, stars) | deepskyproc |
| `readers` | FITS subs, JPEG/TIFF/PNG, SER/AVI/MP4 video (opt in with `readers.install()`, which registers them) | cometproc |
| `stars` | star detection, matching (triangles), transforms, aperture photometry | deepskyproc |
| `calibrate`, `calib_library` | master bias/dark/flat, dark optimisation, the calibration library | deepskyproc |
| `inventory` | sorting frames into lights/darks/flats/bias, light groups, the calibration plan, contact sheets | deepskyproc |
| `calcheck` | the calibration check, dust and flats against the lights, for every tool that uses flats: the chosen flat's age, fit and a better-fitting flat (`plan_check`); dust shadows the flat doesn't cover and dust the flat carries that the lights don't, from a stack's fixed pattern with bright objects left out (`residual_check`, `bright_mask`, `stack_check`, `calibration_check.jpg`); a master flat's own dust spots and age (`flat_check`, for the video flats and eclipseproc); the spot finder (`spots`) and one findings format (`kind`, `level`, `message`, numbers) | new in 0.43 |
| `advisor` | the capture advisor, for every processing tool and astroplan: what to change next time, rule-based from the numbers the tools measure: `night_report` (per light group: the sub length against the read noise, from the calibrated frames' noise and the master bias or dark; dithering, with an amount; sampling from the measured star size; a comet's motion against the sub length), `capture_advice` (a lucky-imaging capture: the f-ratio against the pixel size and the measured blur, clipping, a dim target, long frames, frame count and rate, the rotation limit), `eclipse_advice` (the partial phases' exposure, the totality bracket); `sampling` and `lucky_sampling` (shared with astroplan's warnings before shooting); `write` (capture_advice.json and .md), `log`, `night`, `capture`, `eclipse`; advice only | new in 0.46 |
| `history` | the optics and sky history across nights (0.47): one row per session and light group in `<library>\_processed\_calibration\optics_history.csv` (`night_rows`: the accepted lights' median star size in px and arcseconds, elongation, star count, sky level, setup, the target's altitude and the Moon from the shared site; `upsert`: a re-run of a night replaces its row), `nights` (a night's light groups as one), `drift` (a setup's newest 2 nights against its earlier ones: star size up 25 %, elongation up, fewer stars at the same exposure, a lower target noted), `summary` for AstroProc's chart, `night` (writes `optics_history.json` / `.md`, never fails a run). Its top level is standard library only, so AstroProc loads it from the file | deepskyproc, cometproc, AstroProc |
| `health` | the session health report, for every processing tool: what happened during a night or a capture as a timeline, rule-based from the per-frame numbers (cloud or haze, trailing, soft stars, the sky brightening, optics cooling, focus drift, gaps; drift without dithering, jumps and meridian flips from the registration; a capture's cloud, lost frames, seeing and drift; an eclipse's cloud and gaps): `night_report` (manifest.csv, the stacks' or locate's registration), `capture_report` (a lucky-imaging FrameSet), `eclipse_report`; `write` (session_health.json and .md), `log`, `night`; findings in calcheck's format with start and end times | new in 0.44 |
| `stack` | the two-pass streaming stack (leave-one-out Student-t clip, saturation-aware), warping, fixed-pattern removal; image scale from the gear setup per light group (0.8); each frame's trails masked before both passes (`stack.trails`, 0.45) | deepskyproc |
| `trails` | satellite, plane and meteor trails in calibrated frames: `detect` (straight streaks at half resolution, told from stars, nebula cores and bright stars, checked along their whole length; lines through a protected circle such as a comet's coma left alone), `drop_fixed` (a streak repeated on the sky or the sensor is a feature), `mask`, `summary`, `message`, `contact_sheet` (`trails.jpg`) | new in 0.45 |
| `finish`, `starcolour`, `render` | gradient removal, colour, noise reduction, stretches, star colours (measured / true / white, any strength), star reduction, the finish presets (`resolve_options`), writing JPEG/TIFF/FITS | deepskyproc |
| `skycolour` | large colour blotches in the faint sky: agreement between stacks, fading what isn't real | new in 0.5 |
| `sessions` | the shared `_processed` layout, nights, archival run folders (any tool's stages: `has_outputs(..., markers)`, `plan_run_folder(..., outputs=)`, `resolve_output`) | deepskyproc |
| `events` | `--json` events, strict JSON | deepskyproc |
| `exifcache` | metadata cache | deepskyproc + cometproc |
| `platesolve` | ASTAP plate solving and the TAN (WCS) projection; `solve_picture` for stacks | cometproc |
| `gaia` | Gaia DR3 stars around a position (VizieR, cached); V and temperature from their colours | cometproc |
| `photocolour` | colour calibration from Gaia star colours | new in 0.3 |
| `skycat`, `chart` | NGC/IC/Messier objects (bundled OpenNGC, CC BY-SA 4.0); annotated charts of solved pictures | new in 0.3 |
| `skyimage` | colour sky images around a position for framing: NASA SkyView cut-outs of DSS2 or Mellinger colour by field size, CDS hips2fits (Pan-STARRS, DSS2, Mellinger) the backup (0.42; SkyView was the fallback in 0.40), cached, offline from the cache; the tangent plane (`tangent`, `untangent`) | astroplan (0.32) |
| `horizons` | JPL Horizons: observer tables for any body (comets, asteroids, planets, the Moon), state vectors, comet designations; answers cached by the caller | cometproc (0.6) |
| `sunmoon` | the Sun and the Moon offline (VSOP87 and ELP main terms, Meeus): positions seen from a site, solar and lunar eclipses and their contacts, Earth's shadow; the Sun's disc (P, B0, Carrington L0 and rotation) and the Moon's (phase, bright limb, libration, axis, colongitude), cross-checked with Horizons when it answers (`disc`); ΔT for any date | eclipseproc (0.15) |
| `lucky` | the lucky-imaging core: sub-pixel registration (`align`), image helpers (`imgutil`), the stacker (`stack`): frame sets and pooled captures, frame preparation, the sensor's fixed pattern, the keep share, multi-point alignment, the split alignment, Bayer drizzle, the half-stack noise image and its floor; sharpening by the blur measured at the limb (`sharpen`); restoration from measurements: the Wiener filter, the diffraction limit, the blur from the spectrum, the halo (`restore`); close-ups with no limb registered on their surface detail (`extract_surface`, `frame_kind`, 0.19); flats for video: master flats and flat-darks from calibration videos, matched to each capture by session, divided into every frame (`flats`, 0.21); the frame sources: SER, raw AVI, video, JPEG/TIFF/PNG sequences, camera raw files (CR2, CR3, NEF, ARW, DNG ...) and FITS (mono, Bayer, RGB, cubes) with `open_source` and `describe` (`sources`, 0.24); a whole disc of the Sun or the Moon followed and cropped (`extract_disc`, 0.25); finding and grouping captures, calibration and mosaics, and the catalogue (`captures`), darks, bias, hot pixels and flats from the library (`calib`), the gear check from the headers and from a disc's size (`gearcheck`), north from the drift or the camera's angle (`orient`), the processing path from the filter (`lightpath`), capture run folders (`runs`), synthetic Sun captures (`synthetic`), all 0.25; the Sun and Moon tools' shared pipeline and commands (`disctool`, `disccli`), colour from a mono camera's filters (`lrgb`), the colour finish and "mineral Moon" (`colour`), north from the Moon's lit side and its drift's own-motion offset (`orient`), synthetic Moon captures, all 0.26; planetproc finds and crops its own planets | planetproc (0.17, 0.18, 0.24); solarproc (0.19, 0.21, 0.24, 0.25, 0.26); lunarproc (0.26) |
| `disks` | the Sun's and the Moon's discs in a frame: the lit region, the two limbs (RANSAC + least squares, crescents and partial phases), and the limb to a fraction of a percent (`limb_circle`); one disc on its own, the Sun or the Moon at any phase, whole, an arc or larger than the frame (`fit_limb`), and the Sun's limb darkening (`limb_darkening`, `flatten_limb`, 0.20) | eclipseproc (0.16); solarproc, lunarproc (0.20) |
| `mosaic` | mosaics: panels (stacked videos, bursts or frames, mono or colour, with valid masks and weight maps) registered on their overlaps with no hints needed (rough positions optional), shift and rotation; every panel's pose from all pairs at once, a disagreeing pair dropped, a panel joined to no other left out by name; a gain, offset and optional gradient per panel and colour; feathered or multi-band blending; each seam's step before and after; the assembled disc against the ephemeris (`check_disc`, `expected_radius_px`); deciding which captures make one mosaic stays with each tool | solarproc, lunarproc (0.22); deep-sky mosaics later |
| `scales` | stacks at different image scales on one grid and combined: a disc's centre, size and angle, resampling by the ratio of measured image scales, a small rotation and shift, brightness matching, and combining detail size by detail size, each stack weighted by its signal over noise at each spatial frequency, nothing finer than its own pixels, a planet's rotation as a blur (1.1) | planetproc (1.1, across Barlows); deepskyproc across focal lengths later |
| `workers` | process pools whose workers run the same set-up on every system (Windows starts them fresh); every pool also re-runs the reader set-ups noted with `frames.note_installer` (since 1.1.5), and inventory, calibration and stacking use it | eclipseproc (0.16) |
| `gear` | the shared gear file `_tools\astro_gear.json` (cameras, telescopes and lenses, accessories incl. ADC, filters incl. filter-wheel lists, mounts, named setups, folder overrides): load/save/check, each setup's focal length, f-ratio, image scale and field, and `match()` — which setup took a capture (folder override, lens focal length, a FITS header's telescope focal length (1.1.2), the camera's locked telescope setup, or its telescope setups as candidates for `pick_by_scale()` to choose from by the measured image scale, 0.33). The built-in list of popular gear (`data/gear_db.json`, every entry with the spec page it came from). Standard library only: AstroProc loads it straight from the file | new in 0.7; filters and ADC in 0.23 |
| `resources` | free memory (Windows, macOS, Linux), worker counts and sum precision from it; stacking in bands of rows for large sensors (`plan_bands`, `stack_plan`, each tool's measured memory model) | cometproc; bands 0.14 |
| `defaults`, `settings` | the shared settings and their defaults; merging config files, describing settings for a GUI | deepskyproc |

### Adding a file format

Formats plug in by file extension instead of replacing functions:

```python
from astrocore import frames, sessions
frames.register_reader([".xyz"], mosaic=read_xyz_mosaic, exif=read_xyz_metadata)   # also found as frames
sessions.register_file_source(extra_frames)   # fn(folder, found, limit, exclude) -> list of paths
```

`readers.install()` does exactly this for FITS, JPEG/TIFF/PNG and video. A worker process that is
spawned (always on Windows) starts with none of these registrations, so a set-up of your own that
registers readers should call `frames.note_installer(<that function>)`, as `readers.install()` does:
`workers.pool()` then runs it again in every worker. Start worker processes with `workers.pool()`,
not a plain `ProcessPoolExecutor`. A tool sets its name
with `astrocore.set_program("<tool>")` (default event reporter, the PROGRAM key of FITS files).

Everything kept its name and behaviour: folder names (`_processed\_calibration\deepskyproc\…`),
settings and file formats are what deepskyproc 0.6 and cometproc 0.7 wrote, so earlier results,
calibration masters and caches keep working. `deepskyproc.frames` and the other old names
still work in deepskyproc (they are these modules).

## Tests

```powershell
python -m pytest astrocore\tests       # seconds
```

One command runs every tool's tests, each with its own Python: `run_all_tests.bat` in `_tools`
(double-click; `run_all_tests.sh` on macOS/Linux), or `python run_all_tests.py --quick` to skip
the slow end-to-end runs. pytest is needed for the astrocore and cometproc suites
(`--install-pytest` adds it).

Readers (FITS round trip and header facts, JPEG linearisation, SER to averaged frames, folder
search, the reader registry), plate-solve maths with a stand-in ASTAP, the camera table, memory
planning, the settings helpers, the finish options (presets, white / partial star colour,
star reduction), the sky-colour agreement map, and Gaia's mirrors and cones.
deepskyproc's and cometproc's end-to-end tests run on astrocore too.

## Licence

MIT — see the suite's [`LICENSE`](../../LICENSE). The object catalogue `data/openngc.csv.gz` is OpenNGC by Mattia Verga,
under CC BY-SA 4.0 (`data/OPENNGC-LICENSE.txt`).
