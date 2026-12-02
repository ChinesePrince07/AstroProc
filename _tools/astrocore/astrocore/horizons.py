"""JPL Horizons: observer tables and state vectors for any body (comets, asteroids, planets,
the Moon), shared by cometproc (where it began) and astroplan.

* query(command, ...): an observer table between two UTC times. `command` is Horizons' own:
  "DES=C/2022 E3;CAP;NOFRAG" (a comet), "12P;CAP;NOFRAG" (a numbered periodic comet),
  "1;" (asteroid number 1, Ceres), "Vesta;" (a small body by name), "599" (Jupiter),
  "301" (the Moon). comet_command() and small_body_command() build them.
* parse(text): rows of {"time", "ra", "dec", "ra_rate", "dec_rate", "tmag", "r", "delta", "sot",
  "phase", "psang", "psamv", "ang_diam", "illum", "obs_sub_lon", "obs_sub_lat", "sun_sub_lon",
  "sun_sub_lat", "np_ang"} (NaN where Horizons gave nothing; the last five from quantities 14, 15
  and 17, which astrocore.sunmoon asks for).
* at(rows, t), motion(row): interpolation and sky motion.
* vectors(command, ...): heliocentric state vectors (the dust-tail model).

Answers are cached in the folder the caller gives (each tool keeps its own under
<library>\\_processed\\_calibration\\<tool>\\horizons\\), so re-runs work offline.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
from pathlib import Path

API = "https://ssd.jpl.nasa.gov/api/horizons.api"

# 1 astrometric RA/Dec, 3 rates, 9 magnitude, 19 r, 20 delta, 23 elongation, 27 position angles
DEFAULT_QUANTITIES = "1,3,9,19,20,23,27"
# ... plus 10 illuminated fraction, 13 angular diameter, 14 sub-observer point (its latitude is Saturn's ring
# opening), 17 north pole position angle, 24 phase angle (planets, the Moon, the Sun, asteroids)
DISC_QUANTITIES = "1,3,9,10,13,14,17,19,20,23,24,27"


def designation_from_name(name: str) -> str | None:
    """A comet designation at the start of a name: 'C2020 F3 NEOWISE' -> 'C/2020 F3', 'C/2023 A3' -> same,
    '12P Pons-Brooks' -> '12P'; None if it doesn't look like one."""
    m = re.match(r"^\s*([CPDXIA])\s?[/_-]?\s?(\d{4})\s?([A-Z]{1,2}\d{0,3})\b", name)
    if m:
        return f"{m[1]}/{m[2]} {m[3]}"
    m = re.match(r"^\s*(\d{1,4})([PDI])\b", name)
    if m:
        return f"{int(m[1])}{m[2]}"
    return None


def comet_command(des: str) -> str:
    """Horizons COMMAND for a comet designation ("C/2022 E3", "12P")."""
    return f"{des};CAP;NOFRAG" if des[:1].isdigit() else f"DES={des};CAP;NOFRAG"


def small_body_command(name: str) -> str:
    """Horizons COMMAND for an asteroid or dwarf planet: "1 Ceres" / "1" -> "1;", "2024 YR4" ->
    "DES=2024 YR4;", "Vesta" -> "Vesta;"."""
    name = name.strip()
    if re.fullmatch(r"\d{4}\s?[A-Z]{2}\d{0,3}", name):              # provisional: 2024 YR4
        return f"DES={name[:4]} {name[4:].strip()};"
    m = re.fullmatch(r"\(?(\d+)\)?(?:\s+\D.*)?", name)               # numbered: 4, (4) Vesta, 433 Eros
    if m:
        return f"{int(m[1])};"
    return f"{name};"


def observer_params(command: str, start: dt.datetime, stop: dt.datetime, step_min: int, site: dict,
                    quantities: str = DEFAULT_QUANTITIES) -> dict:
    p = {"format": "json", "COMMAND": f"'{command}'", "OBJ_DATA": "'NO'", "MAKE_EPHEM": "'YES'",
         "EPHEM_TYPE": "'OBSERVER'", "START_TIME": f"'{start:%Y-%m-%d %H:%M}'",
         "STOP_TIME": f"'{stop:%Y-%m-%d %H:%M}'", "STEP_SIZE": f"'{max(1, int(step_min))} m'",
         "QUANTITIES": f"'{quantities}'", "ANG_FORMAT": "'DEG'", "CSV_FORMAT": "'YES'",
         "EXTRA_PREC": "'YES'", "TIME_DIGITS": "'SECONDS'"}
    if site.get("latitude") is not None and site.get("longitude") is not None:
        p.update(CENTER="'coord@399'", COORD_TYPE="'GEODETIC'",
                 SITE_COORD=f"'{float(site['longitude']):.5f},{float(site['latitude']):.5f},"
                            f"{float(site.get('elevation_m') or 0) / 1000:.4f}'")
    else:
        p["CENTER"] = "'500@399'"
    return p


def _fetch(params: dict, timeout_s: float) -> tuple[str | None, str | None]:
    import urllib.parse
    import urllib.request
    url = API + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as r:
            body = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001 - offline, blocked, server error
        return None, f"Horizons not reachable ({type(e).__name__}: {e})"
    if "error" in body:
        return None, f"Horizons: {body['error']}"
    return body.get("result", ""), None


def query(command: str, start_utc: dt.datetime, stop_utc: dt.datetime, site: dict, step_min: int = 5,
          timeout_s: float = 30, cache_dir: Path | None = None, quantities: str = DEFAULT_QUANTITIES,
          fetch=None) -> dict:
    """Horizons observer table between two UTC times. Returns {"ok", "rows", "source", "target",
    "center"} or {"ok": False, "error"}. `fetch(params, timeout_s) -> (text, error)` replaces the
    web request (tests)."""
    start = (start_utc - dt.timedelta(minutes=step_min)).replace(second=0, microsecond=0, tzinfo=None)
    stop = (stop_utc + dt.timedelta(minutes=2 * step_min)).replace(second=0, microsecond=0, tzinfo=None)
    params = observer_params(command, start, stop, step_min, site, quantities)
    key = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
    cached = cache_dir / f"{key}.json" if cache_dir else None
    text, source = None, "horizons"
    if cached and cached.exists():
        try:
            text = json.loads(cached.read_text(encoding="utf-8"))["result"]
            source = f"cache {cached.name}"
        except (OSError, ValueError, KeyError):
            text = None
    if text is None:
        text, err = (fetch or _fetch)(params, timeout_s)
        if err:
            return {"ok": False, "error": err}
    try:
        rows = parse(text)
    except ValueError as e:
        return {"ok": False, "error": f"Horizons answer not understood: {e}"}
    if cached and source == "horizons":
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps({"params": params, "result": text}), encoding="utf-8")
    target = re.search(r"Target body name:\s*(.+?)\s{2,}", text)
    return {"ok": True, "rows": rows, "source": source, "target": target[1].strip() if target else command,
            "center": "topocentric" if "coord@399" in params["CENTER"] else "geocentric"}


_DATE_FORMATS = ("%Y-%b-%d %H:%M:%S.%f", "%Y-%b-%d %H:%M:%S", "%Y-%b-%d %H:%M")


def parse(text: str) -> list[dict]:
    """Rows of a CSV observer table: time (UTC), ra, dec (deg), ra_rate, dec_rate (arcsec/h, RA*cosD),
    tmag, r, delta (au), sot (deg), phase (deg), psang, psamv (deg), ang_diam (arcsec), illum (%),
    obs_sub_lon/lat, sun_sub_lon/lat (deg; the sub-observer and sub-solar points), np_ang (deg; the
    position angle of the target's north pole)."""
    if "$$SOE" not in text:
        tail = " ".join(text.strip().splitlines()[-6:])[:400]
        raise ValueError(tail or "no ephemeris in the answer")
    head, body = text.split("$$SOE", 1)
    body = body.split("$$EOE", 1)[0]
    hdr = next((ln for ln in reversed(head.splitlines()) if "Date" in ln and "," in ln), "")
    cols = [c.strip() for c in hdr.split(",")]

    def idx(pred):
        return next((i for i, c in enumerate(cols) if pred(c)), None)
    tm = idx(lambda c: c.startswith("T-mag"))
    ix = {"ra": idx(lambda c: c.startswith("R.A.")), "dec": idx(lambda c: c.startswith("DEC")),
          "ra_rate": idx(lambda c: c.startswith("dRA")), "dec_rate": idx(lambda c: c.startswith("d(DEC)")),
          "tmag": tm if tm is not None else idx(lambda c: c.startswith("APmag")), "r": idx(lambda c: c == "r"),
          "delta": idx(lambda c: c == "delta"), "sot": idx(lambda c: c.startswith("S-O-T")),
          "phase": idx(lambda c: c.startswith("S-T-O")),
          "psang": idx(lambda c: c == "PsAng"), "psamv": idx(lambda c: c == "PsAMV"),
          "ang_diam": idx(lambda c: c.startswith("Ang-diam")), "illum": idx(lambda c: c.startswith("Illu")),
          "obs_sub_lon": idx(lambda c: c.startswith("ObsSub-LON")), "obs_sub_lat": idx(lambda c: c.startswith("ObsSub-LAT")),
          "sun_sub_lon": idx(lambda c: c.startswith("SunSub-LON")), "sun_sub_lat": idx(lambda c: c.startswith("SunSub-LAT")),
          "np_ang": idx(lambda c: c.startswith("NP.ang"))}
    rows = []
    for ln in body.strip().splitlines():
        f = [x.strip() for x in ln.split(",")]
        if not f or not f[0]:
            continue
        t = None
        for fmt in _DATE_FORMATS:
            try:
                t = dt.datetime.strptime(f[0], fmt).replace(tzinfo=dt.timezone.utc)
                break
            except ValueError:
                continue
        if t is None:
            continue
        row = {"time": t}
        for k, i in ix.items():
            try:
                row[k] = float(f[i]) if i is not None else float("nan")
            except (ValueError, IndexError):
                row[k] = float("nan")
        rows.append(row)
    if not rows:
        raise ValueError("empty ephemeris")
    return rows


def at(rows: list[dict], t: dt.datetime) -> dict:
    """Values linearly interpolated at time t (UTC)."""
    ts = [r["time"] for r in rows]
    if t <= ts[0]:
        return dict(rows[0])
    if t >= ts[-1]:
        return dict(rows[-1])
    j = next(i for i in range(1, len(ts)) if ts[i] >= t)
    a, b = rows[j - 1], rows[j]
    f = (t - a["time"]).total_seconds() / max((b["time"] - a["time"]).total_seconds(), 1e-9)
    out = {"time": t}
    for k in a:
        if k == "time":
            continue
        va, vb = a[k], b[k]
        if k in ("ra", "psang", "psamv", "obs_sub_lon", "sun_sub_lon", "np_ang"):   # angles: across 360
            d = (vb - va + 180) % 360 - 180
            out[k] = (va + f * d) % 360
        else:
            out[k] = va + f * (vb - va)
    return out


def motion(row: dict) -> dict:
    """Sky motion: speed (arcsec/min) and position angle (deg, north through east)."""
    ra, de = row.get("ra_rate", float("nan")), row.get("dec_rate", float("nan"))
    speed = math.hypot(ra, de) / 60.0
    pa = math.degrees(math.atan2(ra, de)) % 360
    return {"speed_arcsec_min": speed, "pa_deg": pa}


def vectors(command: str, start_utc: dt.datetime, stop_utc: dt.datetime, step: str, timeout_s: float = 30,
            cache_dir: Path | None = None, fetch=None) -> dict:
    """Heliocentric state vectors (ICRF equatorial, AU and AU/day) from Horizons: rows of
    {"time", "jd", "r": (x, y, z), "v": (vx, vy, vz)}. command: e.g. "DES=C/2022 E3;CAP;NOFRAG" or "399"."""
    p = {"format": "json", "COMMAND": f"'{command}'", "OBJ_DATA": "'NO'", "MAKE_EPHEM": "'YES'",
         "EPHEM_TYPE": "'VECTORS'", "CENTER": "'500@10'", "REF_PLANE": "'FRAME'", "REF_SYSTEM": "'ICRF'",
         "VEC_TABLE": "'2'", "OUT_UNITS": "'AU-D'", "CSV_FORMAT": "'YES'", "VEC_LABELS": "'NO'",
         "START_TIME": f"'{start_utc:%Y-%m-%d %H:%M}'", "STOP_TIME": f"'{stop_utc:%Y-%m-%d %H:%M}'",
         "STEP_SIZE": f"'{step}'"}
    key = hashlib.sha1(json.dumps(p, sort_keys=True).encode()).hexdigest()[:16]
    cached = cache_dir / f"vec_{key}.json" if cache_dir else None
    text = None
    if cached and cached.exists():
        try:
            text = json.loads(cached.read_text(encoding="utf-8"))["result"]
        except (OSError, ValueError, KeyError):
            text = None
    fresh = text is None
    if fresh:
        text, err = (fetch or _fetch)(p, timeout_s)
        if err:
            return {"ok": False, "error": err}
    try:
        rows = parse_vectors(text)
    except ValueError as e:
        return {"ok": False, "error": f"Horizons answer not understood: {e}"}
    if cached and fresh:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps({"params": p, "result": text}), encoding="utf-8")
    return {"ok": True, "rows": rows}


def parse_vectors(text: str) -> list[dict]:
    if "$$SOE" not in text:
        raise ValueError(" ".join(text.strip().splitlines()[-4:])[:300] or "no vectors in the answer")
    body = text.split("$$SOE", 1)[1].split("$$EOE", 1)[0]
    rows = []
    for ln in body.strip().splitlines():
        f = [x.strip() for x in ln.split(",")]
        if len(f) < 8:
            continue
        try:
            jdv = float(f[0])
            x, y, z, vx, vy, vz = (float(v) for v in f[2:8])
        except ValueError:
            continue
        t = dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc) + dt.timedelta(days=jdv - 2451545.0)
        rows.append({"time": t, "jd": jdv, "r": (x, y, z), "v": (vx, vy, vz)})
    if not rows:
        raise ValueError("empty vector table")
    return rows
