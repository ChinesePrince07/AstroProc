"""Optics and sky history across nights: one row per session, a flag when a setup drifts.

Every night's run already measures its stars (the inventory's star size, elongation, star count and
sky level per frame) and knows its gear (gear.json). One night says little about the optics: the
seeing changes from night to night. Many nights on one setup do (a night's light groups count as one night): a setup whose stars have grown by
a quarter over a month has lost its focus, collimation or spacing, whatever the seeing did.

    <library>\\_processed\\_calibration\\optics_history.csv     one row per session and light group

A row: the night, the tool and its version, the target, the light group, the gear setup (or the
camera and focal length when no setup matched), ISO and exposure, the accepted lights' medians of
star size (pixels, and arcseconds when the image scale is known), elongation, star count and sky
level, the target's median altitude, the Moon's illuminated share, altitude and distance from the
target (from the shared site file, astrocore.site; blank without one), and the run folder.

A re-run of a night replaces that night's row (the key is tool, target, night and light group), so
each session counts once; the earlier run folders stay where they are, never touched. Rows of other
nights, and rows the tools did not write, are kept as they are.

`drift` compares a setup's newest nights with its earlier ones and says when something moved:

    "star size up 31 % since October 2026 on this setup (3.4" against 2.6" over 5 earlier nights):
     check focus, collimation and spacing (or a spell of poor seeing)"

It is rule-based and only reports: no result changes. deepskyproc writes its rows after stacking,
cometproc after locate (when the image scale is measured), and each run folder gets
optics_history.json (its rows and the drift findings for its setups) and the log a line each.
AstroProc's Results tab draws a chart per setup from the CSV (Optics history).

This module's top level uses the standard library only, so AstroProc can load it straight from the
file (as it does site.py) to read the CSV and judge the drift; building rows (numpy, the ephemeris)
imports what it needs inside the functions.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import os
import statistics
import tempfile
from pathlib import Path

FILE = "optics_history.csv"
RUN_FILE = "optics_history.json"
FORMAT = 1
COLUMNS = ["night", "start", "end", "tool", "version", "target", "group", "setup", "camera", "focal_mm", "iso",
           "exposure_s", "frames", "fwhm_px", "fwhm_arcsec", "scale_arcsec_px", "elongation", "stars", "sky",
           "altitude_deg", "moon_illumination", "moon_altitude_deg", "moon_separation_deg", "site", "run",
           "updated"]
KEY = ("tool", "target", "night", "group")
NUMERIC = {"focal_mm", "iso", "exposure_s", "frames", "fwhm_px", "fwhm_arcsec", "scale_arcsec_px", "elongation",
           "stars", "sky", "altitude_deg", "moon_illumination", "moon_altitude_deg", "moon_separation_deg"}

RECENT = 2                  # the newest nights of a setup, compared with ...
MIN_EARLIER = 2             # ... at least this many earlier ones (so a setup needs 4 nights)
SIZE_RISE = 1.25            # star size 25 % above the earlier sessions' median: a warning
SIZE_FALL = 0.8             # 20 % below: worth knowing (something that was changed helped)
ELONG_RISE = 0.15           # elongation this much above the earlier sessions' median ...
ELONG_MIN = 1.3             # ... and at least this: a warning
STARS_DROP = 0.5            # star count below half the earlier sessions' (same exposure): worth knowing
ALT_LOWER = 15.0            # the targets this many degrees lower than before: noted (low targets swell stars)
MOON_BRIGHT = 0.5           # the Moon more than half lit and up ...
MIN_FRAMES = 3              # a light group with fewer accepted lights gets no row

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


# ============================================================================ small helpers
def _f(x, default=float("nan")) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def _med(vals) -> float:
    v = [x for x in (_f(a) for a in vals) if math.isfinite(x)]
    return float(statistics.median(v)) if v else float("nan")


def _time(text) -> dt.datetime | None:
    if isinstance(text, dt.datetime):
        return text
    if not text:
        return None
    import re        # Python 3.10 reads only 3 or 6 digits of a second's fraction
    s = re.sub(r"\.(\d+)", lambda m: "." + (m.group(1) + "000000")[:6], str(text), count=1)
    try:
        return dt.datetime.fromisoformat(s)
    except ValueError:
        return None


def _read_json(p: Path) -> dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def month(night: str) -> str:
    """'2026-10-14' -> 'October 2026' (the night itself when it isn't a date)."""
    try:
        d = dt.date.fromisoformat(str(night)[:10])
    except ValueError:
        return str(night)
    return f"{MONTHS[d.month - 1]} {d.year}"


def setup_of(row: dict) -> str:
    """The setup a row belongs to: its gear setup's name, else its camera and focal length."""
    s = (row.get("setup") or "").strip()
    if s:
        return s
    cam = (row.get("camera") or "").strip() or "unknown camera"
    f = _f(row.get("focal_mm"))
    return f"{cam} at {f:.0f} mm (no setup)" if math.isfinite(f) else f"{cam} (no setup)"


def path(processed: str | Path) -> Path:
    """<processed>\\_calibration\\optics_history.csv."""
    return Path(processed) / "_calibration" / FILE


def processed_dir(library: str | Path, settings: dict | None = None) -> Path:
    """The library's shared output folder (general.output_dirname, _processed by default)."""
    name = ((settings or {}).get("general") or {}).get("output_dirname") or "_processed"
    return Path(library) / name


# ============================================================================ the CSV
def read(csv_path: str | Path) -> list[dict]:
    """The rows of optics_history.csv (numbers as floats, missing ones NaN); [] when there is none."""
    try:
        with open(csv_path, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
    except OSError:
        return []
    out = []
    for r in rows:
        d = {k: (v if v is not None else "") for k, v in r.items() if k is not None}
        for k in NUMERIC:
            if k in d:
                d[k] = _f(d[k])
        out.append(d)
    return out


def _cell(v) -> str:
    if isinstance(v, float):
        return "" if not math.isfinite(v) else f"{v:.6g}"
    return "" if v is None else str(v)


def write(csv_path: str | Path, rows: list[dict]) -> Path:
    """Write the whole table (sorted by night, start, tool, target, group), atomically: a half-written
    file never replaces a good one. Columns this version doesn't know (a newer tool's) are kept."""
    p = Path(csv_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    extra = []
    for r in rows:
        extra += [k for k in r if k not in COLUMNS and k not in extra]
    cols = COLUMNS + extra
    rows = sorted(rows, key=lambda r: (str(r.get("night", "")), str(r.get("start", "")), str(r.get("tool", "")),
                                       str(r.get("target", "")), str(r.get("group", ""))))
    fd, tmp = tempfile.mkstemp(prefix=".optics_history-", suffix=".csv", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({k: _cell(r.get(k)) for k in cols})
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return p


def _key(r: dict) -> tuple:
    return tuple(str(r.get(k, "")) for k in KEY)


def upsert(csv_path: str | Path, new: list[dict]) -> list[dict]:
    """Add these rows, replacing any with the same tool, target, night and group (a re-run of that
    night); returns the whole table."""
    keys = {_key(r) for r in new}
    rows = [r for r in read(csv_path) if _key(r) not in keys] + list(new)
    write(csv_path, rows)
    return rows


# ============================================================================ drift
def by_setup(rows: list[dict]) -> dict[str, list[dict]]:
    """The sessions of each setup, oldest first."""
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(setup_of(r), []).append(r)
    for v in out.values():
        v.sort(key=lambda r: (str(r.get("night", "")), str(r.get("start", ""))))
    return out


def nights(rows: list[dict]) -> list[dict]:
    """One entry per night of a setup's rows, oldest first: a night with several light groups (two
    exposures, say) counts once. Star size, elongation, altitude and the Moon are the frame-weighted
    means of its groups; star count, sky and exposure are its largest group's (they depend on the
    exposure). Keeps "groups" (how many) and the largest group's other fields."""
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(str(r.get("night", "")), []).append(r)
    out = []
    for night in sorted(by):
        rs = by[night]
        main = max(rs, key=lambda r: _f(r.get("frames"), 0.0))
        d = dict(main)

        def wmean(k):
            pairs = [(_f(r.get(k)), max(_f(r.get("frames"), 1.0), 1.0)) for r in rs]  # noqa: B023 (used in this iteration)
            pairs = [(v, w) for v, w in pairs if math.isfinite(v)]
            return sum(v * w for v, w in pairs) / sum(w for _v, w in pairs) if pairs else float("nan")
        for k in ("fwhm_px", "fwhm_arcsec", "elongation", "altitude_deg", "moon_illumination", "moon_altitude_deg",
                  "moon_separation_deg"):
            d[k] = wmean(k)
        if any(not math.isfinite(_f(r.get("fwhm_arcsec"))) for r in rs):
            d["fwhm_arcsec"] = float("nan")
        d["frames"] = sum(_f(r.get("frames"), 0.0) for r in rs)
        d["start"] = min(str(r.get("start", "")) for r in rs)
        d["groups"] = len(rs)
        out.append(d)
    return out


def size_metric(rows: list[dict]) -> tuple[str, str]:
    """('fwhm_arcsec', '"') when every row has the star size in arcseconds, else ('fwhm_px', ' px')."""
    if rows and all(math.isfinite(_f(r.get("fwhm_arcsec"))) for r in rows):
        return "fwhm_arcsec", '"'
    return "fwhm_px", " px"


def _finding(kind: str, level: str, setup: str, message: str, **numbers) -> dict:
    f = {"kind": kind, "level": level, "setup": setup, "message": message}
    f.update({k: (round(v, 3) if isinstance(v, float) and math.isfinite(v) else
                  (None if isinstance(v, float) else v)) for k, v in numbers.items()})
    return f


def drift(rows: list[dict], setup: str = "") -> list[dict]:
    """What moved on one setup: its newest RECENT nights against the earlier ones (rows: that
    setup's rows, any order; a night's light groups count as one night, see `nights`). Findings
    {"kind", "level" ("warning" / "info"), "setup", "message", numbers}: star size up (focus,
    collimation, spacing) or down, elongation up (tilt, collimation, tracking), fewer stars at the
    same exposure (dew, transparency), or steady. [] when the setup has fewer than
    RECENT + MIN_EARLIER nights."""
    setup = setup or (setup_of(rows[0]) if rows else "")
    rows = nights(rows)
    if len(rows) < RECENT + MIN_EARLIER:
        return []
    recent, earlier = rows[-RECENT:], rows[:-RECENT]
    k, unit = size_metric(rows)
    out: list[dict] = []
    n_e = len(earlier)
    since = month(earlier[-1].get("night", ""))
    over = f"over {n_e} earlier night{'s' if n_e != 1 else ''}"
    s_r, s_e = _med(r.get(k) for r in recent), _med(r.get(k) for r in earlier)
    a_r, a_e = _med(r.get("altitude_deg") for r in recent), _med(r.get("altitude_deg") for r in earlier)
    lower = a_e - a_r if math.isfinite(a_r) and math.isfinite(a_e) else float("nan")
    alt_note = (f"; the targets were lower than before ({a_r:.0f}° against {a_e:.0f}°), which alone swells stars"
                if lower >= ALT_LOWER else "")
    moon = [r for r in recent if _f(r.get("moon_illumination")) > MOON_BRIGHT and _f(r.get("moon_altitude_deg")) > 0]
    moon_note = "; the Moon was up and bright on the newest nights" if len(moon) == len(recent) else ""
    nums = dict(recent=[r.get("night") for r in recent], earlier_sessions=n_e, metric=k,
                altitude_recent=a_r, altitude_earlier=a_e)
    if math.isfinite(s_r) and math.isfinite(s_e) and s_e > 0:
        ratio = s_r / s_e
        if ratio >= SIZE_RISE:
            out.append(_finding("star_size", "warning", setup,
                                f"star size up {ratio - 1:.0%} since {since} on this setup ({s_r:.2f}{unit} against "
                                f"{s_e:.2f}{unit} {over}): check focus, collimation and spacing (or a spell of "
                                f"poor seeing){alt_note}", ratio=ratio, size_recent=s_r, size_earlier=s_e, **nums))
        elif ratio <= SIZE_FALL:
            out.append(_finding("star_size", "info", setup,
                                f"star size down {1 - ratio:.0%} since {since} on this setup ({s_r:.2f}{unit} against "
                                f"{s_e:.2f}{unit} {over}): sharper than before (better focus or seeing)",
                                ratio=ratio, size_recent=s_r, size_earlier=s_e, **nums))
    e_r, e_e = _med(r.get("elongation") for r in recent), _med(r.get("elongation") for r in earlier)
    if math.isfinite(e_r) and math.isfinite(e_e) and e_r >= max(ELONG_MIN, e_e + ELONG_RISE):
        out.append(_finding("elongation", "warning", setup,
                            f"stars less round since {since} on this setup (elongation {e_r:.2f} against {e_e:.2f} "
                            f"{over}): check tilt and collimation, or the tracking and balance if it is the "
                            "same direction in every frame", elongation_recent=e_r, elongation_earlier=e_e, **nums))
    # fewer stars at the same exposure: compare only like with like
    exp_r = _med(r.get("exposure_s") for r in recent)
    same = [r for r in earlier if math.isfinite(exp_r) and abs(_f(r.get("exposure_s")) - exp_r) <= 0.25 * exp_r]
    c_r, c_e = _med(r.get("stars") for r in recent), _med(r.get("stars") for r in same)
    if len(same) >= MIN_EARLIER and math.isfinite(c_r) and c_e > 0 and c_r < STARS_DROP * c_e:
        out.append(_finding("stars", "info", setup,
                            f"{1 - c_r / c_e:.0%} fewer stars than on earlier nights at the same exposure "
                            f"({c_r:.0f} against {c_e:.0f}): dew on the optics, haze or a brighter sky{moon_note}"
                            f"{alt_note}", stars_recent=c_r, stars_earlier=c_e, **nums))
    if not out and math.isfinite(s_r) and math.isfinite(s_e):
        out.append(_finding("steady", "info", setup,
                            f"steady: star size {s_r:.2f}{unit} on the newest nights against {s_e:.2f}{unit} {over}, "
                            f"elongation {e_r:.2f}", size_recent=s_r, size_earlier=s_e, **nums))
    return out


def summary(rows: list[dict]) -> dict[str, dict]:
    """Every setup: {"sessions": its rows oldest first, "nights": one per night (`nights`), "metric",
    "unit", "findings"} (AstroProc's chart draws the nights, its table the sessions)."""
    out = {}
    for s, rs in by_setup(rows).items():
        ns = nights(rs)
        k, unit = size_metric(ns)
        out[s] = {"sessions": rs, "nights": ns, "metric": k, "unit": unit.strip() or "px", "findings": drift(rs, s)}
    return out


# ============================================================================ building a night's rows
def _local_tz(site: dict | None):
    tz = (site or {}).get("timezone")
    if tz and tz not in ("", "local"):
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(str(tz))
        except Exception:  # noqa: BLE001 - no tz database (Windows without tzdata): the computer's zone
            return None
    return None


def _aware(t: dt.datetime, tz) -> dt.datetime:
    if t.tzinfo is not None:
        return t
    return t.replace(tzinfo=tz) if tz is not None else t.astimezone()


def sky_at(times: list[dt.datetime], ra: float | None, dec: float | None, site: dict | None) -> dict:
    """The target's median altitude and the Moon's (illuminated share, altitude, distance from the
    target) at the middle of the session, from the site. {} without a site or times."""
    if not site or site.get("latitude") is None or site.get("longitude") is None or not times:
        return {}
    from . import sunmoon
    lat, lon, h = float(site["latitude"]), float(site["longitude"]), _f(site.get("elevation_m"), 0.0)
    tz = _local_tz(site)
    ts = sorted(_aware(t, tz) for t in times)
    out: dict = {}
    if ra is not None and dec is not None:
        picks = [ts[0], ts[len(ts) // 2], ts[-1]] if len(ts) > 2 else ts
        alts = [sunmoon.altaz(ra, dec, sunmoon.positions(t, lat, lon, h)["lst"], lat)[0] for t in picks]
        out["altitude_deg"] = float(statistics.median(alts))
    mid = ts[len(ts) // 2]
    p = sunmoon.positions(mid, lat, lon, h)
    (ra_s, de_s, _), (ra_m, de_m, _) = p["sun"], p["moon"]
    elong, _pa = sunmoon.separation_pa(ra_s, de_s, ra_m, de_m)
    out["moon_illumination"] = (1 - math.cos(math.radians(elong))) / 2
    out["moon_altitude_deg"] = sunmoon.altaz(ra_m, de_m, p["lst"], lat)[0]
    if ra is not None and dec is not None:
        out["moon_separation_deg"] = sunmoon.separation_pa(ra, dec, ra_m, de_m)[0]
    return out


def _target_coords(out: Path, target: str) -> tuple[float | None, float | None]:
    """Where the target is: a comet's solved field centre (locate.json), else the catalogue's object
    the target folder names (astrocore.skycat)."""
    sky = (_read_json(out / "locate.json").get("sky") or {}) if (out / "locate.json").is_file() else {}
    ra, dec = _f(sky.get("field_centre_ra_deg")), _f(sky.get("field_centre_dec_deg"))
    if math.isfinite(ra) and math.isfinite(dec):
        return ra, dec
    try:
        from . import skycat
        o = skycat.find(target)
    except Exception:  # noqa: BLE001 - no catalogue: no altitude
        o = None
    return (float(o.ra), float(o.dec)) if o is not None else (None, None)


def _gear_of(gear: dict, group: str) -> dict:
    return ((gear.get("groups") or {}).get(group) or {}) if gear.get("groups") else gear


def night_rows(out: str | Path, tool: str, version: str, target: str, night: str = "",
               site: dict | None = None, processed: str | Path | None = None) -> list[dict]:
    """The rows of one night's run folder: one per light group with at least MIN_FRAMES accepted
    lights, from manifest.csv (the accepted lights' medians), gear.json (setup, camera, focal
    length, image scale: the measured one, else the setup's), the stacks' or locate's measured star
    size and scale, and the site (altitude, Moon). site: the shared site (None: blank columns)."""
    out = Path(out)
    try:
        with open(out / "manifest.csv", newline="", encoding="utf-8") as fh:
            man = list(csv.DictReader(fh))
    except OSError:
        return []
    groups: dict[str, list[dict]] = {}
    for r in man:
        if r.get("cls") == "light" and r.get("group"):
            groups.setdefault(r["group"], []).append(r)
    gear = _read_json(out / "gear.json")
    loc = _read_json(out / "locate.json") if (out / "locate.json").is_file() else {}
    stacks = {}
    for rp in sorted((out / "stacks").glob("*/report.json")):
        rep = _read_json(rp)
        stacks[rep.get("group") or rp.parent.name] = rep
    ra, dec = _target_coords(out, target)
    run = out.name
    if processed is not None:
        try:
            run = str(out.resolve().relative_to(Path(processed).resolve())).replace(os.sep, "\\")
        except ValueError:
            run = str(out)
    now = dt.datetime.now().isoformat(timespec="seconds")
    rows = []
    for g, ls in sorted(groups.items()):
        if len(ls) < MIN_FRAMES:
            continue
        times = [t for t in (_time(r.get("timestamp")) for r in ls) if t is not None]
        ge = _gear_of(gear, g)
        rep = stacks.get(g, {})
        scale = _f(rep.get("image_scale_arcsec_px"))
        if not scale > 0 and loc:
            scale = _f((loc.get("sky") or {}).get("measured_scale_arcsec_px"))
        for k in ("measured_scale_arcsec_px", "expected_scale_arcsec_px"):
            if not scale > 0:
                scale = _f(ge.get(k))
        fwhm = _med(r.get("fwhm_px") for r in ls)
        cams = [r.get("camera") or "" for r in ls]
        row = {"night": night or (min(times).date().isoformat() if times else ""),
               "start": min(times).isoformat(timespec="seconds") if times else "",
               "end": max(times).isoformat(timespec="seconds") if times else "",
               "tool": tool, "version": version, "target": target, "group": g,
               "setup": ge.get("setup") or "", "camera": max(set(cams), key=cams.count) if cams else "",
               "focal_mm": _f(ge.get("focal_mm"), _med(r.get("focal_mm") for r in ls)),
               "iso": _med(r.get("iso") for r in ls), "exposure_s": _med(r.get("exposure_s") for r in ls),
               "frames": float(len(ls)), "fwhm_px": fwhm,
               "fwhm_arcsec": fwhm * scale if scale > 0 and math.isfinite(fwhm) else float("nan"),
               "scale_arcsec_px": scale if scale > 0 else float("nan"),
               "elongation": _med(r.get("elong") for r in ls), "stars": _med(r.get("stars") for r in ls),
               "sky": _med(r.get("sky") for r in ls), "site": (site or {}).get("name") or "",
               "run": run, "updated": now}
        try:
            row.update(sky_at(times, ra, dec, site))
        except Exception:  # noqa: BLE001 - the ephemeris must not lose the row
            pass
        rows.append(row)
    return rows


def _site():
    try:
        from . import site as _s
        return _s.get()
    except Exception:  # noqa: BLE001 - a broken site file: no altitude or Moon, the row still counts
        return None


def markdown(rows: list[dict], findings: list[dict], csv_path: Path) -> str:
    lines = ["# Optics history", "", f"This night's row{'s' if len(rows) != 1 else ''} in `{csv_path}`.", ""]
    if findings:
        lines += ["## Each setup across nights", ""]
        lines += [f"- **{f['setup']}**: {f['message']}" for f in findings]
        lines.append("")
    else:
        lines += [f"Not enough nights yet to compare (a setup needs {RECENT + MIN_EARLIER}).", ""]
    lines += ["| group | setup | frames | star size (px) | star size (\") | elongation | stars | altitude | Moon |",
              "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        def v(k, fmt, unit=""):
            x = _f(r.get(k))  # noqa: B023 (used in this iteration)
            return format(x, fmt) + unit if math.isfinite(x) else "–"
        moon = (f"{_f(r.get('moon_illumination')):.0%} lit, {v('moon_altitude_deg', '.0f', '°')}"
                if math.isfinite(_f(r.get("moon_illumination"))) else "–")
        lines.append(f"| {r['group']} | {setup_of(r)} | {v('frames', '.0f')} | {v('fwhm_px', '.2f')} | "
                     f"{v('fwhm_arcsec', '.2f')} | {v('elongation', '.2f')} | {v('stars', '.0f')} | "
                     f"{v('altitude_deg', '.0f', '°')} | {moon} |")
    lines += ["", "Rule-based (astrocore.history); it only reports: no result changes. AstroProc's Results tab "
              "draws each setup's history (Optics history).", ""]
    return "\n".join(lines)


def night(out: str | Path, tool: str, version: str, processed: str | Path, reporter=None, title: str = "",
          target: str = "", night_name: str = "", site: dict | None | bool = True) -> dict:
    """Add a night's rows to the library's optics_history.csv, judge its setups' drift, write
    optics_history.json and .md into the run folder and log them. site: True for the shared site
    file, None for none, or a site dict. Never fails a run: on an error it logs a note and returns {}."""
    try:
        out = Path(out)
        s = _site() if site is True else site
        rows = night_rows(out, tool, version, target, night_name, s, processed)
        if not rows:
            return {}
        cp = path(processed)
        table = upsert(cp, rows)
        groups = by_setup(table)
        findings = []
        for name in dict.fromkeys(setup_of(r) for r in rows):
            findings += drift(groups.get(name, []), name)
        rep = {"format": FORMAT, "tool": tool, "title": title, "csv": str(cp), "rows": rows, "findings": findings}
        from .events import clean, write_json
        write_json(out / RUN_FILE, clean(rep))
        (out / RUN_FILE.replace(".json", ".md")).write_text(markdown(rows, findings, cp), encoding="utf-8")
        if reporter is not None:
            pre = f"{title}: " if title else ""
            n = {name: len(nights(groups.get(name, []))) for name in dict.fromkeys(setup_of(r) for r in rows)}
            reporter.info(f"{pre}optics history: {len(rows)} row{'s' if len(rows) != 1 else ''} in {cp} ("
                          + ", ".join(f"{k}: {v} night{'s' if v != 1 else ''}" for k, v in n.items()) + ")")
            for f in findings:
                if f["level"] == "warning":
                    reporter.warning(f"{pre}optics history: {f['setup']}: {f['message']}")
                else:
                    reporter.info(f"  {f['setup']}: {f['message']}")
        return {**rep, "outputs": {"optics_history": str(out / RUN_FILE.replace(".json", ".md")),
                                   "optics_history_json": str(out / RUN_FILE), "optics_history_csv": str(cp)}}
    except Exception as e:  # noqa: BLE001 - the history must not stop processing
        if reporter is not None:
            reporter.info(f"optics history not written ({type(e).__name__}: {e})")
        return {}
