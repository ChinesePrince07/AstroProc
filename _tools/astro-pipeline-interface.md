# Astro pipeline interface (shared by all processing tools)

The contract every processing tool in this project follows (`planetproc`,
`eclipseproc`, `deepskyproc`, `cometproc`, and the planner `astroplan`), so one GUI wrapper can
drive any of them. Each tool is a Python package runnable as
`python -m <tool>` (and could be frozen with PyInstaller). Tools
live side by side in `D:\AstroProc\_tools\` (the repository's `_tools` folder, inside the clone; the photo library is wherever you point the
tools, by default the folder holding `_tools`), with **astrocore**, the code
deepskyproc, cometproc and astroplan share (a package without `__main__`, so not a tool).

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
  <Object>\combined_processed-<stamp>_v<version>\<optics>\   all nights of a target together (deepskyproc)
  <Object>\combined_processed-<stamp>_v<version>\<optics>\finished\   finished pictures (deepskyproc)
  _plans\<target>\plan-<date>_<stamp>_v<version>\   observing plans (astroplan; first night, made when)
  _plans\_sky\sky-<night>[_HHMM]_<stamp>_v<version>\   what's up lists (astroplan sky)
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

- Until November 2026 the first run used the plain base folder (`2024-04-08\`);
  such folders are kept and still count as the oldest run. They are never
  written again, except with `--overwrite` when one is the newest.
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
| other commands | optional | Work outside the pipeline (planetproc `file`, `post`; astroplan `sky`, `update`). List them in `info.extra_commands`. |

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
  cometproc `--target`, `--night`, `--site LAT,LON`, `--designation`).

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
| `message` | `level` (`info` or `warning`), `message`; a warning may add `items`, a list of strings: its separate points (settings, frames, servers ...), each shown on a line of its own (astrocore 0.41, `Reporter.warning(text, items=[...])`). Put the list in `items`, not joined into `message` |
| `stage_done` | `summary` (object), `outputs` (paths; may include `images`, a list of finished image files) |
| `review_needed` | `message`, `outputs`; the run then ends with `run_done` status `paused` |
| `run_done` | `status` (`ok`, `paused`, `nothing` or `error`), `outputs` |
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
- **Session health report** (astrocore 0.44, `astrocore.health`): every processing tool writes
  `session_health.json` and `session_health.md` beside a night's `manifest.csv` (deepskyproc,
  cometproc, eclipseproc) or in each capture's folder (planetproc, solarproc, lunarproc, also as
  `report.json`'s `session_health`), and lists their paths in the stage's `outputs`
  (`session_health`, `session_health_json`). The JSON: `format` (1), `tool`, `stage`, `kind`
  (`night`, `capture` or `eclipse`), `title`, `session` (times, frame counts), `groups` (per light
  group: frames, rejected, the clear-sky levels), `summary` (one sentence), `basis` and `findings`,
  each `{"kind", "level": "info", "group", "message", "start", "end", "t_start", "t_end", "frames",
  numbers}` in time order. Kinds: `cloud`, `haze`, `fewer_stars`, `sky`, `trailing`, `soft`,
  `cooling`, `focus_drift`, `gap`, `drift`, `no_dither`, `dithered`, `jump`, `lost`, `seeing`,
  `seeing_trend`. Only reports; a GUI shows `message` and may phrase it.
- **Capture advice** (astrocore 0.46, `astrocore.advisor`): every processing tool writes
  `capture_advice.json` and `capture_advice.md` beside a night's `manifest.csv` (deepskyproc after
  stacking, cometproc after locate, eclipseproc after the inventory) or in each capture's folder
  (planetproc, solarproc, lunarproc, also as `report.json`'s `capture_advice`: `{"summary",
  "advice"}`), and lists their paths in the stage's `outputs` (`capture_advice`,
  `capture_advice_json`). The JSON: `format` (1), `tool`, `kind` (`night`, `capture` or `eclipse`),
  `title`, `groups` (nights: per light group `exposure_s`, `iso`, `sky_frac`, `frame_noise`,
  `read_noise`, `read_noise_from`, `fwhm_px`, `scale_arcsec_px`), `summary`, `basis` and `advice`,
  each `{"kind", "level", "topic", "group", "message", numbers}`; `level` is `change` (worth
  changing next time), `ok` (fine as it was) or `info`. Kinds: `sub_length`,
  `read_noise_unknown`, `dither`, `sampling`, `comet_motion`, `f_ratio`, `seeing`, `clipped`,
  `dim`, `long_exposure`, `frames`, `frame_rate`, `rotation`, `partial_exposure`,
  `totality_bracket`. Advice only; a GUI shows `message` and may phrase it.
- **Optics history** (astrocore 0.47, `astrocore.history`): deepskyproc (after stacking) and
  cometproc (after locate) add one row per session and light group to the library's
  `_processed\_calibration\optics_history.csv`; a re-run of a night replaces that night's row (key:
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
- **Trail report** (astrocore 0.45, `astrocore.trails`): deepskyproc's stacks (`report.json` →
  `trails`) and cometproc's locate (`locate.json` → `trails`, also in `stacks.json`) list the
  satellite and plane trails per frame: `{"mode", "frames", "frames_with_trails", "trails",
  "frames_discarded", "masked_fraction", "fixed_features_ignored", "by_frame": [{"frame", "trails":
  [{"x0", "y0", "x1", "y1", "length_px", "angle_deg", "fwhm_px", "reach_px", "level", "snr"}]}],
  "contact_sheet"}` (full-resolution sensor pixels), and draw them in `trails.jpg`.

## Shared site file

Where you observe from, in one file every tool reads: `_tools\astro_site.json` (or the file named
by `ASTRO_SITE`; AstroProc sets it for every run). AstroProc's **Site** tab edits it; tools only
read it, through `astrocore.site` (astrocore 0.27). The file is not in the repository (it is in
`.gitignore`); `astro_site.example.json` shows the format:
`{"version": 1, "name", "latitude", "longitude", "elevation_m", "timezone"}` (degrees north and
east, west and south negative; `timezone` an IANA name, a fixed offset such as `UTC-5`, or `local`).

- **A tool's own site wins.** A tool uses the shared site only when its settings give none (both
  latitude and longitude unset): a site in its settings profile, or given for one run (`--site`,
  `--set`), is used instead. The shared time zone fills the tool's only when the tool has none of
  its own (`local` or unset).
- API: `site.get()` (None with no file or no position), `site.fill(section, lat=..., lon=..., h=...,
  tz=...)` for a tool's settings section, whatever its keys are called, `site.load()` / `save()` /
  `validate()`. A broken file raises an error naming it rather than being ignored.
- Used by cometproc (`site.*`), astroplan (`site.*`), eclipseproc (`general.site_lat`,
  `site_lon`, `site_height_m`, `timezone`), solarproc and lunarproc (`general.site_lat`,
  `site_lon`, `site_h`).
- Tests never read the file on the computer they run on: `run_all_tests.py` and each tool's
  `conftest.py` point `ASTRO_SITE` at a file that does not exist.

## Shared gear file

Your gear lives in one file every tool reads: `_tools\astro_gear.json` (or the file named by
`ASTRO_GEAR`; AstroProc sets it for every run). AstroProc's **Gear** tab edits it; tools only read
it, through `astrocore.gear` (astrocore 0.7). **It is the only source of gear: a tool has no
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
  its accessories, agrees with a FITS header's `FOCALLEN` (5 %; astrocore 1.1.2; two fitting only
  without their accessories are left to the image scale), else the camera's locked setup for frames
  with no focal length (`locked`: one telescope setup per camera, forced; `default` in files before astrocore
  0.35 is read as `locked` and rewritten on save), else its only telescope setup, else the candidates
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
  - measured mirroring (eclipseproc 0.16.5): the pictures clearly mirrored, from the data's own
    geometry, on a setup not ticked `mirrored`. A setup ticked `mirrored` that measures unmirrored
    only warns, and a measurement that can't tell follows the setup.
  The `review_needed` message ends with the resume command including `--gear-confirmed` (and the
  `--gear-setup` used); AstroProc's Continue passes it on. A record of the check goes in the
  session folder (cometproc and deepskyproc: `gear.json`, deepskyproc also `"gear"` in each night's
  `session.json`; planetproc: `"gear"` in each capture's `session.json`
  and `report.json`).
- A tool with no gear file (or no setups) runs as before from EXIF and the built-in camera list,
  and says so; it doesn't pause.
- The built-in list of popular gear is `astrocore/data/gear_db.json` (each entry with its source).

Using it: astroplan 0.5 (its setups; `--gear` picks some), cometproc 0.11 (`--gear-setup`,
`--gear-confirmed`, gear check after inventory and locate), planetproc 0.3 (`--gear-setup`,
`--gear-confirmed`, gear check after scan — camera model — and in process — the planet's measured
disc against the setup's image scale, from JPL Horizons), deepskyproc 0.11 (`--gear-setup`,
`--gear-confirmed`, a setup per light group, gear check after inventory — EXIF — and after stack —
each stack's plate-solved image scale), eclipseproc 0.16 (`--gear-setup`, `--gear-confirmed`,
gear check after inventory — EXIF, and the Moon's radius in totality/annularity or the Sun's in
partial phases against their ephemeris sizes — for a lunar eclipse after hdr — the Moon's
radius per lens/telescope group — and after composite — the mirroring, from 0.16.5) and, from
0.16.7, each frame's focal length (`focal_lengths.csv`, `frame_focal` in gear.json; a warning above
1 % change).

## How the GUI wrapper (AstroProc) uses this

AstroProc (`_tools\astrogui\`, built by setup into `AstroProc.exe`, `AstroProc.app` or `AstroProc` at the top of the AstroProc folder; see
`astrogui-gui-wrapper.md`) contains no tool code. It learns everything from the
tools at run time, so a tool change never needs a GUI rebuild. A tool works fully
in it when:

- **Layout.** It is a folder `_tools\<name>\` with a package `<name>\__main__.py`.
  It runs with its own `.venv\Scripts\python.exe` (else `py -3.13`), with its folder
  as the working directory.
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
  `--config <the profile's settings>`. AstroProc 0.3's Planner tab speaks `astroplan/1`; requests are
  `{"id", "op", ...}`, and answers are `{"id", "ok", "result", "messages"}` or `{"id", "ok": false, "error"}`.
- **Choose….** `info.choose` adds the Run tab's *Choose…* button (see
  *Choosing what to process*). The list command's own options don't have to be
  parsed: AstroProc passes `--root`, `--config` and `--json` to it.
- **Settings file.** A file in the tool folder named `<name>*settings*.json`
  (e.g. `cometproc_settings.json`) is offered as a settings profile.

The GUI passes settings as a `--config` file holding only the non-default keys,
and always adds `--json`.

## Status

- `eclipseproc` 0.16: implements this interface fully, including what AstroProc uses.
  Since 0.15.2 every run is written to its own stamped folder, the first one too (`--out`
  names the first run's folder). Since 0.16.2 `list` and `--only` (`"Solar Eclipse/2024-04-08"`,
  `"Lunar Eclipse"`), with `info.choose`. Since 0.16.3 solar sessions are also found by their
  frames' dates (taken during a solar eclipse and showing the Sun; `general.solar_by_date`), like
  lunar ones, so the folder name needn't say "eclipse". Since 0.16.4 the observing site comes
  from the frames' EXIF GPS when none is set (`general.site_from_gps`: auto, prefer, off), recorded
  in `session.json` `site`.
  Since 0.16 the gear comes only from the shared gear file (requires astrocore >= 0.7; setting
  `camera.pixel_um` removed and ignored with a warning, as is `inventory.moon_sd_arcmin`: the
  Moon's and Sun's sizes come from the ephemeris). `--gear-setup SETUP` / `--gear-confirmed` on
  `run` and every stage. Gear check: EXIF (camera, lens focal length) and the image scale from the
  Moon's radius in totality/annularity (else the Sun's in partial phases) right after the
  inventory; for a lunar eclipse the Moon's radius per lens/telescope after `hdr`. A mismatch
  pauses (exit 3, `review_needed` ending with `--from <next> [--gear-setup ...] --gear-confirmed`);
  continuing skips finished sessions and stays in the same run folder. Record: `<session>\gear.json`
  and `session.json` `gear`; `summary.json` `plate_scale` has the measured scale and implied focal length.
  Since 0.14 total, annular and partial-only solar eclipses (`summary.json`
  `eclipse_type`; setting `general.eclipse_type`): for an annular eclipse stage
  `hdr` writes the ring of fire and Baily's beads to `<session>\ring\` (marker
  `ring/report.json`, reused as `"reused": {"ring": ...}`); for a partial-only
  eclipse it is skipped (stage_done summary `skipped: true`, exit 0).
  Since 0.15 lunar eclipses: sessions are found by the frames' EXIF dates (any
  folder with short exposures taken during a lunar eclipse, e.g. `Moon\2025-03-14`),
  listed in `run_start.sessions` with `"kind": "lunar"` (solar sessions `"solar"`;
  also in `session.json`), written to `_processed\Lunar Eclipse\<date>`. Stage `hdr`
  writes the HDR Moon to `<session>\lunar\` (marker `lunar/report.json`, reused as
  `"reused": {"lunar": ...}`); composite and timelapse work as for the Sun.
  `general.timezone` (IANA name) labels times in local time.
  - stages inventory, calibrate, hdr, composite, timelapse; review point after
    inventory (`"review_points": ["inventory"]`); the review message ends with the
    exact resume command (`--session` and `--config` kept);
  - `info` starts without numpy/scipy; all settings carry `help`, 14 carry `choices`;
    path options use `DIR`/`FILE`, `--session` and `--set SECTION.KEY=VALUE` are
    "(repeatable)";
  - the timelapse stage reports its animated GIFs as `images` (MP4s under `videos`);
  - `eclipseproc_settings.json` in its folder (observing site) is offered as a
    settings profile;
  - `tests/interface_check.py` checks all of the above, with the shared layout and
    archival run folders as before.
- `astrocore` 0.13: shared code (since 0.13 `stack.deband_rows` and `stack.deband_frames`; since 0.12 `deband(local=)` and `stars.detect(noise_in_valid=)`; since 0.11 the finish's `clean_background`, `darken_sky`,
  background colour detail and dark-sky colour balance with a camera-wide reference; since 0.10 `choose` (the list command's items, `--only` ids) and `resolve_sessions(only=)`, `Combined.chosen`, `newest_integrated(nights=)`; since 0.9 `sessions.plan_run_folder` gives every run its own stamped folder, the first one too (`stamp_first=False` for a folder named with `--out`; `outputs=` for a tool's own stage markers, used by cometproc), and `sessions.stamped_folder`; since 0.8 stacking and finishing take the image scale from the gear setup (`run_stack(gear=)`) and have no gear settings of their own; since 0.7 the shared gear file, `gear`, and the built-in gear list; since 0.6 the JPL Horizons client, `horizons`, used by cometproc and astroplan) (frames incl. FITS/JPEG/video, stars, calibration, stacking,
  finishing, rendering, run folders, events, settings, ASTAP plate solving, memory planning,
  the camera table, Gaia, photometric colour, the NGC/IC/Messier catalogue and charts), taken from deepskyproc 0.6 and cometproc 0.7. Tools find it beside them in
  `_tools` (or through `ASTROCORE_PATH`). New file formats plug in with
  `frames.register_reader` / `sessions.register_file_source`; a tool names itself with
  `astrocore.set_program`.
- `deepskyproc` 0.16: implements this interface, built on astrocore (0.7 moved its building
  blocks there; 0.16 needs astrocore 0.13). Since 0.16 each frame's row banding removed before
  stacking and each frame's focal length measured (`stacks/focal_lengths.csv`, `frame_focal` in
  gear.json). Since 0.15 short stacks aligned with help from
  their night, each stack's colour vignetting evened out, row banding that changes along the
  row removed. Since 0.14 a darker, cleaner `natural` look (sky
  about 18 of 255, sky-only parts smoothed, stars in their true colour, edge tints removed,
  no balance from stars inside a nebula). Since 0.13 `list` and `--only TARGET[/NIGHT]`
  (`info.choose`); a target with some nights named is combined from those alone. Since 0.12 every run of a night or of `combined` is
  written to its own stamped folder, the first one too (`<night>_processed-...`,
  `combined_processed-...`). Since 0.11 the gear comes only from the shared gear
  file: each night's light groups are matched to a setup (or `--gear-setup NAME`), whose pixel
  size and focal length give the plate-solve hints, the stack reports' `image_scale_arcsec_px`
  and the chart's scale (`camera.pixel_um` and `platesolve.focal_mm` are gone, ignored with a
  warning); the gear check pauses (exit 3) after inventory (EXIF) and after stack (each stack's
  plate-solved scale, 10 %, with the implied focal length), and continuing with
  `--gear-confirmed` skips nights and targets already done. Since 0.9 the finished pictures' look is chosen with settings that carry `choices`
  (`finish.star_colour` measured/true/white, `finish.star_reduction`, `finish.stretch`,
  `finish.noise_reduction`, `finish.sky_colour` compare/smooth/neutral/keep; the integration's
  `maps.npz` carries the nights' colour agreement for it); folders of the user's own processing are not searched for targets
  (`general.skip_folders`). Reads camera raw, FITS, JPEG/TIFF/PNG-only folders and video; finishes with
  photometric colour (ASTAP + Gaia, else the star balance) and `chart.jpg`. Including:
  - the shared layout, archival run folders (per night and for `combined`) and
    strict JSON;
  - stages inventory, calibrate, stack, integrate, finish, with review points
    after inventory and stack. Finish is fully automatic.

  Re-run behaviour:
  - A finish-only re-run makes a new combined folder that refers to the
    integration it finished (`"reused": {"integrate": "<folder>"}`).
  - Resuming with `--from` runs a night's missing earlier stages instead of
    failing.
  - Re-sorting into a new run folder carries the hand edits of manifest.csv
    and calibration_plan.csv over.

  Since 0.6: any LibRaw camera (Fujifilm X-Trans binned 3x3 to RGGB);
  `general.target_mode` "any" takes every top-level library folder with raw
  files as a target; stack reports carry `image_scale_arcsec_px` when the focal
  length is known; `pip install .` gives a `deepskyproc` command.
  Since 0.7 its settings carry `help` and `choices`.
- `solarproc` 0.1 (needs astrocore 0.25): implements this interface fully, category `solar`.
  Stages scan, process; review point after scan (`_processed\Sun\catalog.csv`, process = no). One
  unit per capture (`session` = capture id, e.g. `"Sun/2026-05-01/sun_1400"`), written to
  `_processed\Sun\<date>\<capture>_processed-<stamp>_v<version>`, and per mosaic (close-ups taken one
  after another, after their panels: `"Sun/2026-05-01/mosaic_1410-1413"`). `list` and `--only`
  (a folder, a capture or a mosaic, which brings its panels), `info.choose`, `extra_commands` (list,
  file). `capture_done` statuses: ok, failed, no_target, `handoff` (taken during a solar eclipse:
  left to eclipseproc, with a warning; `general.eclipse_frames = process` stacks it anyway) and
  `gear_check` (held by the disc's size; resume with `--gear-confirmed`). Gear check: the header check
  after scan, the Sun's measured disc against the setup's image scale in process; the record is
  `gear` in each capture's `session.json` and `report.json`, as planetproc's. Images: `final.jpg`,
  `final.png` (also `final.tif` 16-bit, `stack_linear.tif` and `noise_linear.tif` 32-bit float).
  A settings profile `solarproc_settings.json` (the observing site).
  Since solarproc 0.1.1 its stages and commands are astrocore's (`astrocore.lucky.disctool`,
  `disccli`, 0.26), shared with lunarproc.
- `lunarproc` 0.1 (needs astrocore 0.26): implements this interface fully, category `lunar`, on
  the same shared pipeline as solarproc. Stages scan, process; review point after scan
  (`_processed\Moon\catalog.csv`, process = no). One unit per capture (`"Moon/2026-05-26/moon_0200"`),
  written to `_processed\Moon\<date>\<capture>_processed-<stamp>_v<version>`, per mosaic
  (`"Moon/2026-05-26/mosaic_0220-0223"`) and per colour set (a mono camera's R, G, B and L or IR
  captures combined, after their channels: `"Moon/2026-05-26/colour_0230-0233"`). `list` items of kind
  folder, capture, mosaic and `colour`; `--only` a mosaic or a colour set brings its members.
  `capture_done` statuses as solarproc's (`handoff`: taken during a lunar eclipse, left to
  eclipseproc). Gear record: `gear` in each capture's `session.json` and `report.json`; the Moon's
  phase, libration and colongitude in `report.json`'s `moon`. Images as solarproc's. A settings
  profile `lunarproc_settings.json` (the observing site).
- `planetproc` 0.7 (0.7: sharpening and colour steered by hand-made results with a per-capture fit,
  the `fit` command (an extra command, no root) that learns a reference from a stack and its
  hand-made result, settings with `help` and `choices`; 0.6: `list` and `--only PLANET[/DATE[/CAPTURE]]`, `info.choose` and
  `extra_commands` (list, file, post); 0.5: every run processes the captures again, `--skip-done` leaves out
  finished ones, an unfinished run's leftover files are never written over; 0.4: every run in its own stamped folder, the first one too;
  0.3: gear only from the shared gear file, `--gear-setup`,
  `--gear-confirmed`, gear check pauses; needs astrocore >= 0.7 next to it):
  implements this interface (shared layout, archival run
  folders, strict JSON, `info`, `.venv` via `setup.bat` or AstroProc).
  - Gear check per capture: after `scan`, the camera model (SER/AVI header,
    SharpCap settings, EXIF) and a burst's EXIF lens against the setup, and
    in `auto` captures no setup matches (videos have no EXIF focal length:
    the camera's locked setup or a folder override matches them); in
    `process`, after extraction, the planet's disc in pixels against the
    setup's image scale and the planet's angular diameter that night (JPL
    Horizons via `astrocore.horizons`, cached under
    `_calibration\planetproc\horizons`, else a built-in ephemeris; Saturn by
    its ring span). More than 10 % off holds the capture back (nothing
    written) and the pause gives the implied effective focal length. A
    process-stage pause resumes with `run --from process --gear-confirmed`,
    which processes only the held captures (also after `--reprocess`).
    Recorded in `session.json`/`report.json` (`gear`) and `catalog.csv`
    (`gear_setup`, `gear_check`). Held captures end with `capture_done`
    status `gear_check`, `session_done` status `paused`.
  - Stages: scan, process; review point after scan. At the review you edit
    `_processed\catalog.csv`: `process` = no leaves a capture out, `planet`
    corrects it; later scans keep those edits.
  - One unit per capture (`session` = capture id, e.g.
    `"Jupiter/2025-01-10/2025-01-10-0300_0_"`; date from the folder names).
    The process stage's events come inside each capture's session.
  - Run folders: each run of a capture writes `<capture>_processed-<YYYYMMDD-HHMM>_v<version>`
    (a plain `<capture>` folder from before 0.4 counts as its oldest run). Every run processes
    the selected captures again into new folders; `--skip-done` leaves out captures that already
    have a result; `--overwrite` writes into the newest. `session.json` per capture; `index.html` and
    `catalog.csv` (`results`, `latest`) treat the run folders as versions.
  - `--root` may be the library or a planet folder inside it. Extra
    commands `file` and `post` (AstroProc 0.2 offers them under *Other*); extra
    event `capture_done`.
- `cometproc` 0.13 (0.13: `list` and `--only FOLDER[/NIGHT]`, `info.choose`; needs astrocore 0.10; 0.12: every run of a night in its own stamped folder, the first one too, with astrocore 0.9's rule; 0.11: gear only from the shared gear file, `--gear-setup`, gear check pauses): implements this interface, built on astrocore (no longer needs
  deepskyproc) (shared layout, archival run
  folders, strict JSON, `info` with setting `help` / `choices`).
  - Stages: inventory, calibrate (deepskyproc's), locate, stack, finish; review
    points after inventory and locate.
  - No extra commands since 0.9: observing plans moved to astroplan (`cometproc plan`
    only says so, exit 2).
  - One unit per comet folder and night (`session` =
    `"<comet folder> <YYYY-MM-DD>"`); finished pictures in `<night run folder>\finished\`.
  - Reads camera raw, FITS, video (SER/AVI/MP4) and JPEG/TIFF/PNG; optional
    ASTAP plate solving; Gaia photometry and Horizons orbit vectors (internet,
    cached).
- `astroplan` 0.5 (0.5: setups only from the shared gear file): the target planner (category `planning`), built on astrocore. Stage
  `plan` (and `run`, which plans the watch list `plan.targets`); no review points. Extra commands
  (`info.extra_commands`, `--root` optional): `sky` (what's up on a night or at `--time HH:MM`,
  ranked for the gear; `--kind` with choices, repeatable; results in
  `_plans\_sky\sky-<night>[_HHMM]_<stamp>_v<version>\`, images sky_map.png and tonight.png) and
  `update` (comet and asteroid orbit lists from JPL's Small-Body Database into
  `_calibration\astroplan\orbits\`; exit 4 when JPL can't be reached), `eclipses` (lunar and
  solar eclipses ahead for the site, `--months`; `_plans\_eclipses\`), and `shoot` (a shooting plan
  for the eclipse on `--date`; `_plans\_eclipses\shoot-<date>_...`). Live view: `serve`
  (`info.interactive`, protocol `astroplan/1`; ops hello, sky, plan, eclipses, names, update, quit). Options
  `--target NAME` (repeatable: comets, asteroids, planets, the Moon, NGC/IC/Messier objects,
  RA,Dec), `--start`, `--days`, `--site`, `--gear` (repeatable: some of your gear setups). One session per target (`session` = the target's name, `out` =
  its new `_plans\<target>\plan-...` folder); `stage_done.outputs.images` = best_night.png and
  field.png. `astroplan_settings.json` (site, watch list) is offered as a profile.
  `--root` is the library (plans are written, nothing is read); `plan` works without it.
- `astrogui` 0.5.0: the GUI wrapper (0.5: the Run tab's *Choose…* button for tools with `info.choose`; 0.4.3: the Run tab's *Overwrite* tooltip says every run gets its own stamped folder; 0.4: the Gear tab, editing the shared gear file, and the Run tab's Gear setup (`--gear-setup`, Continue after a gear check adds `--gear-confirmed`); 0.3: the Planner tab for tools with `info.interactive`; 0.2.3: an
  option with the metavar `NAME`, such as astroplan's `--target NAME`, is a text field, not a folder picker) (also notices changes in shared code such as astrocore) for every tool above (run, review and
  continue, other commands, settings profiles with descriptions, queue, results
  browser). Known cosmetic quirk: a `session_start` resets finished stage chips
  to pending, so a stage that ran once before the sessions (planetproc's scan)
  shows pending again once the captures start.
- Tests: `_tools\run_all_tests.bat` (or `.sh`, or `python run_all_tests.py [--quick]`) runs
  astrocore's, deepskyproc's, cometproc's, astroplan's, planetproc's and AstroProc's tests (AstroProc's include the Planner tab with real Qt), each with its tool's Python.
- Open idea: one gallery (`index.html`) covering every tool's results.
