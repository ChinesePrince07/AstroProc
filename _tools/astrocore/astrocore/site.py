"""The shared site file: where you observe from, one file for every tool.

astro_site.json in the tools folder (next to astro_gear.json), or the file named by the ASTRO_SITE
environment variable. AstroProc's Site tab edits it; tools only read it. It is not in the
repository (.gitignore): astro_site.example.json shows the format.

    {"version": 2, "locked": null, "sites": [
        {"name": "Home", "latitude": 51.4779, "longitude": -0.0015, "elevation_m": 45.0,
         "timezone": "Europe/London"},
        {"name": "Dark-sky site", "latitude": 54.2, "longitude": -2.1, "elevation_m": 300.0,
         "timezone": "Europe/London"}]}

Several named sites. A tool with no way to tell which one it was (the planner, a comet's position)
uses the *locked* site, else the first in the list; so put the site you use most first. A tool that
can tell (eclipseproc reads the frames' GPS) takes the nearest saved site within MATCH_KM, unless one
is locked: a locked site is always used, as a camera's locked gear setup is. An older one-site file
(version 1, the site's fields at the top level) still loads, as a single unlocked site.

A tool uses it when its own settings give no site: a site in a tool's settings profile, or one
given on its command line (--site, --set), always wins. fill() does that for a tool's settings
section, whatever its keys are called.

    site = get()                           # None when there is no file or it has no position
    fill(cfg["site"])                      # cometproc / astroplan keys
    fill(cfg["general"], lat="site_lat", lon="site_lon", h="site_h", tz=None)

This module uses the standard library only, so AstroProc can load it straight from the file.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import tempfile
from pathlib import Path

FILE_NAME = "astro_site.json"
EXAMPLE_NAME = "astro_site.example.json"
VERSION = 2
MATCH_KM = 25.0                            # a saved site this close to the frames' GPS is where they were taken
FIELDS = ("name", "latitude", "longitude", "elevation_m", "timezone")
NO_TIMEZONE = (None, "", "local")          # "local": this computer's zone, which the tools assume anyway


def default_path() -> Path:
    """ASTRO_SITE if set, else <tools folder>/astro_site.json (the folder holding astrocore)."""
    env = os.environ.get("ASTRO_SITE")
    if env:
        return Path(env)
    # <tools>/astrocore/astrocore/site.py
    return Path(__file__).resolve().parents[2] / FILE_NAME


def empty() -> dict:
    return {"version": VERSION, "name": "", "latitude": None, "longitude": None, "elevation_m": 0.0,
            "timezone": "local"}


def _num(v, what: str):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    bad = ValueError(f"{what} is not a number: {v!r}")
    if isinstance(v, bool):
        raise bad
    try:
        x = float(v)
    except (TypeError, ValueError) as e:
        raise bad from e
    if not math.isfinite(x):
        raise bad
    return x


def normalise(data: dict) -> dict:
    """The fields in their types (numbers as floats, empty text as None); unknown keys kept.
    Raises ValueError for a value that is not a number where one is needed."""
    s = empty()
    for k, v in data.items():
        if k not in s:
            s[k] = v
    s["name"] = str(data.get("name") or "").strip()
    for k in ("latitude", "longitude"):
        s[k] = _num(data.get(k), k)
    h = _num(data.get("elevation_m"), "elevation")
    s["elevation_m"] = 0.0 if h is None else h
    tz = data.get("timezone")
    s["timezone"] = str(tz).strip() if tz not in (None, "") else "local"
    s["version"] = VERSION
    return s


def validate(site: dict) -> list[str]:
    """What is wrong with a (normalised) site, as sentences; [] when it is fine. An empty site
    (no position) is fine: it is the same as having no file."""
    out = []
    lat, lon = site.get("latitude"), site.get("longitude")
    if (lat is None) != (lon is None):
        out.append("latitude and longitude go together: set both or neither")
    if lat is not None and not -90 <= lat <= 90:
        out.append(f"latitude {lat} is outside -90 to 90 (degrees north; south is negative)")
    if lon is not None and not -180 <= lon <= 180:
        out.append(f"longitude {lon} is outside -180 to 180 (degrees east; west is negative)")
    h = site.get("elevation_m") or 0.0
    if not -500 <= h <= 9000:
        out.append(f"elevation {h} m is not a height on Earth (-500 to 9000 m)")
    return out


def _site_list(data: dict) -> tuple[list[dict], str | None]:
    """(raw site dicts, locked name) from file data of either version."""
    if isinstance(data.get("sites"), list):
        locked = data.get("locked")
        return [s for s in data["sites"] if isinstance(s, dict)], (str(locked).strip() or None) if locked else None
    return [data], None                    # version 1: the site's fields at the top level


def validate_all(sites: list[dict], locked: str | None) -> list[str]:
    """What is wrong with a list of (normalised) sites and the locked name; [] when it is fine.
    One site may be empty (no position: the same as no file); with several, each needs a name
    that is not repeated and a position."""
    out = []
    for s in sites:
        out += [f"{s.get('name') or 'a site'}: {m}" for m in validate(s)] if len(sites) > 1 else validate(s)
    if len(sites) > 1:
        names = [s["name"] for s in sites]
        if any(not n for n in names):
            out.append("with several sites each needs a name")
        dup = sorted({n for n in names if n and names.count(n) > 1})
        if dup:
            out.append("site names must be different: " + ", ".join(dup))
        for s in sites:
            if s["name"] and (s["latitude"] is None or s["longitude"] is None):
                out.append(f"{s['name']}: needs a latitude and longitude")
    if locked and locked not in [s["name"] for s in sites]:
        out.append(f"the locked site {locked!r} is not in the list")
    return out


def load_all(path: str | Path | None = None) -> dict:
    """Every saved site, normalised: {"sites": [site, ...], "locked": name or None}. No file ->
    one empty site. A file that cannot be read or is not valid raises ValueError."""
    p = Path(path) if path else default_path()
    if not p.is_file():
        return {"sites": [empty()], "locked": None}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"{p}: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"{p}: not a site file")
    raw, locked = _site_list(data)
    try:
        sites = [normalise(s) for s in raw] or [empty()]
    except ValueError as e:
        raise ValueError(f"{p}: {e}") from e
    problems = validate_all(sites, locked)
    if problems:
        raise ValueError(f"{p}: " + "; ".join(problems))
    return {"sites": sites, "locked": locked}


def save_all(sites: list[dict], locked: str | None = None, path: str | Path | None = None) -> Path:
    """Check and write the site file (atomically). Raises ValueError listing the problems."""
    norm = [normalise(s) for s in sites] or [empty()]
    locked = (locked or "").strip() or None
    problems = validate_all(norm, locked)
    if problems:
        raise ValueError("; ".join(problems))
    p = Path(path) if path else default_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    body = {"version": VERSION, "locked": locked, "sites": [{k: v for k, v in s.items() if k != "version"}
                                                           for s in norm]}
    _write(p, body)
    return p


def _write(p: Path, body: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".astro_site_", suffix=".json", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(body, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km between two points in degrees."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(a)))


def default_site(data: dict) -> dict:
    """The site a tool uses when it can't tell where it was: the locked one, else the first."""
    sites = data["sites"]
    if data.get("locked"):
        for s in sites:
            if s["name"] == data["locked"]:
                return s
    return sites[0]


def choose(data: dict, lat: float | None = None, lon: float | None = None) -> tuple[dict | None, str, float | None]:
    """Which saved site a run is at: (site, how, km). `how` is "locked" (always wins), "matched" (the
    nearest saved site within MATCH_KM of lat/lon, with its distance), "default" (the first site: no
    position given, or none was near; km is then the distance to it when a position was given) or
    "none" (no site has a position)."""
    sites = [s for s in data["sites"] if s["latitude"] is not None and s["longitude"] is not None]
    if not sites:
        return None, "none", None
    if data.get("locked"):
        for s in sites:
            if s["name"] == data["locked"]:
                return s, "locked", None
    first = default_site({"sites": sites, "locked": None})
    if lat is None or lon is None:
        return first, "default", None
    dist = [(distance_km(lat, lon, s["latitude"], s["longitude"]), i) for i, s in enumerate(sites)]
    km, i = min(dist)
    if km <= MATCH_KM:
        return sites[i], "matched", km
    return first, "default", distance_km(lat, lon, first["latitude"], first["longitude"])


def load(path: str | Path | None = None) -> dict:
    """The site a tool uses when it can't tell which (the locked one, else the first), normalised.
    No file -> empty(). A file that cannot be read, or holds something that is not a site, raises
    ValueError with the reason. load_all gives every saved site."""
    return default_site(load_all(path))


def save(site: dict, path: str | Path | None = None) -> Path:
    """Check and write a file holding just this one site (save_all keeps several)."""
    return save_all([site], None, path)


def get(path: str | Path | None = None) -> dict | None:
    """The shared site, or None when there is no file or it gives no position. A broken file
    raises ValueError (so it is fixed, not quietly ignored)."""
    s = load(path)
    if s["latitude"] is None or s["longitude"] is None:
        return None
    return s


def by_name(data: dict, name: str) -> dict:
    """The saved site with this name (case and spaces around it ignored). Raises ValueError saying
    which names there are."""
    want = str(name).strip().casefold()
    for s in data["sites"]:
        if s["name"].strip().casefold() == want and s["latitude"] is not None:
            return s
    have = [s["name"] for s in data["sites"] if s["name"] and s["latitude"] is not None]
    raise ValueError(f"no saved site named {name!r}" + (": the saved sites are " + ", ".join(have) if have else
                                                       " (the site file has none)"))


def fill(section: dict, lat: str = "latitude", lon: str = "longitude", h: str | None = "elevation_m",
         tz: str | None = "timezone", path: str | Path | None = None, name: str | None = None) -> dict | None:
    """Fill a tool's settings section from the shared site when the section has no site of its own
    (both its latitude and longitude unset). The section's own site always wins, and so does its
    own time zone when it has one. Returns the shared site when it was used, else None.

    `name` is a site picked for this run (the tool's --site-name): that saved site is used, over the
    lock and over a site already in the section. An unknown name raises ValueError."""
    if name and str(name).strip():
        s = by_name(load_all(path), name)
        section[lat], section[lon] = s["latitude"], s["longitude"]
        if h:
            section[h] = s["elevation_m"]
        if tz and s["timezone"] not in NO_TIMEZONE:
            section[tz] = s["timezone"]
        return s
    if section.get(lat) is not None or section.get(lon) is not None:
        return None
    s = get(path)
    if s is None:
        return None
    section[lat], section[lon] = s["latitude"], s["longitude"]
    if h:
        section[h] = s["elevation_m"]
    if tz and s["timezone"] not in NO_TIMEZONE and section.get(tz) in NO_TIMEZONE:
        section[tz] = s["timezone"]
    return s


def describe(site: dict | None) -> str:
    """One line for logs and reports."""
    if not site or site.get("latitude") is None:
        return "no site set"
    name = f"{site['name']}: " if site.get("name") else ""
    return (f"{name}{site['latitude']:.4f}, {site['longitude']:.4f}, {site.get('elevation_m') or 0:.0f} m"
            + (f", {site['timezone']}" if site.get("timezone") not in NO_TIMEZONE else ""))


# --------------------------------------------------------------------------- time zones

def fixed_zone(tz: str | None) -> dt.tzinfo | None:
    """A time zone written as 'UTC' (or 'GMT', 'Z') or 'UTC+/-H[:MM]' (or just '+/-H[:MM]');
    None for 'local' and IANA names (cometproc's and astroplan's)."""
    tz = (tz or "local").strip()
    if tz.upper() in ("UTC", "GMT", "Z"):
        return dt.timezone.utc
    m = re.fullmatch(r"(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?", tz, re.I)
    if m:
        return dt.timezone(dt.timedelta(hours=int(m[2]), minutes=int(m[3] or 0)) * (1 if m[1] == "+" else -1))
    return None


def to_utc(local: dt.datetime, tz: str | None) -> dt.datetime:
    """A camera clock's time (naive) in UTC, with tz 'local' (this computer's zone on that date),
    an IANA name or a fixed zone (fixed_zone)."""
    fixed = fixed_zone(tz)
    if fixed is not None:
        return local.replace(tzinfo=fixed).astimezone(dt.timezone.utc)
    tz = (tz or "local").strip()
    if tz.lower() == "local":
        return local.astimezone().astimezone(dt.timezone.utc)
    from zoneinfo import ZoneInfo
    return local.replace(tzinfo=ZoneInfo(tz)).astimezone(dt.timezone.utc)
