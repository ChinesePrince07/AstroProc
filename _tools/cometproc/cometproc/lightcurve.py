"""A comet across nights: its brightness and Afρ over time, and the magnitude law they follow.

Each night is processed on its own (the comet changes from night to night). This collects, for
every night of a comet, the newest run folder that has science results (finished\\science.json,
with the time, distances and phase angle from locate.json), and writes to
<library>\\_processed\\<comet>\\lightcurve_processed-<date-time>_v<version>\\:

  lightcurve.csv    one row per night: time, r (Sun) and Δ (Earth) in au, phase angle, the total
                    magnitude estimate, every aperture's V magnitude, Afρ per aperture at the comet
  lightcurve.json   the same, and the fitted magnitude law
  lightcurve.txt    a summary
  lightcurve.png    magnitude against date (with the fitted law), Afρ against date, and the
                    "reduced" magnitude m - 5 log Δ against log r (the law is a straight line there)

The magnitude law is the usual one for comets' total magnitudes,

    m = H + 5 log10(Δ) + 2.5 n log10(r),

H the absolute magnitude (at r = Δ = 1 au) and n how steeply the comet brightens towards the Sun
(about 4 on average; 2 for some dusty comets, 6 or more for some new ones). With nights spread
enough in r (lightcurve.fit_min_nights, and log10 r spanning 0.01 or more) both H and n are fitted;
otherwise n is held at lightcurve.n_fixed and only H is fitted. Night-to-night magnitudes from a
DSLR's green channel against Gaia are good to about 0.1-0.2 mag (see science.py), which is the
scatter to expect around the law.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
from pathlib import Path

NIGHT = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:_processed-\d{8}-\d{4}(?:-\d+)?_v.+)?$")


def _night_bases(comet_dir: Path) -> list[Path]:
    """Each night's base folder (<comet>\\YYYY-MM-DD, existing or not), oldest night first."""
    days = sorted({m[1] for p in comet_dir.iterdir() if p.is_dir() and (m := NIGHT.match(p.name))})
    return [comet_dir / d for d in days]


def _finite(x) -> bool:
    return isinstance(x, (int, float)) and math.isfinite(x)


def night_rows(comet_dir: Path) -> tuple[list[dict], list[str]]:
    """One row per night with science results (its newest such run folder), and notes on nights
    left out."""
    from astrocore.sessions import run_folders
    rows, notes = [], []
    for base in _night_bases(comet_dir):
        runs = [f for f in reversed(run_folders(base)) if (f / "finished" / "science.json").exists()]
        if not runs:
            notes.append(f"{base.name}: no science results (finish stage not run)")
            continue
        f = runs[0]
        try:
            sci = json.loads((f / "finished" / "science.json").read_text(encoding="utf-8"))
            loc = json.loads((f / "locate.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            notes.append(f"{base.name}: unreadable results in {f.name} ({e})")
            continue
        sky = loc.get("sky") or {}
        phot = sci.get("photometry") or None
        row = {"night": base.name, "run_folder": f.name, "utc": sky.get("utc_reference"),
               "designation": sky.get("designation"), "r_au": sci.get("r_au"), "delta_au": sci.get("delta_au"),
               "phase_deg": sci.get("phase_angle_deg"), "m1": None, "m1_error": None, "m1_aperture_arcsec": None,
               "zero_point": None, "zp_scatter": None, "zp_stars": None, "mags": {}, "afrho": {},
               "notes": list(sci.get("notes") or [])}
        if phot:
            row.update(zero_point=phot.get("zero_point"), zp_scatter=phot.get("zp_scatter"),
                       zp_stars=phot.get("stars"), m1=phot.get("m1_estimate"),
                       m1_aperture_arcsec=phot.get("m1_aperture_arcsec"))
            for a in phot.get("apertures") or []:
                if _finite(a.get("mag_v")):
                    row["mags"][a["aperture"]] = {"mag": a["mag_v"], "error": a.get("error"),
                                                  "radius_arcsec": a.get("radius_arcsec"), "rho_km": a.get("rho_km")}
                if a.get("afrho_cm") and a["aperture"].endswith(" km"):
                    row["afrho"][a["aperture"]] = a["afrho_cm"]
                if row["m1"] is not None and a.get("radius_arcsec") == row["m1_aperture_arcsec"]:
                    row["m1_error"] = a.get("error")
        if row["m1"] is None:
            why = "; ".join(row["notes"]) or "no photometry"
            notes.append(f"{base.name}: no magnitude ({why})")
        if not row["utc"]:
            notes.append(f"{base.name}: no observation time in locate.json; left out")
            continue
        rows.append(row)
    return rows, notes


def fit_law(rows: list[dict], n_fixed: float = 4.0, min_nights: int = 3) -> dict:
    """H and n of m = H + 5 log10 Δ + 2.5 n log10 r from the nights' total magnitudes (weighted
    by 1/error², errors floored at 0.05 mag)."""
    pts = [(r["m1"], max(r["m1_error"] or 0.1, 0.05), r["r_au"], r["delta_au"]) for r in rows
           if _finite(r.get("m1")) and _finite(r.get("r_au")) and _finite(r.get("delta_au")) and r["r_au"] > 0
           and r["delta_au"] > 0]
    if not pts:
        return {"ok": False, "error": "no night has a magnitude and distances", "nights": 0}
    y = [m - 5 * math.log10(d) for m, _, _, d in pts]                 # reduced magnitude
    x = [2.5 * math.log10(r) for _, _, r, _ in pts]
    w = [1 / e ** 2 for _, e, _, _ in pts]
    span = (max(x) - min(x)) / 2.5
    if len(pts) >= min_nights and span >= 0.01:
        sw, sx, sy = sum(w), sum(wi * xi for wi, xi in zip(w, x, strict=True)), sum(wi * yi for wi, yi in zip(w, y, strict=True))
        sxx = sum(wi * xi * xi for wi, xi in zip(w, x, strict=True))
        sxy = sum(wi * xi * yi for wi, xi, yi in zip(w, x, y, strict=True))
        det = sw * sxx - sx * sx
        n = (sw * sxy - sx * sy) / det
        h = (sy - n * sx) / sw
        res = [yi - (h + n * xi) for xi, yi in zip(x, y, strict=True)]
        dof = max(len(pts) - 2, 1)
        chi = sum(wi * ri * ri for wi, ri in zip(w, res, strict=True)) / dof
        scale = max(chi, 1.0)                                          # errors too small for the scatter: widen
        return {"ok": True, "H": h, "n": n, "H_error": math.sqrt(scale * sxx / det), "n_error": math.sqrt(scale * sw / det),
                "n_fitted": True, "nights": len(pts), "rms_mag": math.sqrt(sum(ri * ri for ri in res) / len(res)),
                "log_r_span": span}
    n = float(n_fixed)
    sw = sum(w)
    h = sum(wi * (yi - n * xi) for wi, xi, yi in zip(w, x, y, strict=True)) / sw
    res = [yi - (h + n * xi) for xi, yi in zip(x, y, strict=True)]
    why = (f"only {len(pts)} night{'s' if len(pts) != 1 else ''} with a magnitude" if len(pts) < min_nights
           else f"the nights span too little distance from the Sun (log r {span:.3f})")
    return {"ok": True, "H": h, "n": n, "H_error": math.sqrt(1 / sw) if len(pts) == 1 else
            max(math.sqrt(1 / sw), math.sqrt(sum(ri * ri for ri in res) / max(len(res) - 1, 1) / len(res))),
            "n_error": None, "n_fitted": False, "nights": len(pts),
            "rms_mag": math.sqrt(sum(ri * ri for ri in res) / len(res)), "log_r_span": span,
            "note": f"n held at {n:g} ({why})"}


def predicted(law: dict, r_au: float, delta_au: float) -> float:
    return law["H"] + 5 * math.log10(delta_au) + 2.5 * law["n"] * math.log10(r_au)


# --------------------------------------------------------------------------- outputs

def _t(row) -> dt.datetime:
    return dt.datetime.fromisoformat(row["utc"].replace("Z", "+00:00")).replace(tzinfo=None)


def write_csv(path: Path, rows: list[dict]) -> None:
    mags = sorted({k for r in rows for k in r["mags"]}, key=_aperture_order)
    afs = sorted({k for r in rows for k in r["afrho"]}, key=_aperture_order)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["night", "utc", "r_au", "delta_au", "phase_deg", "m1", "m1_error", "m1_aperture_arcsec",
                    "zero_point", "zp_scatter", "zp_stars"] + [f"mag_{k}" for k in mags] +
                   [f"afrho_cm_{k}" for k in afs] + ["run_folder", "notes"])
        for r in rows:
            w.writerow([r["night"], r["utc"], _fmt(r["r_au"], 5), _fmt(r["delta_au"], 5), _fmt(r["phase_deg"], 2),
                        _fmt(r["m1"], 3), _fmt(r["m1_error"], 3), _fmt(r["m1_aperture_arcsec"], 1),
                        _fmt(r["zero_point"], 3), _fmt(r["zp_scatter"], 3), r["zp_stars"] or ""] +
                       [_fmt(r["mags"].get(k, {}).get("mag"), 3) for k in mags] +
                       [_fmt(r["afrho"].get(k), 1) for k in afs] + [r["run_folder"], " | ".join(r["notes"])])


def _fmt(v, nd: int) -> str:
    return f"{v:.{nd}f}" if _finite(v) else ""


def _aperture_order(label: str) -> tuple:
    num = float(re.sub(r"[^\d.]", "", label) or 0)
    return (0 if "km" not in label else 1, num)


def summary_text(comet: str, rows: list[dict], law: dict, notes: list[str], afrho_label: str) -> list[str]:
    L = [f"Light curve of {comet}: {len(rows)} night{'s' if len(rows) != 1 else ''} with results", ""]
    L.append(f"{'night':<11} {'r (au)':>7} {'Δ (au)':>7} {'phase':>6} {'m1':>6} {'±':>5} {'Afρ ' + afrho_label:>16}")
    for r in rows:
        af = r["afrho"].get(afrho_label)
        L.append(f"{r['night']:<11} {_fmt(r['r_au'], 3):>7} {_fmt(r['delta_au'], 3):>7} {_fmt(r['phase_deg'], 1):>6} "
                 f"{_fmt(r['m1'], 2):>6} {_fmt(r['m1_error'], 2):>5} {(f'{af:.0f} cm' if af else ''):>16}")
    L.append("")
    if law.get("ok"):
        if law["n_fitted"]:
            L.append(f"Magnitude law: m = {law['H']:.2f} + 5 log Δ + 2.5 × {law['n']:.2f} log r "
                     f"(H ± {law['H_error']:.2f}, n ± {law['n_error']:.2f}; {law['nights']} nights, "
                     f"scatter {law['rms_mag']:.2f} mag)")
        else:
            L.append(f"Magnitude law: m = {law['H']:.2f} + 5 log Δ + 2.5 × {law['n']:g} log r "
                     f"(H ± {law['H_error']:.2f}; {law['note']})")
    else:
        L.append(f"No magnitude law: {law.get('error')}")
    if notes:
        L += ["", "Notes:"] + [f"  {n}" for n in notes]
    L += ["", "m1: the total-magnitude estimate (the largest aperture measured to better than 0.1 mag);",
          "Afρ is not corrected for the phase angle (listed). Magnitudes from the camera's green channel",
          "against Gaia are good to about 0.1-0.2 mag."]
    return L


def draw(path: Path, comet: str, rows: list[dict], law: dict, afrho_label: str, width: int = 1500) -> str | None:
    """lightcurve.png: magnitude and Afρ against date, reduced magnitude against log r."""
    from PIL import Image, ImageDraw, ImageFont
    pts = [r for r in rows if _finite(r.get("m1"))]
    if not pts:
        return None
    try:
        font, small = ImageFont.load_default(size=18), ImageFont.load_default(size=14)
    except TypeError:                                                  # Pillow before 10.1
        font = small = ImageFont.load_default()
    panel_h = 360
    im = Image.new("RGB", (width, 3 * panel_h + 70), "white")
    d = ImageDraw.Draw(im)
    d.text((20, 15), f"{comet}: light curve", fill="black", font=font)
    t0 = min(_t(r) for r in rows)
    days = [(_t(r) - t0).total_seconds() / 86400 for r in pts]

    def axes(top, xs, ys, title, xlabel, invert=False, log=False, xticks=None):
        box = (90, top + 40, width - 30, top + panel_h - 40)
        x0, x1 = min(xs), max(xs)
        pad = 0.08 * (x1 - x0) or 0.5
        x0, x1 = x0 - pad, x1 + pad
        yv = [math.log10(v) if log else v for v in ys]
        y0, y1 = min(yv), max(yv)
        ypad = 0.15 * (y1 - y0) or (0.2 if log else 0.3)
        y0, y1 = y0 - ypad, y1 + ypad

        def px(x, y):
            y = math.log10(y) if log else y
            fy = (y - y0) / (y1 - y0)
            return (box[0] + (x - x0) / (x1 - x0) * (box[2] - box[0]),
                    box[1] + (fy if invert else 1 - fy) * (box[3] - box[1]))
        d.rectangle(box, outline="black")
        d.text((box[0], top + 12), title, fill="black", font=font)
        d.text(((box[0] + box[2]) / 2 - 60, box[3] + 18), xlabel, fill="black", font=small)
        for k in range(5):
            yy = y0 + (y1 - y0) * k / 4
            yl = 10 ** yy if log else yy
            _, py = px(x0, yl)
            d.line([(box[0] - 5, py), (box[0], py)], fill="black")
            d.text((8, py - 8), (f"{yl:.0f}" if log else f"{yl:.2f}"), fill="black", font=small)
        for xv, lab in (xticks or _nice_ticks)(x0, x1):                # x ticks at round values
            qx = box[0] + (xv - x0) / (x1 - x0) * (box[2] - box[0])
            d.line([(qx, box[3]), (qx, box[3] + 5)], fill="black")
            d.text((qx - 4 * len(lab), box[3] + 6), lab, fill="black", font=small)
        return px, (x0, x1)

    # 1. magnitude against date (brighter up), with the law at each night
    px, (x0, x1) = axes(50, days, [r["m1"] for r in pts], "Total magnitude m1 (V) - brighter up",
                        f"days from {t0:%Y-%m-%d}", invert=True)
    if law.get("ok"):
        lp = [(dd, predicted(law, r["r_au"], r["delta_au"])) for dd, r in zip(days, pts, strict=True)
              if _finite(r.get("r_au")) and _finite(r.get("delta_au"))]
        if len(lp) > 1:
            d.line([px(a, b) for a, b in lp], fill=(220, 120, 0), width=2)
    for dd, r in zip(days, pts, strict=True):
        a, b = px(dd, r["m1"])
        e = r["m1_error"] or 0
        d.line([px(dd, r["m1"] - e), px(dd, r["m1"] + e)], fill=(40, 80, 200), width=2)
        d.ellipse([a - 5, b - 5, a + 5, b + 5], fill=(40, 80, 200))

    # 2. Afρ against date (log scale)
    top = 50 + panel_h
    ar = [(dd, r["afrho"][afrho_label]) for dd, r in zip(days, pts, strict=True) if r["afrho"].get(afrho_label)]
    if ar:
        px2, _ = axes(top, days, [b for _, b in ar], f"Afrho in a {afrho_label} aperture (cm, log scale)",
                      f"days from {t0:%Y-%m-%d}", log=True)
        for a, b in ar:
            p = px2(a, b)
            d.ellipse([p[0] - 5, p[1] - 5, p[0] + 5, p[1] + 5], fill=(30, 140, 60))
    else:
        d.text((90, top + 60), f"No Afrho in a {afrho_label} aperture (needs JPL Horizons' distances)",
               fill="black", font=font)

    # 3. reduced magnitude against log r (the law is a straight line)
    top = 50 + 2 * panel_h
    rr = [(math.log10(r["r_au"]), r["m1"] - 5 * math.log10(r["delta_au"])) for r in pts
          if _finite(r.get("r_au")) and _finite(r.get("delta_au")) and r["r_au"] > 0 and r["delta_au"] > 0]
    if rr:
        px3, (u0, u1) = axes(top, [a for a, _ in rr], [b for _, b in rr],
                             "Reduced magnitude m1 - 5 log(Delta) - brighter up", "r, distance from the Sun (au)",
                             invert=True, xticks=_log_r_ticks)
        if law.get("ok"):
            d.line([px3(u, law["H"] + 2.5 * law["n"] * u) for u in (u0, u1)], fill=(220, 120, 0), width=2)
            lbl = (f"H = {law['H']:.2f}, n = {law['n']:.2f}" + ("" if law["n_fitted"] else " (held)"))
            d.text((width - 330, top + 12), lbl, fill=(220, 120, 0), font=font)
        for a, b in rr:
            p = px3(a, b)
            d.ellipse([p[0] - 5, p[1] - 5, p[0] + 5, p[1] + 5], fill=(40, 80, 200))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return str(path)


def _nice_step(span: float, want: int = 6) -> float:
    raw = span / want
    mag = 10 ** math.floor(math.log10(raw))
    return next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw)


def _fmt_tick(v: float, step: float) -> str:
    nd = max(0, -math.floor(math.log10(step)))
    return f"{v:.{nd}f}"


def _nice_ticks(x0: float, x1: float) -> list[tuple[float, str]]:
    """Ticks at round values (1, 2 or 5 times a power of ten apart) inside x0..x1."""
    step = _nice_step(x1 - x0)
    k = math.ceil(x0 / step)
    out = []
    while k * step <= x1:
        out.append((k * step, _fmt_tick(k * step, step)))
        k += 1
    return out


def _log_r_ticks(u0: float, u1: float) -> list[tuple[float, str]]:
    """Ticks for an axis in log10 r, labelled with round values of r."""
    return [(math.log10(v), lab) for v, lab in _nice_ticks(10 ** u0, 10 ** u1) if v > 0]


def build(comet_dir: Path, settings: dict, version: str, rep, overwrite: bool = False) -> dict:
    """Collect the nights, fit the law, write the outputs. Returns a summary (status ok / nothing)."""
    from astrocore.events import write_json
    from astrocore.sessions import run_folders, stamped_folder
    ls = settings["lightcurve"]
    rows, notes = night_rows(comet_dir)
    with_mag = [r for r in rows if r["m1"] is not None]
    if len(rows) < 1:
        return {"status": "nothing", "message": f"{comet_dir.name}: no night has science results yet", "notes": notes}
    law = fit_law(rows, float(ls["n_fixed"]), int(ls["fit_min_nights"]))
    base = comet_dir / "lightcurve"
    earlier = run_folders(base)
    out = earlier[-1] if (overwrite and earlier) else stamped_folder(base, version)
    out.mkdir(parents=True, exist_ok=True)
    label = f"{int(ls['afrho_aperture_km'])} km"
    write_csv(out / "lightcurve.csv", rows)
    lines = summary_text(comet_dir.name, rows, law, notes, label)
    (out / "lightcurve.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    img = None
    try:
        img = draw(out / "lightcurve.png", comet_dir.name, rows, law, label)
    except Exception as e:  # noqa: BLE001 - the numbers matter more than the picture
        notes.append(f"lightcurve.png not drawn ({type(e).__name__}: {e})")
    summary = {"status": "ok", "comet": comet_dir.name, "nights": len(rows), "nights_with_magnitude": len(with_mag),
               "law": law, "afrho_aperture": label, "notes": notes, "out": str(out),
               "outputs": {"csv": str(out / "lightcurve.csv"), "text": str(out / "lightcurve.txt"),
                           "json": str(out / "lightcurve.json"), "images": [img] if img else []}}
    write_json(out / "lightcurve.json", {**summary, "rows": rows})
    if law.get("ok"):
        rep.info(f"{comet_dir.name}: light curve from {len(with_mag)} night(s): H = {law['H']:.2f}, n = {law['n']:.2f}"
                 + ("" if law["n_fitted"] else " (held)"))
    for n in notes:
        rep.info(f"  {n}")
    return summary


def is_comet_dir(p: Path) -> bool:
    """A folder of cometproc's results: some night run folder in it has comet.csv (cometproc's
    inventory), which deepskyproc's targets in the same _processed folder never have."""
    return any((n / "comet.csv").exists() for n in p.iterdir() if n.is_dir() and NIGHT.match(n.name))


def comet_dirs(library: Path, settings: dict, only: list[str] | None = None) -> list[Path]:
    """The comet folders in <library>\\_processed (cometproc's results); `only`: their names (a
    FOLDER/YYYY-MM-DD id counts as its folder)."""
    proc = library / settings["general"]["output_dirname"]
    if not proc.is_dir():
        return []
    want = {o.replace("\\", "/").split("/")[0] for o in only} if only else None
    return [p for p in sorted(proc.iterdir())
            if p.is_dir() and not p.name.startswith(("_", ".")) and (want is None or p.name in want)
            and is_comet_dir(p)]
