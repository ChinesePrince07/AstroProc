# Astro pipeline interface (shared by all processing tools)

The contract every tool in AstroProc follows, so that one window, AstroProc, can drive any of them:
deepskyproc, cometproc, planetproc, eclipseproc, solarproc, lunarproc and the planner astroplan. Each
tool is a Python package that runs as `python -m <tool>`. The tools sit side by side in the
repository's `_tools` folder, with **astrocore**, the code they share. astrocore is a package with no
`__main__`, so it is not a tool. The photo library is wherever you point the tools; by default it is
the folder that holds `_tools`.

## Output layout (shared library)

Every tool writes into one output folder in the photo library, sorted by
object and date:

```
<library>\_processed\                (every run folder is <name>_processed-<YYYYMMDD-HHMM>_v<version>, see below)
  <Object>\<YYYY-MM-DD>_processed-<stamp>_v<version>\...
        e.g. Jupiter\2025-01-10\<capture>_processed-20250111-2130_v1.0.0\   (planetproc, one capture)
             Solar Eclipse\2024-04-08_processed-20260412-2130_v1.0.0\         (eclipseproc)
             Lunar Eclipse\2025-03-14_processed-...\                          (eclipseproc, lunar)
             M42 - Great Orion Nebula\2025-01-05_processed-...\               (deepskyproc, one night)
             C2020 F3 NEOWISE\2020-07-15_processed-...\                       (cometproc, one night)
             Sun\2026-05-01\<capture>_processed-...\                         (solarproc, one capture)
             Moon\2026-05-26\<capture>_processed-...\                        (lunarproc, one capture)
  <Object>\combined_processed-<stamp>_v<version>\<optics>\   all nights of a target together (deepskyproc)
  <Object>\combined_processed-<stamp>_v<version>\<optics>\finished\   finished pictures (deepskyproc)
  _plans\<target>\plan-<date>_<stamp>_v<version>\   observing plans (astroplan; first night, made when)
  _plans\_sky\sky-<night>[_HHMM]_<stamp>_v<version>\   what's up lists (astroplan sky)
  _plans\_eclipses\                eclipses ahead and eclipse shooting plans (astroplan)
  _calibration\                  shared calibration caches (planetproc);
                                 optics_history.csv (a row per deep-sky or comet session, astrocore.history)
                                 _calibration\deepskyproc\ (library masters, EXIF cache, Gaia cache; astrocore keeps this name, used by both tools)
                                 _calibration\cometproc\ (EXIF cache, JPL Horizons and Gaia answers)
                                 _calibration\astroplan\ (Horizons answers; orbits\ = JPL comet and asteroid lists)
  catalog.csv/json, index.html   planetproc's catalogue and gallery
```

- Dates come from the data (EXIF, SER timestamps), falling back to folder names.
- Each tool owns its object folders. Several sessions on one date get
  `<date> - <source folder name>` (eclipseproc) or one subfolder per capture
  (planetproc). deepskyproc's sessions are nights (from EXIF, frames before
  noon belong to the evening before), plus one `combined` unit per target.
- Session-specific calibration stays inside the session folder.

### Every run in its own folder (archival run folders)

Every run writes to its own folder next to the session's base name (the date,
the capture, `combined`), stamped with the processing date and time and the
tool version, the first run too. Earlier results are never overwritten, and
each folder says when and with which version it was made:

```
Solar Eclipse\
  2024-04-08_processed-20261023-1415_v0.8.0\   a run: <base>_processed-<YYYYMMDD-HHMM>_v<version>
  2024-04-08_processed-20261112-2130_v0.15.2\  a later run
  2024-04-08_processed-20261112-2130-2_v0.15.2\ same-minute collision
  2024-04-08\                                  plain name: results from before every run was stamped
```

- A plain base folder (`2024-04-08\`) holds results from before every run was
  stamped. It counts as the oldest run, and is never written again, except with
  `--overwrite` when it is the newest.
- `--out DIR` names the folder: the first run writes to `DIR` itself, later
  runs make stamped folders next to it.
- The newest folder (by stamp) is the session's current one. A run that only
  adds missing stages (e.g. resuming after `--review`) continues in it.
- A re-run starting at a later stage (`--from X`) reuses earlier stages from
  the newest folder: small records (manifest, summary) are copied; large data
  (calibration masters) is referenced by path in `session.json` under
  `reused` (e.g. `"reused": {"inventory": "<folder>", "calibration": "<folder>\\calibration"}`).
- `--overwrite` writes into the newest folder instead.
- A gallery or catalogue should treat the `<base>_processed-*` folders (and an
  older plain `<base>`) as versions of one session.

## Commands

| command | required | purpose |
|---|---|---|
| `info` | yes | Print one JSON object describing the tool (below). No side effects. |
| `init-config FILE` | yes | Write every setting with its default to a JSON file. |
| `run --root DIR` | yes | Run the whole pipeline on everything the tool recognises under DIR. |
| `<stage> --root DIR` | recommended | Run one stage. |
| `list --root DIR` | recommended | What a run would process, as a tree you can pick from with `--only` (see *Choosing what to process*). |
| other commands | optional | Work outside the pipeline (planetproc `file`, `post`, `fit`; cometproc `lightcurve`; astroplan `sky`, `frame`, `eclipses`, `shoot`, `update`). List them in `info.extra_commands`. |

Common options on `run` and stage commands:

- `--root DIR`: the photo library (the tool finds its own material) or one
  specific folder. Read only.
- `--out DIR`: override the output folder (single session/capture only). The
  first run writes to `DIR` as named; later runs get stamped folders next to it.
  Default: the shared layout above.
- `--config FILE`: JSON settings. Precedence: defaults < config < CLI options.
- `--json`: machine-readable events on stdout (below); human text goes to stderr.
- `--workers N`: parallel processes
- `--overwrite`: write into the newest existing run folder instead of a new one.
- `--gear-setup NAME` / `--gear-confirmed`: the gear (see *Shared gear file*), for tools that use it.
- `--only ID` (repeatable): process exactly the items the `list` command names
  (see *Choosing what to process*).
- `run` only: `--review` to pause at the tool's review point(s); `--from STAGE` to
  resume. A tool with several review points (deepskyproc: after `inventory`
  and after `stack`) pauses at the first one after the starting stage; the
  `review_needed` message gives the exact resume command.
- Tool-specific filters and options are allowed (planetproc `--planet`;
  eclipseproc `--session`, `hdr --resolution`; deepskyproc `--target`, `--night`;
  cometproc `--target`, `--night`, `--site LAT,LON`, `--designation`; solarproc and lunarproc
  `--orientation`, `--colour`).

Other commands take `--config` and `--json` too, and emit the same events
(`run_start`, `stage_start`, `stage_done`, `run_done`, `error`).

Config files are nested `{"section": {"key": value}}`. Unknown keys are
errors, and keys starting with `_` are ignored (comments).

## `info` output

```json
{
  "tool": "eclipseproc", "version": "0.8.0", "title": "Solar eclipse processing",
  "category": "eclipse",                      // planetary | solar | lunar | eclipse | comet | deep-space | planning | ...
  "description": "...",
  "input": {"kind": "folder", "contains": "camera raw files (CR2, CR3, NEF ...)"},
  "default_out": "<library>/_processed/Solar Eclipse/<YYYY-MM-DD>_processed-<YYYYMMDD-HHMM>_v<version>",
  "rerun_out": "every run gets its own folder (the first one too); ...",
  "stages": ["inventory", "calibrate", "hdr"],
  "review_points": ["inventory"],             // optional: stages after which --review pauses
  "commands": ["info", "init-config", "run", "..."],
  "extra_commands": [                          // optional: commands outside the pipeline
    {"name": "post", "title": "Sharpen a stack", "description": "...",
     "root": "none",                           // required | optional | none
     "outputs": "next to the image"}],
  "events": ["run_start", "stage_start", "progress", "..."],
  "requires": ["astrocore >= 1.1.8 (next to the tool in _tools)"],   // the astrocore it needs
  "gear": {"options": ["--gear-setup", "--gear-confirmed"],        // optional: the tool checks the gear
           "checks": ["inventory"], "file": "astro_gear.json in _tools, or ASTRO_GEAR"},
  "interactive": {"command": "serve", "protocol": "astroplan/1",   // optional: a live view (AstroProc's Planner)
                  "title": "Planner"},
  "choose": {"command": "list", "option": "--only",                 // optional: AstroProc's Choose... button
             "title": "Choose eclipses", "help": "Tick the eclipses to process."},
  "exit_codes": {"0": "ok", "1": "nothing to process", "2": "bad arguments",
                 "3": "paused for review", "4": "stage failed"},
  "settings": [{"key": "section.name", "default": 3.0, "type": "float",
                "help": "one line on what it does",           // optional
                "choices": ["auto", "all", "off"]}, "..."]     // optional: the allowed values
}
```

A GUI can list tools by `category`, build a settings form from `settings`
(a list to pick from where `choices` is given, `help` beside each setting), and
show stage progress from `stages`.

## Choosing what to process (`list` and `--only`)

A tool can say what a run would process, so a GUI can let you tick some of it:

- `<tool> list --root DIR [--config FILE] [--json]` finds what `run --root DIR`
  would process and writes nothing. With `--json` it emits `run_start`, any
  `progress`, one `items` event and `run_done`; without it, an indented list.
- The `items` event: `{"event": "items", "root": ..., "items": [...]}`, a tree in
  display order. Each item:

  ```json
  {"id": "M42 - Great Orion Nebula/2025-01-03", "parent": "M42 - Great Orion Nebula",
   "label": "2025-01-03", "kind": "night", "detail": "84 frames",
   "done": "2025-01-03_processed-20250104-2130_v1.0.0", "unticked": false}
  ```

  `parent` is null at the top. `done` names the newest run folder with
  results (null if none). `unticked` (optional) means a plain run leaves the
  item out, e.g. planetproc's `process = no`.
- `--only ID` (repeatable; `;` separates several in one value) on `run` and the
  stage commands processes exactly the items named. A parent's id stands for
  everything under it. An id that names nothing is an error (exit 2). Ids are
  `/`-separated names, so they work in a settings profile and on the command line:
  - deepskyproc, cometproc: `<target folder>` or `<target folder>/<YYYY-MM-DD>`.
    With only some nights of a deep-sky target named, its combined picture is
    made from those nights alone (`session.json` lists them, with
    `"nights_chosen": true`). A combined run only continues in a folder made
    from the same nights, and a finish-only run finishes the newest
    integration made from them.
  - eclipseproc: `Solar Eclipse/2024-04-08` (the results folder's name under
    `_processed`) or `Solar Eclipse` / `Lunar Eclipse` for all of a kind.
  - planetproc: a planet (`Jupiter`), a date folder (`Jupiter/2025-01-10`) or a
    capture id. A capture named exactly is processed even if `catalog.csv`
    says `process = no`.
- `info.choose` (`command`, `option`, `title`, `help`) tells a GUI to offer it.
  AstroProc's **Choose…** button runs the list command on the Run tab's folder
  with the profile's settings, shows the tree with tick boxes, and fills
  `--only` with the fewest ids that select what's ticked. Ticking everything
  clears `--only`.

## Events (`--json`)

One JSON object per line on stdout. Every event has `event`, `tool` and `time`
(ISO 8601), plus `stage` inside a stage and the tool's unit of work (e.g.
`session`) inside one.

| event | fields |
|---|---|
| `run_start` | `stages`, `root`, `out`, and optionally the list of units found (e.g. `sessions`, with their base folders) |
| `stage_start` | `stage`, `total` (int or null) |
| `progress` | `done`, `total`, `message` |
| `message` | `level` (`info` or `warning`), `message`; a warning may add `items`, a list of strings: its separate points (settings, frames, servers ...), each shown on a line of its own (`Reporter.warning(text, items=[...])`). Put the list in `items`, not joined into `message` |
| `stage_done` | `summary` (object), `outputs` (paths; may include `images`, a list of finished image files) |
| `review_needed` | `message`, `outputs`; the run then ends with `run_done` status `paused` |
| `run_done` | `status` (`ok`, `paused`, `nothing` or `error`), `outputs` |
| `items` | `root`, `items`: the `list` command's tree (see *Choosing what to process*) |
| `error` | `message`, `stage` |

Tools may add their own events, e.g. planetproc's `capture_done`, or
eclipseproc's and deepskyproc's `session_start` (`source`, `out`, `date`) and
`session_done` (`status`, `out`). deepskyproc's `session` is
`"<object> <YYYY-MM-DD>"` for a night and `"<object> combined"` (date
`combined`) for the integrate and finish stages. planetproc's combined results (a night's
captures stacked together) are sessions of their own in its process stage, after the captures,
named `<planet>/<night folder>/combined_<HHMM>-<HHMM>` (`..._scales` for those across image scales, `..._derotated` for a night's stacks derotated to one time). `session_start.out` is the folder actually written (the
run's stamped folder). A GUI should ignore event types it doesn't know.

## Exit codes

0 ok · 1 nothing to process · 2 bad arguments/config · 3 paused for review ·
4 stage failed

## Conventions

- Never modify input files. Write only under the shared `_processed` folder (or `--out`).
- Never overwrite earlier results unless `--overwrite` is given (see above).
- Keep a human-editable record of decisions (e.g. a manifest CSV) that later
  runs respect.
- Write a summary JSON per stage, and a small info JSON per session or capture
  (source path, date, tool version, stages run, what was reused). Paths in
  events are absolute. Report JSON is strict (no NaN; null instead).
- Long work reports `progress` at least every few seconds.
- Finished images: 16-bit TIFF + JPEG, plus 32-bit float TIFF for linear data,
  so a GUI can preview the JPEGs.
- **Session health report** (`astrocore.health`): every processing tool writes
  `session_health.json` and `session_health.md` beside a night's `manifest.csv` (deepskyproc,
  cometproc, eclipseproc) or in each capture's folder (planetproc, solarproc, lunarproc, also as
  `report.json`'s `session_health`). It lists their paths in the stage's `outputs`
  (`session_health`, `session_health_json`). The JSON: `format` (1), `tool`, `stage`, `kind`
  (`night`, `capture` or `eclipse`), `title`, `session` (times, frame counts), `groups` (per light
  group: frames, rejected, the clear-sky levels), `summary` (one sentence), `basis` and `findings`,
  each `{"kind", "level": "info", "group", "message", "start", "end", "t_start", "t_end", "frames",
  numbers}` in time order. Kinds: `cloud`, `haze`, `fewer_stars`, `sky`, `trailing`, `soft`,
  `cooling`, `focus_drift`, `gap`, `drift`, `no_dither`, `dithered`, `jump`, `lost`, `seeing`,
  `seeing_trend`. Only reports; a GUI shows `message` and may phrase it.
- **Capture advice** (`astrocore.advisor`): every processing tool writes
  `capture_advice.json` and `capture_advice.md` beside a night's `manifest.csv` (deepskyproc after
  stacking, cometproc after locate, eclipseproc after the inventory) or in each capture's folder
  (planetproc, solarproc, lunarproc, also as `report.json`'s `capture_advice`: `{"summary",
  "advice"}`). It lists their paths in the stage's `outputs` (`capture_advice`,
  `capture_advice_json`). The JSON: `format` (1), `tool`, `kind` (`night`, `capture` or `eclipse`),
  `title`, `groups` (nights: per light group `exposure_s`, `iso`, `sky_frac`, `frame_noise`,
  `read_noise`, `read_noise_from`, `fwhm_px`, `scale_arcsec_px`), `summary`, `basis` and `advice`,
  each `{"kind", "level", "topic", "group", "message", numbers}`; `level` is `change` (worth
  changing next time), `ok` (fine as it was) or `info`. Kinds: `sub_length`,
  `read_noise_unknown`, `dither`, `sampling`, `comet_motion`, `f_ratio`, `seeing`, `clipped`,
  `dim`, `long_exposure`, `frames`, `frame_rate`, `rotation`, `partial_exposure`,
  `totality_bracket`. Advice only; a GUI shows `message` and may phrase it.
- **Optics history** (`astrocore.history`): deepskyproc (after stacking) and
  cometproc (after locate) add one row per session and light group to the library's
  `_processed\_calibration\optics_history.csv`. A re-run of a night replaces that night's row (key:
  `tool`, `target`, `night`, `group`), other rows and unknown columns are kept. Columns: `night`,
  `start`, `end`, `tool`, `version`, `target`, `group`, `setup` (the gear setup's name, empty when
  none matched: then `camera` and `focal_mm` name it), `iso`, `exposure_s`, `frames` (accepted
  lights), the accepted lights' medians `fwhm_px`, `fwhm_arcsec` (with `scale_arcsec_px`: measured,
  else the setup's), `elongation`, `stars`, `sky`, and from the shared site file `altitude_deg`
  (the target's median), `moon_illumination` (0-1), `moon_altitude_deg`, `moon_separation_deg`,
  `site` (blank without a site), then `run` (the run folder under `_processed`) and `updated`. The
  run folder gets `optics_history.json` and `.md` (outputs `optics_history`,
  `optics_history_json`, `optics_history_csv`): `format` (1), `tool`, `title`, `csv`, `rows` (this
  night's) and `findings` for its setups, each `{"kind", "level" ("warning" / "info"), "setup",
  "message", numbers}`; kinds `star_size`, `elongation`, `stars`, `steady`. A setup is judged once it
  has 4 nights (a night's light groups count as one: `nights`): its newest 2 against the earlier ones.
  Only reports.
- **Trail report** (`astrocore.trails`): deepskyproc's stacks (`report.json` →
  `trails`) and cometproc's locate (`locate.json` → `trails`, also in `stacks.json`) list the
  satellite and plane trails per frame: `{"mode", "frames", "frames_with_trails", "trails",
  "frames_discarded", "masked_fraction", "fixed_features_ignored", "by_frame": [{"frame", "trails":
  [{"x0", "y0", "x1", "y1", "length_px", "angle_deg", "fwhm_px", "reach_px", "level", "snr"}]}],
  "contact_sheet"}` (full-resolution sensor pixels), and draw them in `trails.jpg`.

## Shared site file

Where you observe from, in one file every tool reads: `_tools\astro_site.json`, or the file named by
`ASTRO_SITE`, which AstroProc sets for every run. AstroProc's **Site** tab edits it; tools only read it,
through `astrocore.site`. The file is not in the repository (it is in `.gitignore`);
`astro_site.example.json` shows the format:

```json
{"version": 2, "locked": null, "sites": [
  {"name": "Royal Observatory, Greenwich", "latitude": 51.4779, "longitude": -0.0015,
   "elevation_m": 45.0, "timezone": "Europe/London"}]}
```

Latitude and longitude are in degrees, south and west negative; `timezone` is an IANA name, a fixed
offset such as `UTC-5`, or `local`. `locked` names the site every tool must use, or is null.

- **Which site a run uses:** the locked site, else the first in the list. eclipseproc picks the saved
  site nearest the frames' GPS, within 25 km (`site.choose`, `site.MATCH_KM`). `--site-name NAME` picks
  a saved site for one run (`site.by_name`).
- **A tool's own site wins.** A tool uses the shared site only when its settings give none (both
  latitude and longitude unset): a site in its settings profile, or given for one run (`--site`,
  `--set`), is used instead. The shared time zone fills the tool's only when the tool has none of its
  own (`local` or unset).
- **API:** `site.get()` (None with no file or no position); `site.fill(section, lat=..., lon=..., h=...,
  tz=...)` for a tool's settings section, whatever its keys are called; `site.load_all()`,
  `save_all()` and `validate_all()` for the whole file. A broken file raises an error naming it rather
  than being ignored.
- **Used by** cometproc and astroplan (`site.*`), eclipseproc (`general.site_lat`, `site_lon`,
  `site_height_m`, `timezone`), and solarproc and lunarproc (`general.site_lat`, `site_lon`, `site_h`).
- **Tests never read the file on the computer they run on:** `run_all_tests.py` and each tool's
  `conftest.py` point `ASTRO_SITE` at a file that does not exist.

## Shared gear file

Your gear lives in one file every tool reads: `_tools\astro_gear.json` (or the file named by
`ASTRO_GEAR`; AstroProc sets it for every run). AstroProc's **Gear** tab edits it; tools only read
it, through `astrocore.gear`. **It is the only source of gear: a tool has no
settings of its own for pixel size, sensor size, focal length or mirroring**, and ignores such
keys in older settings files (with a warning).

- File: `cameras`, `optics` (telescopes and lenses), `accessories` (focal-length `factor`,
  `mirrors`), `mounts` (`tracking`), `setups` (`camera`, `optic`, `accessories`, `mount`, optional
  `focal_mm` for a zoom kept at one length, `locked`, `mirrored`), and `folders` (folder → setup).
  Parts are referred to by `name`.
- API: `gear.load()`, `gear.setups(g)` / `gear.resolve(g, name)` (focal length with accessories,
  f-ratio, pixel and sensor size, scale, field, tracking), and `gear.match(g, exif_camera,
  exif_focal_mm, folder)`: a folder override, else a lens setup whose focal length agrees with
  EXIF (5 %, or inside a zoom's range), else a telescope setup whose focal length, with or without
  its accessories, agrees with a FITS header's `FOCALLEN` (5 %; two fitting only without their accessories are left to the image scale), else the camera's locked setup for frames
  with no focal length (`locked`: one telescope setup per camera, forced; an older file's `default` is read as `locked` and rewritten on save), else its only telescope setup, else the candidates
  the image scale chooses among.
- **Choosing.** A processing tool takes `--gear-setup NAME` (`auto` = `gear.match` per night or
  capture). AstroProc's Run tab offers *Auto* and your setups.
- **Gear check.** The tool compares the setup with the data and pauses (exit 3, `review_needed`)
  when they disagree, unless `--gear-confirmed` is given:
  - EXIF and FITS headers: a different camera model; a lens focal length that isn't the setup's; a
    focal length that fits neither a telescope setup's effective focal length nor its telescope's
    own, or none on a lens setup; frames no setup matches (auto); frames
    matching different setups;
  - measured: the image scale (plate solve, or the target's known size or motion) more than 10 %
    from the setup's; the message gives the effective focal length it implies (e.g. eclipseproc's
    Moon radius during totality, cometproc's plate solve or comet motion);
  - measured mirroring (eclipseproc): the pictures clearly mirrored, from the data's own
    geometry, on a setup not ticked `mirrored`. A setup ticked `mirrored` that measures unmirrored
    only warns, and a measurement that can't tell follows the setup.
  The `review_needed` message ends with the resume command including `--gear-confirmed` (and the
  `--gear-setup` used); AstroProc's Continue passes it on. A record of the check goes in the
  session folder (cometproc and deepskyproc: `gear.json`, deepskyproc also `"gear"` in each night's
  `session.json`; planetproc: `"gear"` in each capture's `session.json`
  and `report.json`).
- A processing tool with no gear file, or no setups, runs from EXIF and the built-in camera list,
  and says so; it doesn't pause. astroplan, which compares setups, stops and says so.
- The built-in list of popular gear is `astrocore/data/gear_db.json` (each entry with its source).

Which tools check what:

| Tool | Checked against the gear |
|---|---|
| deepskyproc | After inventory, the EXIF; after stack, each stack's plate-solved image scale. A setup per light group, and each frame's focal length (`stacks/focal_lengths.csv`). |
| cometproc | After inventory, the EXIF; after locate, the plate solve or the comet's motion. |
| eclipseproc | After inventory, the EXIF and the Moon's or the Sun's radius against the ephemeris; for a lunar eclipse, the Moon's radius after hdr; the mirroring after composite; each frame's focal length (`focal_lengths.csv`). |
| planetproc | After scan, the camera model and a burst's lens; in process, the planet's disc against the setup's image scale and its size that night. |
| solarproc, lunarproc | After scan, the headers; in process, the disc's size against the ephemeris. |
| astroplan | Compares your setups for each target; `--gear` picks some. |

## How the GUI wrapper (AstroProc) uses this

AstroProc (`_tools\astrogui\`, built by setup into `AstroProc.exe`, `AstroProc.app` or `AstroProc` at
the top of the AstroProc folder; see [the AstroProc window](astrogui/README.md)) contains no tool code. It learns everything from the
tools at run time, so a tool change never needs a GUI rebuild. A tool works fully
in it when:

- **Layout.** It is a folder `_tools\<name>\` with a package `<name>\__main__.py`.
  It runs with the Python set for it in AstroProc's settings, else its own `.venv`, else the
  computer's Python (the `py` launcher on Windows, newest first from 3.13; `python3` elsewhere), with
  its folder as the working directory.
- **`info`.** It works without the heavy imports (import numpy etc. lazily).
  `stages` equal the stage command names, and `review_points` lists the pause points.
- **Options use argparse.** The GUI builds its option form from `run --help`,
  `<stage> --help` and `<extra command> --help`:
  - mark repeatable options "(repeatable)" in their help;
  - use the metavars `DIR`/`FILE` for paths;
  - give `--from` its `choices=`.
- **Other commands.** `info.extra_commands` (title, description, whether `--root`
  is needed) puts them under *Other* in the Run tab. Without it, AstroProc offers
  every command that isn't a stage, `run`, `info` or `init-config`, by name.
- **Settings.** `help` and `choices` in `info.settings` show as the *About*
  column and as drop-down lists in the Settings tab.
- **Resume command.** The `review_needed` message ends with the exact resume
  command (`... --from X` [`--review`]). The command starts with the Python
  that is running the tool, then `-m <tool>` (`astrocore.clitools.command`),
  because a tool's `.venv` has no command named after the tool. The path is
  relative to the current folder when it is inside it, and quoted when it has a
  space. The GUI's Continue button reads `--from X` from it; without it, it
  takes the stage after the paused one.
- **Outputs.** `stage_done.outputs.images` lists the finished pictures, and
  `session_start.out` is the folder written (used by the GUI's "Show results").
- **Live view.** `info.interactive` (`command`, `protocol`, `title`) names a long-running command
  that reads one JSON request per line on stdin and answers one JSON object per line on stdout
  (first `{"event": "ready", "protocol": ...}`). It is started with `--root <library>` and
  `--config <the profile's settings>`. AstroProc's Planner tab speaks `astroplan/1`; requests are
  `{"id", "op", ...}`, and answers are `{"id", "ok", "result", "messages"}` or `{"id", "ok": false, "error"}`.
- **Choose….** `info.choose` adds the Run tab's *Choose…* button (see
  *Choosing what to process*). The list command's own options don't have to be
  parsed: AstroProc passes `--root`, `--config` and `--json` to it.
- **Settings file.** A file in the tool folder named `<name>*settings*.json`
  (e.g. `cometproc_settings.json`) is offered as a settings profile.

The GUI passes settings as a `--config` file holding only the non-default keys,
and always adds `--json`.

A known quirk: a `session_start` sets the finished stages' chips back to pending, since a new
session goes through the stages again. A stage that ran once before the sessions, such as
planetproc's scan, then shows as pending once the captures start.

## The tools

What each tool reports in `info`, checked against the tools themselves (`python -m <tool> info`):

| Tool | Category | Stages | Review points | Other commands | Unit of work (`session`) |
|---|---|---|---|---|---|
| deepskyproc | `deep-space` | inventory, calibrate, stack, integrate, finish | inventory, stack | `list` | `"<object> <YYYY-MM-DD>"`, and `"<object> combined"` for integrate and finish |
| cometproc | `comet` | inventory, calibrate, locate, stack, finish | inventory, locate | `list`, `lightcurve` | `"<comet folder> <YYYY-MM-DD>"` |
| planetproc | `planetary` | scan, process | scan | `list`, `file`, `post`, `fit` | a capture id, such as `"Jupiter/2025-01-10/<capture>"`; a night's combined results after them |
| eclipseproc | `eclipse` | inventory, calibrate, hdr, composite, timelapse | inventory | `list` | one eclipse session |
| solarproc | `solar` | scan, process | scan | `list`, `file` | a capture id, then each mosaic (`"Sun/<date>/mosaic_HHMM-HHMM"`) |
| lunarproc | `lunar` | scan, process | scan | `list`, `file` | a capture id, then each mosaic and colour set (`"Moon/<date>/colour_HHMM-HHMM"`) |
| astroplan | `planning` | plan | none | `sky`, `frame`, `eclipses`, `shoot`, `update` | a target's name |

- **`list` and `--only`:** every processing tool offers them, with `info.choose`; the ids are described
  under *Choosing what to process*. solarproc and lunarproc take a folder, a capture, a mosaic (which
  brings its panels) or, for lunarproc, a colour set (which brings its channels).
- **Live view:** astroplan's `serve` (`info.interactive`, protocol `astroplan/1`).
- **Extra events:** planetproc, solarproc and lunarproc send `capture_done`. Its statuses include `ok`,
  `failed`, `no_target`, `gear_check` (held by the gear check) and, for solarproc and lunarproc,
  `handoff` (a capture taken during an eclipse, left to eclipseproc).
- **Settings profiles:** a tool's `<name>_settings.json` in its folder, where there is one.
- **Each tool's guide** says what it does; its *how it works* page says why.
- **Tests:** `run_all_tests.py` runs every tool's tests, each with its own Python; eclipseproc's
  `tests/interface_check.py` checks this interface end to end.
- **An open idea:** one gallery (`index.html`) covering every tool's results.
