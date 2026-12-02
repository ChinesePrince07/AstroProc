"""Where the photos were taken: the observing site of a session.

The site (general.site_lat / site_lon / site_height_m) gives the contact times, the Sun's and
Moon's track across the sky and the zenith-up pictures. When it isn't set, a camera that recorded
GPS in its EXIF (a phone, many newer cameras) says where it was. general.site_from_gps:

  auto     the GPS fills in a site that isn't set; when both exist and are more than
           SITE_MISMATCH_KM apart (a trip to the eclipse with the home site in the settings),
           the settings' site is used and the run says so;
  prefer   the GPS wins over the settings' site;
  off      the GPS is never used.

When the settings' site is one of the saved sites (the shared site file, astrocore.site: several
named sites, one of which can be locked), the GPS first picks among those: the nearest saved site
within astrocore.site.MATCH_KM is used, by name, with its own height and time zone. A locked site is
always used (the warning says to unlock it if the frames were shot elsewhere).

The outcome goes in session.json ("site": lat, lon, h, where it came from).
"""
from __future__ import annotations

import copy
import math
import statistics
from pathlib import Path

SITE_MISMATCH_KM = 25.0
SAMPLE = 12


def distance_km(a: dict, b: dict) -> float:
    """Great-circle distance between two sites ({"lat", "lon"} in degrees)."""
    p1, p2 = math.radians(a["lat"]), math.radians(b["lat"])
    dl = math.radians(b["lon"] - a["lon"])
    c = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(c)))


def gps_site(source: Path) -> dict | None:
    """The site the session's frames recorded (median of a sample), with how many recorded one."""
    from . import frames as F
    from .sessions import _raw_files
    raws = _raw_files(Path(source))
    if not raws:
        return None
    pick = [raws[int(i * (len(raws) - 1) / max(SAMPLE - 1, 1))] for i in range(min(SAMPLE, len(raws)))]
    found = []
    for p in dict.fromkeys(pick):
        try:
            g = F.read_exif(p).get("gps")
        except Exception:  # noqa: BLE001 - unreadable file
            g = None
        if g:
            found.append(g)
    if not found:
        return None
    hs = [g["h"] for g in found if g.get("h") is not None]
    return {"lat": statistics.median(g["lat"] for g in found), "lon": statistics.median(g["lon"] for g in found),
            "h": statistics.median(hs) if hs else None, "frames": len(found), "of": len(dict.fromkeys(pick))}


def _match_km() -> float:
    from astrocore import site as S
    return S.MATCH_KM


def _saved_choice(mine: dict, gps: dict) -> dict | None:
    """Which saved site the frames' GPS points at, when the settings' site is one of the saved ones
    (not a site of the tool's own). None when there is no site file or it has fewer than two sites."""
    try:
        from astrocore import site as S
        data = S.load_all()
    except (ImportError, ValueError):
        return None
    if len(data["sites"]) < 2:
        return None
    dflt = S.default_site(data)
    if dflt["latitude"] is None or abs(dflt["latitude"] - mine["lat"]) > 1e-9 or abs(dflt["longitude"] - mine["lon"]) > 1e-9:
        return None                                 # the tool's own site: leave it alone
    site, how, km = S.choose(data, gps["lat"], gps["lon"])
    return {"site": site, "how": how, "km": km} if site else None


def session_site(source: Path, settings: dict, rep=None) -> tuple[dict, dict | None]:
    """The settings to run a session with (a copy, with the site filled in from GPS when that
    applies) and the record for session.json."""
    gen = settings["general"]
    mode = str(gen.get("site_from_gps", "auto")).lower()
    have = gen.get("site_lat") is not None and gen.get("site_lon") is not None
    mine = {"lat": float(gen["site_lat"]), "lon": float(gen["site_lon"]),
            "h": float(gen.get("site_height_m") or 0.0)} if have else None
    gps = gps_site(source) if mode != "off" else None
    say = (lambda m: rep.info(m)) if rep else (lambda m: None)
    warn = (lambda m: rep.warning(m)) if rep else (lambda m: None)
    record = None
    use = mine
    picked = bool(str(gen.get("site_name") or "").strip())      # a site chosen for this run: no matching
    saved = _saved_choice(mine, gps) if (gps and mine and mode != "prefer" and not picked) else None
    if saved and saved["how"] == "matched":
        s = saved["site"]
        use = {"lat": s["latitude"], "lon": s["longitude"], "h": s["elevation_m"], "name": s["name"],
               "timezone": s["timezone"]}
        record = f"saved site: {s['name']}"
        say(f"the frames' GPS ({gps['lat']:.4f}, {gps['lon']:.4f}) is {saved['km']:,.1f} km from your saved site "
            f"{s['name']}: using it")
    elif gps:
        where = f"{gps['lat']:.4f}, {gps['lon']:.4f}"
        if mine is None:
            use, record = gps, "EXIF GPS"
            say(f"observing site from the frames' GPS ({gps['frames']} of {gps['of']} sampled frames): {where}")
        else:
            d = distance_km(mine, gps)
            if d > SITE_MISMATCH_KM:
                if mode == "prefer":
                    use, record = gps, "EXIF GPS"
                    warn(f"the frames' GPS puts them at {where}, {d:,.0f} km from the site in the settings; "
                         "using the GPS (general.site_from_gps = prefer)")
                else:
                    if saved and saved["how"] == "locked":
                        hint = (f"the saved site {saved['site']['name']} is locked, so it is used; unlock it in "
                                "AstroProc's Site tab to match the frames' GPS to a saved site")
                    elif saved:
                        hint = ("none of your saved sites is within "
                                f"{_match_km():g} km of it, so the first one is used; add the place in AstroProc's "
                                "Site tab (or set general.site_from_gps to prefer to use the GPS itself)")
                    else:
                        hint = ("using the settings' site. If you took them elsewhere, set general.site_from_gps to "
                                "prefer, or change the site")
                    warn(f"the frames' GPS puts them at {where}, {d:,.0f} km from the site in the settings; " + hint)
    if use is None:
        return settings, None
    out = copy.deepcopy(settings)
    if use.get("timezone") not in (None, "", "local"):
        out["general"]["timezone"] = use["timezone"]
    out["general"]["site_lat"], out["general"]["site_lon"] = use["lat"], use["lon"]
    out["general"]["site_height_m"] = use["h"] if use.get("h") is not None else (mine or {}).get("h", 0.0)
    info = {"lat": use["lat"], "lon": use["lon"], "h": out["general"]["site_height_m"],
            "from": record or "settings"}
    if use.get("name"):
        info["name"] = use["name"]
    if gps:
        info["gps"] = {k: gps[k] for k in ("lat", "lon", "h", "frames", "of")}
        if mine is not None:
            info["gps"]["distance_km"] = round(distance_km(mine, gps), 1)
    return out, info
