"""The gear behind a session's frames, from the shared gear file (AstroProc's Gear tab), checked
against the frames.

The gear file is the only source of pixel size and focal length; eclipseproc has no settings of
its own for them. The run names a setup (--gear-setup NAME) or leaves it to the file (auto: a
folder assigned in the Gear tab, a lens setup for the EXIF focal length, or the camera's locked
setup; a camera with two or more telescope setups and none locked leaves the choice to the image
scale measured from the eclipse: the nearest, within 35 %; when two fit about equally the
nearest is still taken, and when nothing could be measured the first setup listed in the Gear tab
is, each said in the log and in gear.json; none within 35 % pauses the run and lists them).

Checks; any that fails pauses the run for you to confirm (--gear-confirmed carries on):

* after the inventory, against the Moon frames' EXIF: a different camera model; a lens focal
  length that isn't the setup's (5 %, or outside a zoom's range); a lens focal length on a
  telescope setup, or none on a lens setup; frames no setup matches, or frames matching
  different setups (auto);
* the image scale measured from the eclipse itself against the setup's, more than 10 % apart,
  which usually means a reducer or Barlow missing from the setup (or the wrong setup). The
  Moon's or the Sun's apparent size comes from the ephemeris, so the radius in pixels gives the
  scale; the message gives the effective focal length it implies:
    - solar eclipse, after the inventory: the Moon's radius during totality or annularity (else
      the Sun's, fitted in partial phases);
    - lunar eclipse, after stage 3 (hdr), which finds the Moon in every frame: the Moon's radius
      for each group of frames with one Moon size (a change of lens or telescope mid-session);
* each frame's focal length (focal_lengths.csv), from the Sun's radius in each partial frame
  (after the inventory) or the Moon's in each lunar frame (after the composite, which finds the
  camera clock): a change of more than 1 % over the session warns, it doesn't pause;
* after stage 4 (composite), whether the pictures are mirrored, from the eclipse's geometry:
  clearly mirrored on a setup not ticked Mirrored pauses (mirror_check). A central eclipse can't
  tell; then the setup's Mirrored box decides.

The record is gear.json in the session's results folder (setup, how it was matched, expected and
measured scale, implied focal length, what disagrees, whether it was confirmed).
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from astrocore import gearframes as GF   # the steps shared with deepskyproc and cometproc
from astrocore.values import finite_float as _finite_float

GEAR_JSON, SCALE_TOLERANCE, AUTO = GF.GEAR_JSON, GF.SCALE_TOLERANCE, GF.AUTO
MOON_CLASSES = ("partial", "contact", "totality", "annular", "lunar")


# --------------------------------------------------------------------------- astrocore

def gear_module():
    """astrocore.gear (the shared gear file), with RuntimeError saying what to do when astrocore is
    missing or too old."""
    try:
        import astrocore
    except ImportError:
        raise RuntimeError("eclipseproc needs astrocore for the shared gear file: keep the astrocore folder "
                           "next to eclipseproc in _tools (or set ASTROCORE_PATH to the folder "
                           "that contains the astrocore package)") from None
    try:
        astrocore.require("eclipseproc", "1.1.3")
    except ImportError as e:
        raise RuntimeError(str(e)) from None
    from astrocore import gear
    return gear


# --------------------------------------------------------------------------- helpers

def _lights(out: Path) -> list[dict]:
    p = out / "manifest.csv"
    if not p.exists():
        return []
    with open(p, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return [r for r in rows if (r.get("cls") or "") in MOON_CLASSES]


_focal = GF.focal


_n = GF.n


def _num(v) -> float | None:
    """A finite number, else None (astrocore.values.finite_float)."""
    return _finite_float(v, None)


# --------------------------------------------------------------------------- the setup

def prepare(out: Path, source, choice: str | None, confirmed: bool, rep=None) -> dict:
    """Work out (and record in gear.json) the session's gear and what disagrees with the frames' EXIF."""
    gear_module()                              # astrocore new enough, or a RuntimeError saying what to do
    return GF.prepare(out, _lights(out), source, choice, confirmed, rep, whole="session", with_camera=True,
                      no_setups_note="no gear setups yet (AstroProc's Gear tab): the pixel size comes from the "
                                     "built-in camera list and the focal length from EXIF; the image scale is still "
                                     "measured from the eclipse")


def _disagreements(G, s, cam: str, f: float | None, k: int) -> list[str]:
    return GF.disagreements(s, cam, f, k)


# --------------------------------------------------------------------------- the image scale

def scale_check(info: dict, radius_px: float, apparent_arcsec: float, what: str) -> str | None:
    """A body of known apparent radius measured at radius_px, against the setup's image scale.
    Recorded in info["measured"]; returns a message when they disagree by more than 10 %."""
    if not radius_px or not apparent_arcsec:
        return GF.pending_message(info, f"{what} could not be measured")
    measured = apparent_arcsec / radius_px
    picked, unsettled = GF.settle(info, measured, what)
    exp, pu = info.get("expected_scale_arcsec_px"), info.get("pixel_um")
    rec = {"from": what, "radius_px": round(radius_px, 1), "apparent_radius_arcsec": round(apparent_arcsec, 2),
           "measured_scale_arcsec_px": round(measured, 4),
           "implied_focal_mm": round(206.265 * pu / measured) if pu else None,
           "expected_radius_px": round(apparent_arcsec / exp, 1) if exp else None, "scale_off": None}
    info["measured"] = [m for m in info.get("measured", []) if m.get("from") != what] + [rec]
    if unsettled:
        return unsettled
    if not exp:
        return None
    off = measured / exp - 1
    rec["scale_off"] = round(off, 4)
    if abs(off) <= SCALE_TOLERANCE:
        return None
    if picked and abs(off) <= GF.gear_module().PICK_TOLERANCE:
        return None                        # the scale chose this setup: the nearest, if not on its nominal
    who = f"'{info['setup']}'" if info.get("setup") else "the EXIF focal length"
    msg = (f"{what}: {radius_px:.0f} px, but {who} gives {apparent_arcsec / exp:.0f} px "
           f"({info.get('focal_mm') or 0:.0f} mm, {exp:.3f}\"/px; measured {measured:.3f}\"/px, "
           f"{abs(off) * 100:.0f}% {'coarser' if off > 0 else 'finer'})")
    if pu:
        msg += (f": the effective focal length is about {206.265 * pu / measured:.0f} mm (a reducer or Barlow "
                "missing from the setup, a different reducer factor, or the wrong setup?)")
    return msg


def _site(settings: dict) -> dict | None:
    gen = settings["general"]
    if gen.get("site_lat") is None or gen.get("site_lon") is None:
        return None
    return {"lat": float(gen["site_lat"]), "lon": float(gen["site_lon"]), "h": float(gen.get("site_height_m") or 0)}


def _older_plate_scale(ps: dict, summary: dict, settings: dict) -> dict:
    """An older summary.json has only the Moon's radius: add its apparent size."""
    import datetime as dt

    from astrocore import sunmoon as ephem
    first = (summary.get("time_span") or {}).get("first")
    if not ps.get("moon_radius_px") or not first:
        return ps
    t = dt.datetime.fromisoformat(first).replace(tzinfo=dt.timezone.utc)
    site = _site(settings)
    if site:
        lc = ephem.local_circumstances(t - dt.timedelta(hours=18), site["lat"], site["lon"], site["h"], hours=36)
        t = lc.get("max") or t
    sd, how = ephem.apparent_radius_deg("moon", t, site)
    r = float(ps["moon_radius_px"])
    return {**ps, "body": "moon", "radius_px": r, "measured_from": "the Moon's radius during totality",
            "apparent_radius_arcsec": round(sd * 3600, 2), "apparent_radius_from": f"ephemeris, {how}",
            "arcsec_per_px": round(sd * 3600 / r, 4)}


def solar_check(out: Path, info: dict, summary: dict, settings: dict) -> list[str]:
    """After the inventory of a solar eclipse: the Moon's (or Sun's) radius against the setup.
    Also adds the implied focal length to summary.json's plate_scale."""
    ps = summary.get("plate_scale") or {}
    if ps and not ps.get("apparent_radius_arcsec"):
        ps = _older_plate_scale(ps, summary, settings)
    if not ps.get("radius_px") or not ps.get("apparent_radius_arcsec"):
        msg = GF.pending_message(info, "neither the Moon's nor the Sun's radius could be measured")
        if msg:
            info["mismatches"].append(msg)
            write(out, info)
        return [msg] if msg else []
    msg = scale_check(info, float(ps["radius_px"]), float(ps["apparent_radius_arcsec"]), ps["measured_from"])
    rec = info["measured"][-1]
    if rec.get("implied_focal_mm"):
        ps.update(focal_length_mm_est=rec["implied_focal_mm"], pixel_um=info.get("pixel_um"),
                  pixel_um_from=f"gear setup '{info['setup']}'" if info.get("setup") else "built-in camera list")
        summary["plate_scale"] = ps
        (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    if msg:
        info["mismatches"].append(msg)
    write(out, info)
    return [msg] if msg else []


def lunar_check(out: Path, info: dict, report: dict, summary: dict, settings: dict) -> list[str]:
    """After stage 3 of a lunar eclipse: the Moon's radius of each group of frames (one per lens
    or telescope used) against the setup."""
    import datetime as dt

    from astrocore import sunmoon as ephem
    le = summary.get("lunar_eclipse") or {}
    groups = report.get("setups") or []
    if not le.get("max") or not groups:
        msg = GF.pending_message(info, "the Moon's size could not be measured" if le.get("max")
                                 else "the eclipse's time isn't known, so the Moon's size can't give the scale")
        if msg:
            info["mismatches"].append(msg)
            write(out, info)
        return [msg] if msg else []
    site = _site(settings)
    sd, how = ephem.apparent_radius_deg("moon", dt.datetime.fromisoformat(le["max"]), site)
    msgs = []
    # a pending setup is chosen by the group with the most frames; the others are then checked against it
    if GF.is_pending(info):
        groups = sorted(groups, key=lambda g: -int(g.get("frames") or 0))
    for g in groups:
        what = "the Moon's radius" + (f" (frames of Moon size {g['setup'] + 1} of {len(groups)}, {_n(g['frames'])})"
                                      if len(groups) > 1 else "")
        m = scale_check(info, float(g["radius_px"]), sd * 3600, what)
        info["measured"][-1]["apparent_radius_from"] = f"ephemeris, {how}"
        if m:
            msgs.append(m)
    info["mismatches"] += msgs
    write(out, info)
    return msgs


# --------------------------------------------------------------------------- focal length per frame

FOCAL_DRIFT_TOLERANCE, FOCAL_CSV = GF.FOCAL_DRIFT_TOLERANCE, GF.FOCAL_CSV
# a frame's radius counts when its limb (disks.limb_circle) was found over this much of the circle
# and its points lie this close to it (a fraction of the radius). On 20 of the 2024 eclipse's
# frames the 11 that pass agree to 0.35 %; the others (haze) scatter by several percent. Under
# 180 deg (a deep crescent) the cusps pull the circle out by up to 1 % (tests/frame_focal_check.py)
SPAN_MIN = 180.0
LIMB_RMS_MAX = 0.004
# a lunar frame whose Moon is partly saturated (a bracket's long exposure) has a bloated limb, and
# deep in the eclipse its dim shadowed side moves the fit too: only unsaturated frames count
LUNAR_SAT_MAX = 0.001


def _frame_focal(out: Path, info: dict, rows: list[dict], note: str = "") -> list[str]:
    """rows: frame, class, time, body, radius_px, span (deg), rms (of the limb, a fraction of the
    radius), apparent_radius_arcsec, group. Writes
    focal_lengths.csv, a summary per group in info["frame_focal"]; returns a warning for each group
    whose focal length changed by more than 1 % (5th to 95th percentile: a trend, not one odd frame)."""
    import numpy as np
    pu = info.get("pixel_um")
    for r in rows:
        r["arcsec_per_px"] = r["apparent_radius_arcsec"] / r["radius_px"]
        r["focal_mm"] = 206.265 * pu / r["arcsec_per_px"] if pu else None
    with open(out / FOCAL_CSV, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["frame", "class", "time", "body", "radius_px", "limb_span_deg", "limb_rms_pct",
                    "apparent_radius_arcsec", "arcsec_per_px", "focal_mm", "group"])
        for r in sorted(rows, key=lambda r: r["time"]):
            w.writerow([r["frame"], r["class"], r["time"], r["body"], f"{r['radius_px']:.2f}", f"{r['span']:.0f}",
                        f"{r['rms'] * 100:.3f}",
                        f"{r['apparent_radius_arcsec']:.2f}", f"{r['arcsec_per_px']:.5f}",
                        f"{r['focal_mm']:.1f}" if r["focal_mm"] else "", r["group"]])
    msgs, summ = [], {}
    for g in sorted({r["group"] for r in rows}):
        gr = [r for r in rows if r["group"] == g]
        inv = np.array([1 / r["arcsec_per_px"] for r in gr])             # proportional to focal length
        p5, p95, drift = GF.drift(inv)
        drift = drift if len(gr) >= 5 else 0.0
        s = {"frames": len(gr), "body": gr[0]["body"], "drift_pct": round(drift * 100, 2),
             "arcsec_per_px_median": round(float(np.median([r["arcsec_per_px"] for r in gr])), 4)}
        if pu:
            fo = np.array([r["focal_mm"] for r in gr])
            s.update(focal_median_mm=round(float(np.median(fo)), 1), focal_p5_mm=round(float(p5 * 206.265 * pu), 1),
                     focal_p95_mm=round(float(p95 * 206.265 * pu), 1))
        if note:
            s["note"] = note
        summ[g] = s
        if drift > FOCAL_DRIFT_TOLERANCE:
            what = (f"{s['focal_p5_mm']:.0f} to {s['focal_p95_mm']:.0f} mm" if pu
                    else f"{1 / p95:.4f} to {1 / p5:.4f}\"/px")
            msgs.append(f"{g + ': ' if g != 'all' else ''}the focal length changed by "
                        f"{drift * 100:.1f}% during the session ({what}, the 5th to 95th percentile of {len(gr)} "
                        f"frames): refocused, spacing slipped, or a zoom lens moved? Each frame's value is in "
                        f"{FOCAL_CSV}")
    info["frame_focal"] = summ
    write(out, info)
    return msgs


def solar_frame_focal(out: Path, info: dict, summary: dict, settings: dict) -> list[str]:
    """After the inventory of a solar eclipse: each partial, contact or annular frame's focal
    length, from the Sun's radius fitted in it (frames.process_file) against the ephemeris. The
    Sun's apparent size changes by about 0.001 % a day, so the camera clock doesn't matter."""
    import datetime as dt

    from astrocore import sunmoon as ephem
    man = out / "manifest.csv"
    if not man.exists():
        return []
    with open(man, newline="", encoding="utf-8") as fh:
        frames = [r for r in csv.DictReader(fh) if r.get("cls") in ("partial", "contact", "annular")]
    rows = []
    for r in frames:
        rad, span, rms = _num(r.get("sun_r_px")), _num(r.get("sun_span_deg")), _num(r.get("sun_limb_rms"))
        if rad and span and span >= SPAN_MIN and rms is not None and rms <= LIMB_RMS_MAX and r.get("timestamp"):
            rows.append({"frame": Path(r["path"]).name, "class": r["cls"], "time": r["timestamp"], "body": "sun",
                         "radius_px": rad, "span": span, "rms": rms, "group": "all"})
    if len(rows) < 3:
        info.pop("frame_focal", None)
        write(out, info)
        return []
    ps = summary.get("plate_scale") or {}
    if ps.get("body") == "sun" and ps.get("apparent_radius_arcsec"):
        sd_arcsec = float(ps["apparent_radius_arcsec"])
    else:
        t = dt.datetime.fromisoformat(sorted(r["time"] for r in rows)[len(rows) // 2]).replace(tzinfo=dt.timezone.utc)
        sd_arcsec = ephem.apparent_radius_deg("sun", t, _site(settings))[0] * 3600
    for r in rows:
        r["apparent_radius_arcsec"] = sd_arcsec
    return _frame_focal(out, info, rows)


def lunar_frame_focal(out: Path, info: dict, settings: dict) -> list[str]:
    """After the composite of a lunar eclipse (which finds the camera clock): each unsaturated
    frame's focal length, from the Moon's radius fitted in it (lunar stage 3, frame_radii) against the Moon's
    apparent size at that moment from the site (it grows by up to 1.7 % as the Moon climbs). With
    no clock, the size at greatest eclipse for every frame."""
    import datetime as dt

    from astrocore import sunmoon as ephem
    from .sessions import resolve_composite, resolve_lunar
    lun = resolve_lunar(out)
    try:
        rep_l = json.loads((lun / "report.json").read_text(encoding="utf-8")) if lun else {}
    except (OSError, ValueError):
        rep_l = {}
    fr = [x for x in rep_l.get("frame_radii") or [] if x.get("span_deg", 0) >= SPAN_MIN and x.get("r_px")
          and x.get("limb_rms", 1.0) <= LIMB_RMS_MAX and x.get("sat_frac", 0) < LUNAR_SAT_MAX]
    if len(fr) < 3:
        return []
    offset, note = None, ""
    comp = resolve_composite(out)
    try:
        clk = json.loads((comp / "report.json").read_text(encoding="utf-8")).get("clock") if comp else None
        if clk and clk.get("camera_minus_utc_s") is not None:
            offset = dt.timedelta(seconds=float(clk["camera_minus_utc_s"]))
    except (OSError, ValueError):
        pass
    try:
        le = json.loads((out / "summary.json").read_text(encoding="utf-8")).get("lunar_eclipse") or {}
    except (OSError, ValueError):
        le = {}
    if offset is None:
        if not le.get("max"):
            return []
        note = "the camera clock isn't known: the Moon's size at greatest eclipse for every frame"
    site = _site(settings)
    if site is None:
        note = (note + "; " if note else "") + "no observing site: the Moon's size from the Earth's centre"
    n_setups = len({x.get("setup") for x in fr})
    rows = []
    for x in fr:
        cam = dt.datetime.fromisoformat(x["cam"])
        t = ((cam - offset).replace(tzinfo=dt.timezone.utc) if offset is not None
             else dt.datetime.fromisoformat(le["max"]))
        sd = ephem.apparent_radius_deg("moon", t, site)[0]
        rows.append({"frame": x["frame"], "class": "lunar", "time": x["cam"], "body": "moon",
                     "radius_px": float(x["r_px"]), "span": float(x["span_deg"]), "rms": float(x["limb_rms"]),
                     "apparent_radius_arcsec": sd * 3600,
                     "group": f"Moon size {int(x.get('setup') or 0) + 1}" if n_setups > 1 else "all"})
    return _frame_focal(out, info, rows, note)


# --------------------------------------------------------------------------- mirroring

def mirror_check(out: Path, info: dict) -> tuple[list[str], list[str]]:
    """After stage 4 (composite): whether the pictures are mirrored, measured from the eclipse's
    geometry (composite.solve_camera_angle), against the setup's Mirrored box.

    Returns (what pauses, what only warns). Measured clearly mirrored on a setup not ticked
    Mirrored pauses; clearly not mirrored on a setup ticked Mirrored only warns (the box was ticked
    on purpose). Unclear measurements (a central eclipse) follow the box, so nothing disagrees."""
    from .sessions import resolve_composite
    d = resolve_composite(out)
    if d is None:
        return [], []
    try:
        cam = json.loads((d / "report.json").read_text(encoding="utf-8")).get("camera_angle") or {}
    except (OSError, ValueError):
        return [], []
    mi = cam.get("mirroring")
    if not mi:                                      # an older composite
        return [], []
    info["mirroring"] = mi
    if not mi.get("clear") or not info.get("setup") or mi.get("measured") is None:
        return [], []
    fits = (f"the eclipse's geometry fits {mi['rms_mirrored_deg']:.1f} deg mirrored, "
            f"{mi['rms_not_mirrored_deg']:.1f} deg not mirrored")
    if mi["measured"] and not info.get("mirrored"):
        return [f"the pictures are mirrored ({fits}), but '{info['setup']}' isn't ticked Mirrored (a star "
                "diagonal or another mirror in the light path?). Tick Mirrored for that setup in AstroProc's Gear "
                "tab; the composite already uses the measured mirroring"], []
    if not mi["measured"] and info.get("mirrored"):
        return [], [f"the pictures are not mirrored ({fits}), but '{info['setup']}' is ticked Mirrored; "
                    "the composite uses the measured (not mirrored)"]
    return [], []


# --------------------------------------------------------------------------- record

def write(out: Path, info: dict) -> None:
    GF.write(out, info)


def read(out: Path) -> dict:
    return GF.read(out)


def summary(info: dict) -> str:
    return GF.summary(info, "from the eclipse")


def short(info: dict) -> dict:
    """What goes into session.json and the stage summary."""
    return {k: info.get(k) for k in ("setup", "how", "focal_mm", "pixel_um", "expected_scale_arcsec_px",
                                     "mirrored", "mismatches", "confirmed", "scale_pick")} | {
        "mirroring": ({k: info["mirroring"].get(k) for k in ("used", "from", "clear")}
                      if info.get("mirroring") else None),
        "frame_focal": info.get("frame_focal"),
        "implied_focal_mm": [m.get("implied_focal_mm") for m in info.get("measured", [])]}

