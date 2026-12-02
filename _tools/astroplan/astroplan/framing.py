"""`astroplan frame`: how a target sits in each gear setup's field, over a real colour sky image.

For one target on one night (and, for a moving target, at one time):

* the sky around it as a colour survey image (astrocore.skyimage: Pan-STARRS, DSS2 or Mellinger
  colour by the field's size, downloaded once and cached; without one, a dark chart);
* every setup's field drawn on it at the camera angle (`frame.angle_deg`: the direction of the top
  of the frame, degrees from north through east), the chosen setup with its mosaic panels
  (`frame.panels` "CxR" or "auto", `frame.overlap_pct`);
* catalogue objects and bright stars marked, to check the image's orientation and scale;
* the Sun, the Moon or a planet on top (astroplan.discs: a real map projected at the size, phase, face
  and pole JPL Horizons gives; the Sun from the day's SDO picture), as no survey shows them where
  they are tonight, with a magnified inset when small;
* for each setup a picture as the camera would see it (the frame upright), and readouts: the field,
  the image scale, the sampling against the seeing, the target's size in pixels, and a warning when
  it is too small (or too big) for the frame;
* the mosaic's panel centres in mosaic.csv.

The geometry is on the tangent plane about the target (the projection both the sensor and the
survey image use), so the fields and panels are exact, and a new angle needs no new download.
"""
from __future__ import annotations

import csv
import datetime as dt
import math
import re
from pathlib import Path

from . import discs as DS
from . import gear as G
from . import sky
from . import targets as T

D2R = math.pi / 180.0
COLOURS = [(255, 90, 90), (90, 200, 255), (255, 210, 90), (200, 130, 255), (120, 255, 200), (255, 150, 200)]
MAX_PANELS = 12


# --------------------------------------------------------------------------- geometry (tangent plane, radians)

def _rot(x: float, y: float, ang_deg: float) -> tuple[float, float]:
    """(x right, y up) in the frame -> (xi east, eta north) for a frame whose top points ang_deg east of
    north. With ang 0 the frame's top is north and its right is west (north up, east left)."""
    a = ang_deg * D2R
    # frame up = (sin a, cos a) in (xi, eta); frame right = up turned clockwise on the sky image = (-cos a, sin a)
    return -x * math.cos(a) + y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def half_field(s: G.Setup) -> tuple[float, float]:
    """Half the sensor's width and height on the tangent plane (exact for a gnomonic projection)."""
    return s.sensor_mm[0] / 2 / s.focal_mm, s.sensor_mm[1] / 2 / s.focal_mm


def parse_panels(text) -> tuple[int, int] | str:
    t = str(text or "1x1").strip().lower()
    if t == "auto":
        return "auto"
    m = re.fullmatch(r"(\d+)\s*[x*×]\s*(\d+)", t)
    if not m:
        if t.isdigit():
            return int(t), int(t)
        raise ValueError(f"frame.panels: '{text}' should be CxR (columns x rows, e.g. 3x2) or auto")
    c, r = int(m[1]), int(m[2])
    if not (1 <= c <= MAX_PANELS and 1 <= r <= MAX_PANELS):
        raise ValueError(f"frame.panels: 1 to {MAX_PANELS} columns and rows")
    return c, r


def target_extent(tgt: T.Target, night: dict | None) -> tuple[float, float, float] | None:
    """(major, minor, PA) of what is worth framing, degrees; None for points of light."""
    night = night or {}
    if tgt.kind == T.DEEPSKY and math.isfinite(tgt.maj_arcmin):
        mn = tgt.min_arcmin if math.isfinite(tgt.min_arcmin) else tgt.maj_arcmin
        return tgt.maj_arcmin / 60, mn / 60, tgt.pa_deg if math.isfinite(tgt.pa_deg) else 0.0
    if tgt.kind in T.DISCS:
        d = night.get("ang_diam") or DS.DEFAULT_DIAM.get(tgt.kind, float("nan"))
        if d and math.isfinite(d):
            return d / 3600, d / 3600, 0.0
    if tgt.kind == T.COMET:
        e = G.comet_extent_deg(night.get("magnitude", float("nan")))
        return e, e, 0.0
    return None


def auto_panels(ext, s: G.Setup, angle: float, overlap: float) -> tuple[int, int]:
    """Columns and rows to cover the target's ellipse (with a 10 % margin) at this angle."""
    if ext is None:
        return 1, 1
    maj, mn, pa = ext
    a, b = math.tan(maj / 2 * D2R) * 1.1, math.tan(mn / 2 * D2R) * 1.1
    # the ellipse's half-extent along the frame's axes: its major axis is (pa - angle) from the frame's top
    t = (pa - angle) * D2R
    half_y = math.sqrt((a * math.cos(t)) ** 2 + (b * math.sin(t)) ** 2)
    half_x = math.sqrt((a * math.sin(t)) ** 2 + (b * math.cos(t)) ** 2)
    hw, hh = half_field(s)

    def need(half_t, half_f):
        if half_t <= half_f:
            return 1
        return min(MAX_PANELS, math.ceil((2 * half_t - 2 * half_f * overlap) / (2 * half_f * (1 - overlap)) - 1e-9))
    return need(half_x, hw), need(half_y, hh)


def best_angle(ext, s: G.Setup, overlap: float, now: float = 0.0) -> tuple[float, int]:
    """The camera angle (0-175, 5 degree steps) that covers the target with the fewest panels, the one
    nearest `now` among equals; and that number of panels."""
    best = None
    for a in range(0, 180, 5):
        c, r = auto_panels(ext, s, a, overlap)
        dist = min(abs((a - now) % 180), 180 - abs((a - now) % 180))
        key = (c * r, dist)
        if best is None or key < best[0]:
            best = (key, float(a), c * r)
    return best[1], best[2]


def panels(s: G.Setup, angle: float, cols: int, rows: int, overlap: float) -> list[dict]:
    """The mosaic's panels about the target: each with its centre and corners as (xi, eta), numbered
    across the top row first (from the frame's left)."""
    hw, hh = half_field(s)
    sx, sy = 2 * hw * (1 - overlap), 2 * hh * (1 - overlap)
    out = []
    for j in range(rows):
        for i in range(cols):
            cx, cy = (i - (cols - 1) / 2) * sx, ((rows - 1) / 2 - j) * sy
            corners = [_rot(cx + dx, cy + dy, angle) for dx, dy in ((-hw, hh), (hw, hh), (hw, -hh), (-hw, -hh))]
            out.append({"panel": len(out) + 1, "col": i + 1, "row": j + 1, "centre": _rot(cx, cy, angle),
                        "corners": corners})
    return out


def coverage_deg(s: G.Setup, cols: int, rows: int, overlap: float) -> tuple[float, float]:
    hw, hh = half_field(s)
    w = 2 * hw * (cols - (cols - 1) * overlap)
    h = 2 * hh * (rows - (rows - 1) * overlap)
    return 2 * math.degrees(math.atan(w / 2)), 2 * math.degrees(math.atan(h / 2))


# --------------------------------------------------------------------------- readouts

def readouts(s: G.Setup, tgt: T.Target, night: dict, seeing: float) -> tuple[list[str], list[str]]:
    """(lines, warnings) for one setup."""
    fw, fh = s.field_deg
    sc = s.scale_arcsec_px
    lines = [f"field {fw:.2f} x {fh:.2f} deg ({fw * 60:.0f}' x {fh * 60:.0f}'), {sc:.2f}\"/px"
             + (f", f/{s.f_ratio:.1f}" if s.f_ratio else "")]
    warn = []
    for samp, adv in G.sampling_notes(s, tgt, seeing):
        lines.append(samp)
        if adv:
            warn.append(f"{s.name}: {samp}: {adv}")
    ext = target_extent(tgt, night)
    short = min(fw, fh)
    if ext is None:
        lines.append("the target: a point of light")
        return lines, warn
    maj = ext[0]
    px = maj * 3600 / sc
    frac = maj / short
    lines.append(f"the target: {maj * 60:.1f}' across, {px:.0f} px, {frac * 100:.0f}% of the short side")
    if tgt.kind == T.PLANET:
        if px < 2:
            warn.append(f"{s.name}: the planet is under 2 px across: a dot")
        elif px < 30:
            warn.append(f"{s.name}: the planet is only {px:.0f} px across: a Barlow or a longer focal length shows detail")
    elif frac < 0.1:
        warn.append(f"{s.name}: the target is small in this frame ({frac * 100:.0f}% of the short side, "
                    f"{px:.0f} px); a longer focal length frames it better")
    elif frac > 1.0:
        warn.append(f"{s.name}: the target is larger than the frame ({frac * 100:.0f}% of the short side): "
                    "a mosaic, or a shorter focal length")
    return lines, warn


# --------------------------------------------------------------------------- pictures

def _font(size):
    from .charts import _font as f
    return f(size)


def _background(img_info, size: int, fov_rad_half: float):
    """The sky image resampled to size x size, or a dark background; and pixels per radian of tangent plane."""
    from PIL import Image
    k = (size / 2) / fov_rad_half
    if img_info is None:
        return Image.new("RGB", (size, size), (8, 10, 18)), k, False
    src = Image.open(img_info.path).convert("RGB")
    # the downloaded image's half-side on the tangent plane: hips2fits's TAN pixels are linear there
    src_half = math.radians(img_info.fov_deg / 2)
    side = src.size[0] * fov_rad_half / src_half          # crop the part we show (centred), then resize
    c = src.size[0] / 2
    box = (round(c - side / 2), round(c - side / 2), round(c + side / 2), round(c + side / 2))
    return src.crop(box).resize((size, size), Image.LANCZOS), k, True


def _overlay_catalogue(d, P, ra0, dec0, half_rad, tgt, k, f):
    """Catalogue objects (and bright stars) in the field: a circle the catalogue size, labelled."""
    from astrocore import skycat
    lim = math.degrees(math.atan(half_rad * 1.42)) + 0.05
    seen = 0
    objs = []
    for o in skycat.catalogue():
        if abs(o.dec - dec0) > lim + 1 or sky.separation(o.ra, o.dec, ra0, dec0) > lim:
            continue
        size = o.maj_arcmin if math.isfinite(o.maj_arcmin) else 1.0
        objs.append((-(size if o.messier == 0 else size + 1000), o))
    for _, o in sorted(objs, key=lambda x: x[0])[:40]:
        p = P(o.ra, o.dec)
        if p is None or (tgt.kind == T.DEEPSKY and sky.separation(o.ra, o.dec, tgt.ra, tgt.dec) < 1e-3):
            continue
        maj = o.maj_arcmin if math.isfinite(o.maj_arcmin) else 1.0
        mn = o.min_arcmin if math.isfinite(o.min_arcmin) else maj
        a, b = max(4.0, k * math.tan(maj / 120 * D2R)), max(4.0, k * math.tan(mn / 120 * D2R))
        d.line(_ellipse(p, a, b, o.pa_deg if math.isfinite(o.pa_deg) else 0.0), fill=(150, 255, 170), width=1)
        name = f"M {o.messier}" if o.messier else o.name
        d.text((p[0] + a * 0.72 + 3, p[1] - a * 0.72 - 12), name, fill=(150, 255, 170), font=f)
        seen += 1
    for name, sra, sdec, _smag in sky.BRIGHT_STARS:
        p = P(sra, sdec)
        if p is not None:
            d.ellipse([p[0] - 9, p[1] - 9, p[0] + 9, p[1] + 9], outline=(255, 255, 160), width=1)
            d.text((p[0] + 11, p[1] - 7), name, fill=(255, 255, 160), font=f)
            seen += 1
    return seen


def _ellipse(p, a: float, b: float, pa_deg: float, n: int = 72) -> list[tuple[float, float]]:
    """An ellipse's outline on the north-up, east-left picture: semi-axes a (along PA) and b, in pixels."""
    t = pa_deg * D2R
    pts = []
    for i in range(n + 1):
        u = 2 * math.pi * i / n
        x, y = a * math.cos(u), b * math.sin(u)              # along / across the major axis
        xi, eta = x * math.sin(t) + y * math.cos(t), x * math.cos(t) - y * math.sin(t)
        pts.append((p[0] - xi, p[1] - eta))
    return pts


def overview(path: Path, ra0: float, dec0: float, img_info, half_rad: float, entries: list[dict], chosen: int,
             mosaic: list[dict], tgt: T.Target, night: dict, title: str, labels: bool, size: int = 1000) -> str:
    """framing.png: the sky image, every setup's field at the angle, the chosen setup's mosaic panels."""
    from PIL import ImageDraw
    from astrocore.skyimage import tangent
    img, k, _real = _background(img_info, size, half_rad)
    d = ImageDraw.Draw(img, "RGBA")
    c = size / 2

    def xy(xi, eta):
        return c - k * xi, c - k * eta                     # east left, north up

    def P(ra, dec):
        t = tangent(ra, dec, ra0, dec0)
        if t is None:
            return None
        p = xy(*t)
        return p if -50 <= p[0] <= size + 50 and -50 <= p[1] <= size + 50 else None
    f, fs = _font(16), _font(13)
    if labels:
        _overlay_catalogue(d, P, ra0, dec0, half_rad, tgt, k, fs)
    ext = target_extent(tgt, night)
    if ext is not None and tgt.kind == T.DEEPSKY:
        d.line(_ellipse((c, c), k * math.tan(ext[0] / 2 * D2R), k * math.tan(ext[1] / 2 * D2R), ext[2]),
               fill=(120, 255, 140), width=2)
    lk = DS.look(tgt, night)
    r_body = None
    if lk is not None:                                     # the surveys don't show it: draw it
        img, r_body = DS.draw(img, c, c, k, lk)
        img = DS.finder(img, c, c, r_body, lk)
        d = ImageDraw.Draw(img, "RGBA")
    for i, e in enumerate(entries):
        col = COLOURS[i % len(COLOURS)]
        if i == chosen and len(mosaic) > 1:
            for p in mosaic:
                d.polygon([xy(*q) for q in p["corners"]], outline=col + (255,), width=2)
                cx, cy = xy(*p["centre"])
                d.text((cx - 5, cy - 8), str(p["panel"]), fill=col, font=f)
        else:
            d.polygon([xy(*q) for q in e["corners"]], outline=col + (255,), width=3 if i == chosen else 2)
        top = e["corners"][0], e["corners"][1]              # mark the frame's top edge (the mosaic's)
        if i == chosen and len(mosaic) > 1:
            top = mosaic[0]["corners"][0], mosaic[e["cols"] - 1]["corners"][1]
        (x0, y0), (x1, y1) = xy(*top[0]), xy(*top[1])
        d.line([x0, y0, x1, y1], fill=col, width=5 if i == chosen else 3)
    if lk is None:                                         # the centre (a drawn body marks it itself)
        d.ellipse([c - 3, c - 3, c + 3, c + 3], outline=(255, 255, 255), width=1)
    # compass and scale
    d.text((c - 5, 6), "N", fill=(240, 240, 240), font=f)
    d.text((6, c - 9), "E", fill=(240, 240, 240), font=f)
    deg = _nice_bar(math.degrees(half_rad))
    one = k * math.tan(deg * D2R)
    d.rectangle([20, size - 64, 40 + max(one, 60), size - 20], fill=(0, 0, 0, 140))
    d.line([30, size - 30, 30 + one, size - 30], fill=(235, 235, 235), width=2)
    d.text((30, size - 56), f"{deg:g}°" if deg >= 1 else f"{deg * 60:.0f}'", fill=(235, 235, 235), font=f)
    head = [f"{title}  {night.get('when', '')}"]
    for i, e in enumerate(entries):
        s = e["setup"]
        fw, fh = s.field_deg
        head.append((f"{s.name}: {fw:.2f} x {fh:.2f}°, {s.scale_arcsec_px:.2f}\"/px"
                     + (f", {e['cols']}x{e['rows']} panels" if i == chosen and len(mosaic) > 1 else ""), i))
    _panel_text(d, head, f, fs)
    if lk is not None:
        img = DS.inset(img, lk, 0.0, r_body, "br")
        d = ImageDraw.Draw(img, "RGBA")
    credit = (f"{img_info.label}: {img_info.credit}. {img_info.service or 'hips2fits (CDS)'}" if img_info else
              "no sky image (offline or not reachable): catalogue objects only")
    if lk is not None:
        credit = f"{DS.credit(lk)}; stars: " + credit
    d.rectangle([0, size - 16, size, size], fill=(0, 0, 0, 170))
    d.text((6, size - 15), credit[:170], fill=(200, 200, 200), font=_font(11))
    img.save(path)
    return str(path)


def _panel_text(d, head, f, fs):
    w = 14 + 8 * max(len(h if isinstance(h, str) else h[0]) for h in head)
    d.rectangle([10, 26, min(w, 980), 30 + 20 * len(head)], fill=(0, 0, 0, 140))
    y = 30
    for h in head:
        if isinstance(h, str):
            d.text((16, y), h, fill=(240, 240, 240), font=f)
        else:
            d.text((16, y), h[0], fill=COLOURS[h[1] % len(COLOURS)], font=fs)
        y += 20


def _nice_bar(half_deg: float) -> float:
    for v in (20, 10, 5, 2, 1, 0.5, 1 / 3, 0.25, 1 / 6, 0.1, 1 / 12, 1 / 30, 1 / 60):
        if v <= half_deg * 0.6:
            return v
    return 1 / 60


def camera_view(path: Path, img_info, s: G.Setup, angle: float, cols: int, rows: int, overlap: float,
                tgt: T.Target, night: dict, title: str, max_px: int = 900) -> str | None:
    """The frame (or the whole mosaic) as the camera sees it: upright, cropped to the sensor's shape."""
    from PIL import Image, ImageDraw
    lk = DS.look(tgt, night)
    hw, hh = half_field(s)
    W = 2 * hw * (cols - (cols - 1) * overlap)
    H = 2 * hh * (rows - (rows - 1) * overlap)
    if img_info is None:
        if lk is None:
            return None
        n = 1200                                             # no sky image: the body on a dark sky
        src = Image.new("RGB", (n, n), (8, 10, 18))
        k = (n / 2) / (math.hypot(W, H) / 2 * 1.02)
    else:
        src = Image.open(img_info.path).convert("RGB")
        n = src.size[0]
        k = (n / 2) / math.radians(img_info.fov_deg / 2)    # pixels per radian of tangent plane
    if math.hypot(W, H) / 2 * k > n / 2 + 1:
        return None                                          # the image doesn't cover this frame
    # the frame's top points `angle` east of north = counter-clockwise on the north-up, east-left image;
    # turning the image clockwise by `angle` brings it upright
    up = src.rotate(-angle, resample=Image.BICUBIC, center=(n / 2, n / 2))
    box = (n / 2 - W / 2 * k, n / 2 - H / 2 * k, n / 2 + W / 2 * k, n / 2 + H / 2 * k)
    crop = up.crop(tuple(round(v) for v in box))
    scale = min(1.0, max_px / max(crop.size)) if max(crop.size) > max_px else max(1.0, 500 / max(crop.size))
    crop = crop.resize((max(1, round(crop.size[0] * scale)), max(1, round(crop.size[1] * scale))), Image.LANCZOS)
    r_body = None
    if lk is not None:
        crop, r_body = DS.draw(crop, crop.size[0] / 2, crop.size[1] / 2, k * scale, lk, angle)
        crop = DS.finder(crop, crop.size[0] / 2, crop.size[1] / 2, r_body, lk)
    d = ImageDraw.Draw(crop, "RGBA")
    if cols * rows > 1:
        kk = k * scale
        sx, sy = 2 * hw * (1 - overlap) * kk, 2 * hh * (1 - overlap) * kk
        for j in range(rows):
            for i in range(cols):
                x0, y0 = i * sx, j * sy
                d.rectangle([x0, y0, x0 + 2 * hw * kk, y0 + 2 * hh * kk], outline=(255, 255, 255, 150), width=1)
                d.text((x0 + 6, y0 + 4), str(j * cols + i + 1), fill=(255, 255, 255), font=_font(14))
    # north arrow: the image was turned clockwise by `angle`, so north points that far clockwise from up
    a = angle * D2R
    cx, cy, L = crop.size[0] - 40, 40, 26
    d.line([cx, cy, cx + L * math.sin(a), cy - L * math.cos(a)], fill=(255, 255, 255), width=2)
    d.text((cx + (L + 8) * math.sin(a) - 4, cy - (L + 8) * math.cos(a) - 8), "N", fill=(255, 255, 255), font=_font(13))
    H_ = crop.size[1]
    d.rectangle([0, H_ - 22, min(crop.size[0], 12 + 7 * len(s.name) + 160), H_], fill=(0, 0, 0, 140))
    d.text((6, H_ - 18), f"{s.name}, angle {angle:.0f}°", fill=(255, 255, 255), font=_font(13))
    if lk is not None:
        crop = DS.inset(crop, lk, angle, r_body, "tl", box=min(170, max(90, min(crop.size) // 3)))
    crop.save(path)
    return str(path)


# --------------------------------------------------------------------------- the whole thing

def position(tgt: T.Target, day: dt.date, at: dt.time | None, settings: dict, rep, cache=None, lib=None,
             fetch=None) -> tuple[dict | None, str | None]:
    """The target's position (J2000) and night facts for the frame: at `at` (local) on that night, else
    at its best time. (night dict, error)."""
    from astrocore import horizons as hz

    from .plan import _query_rows, nights
    ps, site = settings["plan"], dict(settings["site"])
    tzi = sky.tzinfo_for(site.get("timezone", "local"))
    if not tgt.moving:
        n = {"ra": tgt.ra, "dec": tgt.dec, "magnitude": tgt.mag, "when": f"night of {day.isoformat()}",
             "date": day.isoformat()}
        return n, None
    if site.get("latitude") is None or site.get("longitude") is None:
        return None, "a moving target needs your site: --site LAT,LON, or the Site tab"
    t0 = dt.datetime(day.year, day.month, day.day, 12, 0, tzinfo=tzi).astimezone(dt.timezone.utc)
    t1 = t0 + dt.timedelta(days=1)
    q = _query_rows(tgt, t0, t1, site, ps, settings, cache, fetch, lib, rep)
    if not q["ok"]:
        return None, q["error"]
    ss = G.setups(settings)
    n = nights(q["rows"], tgt, day, 1, site, ps, tzi, ss[0])[0]
    if at is not None:
        t = dt.datetime.combine(day if at.hour >= 12 else day + dt.timedelta(days=1), at, tzinfo=tzi)
        r = hz.at(q["rows"], t.astimezone(dt.timezone.utc))
        n.update(ra=r["ra"], dec=r["dec"], ang_diam=r.get("ang_diam"), psang=r.get("psang"), illum=r.get("illum"),
                 np_ang=r.get("np_ang"), obs_sub_lat=r.get("obs_sub_lat"), obs_sub_lon=r.get("obs_sub_lon"),
                 phase=r.get("phase"), best=t)
    n["when"] = f"{n['best'].astimezone(tzi):%Y-%m-%d %H:%M}" if n.get("best") else f"night of {day.isoformat()}"
    return n, None


def run_frame(tgt: T.Target, day: dt.date, at: dt.time | None, settings: dict, out: Path, rep, lib: Path,
              offline: bool = False, fetch_sky=None, fetch=None, setup_name: str | None = None) -> dict:
    """Write the framing pictures, mosaic.csv, frame.txt and frame.json for tgt into out."""
    from astrocore import skyimage
    from astrocore.events import write_json
    fs = settings["frame"]
    angle = float(fs["angle_deg"]) % 360
    overlap = min(max(float(fs["overlap_pct"]) / 100.0, 0.0), 0.6)
    want = parse_panels(fs["panels"])
    seeing = float(settings["plan"]["seeing_arcsec"])
    cache_hz = lib / "_calibration" / "astroplan" / "horizons"
    n, err = position(tgt, day, at, settings, rep, cache_hz, lib, fetch)
    if n is None:
        return {"status": "ephemeris_failed", "error": err}
    if tgt.kind == T.SUN:                                    # the day's picture of the Sun
        when = n.get("best") or dt.datetime(day.year, day.month, day.day, 12, tzinfo=dt.timezone.utc)
        n["sun_image"], note = DS.sun_picture(when, lib / "_calibration" / "astroplan" / "sun", offline=offline,
                                              fetch=fetch_sky, timeout_s=float(fs["timeout_s"]))
        rep.info(note)
    ss = G.setups(settings)
    for s in ss:
        if s.note:
            rep.warning(f"{s.name}: {s.note}")
    ranking = G.rank(tgt, ss, n, seeing)
    order = [r["setup"] for r in ranking]
    chosen = 0
    if setup_name:
        names = [s.name for s in order]
        if setup_name not in names:
            return {"status": "bad_setup", "error": f"no gear setup named '{setup_name}' ({', '.join(names)})"}
        chosen = names.index(setup_name)
    ext = target_extent(tgt, n)
    entries = []
    warnings: list[str] = []
    for i, s in enumerate(order):
        if want == "auto":
            cols, rows = auto_panels(ext, s, angle, overlap)
        else:
            cols, rows = want if i == chosen else (1, 1)
        pn = panels(s, angle, cols, rows, overlap)
        hw, hh = half_field(s)
        corners = [_rot(x, y, angle) for x, y in ((-hw, hh), (hw, hh), (hw, -hh), (-hw, -hh))]
        lines, warn = readouts(s, tgt, n, seeing)
        warnings += warn
        entries.append({"setup": s, "cols": cols, "rows": rows, "panels": pn, "corners": corners, "lines": lines,
                        "fit": ranking[i]["score"], "why": ranking[i]["why"]})
    if tgt.kind == T.SUN:
        warnings.insert(0, "the Sun: only with a certified solar filter over the front of the optics (white light: "
                           "optical density 5.0) and the finder capped")
    best = entries[chosen]
    mosaic = best["panels"]
    # the overview image: big enough for every field (all angles) and the chosen mosaic, and the target
    reach = max(math.hypot(*half_field(e["setup"])) for e in entries)
    reach = max(reach, max(math.hypot(*q) for p in mosaic for q in p["corners"]))
    if ext is not None:
        reach = max(reach, math.tan(ext[0] / 2 * D2R) * 1.1)
    half = reach * float(fs["margin"])
    fov = 2 * math.degrees(math.atan(half))
    sky_cache = lib / "_calibration" / "astroplan" / "sky"
    endpoints = list(fs["endpoints"]) or None
    img, notes = skyimage.get(n["ra"], n["dec"], fov, sky_cache, size_px=int(fs["image_px"]), survey=fs["survey"],
                              endpoints=endpoints, timeout_s=float(fs["timeout_s"]), offline=offline, fetch=fetch_sky,
                              fallback=bool(fs["fallback"]))
    for x in notes:
        rep.info(x)
    out.mkdir(parents=True, exist_ok=True)
    title = tgt.name
    images = [overview(out / "framing.png", n["ra"], n["dec"], img, half, entries, chosen, mosaic, tgt, n, title,
                       bool(fs["labels"]))]
    views = {}
    for _i, e in enumerate(entries):
        s = e["setup"]
        # each setup's own close image, so a small field still has detail (a wide one reuses the overview)
        hw, hh = half_field(s)
        W = hw * (e["cols"] - (e["cols"] - 1) * overlap)
        H = hh * (e["rows"] - (e["rows"] - 1) * overlap)
        own_half = math.hypot(W, H) * 1.05
        own = img
        if img is not None and own_half < 0.6 * half:
            own, more = skyimage.get(n["ra"], n["dec"], 2 * math.degrees(math.atan(own_half)), sky_cache,
                                     size_px=int(fs["image_px"]), survey=fs["survey"], endpoints=endpoints,
                                     timeout_s=float(fs["timeout_s"]), offline=offline, fetch=fetch_sky,
                                     fallback=bool(fs["fallback"]))
            if own is None:
                own = img
        p = camera_view(out / f"camera_{_safe(s.name)}.png", own, s, angle, e["cols"], e["rows"], overlap, tgt, n, title)
        if p:
            views[s.name] = p
            images.append(p)
    _write_mosaic_csv(out / "mosaic.csv", best, n, angle, overlap)
    lines = [f"{title} ({tgt.kind}): framing at {n['when']}, RA {n['ra']:.4f} Dec {n['dec']:+.4f} (J2000)",
             f"camera angle {angle:.0f}° (the top of the frame, from north through east); overlap {overlap * 100:.0f}%",
             (f"sky image: {img.label}, {img.fov_deg:.2f}° square ({img.source})" if img else
              "sky image: none (" + notes[-1] + ")"), ""]
    for i, e in enumerate(entries):
        s = e["setup"]
        mark = " (chosen)" if i == chosen else ""
        lines.append(f"{i + 1}. {s.name}{mark}: {s.camera}, {s.focal_mm:.0f} mm; fit {e['fit'] * 100:.0f}%: {e['why']}")
        lines += [f"   {x}" for x in e["lines"]]
        if e["cols"] * e["rows"] > 1:
            cw, ch = coverage_deg(s, e["cols"], e["rows"], overlap)
            lines.append(f"   mosaic {e['cols']}x{e['rows']} ({e['cols'] * e['rows']} panels) covers {cw:.2f} x {ch:.2f} deg")
        if ext is not None and auto_panels(ext, s, angle, overlap) != (1, 1):
            ba, bn = best_angle(ext, s, overlap, angle)
            ca, cr = auto_panels(ext, s, angle, overlap)
            if bn < ca * cr:
                lines.append(f"   fewest panels for the whole target: {bn} at angle {ba:.0f}° ({ca * cr} at {angle:.0f}°)")
                e["best_angle"] = ba
    if warnings:
        lines += ["", "Warnings:"] + [f"  - {w}" for w in warnings]
    if len(mosaic) > 1:
        lines += ["", f"Panels of {best['setup'].name} (mosaic.csv):"]
        for p in mosaic:
            ra, dec = skyimage.untangent(p["centre"][0], p["centre"][1], n["ra"], n["dec"])
            lines.append(f"  {p['panel']:2d}  row {p['row']} col {p['col']}  RA {_hms(ra)}  Dec {_dms(dec)}")
    lk = DS.look(tgt, n)
    if lk is not None:
        lines += ["", f"{lk.name}: {lk.note}."]
    lines += ["", "framing.png: every setup over the sky (the thick edge is the frame's top); camera_*.png: each as "
              "the camera sees it. Catalogue objects are circled in green to check the image's orientation."]
    (out / "frame.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for w in warnings:
        rep.warning(w)
    res = {"target": tgt.to_dict(), "title": title, "when": n["when"], "ra": n["ra"], "dec": n["dec"],
           "angle_deg": angle, "overlap_pct": overlap * 100, "chosen": best["setup"].name,
           "sky_image": img.to_dict() if img else None, "notes": notes, "warnings": warnings,
           "setups": [dict(e["setup"].to_dict(), fit=e["fit"], why=e["why"], lines=e["lines"], cols=e["cols"],
                           rows=e["rows"], camera_view=views.get(e["setup"].name),
                           best_angle=e.get("best_angle")) for e in entries],
           "panels": [_panel_row(p, n) for p in mosaic]}
    write_json(out / "frame.json", res)
    return {"status": "ok", "result": res, "text": lines,
            "outputs": {"text": str(out / "frame.txt"), "json": str(out / "frame.json"),
                        "csv": str(out / "mosaic.csv"), "images": images}}


def _panel_row(p: dict, n: dict) -> dict:
    from astrocore.skyimage import untangent
    ra, dec = untangent(p["centre"][0], p["centre"][1], n["ra"], n["dec"])
    return {"panel": p["panel"], "row": p["row"], "col": p["col"], "ra": ra, "dec": dec,
            "ra_hms": _hms(ra), "dec_dms": _dms(dec)}


def _write_mosaic_csv(path: Path, e: dict, n: dict, angle: float, overlap: float) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["panel", "row", "col", "ra_deg", "dec_deg", "ra_hms", "dec_dms", "angle_deg", "overlap_pct", "setup"])
        for p in e["panels"]:
            r = _panel_row(p, n)
            w.writerow([r["panel"], r["row"], r["col"], f"{r['ra']:.5f}", f"{r['dec']:.5f}", r["ra_hms"], r["dec_dms"],
                        f"{angle:.1f}", f"{overlap * 100:.0f}", e["setup"].name])


def _hms(ra: float) -> str:
    h = (ra % 360) / 15
    hh, mm = int(h), int((h % 1) * 60)
    ss = ((h * 60) % 1) * 60
    if ss >= 59.95:
        ss, mm = 0.0, mm + 1
    if mm == 60:
        mm, hh = 0, (hh + 1) % 24
    return f"{hh:02d}h{mm:02d}m{ss:04.1f}s"


def _dms(dec: float) -> str:
    sgn = "-" if dec < 0 else "+"
    a = abs(dec)
    d, m = int(a), int((a % 1) * 60)
    s = ((a * 60) % 1) * 60
    if s >= 59.5:
        s, m = 0.0, m + 1
    if m == 60:
        m, d = 0, d + 1
    return f"{sgn}{d:02d}°{m:02d}'{s:02.0f}\""


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "setup"
