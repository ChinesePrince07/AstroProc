"""Derotation: a night's stacks of a planet turned to one time and combined, and a rotation timelapse.

A planet turns while it is photographed (Jupiter 36 degrees an hour, Saturn 34, Mars 15), so stacks
taken more than a few minutes apart show its details in different places. Derotation (as WinJUPOS
does it) moves each stack's details back to where they were at one chosen time: every point of the
disc is taken as a point on the planet's globe (an ellipsoid seen at the tilt of its axis towards us),
turned about the axis by the planet's rotation between the stack's time and the chosen one, and
looked up where it was. The derotated stacks then combine like stacks taken at one moment
(astrocore.scales: detail size by detail size, each weighted by its signal over noise), across image
scales too.

What it needs:
- **The disc on one grid**: each stack resampled to the finest image scale and centred, as for the
  combined results across image scales (combine_scales.py).
- **The axis**: its direction in the picture. A flattened planet (Jupiter, Saturn: the disc's outline
  or Saturn's rings) gives the axis's line, perpendicular to the long axis; which end is north, and on
  a round disc (Mars) the direction itself, is found from the stacks: the direction that lines up the
  derotated stacks' details best. Its tilt towards us is the ephemeris's (astrocore.planets).
- **The rotation period** (planets.<name>.rotation_period_h; Jupiter's System II).

Each derotated stack has a weight per pixel: near its own limb (where it saw the detail at a grazing
angle) and beyond it (the far side, turned into view since) it has nothing, and there the other
stacks' mean fills in. Outside the globe (the sky, Saturn's rings beyond it) nothing moves. What is
left of the turn after derotation (the globe's shape, the period, the axis's direction) counts as a
tenth of the turn (derotate.residual), as a blur against the stack's fine detail.

Results, beside the others:

    <library>\\_processed\\Jupiter\\2026-01-10\\combined_0300-0350_derotated_processed-<stamp>_v<version>\\
        final.png ...         the night's stacks derotated to the best stack's time and combined
        timelapse.gif         the planet turning: frames every few degrees, each the stacks near its
        timelapse\\frame_*.png time derotated to it and combined, finished alike

Written when two or more stacks of a planet's night are further apart than the rotation lets the
other combined results use (more than derotate.min_turn_blur blurs at the disc's centre).
"""
from __future__ import annotations

import copy
import datetime as dt
import math
import time
import traceback
from pathlib import Path

import cv2
import numpy as np

from . import __version__, combine_scales
from . import _lucky  # noqa: F401  (astrocore found, or a clear error)
from astrocore import planets
from astrocore import scales as S
from astrocore.lucky import sources
from .config import planet_profile
from .events import TOOL

SUFFIX = "_derotated"
RETROGRADE = {"Venus", "Uranus"}      # turning the other way about their IAU north pole
FLAT_ENOUGH = 0.97                    # a polar ratio below this: the outline gives the axis's line
VALID = (0.12, 0.30)                  # a derotated pixel counts from 0 (seen at mu = 0.12) to fully (0.30)


# ------------------------------------------------------------------------------------ the globe
def globe(disc: dict, planet: str, when: float) -> dict:
    """The planet's globe on a grid: centre, equatorial radius R (px), the apparent polar ratio q (the
    disc's minor over major axis), the tilt of its axis towards us (deg) and the long axis's angle in
    the picture (deg, image coordinates, from cv2's ellipse). Saturn's outline is its rings': the
    globe is 1/2.27 of it."""
    t = dt.datetime.fromtimestamp(when, dt.timezone.utc)
    try:
        tilt = planets.sub_earth_latitude(planet, t) if planet in planets.POLES else 0.0
    except Exception:  # noqa: BLE001 - an unknown planet: no tilt
        tilt = 0.0
    if planet in RETROGRADE:
        tilt = -tilt                         # its "north" for the turn is the IAU south pole
    R = 0.5 * disc["major"]
    if planet == "Saturn":
        R /= planets.SATURN_RING_RATIO
    b = planets.POLAR_RATIO.get(planet, 1.0)
    D = math.radians(tilt)
    q = math.sqrt((b * math.cos(D)) ** 2 + math.sin(D) ** 2)
    return {"cx": disc["cx"], "cy": disc["cy"], "R": R, "q": q, "tilt_deg": tilt, "long_axis_deg": disc["angle_deg"],
            "polar_ratio": b}


def pole_candidates(g: dict, planet: str) -> list[float]:
    """Directions of the north pole to try (deg, counter-clockwise from the picture's right, y up): near
    the outline's short axis on a flattened planet (and Saturn, from its rings), all round otherwise."""
    if g["polar_ratio"] < FLAT_ENOUGH or planet == "Saturn":
        base = (-g["long_axis_deg"] + 90.0) % 360.0
        return [(base + k + d) % 360.0 for k in (0.0, 180.0) for d in np.arange(-8.0, 8.01, 2.0)]
    return [float(a) for a in np.arange(0.0, 360.0, 6.0)]


def turn_deg(planet_prof: dict, dt_s: float, planet: str) -> float:
    """How far the planet turns in dt_s seconds (deg, positive with time; about the pole it turns
    counter-clockwise around, seen from above it: the IAU south pole for Venus and Uranus)."""
    p = planet_prof.get("rotation_period_h") or 0
    return 0.0 if p <= 0 else 360.0 * dt_s / (float(p) * 3600.0)


def derotation_map(shape, g: dict, pole_deg: float, turn: float):
    """(map_x, map_y, weight, limb) on a (h, w) grid: where each pixel's detail was `turn` degrees of
    rotation earlier (a negative turn: later); how much that sample counts (0 beyond the limb it was
    seen from, rising to 1 away from it); and the factor that moves its limb darkening from where it
    was seen to where it is now ((mu_now / mu_then)^k, k = g["limb_k"]). Outside the globe: the pixel
    itself, weight 1, factor 1."""
    h, w = shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float64)
    th = math.radians(pole_deg)
    n = (math.cos(th), math.sin(th))
    e = (math.sin(th), -math.cos(th))
    dx, dyu = x - g["cx"], -(y - g["cy"])
    R, q = g["R"], g["q"]
    X = (dx * e[0] + dyu * e[1]) / R
    Y = (dx * n[0] + dyu * n[1]) / (R * q)
    rho2 = X * X + Y * Y
    inside = rho2 < 1.0
    Z = np.sqrt(np.clip(1.0 - rho2, 0, 1))
    D = math.radians(g["tilt_deg"])
    cD, sD = math.cos(D), math.sin(D)
    xb, yb, zb = X, Y * cD + Z * sD, -Y * sD + Z * cD
    b = -math.radians(turn)                     # back to where the detail was
    cb, sb = math.cos(b), math.sin(b)
    x2, z2 = xb * cb + zb * sb, -xb * sb + zb * cb
    X2, Y2, Z2 = x2, yb * cD - z2 * sD, yb * sD + z2 * cD
    sx = g["cx"] + R * (X2 * e[0] + q * Y2 * n[0])
    sy = g["cy"] - R * (X2 * e[1] + q * Y2 * n[1])
    wgt = np.clip((Z2 - VALID[0]) / (VALID[1] - VALID[0]), 0, 1)
    wgt = wgt * wgt * (3 - 2 * wgt)
    mx = np.where(inside, sx, x).astype(np.float32)
    my = np.where(inside, sy, y).astype(np.float32)
    k = float(g.get("limb_k") or 0.0)
    limb = (np.maximum(Z, 0.02) / np.maximum(Z2, VALID[0])) ** k if k else np.ones_like(Z)
    return (mx, my, np.where(inside, wgt, 1.0).astype(np.float32),
            np.where(inside, limb, 1.0).astype(np.float32))


def limb_darkening(img, g: dict, pole_deg: float) -> float:
    """The exponent k of the disc's limb darkening, brightness = I0 mu^k (Minnaert's law, mu the cosine
    of the angle from the line of sight), fitted to the median brightness in rings of mu from 0.25 to
    0.95 (the median keeps belts and spots out). Between 0 and 1.5."""
    h, w = img.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float64)
    th = math.radians(pole_deg)
    dx, dyu = x - g["cx"], -(y - g["cy"])
    X = (dx * math.sin(th) - dyu * math.cos(th)) / g["R"]
    Y = (dx * math.cos(th) + dyu * math.sin(th)) / (g["R"] * g["q"])
    mu = np.sqrt(np.clip(1 - X * X - Y * Y, 0, 1))
    lum = img.mean(axis=2) if img.ndim == 3 else img
    lm, lv = [], []
    for a in np.arange(0.25, 0.95, 0.05):
        m = (mu >= a) & (mu < a + 0.05)
        if m.sum() >= 20:
            v = float(np.median(lum[m]))
            if v > 0:
                lm.append(math.log(a + 0.025))
                lv.append(math.log(v))
    if len(lm) < 4:
        return 0.0
    k = float(np.polyfit(lm, lv, 1)[0])
    return float(np.clip(k, 0.0, 1.5))


def derotated(s, g, pole, turn, shape):
    """Stack `s` derotated by `turn` degrees onto the target grid: (image, noise or None, weight), its
    limb darkening moved with it and its brightness gain applied when it has one."""
    mx, my, wt, limb = derotation_map(shape, g, pole, turn)
    gain = s.get("gain")
    img = remap(s["image"], s["matrix"], mx, my)
    nz = None if s.get("noise") is None else remap(s["noise"], s["matrix"], mx, my)
    f = limb[..., None] if img.ndim == 3 else limb
    if gain is not None:
        f = f * (gain if img.ndim == 3 else float(gain[0]))
    return img * f, (None if nz is None else nz * f), wt


def remap(img, M, mx, my):
    """The stack `img` sampled at target-grid points (mx, my), through the forward matrix M (stack ->
    target grid): one interpolation from the stack's own pixels."""
    inv = cv2.invertAffineTransform(np.asarray(M, np.float64))
    sx = (inv[0, 0] * mx + inv[0, 1] * my + inv[0, 2]).astype(np.float32)
    sy = (inv[1, 0] * mx + inv[1, 1] * my + inv[1, 2]).astype(np.float32)
    a = np.asarray(img, np.float32)
    if a.ndim == 3:
        return np.dstack([cv2.remap(np.ascontiguousarray(a[..., c]), sx, sy, cv2.INTER_LANCZOS4,
                                    borderMode=cv2.BORDER_CONSTANT, borderValue=0.0) for c in range(a.shape[2])])
    return cv2.remap(a, sx, sy, cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)


def _detail(img, R):
    lum = img.mean(axis=2) if img.ndim == 3 else img
    return lum - cv2.GaussianBlur(lum, (0, 0), max(1.0, R / 12.0))


def find_pole(tgt, others, g, planet, prof, log=print):
    """The north pole's direction (deg) that lines the derotated stacks' details up best on the target,
    and how sure: {"pole_deg", "score", "score_unturned", "found"}. Only stacks that turned visibly
    count; `found` is False when derotating doesn't beat leaving them as they are."""
    shape = tgt["image"].shape
    y, x = np.mgrid[0:shape[0], 0:shape[1]].astype(np.float64)
    rr = ((x - g["cx"]) / g["R"]) ** 2 + ((y - g["cy"]) / (g["R"] * g["q"])) ** 2
    core = (rr < 0.6 ** 2)
    ref = _detail(tgt["image"], g["R"])
    use = [s for s in others if abs(s["turn"]) > 0.5]
    if not use:
        return {"pole_deg": None, "score": None, "score_unturned": None, "found": False}

    def score(pole, unturned=False):
        tot = wsum = 0.0
        for s in use:
            img, _n, wt = derotated(s, g, pole, 0.0 if unturned else s["turn"], shape)
            d = _detail(img, g["R"])
            m = core & (wt > 0.5)
            if m.sum() < 50:
                continue
            a, b = d[m] - d[m].mean(), ref[m] - ref[m].mean()
            c = float((a * b).sum() / math.sqrt(float((a * a).sum() * (b * b).sum()) + 1e-20))
            tot += abs(s["turn"]) * c
            wsum += abs(s["turn"])
        return tot / wsum if wsum else -1.0
    cands = pole_candidates(g, planet)
    scores = [score(p) for p in cands]
    best = cands[int(np.argmax(scores))]
    for d in (2.0, 1.0, 0.5):
        trial = [best - d, best, best + d]
        best = trial[int(np.argmax([score(p) for p in trial]))] % 360.0
    s_best, s0 = score(best), score(best, unturned=True)
    return {"pole_deg": round(best, 1), "score": round(s_best, 4), "score_unturned": round(s0, 4),
            "found": s_best > s0 + 0.01}


# ------------------------------------------------------------------------ on one grid, combined
def prepare(stacks, cfg, log=print):
    """The night's stacks on the target's grid, aligned by their discs (centre and size). The target is
    the finest image scale's stack nearest the middle of the night (the least turning to undo; then the
    least noisy). Each stack gets "matrix" and "factor"; returns the target."""
    tol = float(cfg["combine"]["max_scale_difference"])
    dmax = max(s["disc"]["diameter"] for s in stacks)
    finest = [s for s in stacks if s["disc"]["diameter"] >= dmax / (1 + tol)]
    tgt = min(finest, key=lambda s: (round(sum(abs(s["mid"] - o["mid"]) for o in stacks) / 60.0),
                                     s["rel_noise"] if s["rel_noise"] is not None else 1e9))
    td = tgt["disc"]
    for s in stacks:
        s["factor"] = td["diameter"] / s["disc"]["diameter"]
        s["matrix"] = np.eye(2, 3) if s is tgt else \
            S.scale_matrix((s["disc"]["cx"], s["disc"]["cy"]), (td["cx"], td["cy"]), s["factor"])
        s["registered"] = s is tgt
    return tgt


def refine(tgt, stacks, g, pole, log=print):
    """Each stack's alignment refined on the target after derotating it (a small turn and shift: the
    camera turned in its holder, the disc's centre measured a little off)."""
    shape = tgt["image"].shape
    soft = max(s["sigma"] * s["factor"] for s in stacks)
    for s in stacks:
        if s is tgt:
            continue
        d, _n, _wt = derotated(s, g, pole, s["turn"], shape)
        R, ok = S.register(tgt["image"], d, sigma=soft)
        if ok:
            s["matrix"] = S.compose(R, s["matrix"])
        s["registered"] = ok


def gains(tgt, stacks, g, pole):
    shape = tgt["image"].shape
    inner = S.disc_mask(shape, tgt["disc"], grow=0.85) > 0.5
    soft = max(s["sigma"] * s["factor"] for s in stacks)
    for s in stacks:
        if s is tgt:
            s["gain"] = np.ones(1, np.float32)
            continue
        d, _n, wt = derotated(dict(s, gain=None), g, pole, s["turn"], shape)
        s["gain"] = S.match_gain(d, tgt["image"], inner & (wt > 0.9), sigma=soft)


def at_time(stacks, g, pole, when, prof, planet, residual, shape):
    """Every stack derotated to `when` and combined (astrocore.scales), with where each saw nothing filled
    by the others' mean. Returns (image, noise or None, per-stack summary)."""
    outs = []
    for s in stacks:
        turn = turn_deg(prof, when - s["mid"], planet)
        img, nz, wt = derotated(s, g, pole, turn, shape)
        outs.append((s, turn, img, nz, wt))
    wsum = sum(o[4] for o in outs)
    expand = (lambda a, im: a[..., None] if im.ndim == 3 else a)
    fill = sum(expand(o[4], o[2]) * o[2] for o in outs) / np.maximum(expand(wsum, outs[0][2]), 1e-6)
    nfill = None
    if all(o[3] is not None for o in outs):
        nfill = sum(expand(o[4], o[3]) * o[3] for o in outs) / np.maximum(expand(wsum, outs[0][3]), 1e-6)
    window = S.disc_mask(shape, {"cx": g["cx"], "cy": g["cy"], "major": 2 * g["R"], "minor": 2 * g["R"] * g["q"],
                                 "angle_deg": (90.0 - pole) % 180.0}, soft=3.0)
    members, imgs, noises = [], [], []
    for s, turn, img, nz, wt in outs:
        w3 = expand(wt, img)
        img = w3 * img + (1 - w3) * fill
        if nz is not None and nfill is not None:
            nz = w3 * nz + (1 - w3) * nfill
        f, sig = S.radial_power(img, window)
        if nz is not None and nfill is not None:
            _, npw = S.radial_power(nz, window)
        else:
            lum = img.mean(axis=2) if img.ndim == 3 else img
            v = ((s["rel_noise"] or 0.01) * float(np.median(lum[window > 0.5]))) ** 2
            npw = v * float((window ** 2).sum()) * np.ones_like(f) * S.band_limit(f, 0.5 / s["factor"]) ** 2
        off = residual * abs(math.radians(turn)) * g["R"]
        members.append({"f": f, "signal": sig, "noise": npw, "nyquist": 0.5 / s["factor"], "offset_px": off})
        imgs.append(img)
        noises.append(nz if nfill is not None else None)
    ws, summary = S.frequency_weights(shape[:2], members)
    image = S.combine(imgs, ws)
    noise = S.combine(noises, ws) if all(n is not None for n in noises) else None
    info = [{"id": o[0]["rec"]["id"], "turn_deg": round(o[1], 2), **sm} for o, sm in zip(outs, summary, strict=True)]
    return image, noise, info


# ------------------------------------------------------------------------------------- choosing
def choose(stacks, cfg) -> tuple[dict | None, list, list]:
    """(target, stacks to derotate, [(id, why left out)]): stacks of the target's channels within
    derotate.max_turn_deg of its time; None when none of them turned more than derotate.min_turn_blur
    blurs (the other combined results cover it) or fewer than two remain."""
    dc = cfg["derotate"]
    if len(stacks) < 2:
        return None, [], []
    tgt = prepare(stacks, cfg)
    planet = tgt["rec"]["planet"]
    prof = planet_profile(cfg, planet)
    if not prof.get("rotation_period_h"):
        return None, [], []
    used, left = [tgt], []
    for s in stacks:
        s["turn"] = turn_deg(prof, tgt["mid"] - s["mid"], planet)
        if s is tgt:
            continue
        if s["channels"] != tgt["channels"]:
            left.append((s["rec"]["id"], "colour and mono stacks are not combined"))
        elif abs(s["turn"]) > float(dc["max_turn_deg"]):
            left.append((s["rec"]["id"], f"the planet turned {abs(s['turn']):.0f} degrees from the target's time, "
                                         f"more than derotate.max_turn_deg ({dc['max_turn_deg']:g})"))
        else:
            used.append(s)
    R = 0.5 * tgt["disc"]["diameter"]
    moved = [abs(math.radians(s["turn"])) * R for s in used]
    if len(used) < 2 or max(moved) <= float(dc["min_turn_blur"]) * tgt["sigma"]:
        return None, [], left
    used.sort(key=lambda s: s["mid"])
    return tgt, used, left


def record(used) -> dict:
    r = combine_scales.record(used)
    name = Path(r["output"]).name.replace(combine_scales.SUFFIX, SUFFIX)
    r["output"] = str(Path(r["output"]).with_name(name))
    r["id"] = r["id"].rsplit("/", 1)[0] + "/" + name if "/" in r["id"] else name
    return r


def _iso(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# -------------------------------------------------------------------------------------- the run
def run(chosen, all_stacks, cfg, out, prog, write_outputs, finish_frame, prev=None):
    """Derotate and combine `chosen` (target, used) into `out`, and make the timelapse from all of the
    night's stacks (all_stacks). Returns (record, result)."""
    t0 = time.time()
    tgt, used = chosen
    rec = record(used)
    planet = rec["planet"]
    prof = planet_profile(cfg, planet)
    dc = cfg["derotate"]
    result = {k: rec.get(k) for k in ("id", "planet", "kind", "camera", "date", "start_utc", "duration_s",
                                      "files", "members")}
    result.update(tool=TOOL, version=__version__, output=str(out), base=rec["output"],
                  previous=str(prev) if prev else None, warnings=[])
    gear = tgt["res"].get("gear")
    if gear is not None:
        result["gear"] = dict(gear, mismatches=list(gear.get("mismatches") or []))
    try:
        shape = tgt["image"].shape
        g = globe(tgt["disc"], planet, tgt["mid"])
        span = (max(s["mid"] for s in used) - min(s["mid"] for s in used)) / 60.0
        prog.log(f"[{planet}] {rec['id']}  ({len(used)} stacks over {span:.0f} min, derotated to "
                 f"{_iso(tgt['mid'])[11:16]} UTC, the time of {tgt['rec']['id']})")
        others = [s for s in used if s is not tgt]
        # the limb darkening first, with the outline's axis (on a round disc any: mu doesn't depend on it)
        g["limb_k"] = limb_darkening(tgt["image"], g, (-g["long_axis_deg"] + 90.0) % 360.0)
        pole = find_pole(tgt, others, g, planet, prof, prog.log)
        if not pole["found"]:
            result.update(status="nothing", reason="the planet's axis could not be found from the stacks (derotating "
                                                    "them lined their details up no better than leaving them): no "
                                                    "derotated result")
            return rec, result
        refine(tgt, used, g, pole["pole_deg"], prog.log)
        pole = dict(pole, refined=find_pole(tgt, others, g, planet, prof)["pole_deg"])
        p = pole["refined"] if pole["refined"] is not None else pole["pole_deg"]
        gains(tgt, used, g, p)
        image, noise, info = at_time(used, g, p, tgt["mid"], prof, planet, float(dc["residual"]), shape)
        result["derotated"] = {
            "target": tgt["rec"]["id"], "time_utc": _iso(tgt["mid"]),
            "rotation_period_h": prof.get("rotation_period_h"), "pole_deg": p,
            "pole_from": "the disc's outline and the stacks" if (g["polar_ratio"] < FLAT_ENOUGH or planet == "Saturn")
            else "the stacks", "axis_tilt_deg": round(g["tilt_deg"], 2), "limb_darkening_k": round(g["limb_k"], 3), "fit": pole,
            "max_turn_deg": dc["max_turn_deg"], "residual": dc["residual"],
            "stacks": [dict(i, disc_px=round(s["disc"]["diameter"], 1), factor=round(s["factor"], 4),
                            registered=bool(s["registered"]), gain=[round(float(x), 4) for x in s["gain"]],
                            minutes_from_target=round((s["mid"] - tgt["mid"]) / 60, 2))
                       for s, i in zip(used, info, strict=True)]}
        prog.log(f"    the axis at {p:.0f} degrees in the picture (tilted {g['tilt_deg']:+.1f} towards us); "
                 "turns " + ", ".join(f"{i['turn_deg']:+.0f}" for i in info) + " degrees")
        Path(out).mkdir(parents=True, exist_ok=True)
        lossy = any(bool((s["res"].get("linear") or {}).get("lossy")) for s in used)
        gw = None if gear is None else dict(gear, mirrored=False)
        scale = float(tgt["res"]["linear"].get("scale") or 1.0)
        write_outputs(result, Path(out), image, noise, scale, None, None, gw, cfg, planet, lossy, prog)
        if dc.get("timelapse", True):
            result["timelapse"] = timelapse(all_stacks, tgt, g, p, cfg, prof, planet, Path(out), scale, gw, lossy,
                                            finish_frame, prog, result.get("post"))
        result["status"] = "ok"
        prog.log(f"    derotated {len(used)} stacks in {time.time() - t0:.0f}s -> {out}")
    except Exception as e:  # noqa: BLE001 - a failed derotation must not stop the run
        result.update(status="failed", reason=f"{type(e).__name__}: {e}", traceback=traceback.format_exc())
    result["elapsed_s"] = round(time.time() - t0, 1)
    return rec, result


def timelapse(stacks, tgt, g, pole, cfg, prof, planet, out: Path, scale, gear, lossy, finish_frame, prog, look=None):
    """The planet turning: frames every derotate.timelapse_step_deg degrees across the night's stacks,
    each the stacks within derotate.max_turn_deg of its time derotated to it and combined, finished
    alike (`look`: the derotated result's own finish, fixed, so the frames don't flicker), cropped
    alike; timelapse.gif and timelapse/frame_NNN.png. Returns its summary."""
    dc = cfg["derotate"]
    ok = [s for s in stacks if s["channels"] == tgt["channels"]]
    for s in ok:
        if "gain" not in s:          # beyond the derotated result's stacks: lined up by its disc
            d, _n, wt = derotated(dict(s, gain=None), g, pole, turn_deg(prof, tgt["mid"] - s["mid"], planet),
                                  tgt["image"].shape)
            inner = S.disc_mask(tgt["image"].shape, tgt["disc"], grow=0.85) > 0.5
            s["gain"] = S.match_gain(d, tgt["image"], inner & (wt > 0.9), 2.0)
    t_first, t_last = min(s["mid"] for s in ok), max(s["mid"] for s in ok)
    total = turn_deg(prof, t_last - t_first, planet)
    step = float(dc["timelapse_step_deg"])
    n = int(min(int(dc["timelapse_max_frames"]), max(2, math.floor(total / step) + 1)))
    if total < step or len(ok) < 2:
        return {"frames": 0, "reason": "the stacks span less than one frame's turn"}
    times = np.linspace(t_first, t_last, n)
    fcfg = copy.deepcopy(cfg)
    fcfg["post"]["adapt"] = 0.0                     # (the faithful style: no per-capture fit to fix)
    frames_dir = out / "timelapse"
    frames_dir.mkdir(parents=True, exist_ok=True)
    half = int(round(0.5 * tgt["disc"]["diameter"] * float(cfg["post"]["pad_factor"])))
    cx, cy = int(round(tgt["disc"]["cx"])), int(round(tgt["disc"]["cy"]))
    pics, prog_frames = [], prog.frames("timelapse frames")
    for k, t in enumerate(times):
        near = [s for s in ok if abs(turn_deg(prof, t - s["mid"], planet)) <= float(dc["max_turn_deg"])]
        img, noise, _info = at_time(near, g, pole, t, prof, planet, float(dc["residual"]), tgt["image"].shape)
        fin = finish_frame(img, noise, scale, gear, fcfg, planet, lossy, look)
        pic = _crop(fin, cx, cy, half)
        u8 = np.clip(pic * 255 + 0.5, 0, 255).astype(np.uint8)
        sources.imwrite(frames_dir / f"frame_{k:03d}.png", u8)
        pics.append(u8)
        prog_frames(k + 1, n)
    gif = out / "timelapse.gif"
    write_gif(gif, pics, fps=float(dc["timelapse_fps"]))
    return {"frames": n, "step_deg": round(total / max(n - 1, 1), 2), "from_utc": _iso(t_first), "to_utc": _iso(t_last),
            "turn_deg": round(total, 1), "gif": gif.name, "folder": frames_dir.name}


def _crop(img, cx, cy, half):
    h, w = img.shape[:2]
    out = np.zeros((2 * half, 2 * half) + img.shape[2:], img.dtype)
    x0, y0 = cx - half, cy - half
    sx0, sy0, sx1, sy1 = max(x0, 0), max(y0, 0), min(x0 + 2 * half, w), min(y0 + 2 * half, h)
    out[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = img[sy0:sy1, sx0:sx1]
    return out


def write_gif(path: Path, frames, fps: float = 8.0):
    """An animated GIF (looping) of 8-bit frames (BGR or grey), with Pillow."""
    from PIL import Image
    ims = []
    for f in frames:
        rgb = cv2.cvtColor(f, cv2.COLOR_BGR2RGB) if f.ndim == 3 else f
        ims.append(Image.fromarray(rgb).convert("P", palette=Image.Palette.ADAPTIVE, colors=255))
    ims[0].save(str(path), save_all=True, append_images=ims[1:], duration=int(round(1000 / max(fps, 0.5))),
                loop=0, optimize=False, disposal=2)


def candidates(units_, cfg):
    """Groups of a planet's night's stacks (combine_scales.candidates), when derotation is on."""
    if not cfg["derotate"].get("enabled", True):
        return []
    c = copy.deepcopy(cfg)
    c["combine"]["across_scales"] = True
    c["combine"]["enabled"] = True
    return combine_scales.candidates(units_, c)

