"""Capture advisor: from what a night's or a capture's measurements show,
what to change next time.

The session health report (astrocore.health) says what happened; this module says what to do
differently at the telescope, from the same numbers and a few more:

  "subs of 30 s: the sky's noise is only 2.1x the read noise's, so read noise adds 11 % to each
   frame's noise; subs of 120 s would lift the sky clear of it (the same hours would count as
   about 25 % more exposure)"
  "not dithered: dither by about 12 px between subs (every frame, or every 2-3 frames)"
  "stars span 5.6 px (9.1\" at 1.62\"/px): oversampled; 2x2 binning or a reducer of about 0.55x
   gives the same detail with more signal per pixel"
  "f/28 with 3.75 um pixels (7.5x the pixel size): above f/19 the light is spread thinner with no
   more detail; drop to a 1.5x Barlow or none"

Rule-based; it changes nothing (advice only, not a capture scheduler). Three kinds of session, as
in astrocore.health:

  night    deepskyproc and cometproc, per light group, after stacking (locate): the sub length
           against the read noise, dithering, the sampling from the measured star size, and
           (comets) the longest sub before the comet's own motion smears its coma
  capture  planetproc, solarproc, lunarproc, per capture: the f-ratio against the pixel size and
           the seeing the stack measured, exposure and clipping, frame count and frame rate, and
           (planets) the capture's length against the rotation limit
  eclipse  eclipseproc: the partial phases' exposure, and the totality bracket's span for the
           HDR corona

The sampling rules are shared with astroplan, which warns before shooting (`sampling` for deep
sky, `lucky_sampling` for planets, the Sun and the Moon).

An item: {"kind", "level" ("change": worth changing next time; "ok": fine as it is; "info"),
"group", "topic", "message", numbers}. `write` puts the report in capture_advice.json (for
AstroProc) and capture_advice.md (to read).
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

from .events import clean, write_json
from .values import finite_float as _f

FILE_JSON = "capture_advice.json"
FILE_MD = "capture_advice.md"
FORMAT = 1

CHANGE, OK, INFO = "change", "ok", "info"

# ---- sub length against the read noise
SWAMP = 10.0              # the sky's noise variance at least 10x the read noise's: read noise adds under 5 %
SWAMP_LOW = 3.0           # below 3x it adds over 15 %: read-noise limited
SWAMP_HIGH = 30.0         # above 30x: sky-limited with room to spare (shorter subs cost nothing)
SKY_CAP = 0.15            # longer subs only while the sky stays below this share of full scale
MAX_FACTOR = 8.0          # never advise more than 8x the sub length at once
WORTH_GAIN = 0.15         # longer subs worth changing to when the same hours would gain 15 % or more
ELONG_TRACKING = 1.3      # stars already this elongated: longer subs need better tracking
NICE_S = (1, 2, 3, 4, 5, 6, 8, 10, 15, 20, 25, 30, 40, 45, 60, 90, 120, 150, 180, 240, 300, 360, 420, 480,
          600, 900, 1200, 1800)
# ---- dithering
DITHER_NONE_PX = 3.0      # scatter about a steady drift below this: not dithered (astrocore.health)
DITHER_MIN_PX = 10        # dither at least this far ...
DITHER_STARS = 3.0        # ... and at least 3 star widths ...
DITHER_MAX_PX = 30        # ... (no more than 30 px is needed)
# ---- sampling
UNDER = 1.5               # px across the star size (or the seeing): below this undersampled
OVER = 4.0                # above this oversampled (astroplan's limits)
TARGET_PX = 3.0           # the sampling a reducer or Barlow would aim for
MEASURE_FLOOR_PX = 2.5    # star sizes below this are uncertain (measured at half resolution)
# ---- comets
COMET_SMEAR = 0.5         # the comet may move at most half a star width in one sub
# ---- lucky imaging
F_LO, F_HI = 3.0, 5.0     # f-ratio per um of pixel: 3-5x samples best (a 3.75 um camera: f/11-f/19)
SEEING_PX = 6.0           # a stack blurred over this many px (FWHM, native) didn't need the f-ratio
CLIPPED = 0.01            # more than 1 % of the disc clipped
DIM_LEVEL = 0.25          # the disc's level below this share of full scale
LONG_EXPOSURE_MS = 20.0   # single frames longer than this let the seeing blur them
FEW_FRAMES = 200          # fewer frames than this in the stack: more frames help
ROTATION_OVER = 1.15      # the capture ran this much longer than the rotation limit
ROTATION_SHORT = 0.5      # ... or used under half of it
SLOW_FPS = 0.5            # the frame rate under half of what the exposure allows
DISC_FILL_MAX = 0.9       # a whole disc may fill up to 90 % of the frame's short side
# ---- eclipses
PARTIAL_CLIPPED = 0.001   # a partial-phase frame with more of the Sun clipped
PARTIAL_DIM = 0.3         # the Sun's brightest part below 30 % of full scale
TOTALITY_EV = 8.0         # a totality bracket spanning fewer stops than this: widen it for the corona
TOTALITY_LONG_S = 1.0     # the longest totality frame shorter than this: the outer corona is short of light
TOTALITY_SHORT_SAT = 0.002  # the shortest totality frame clipped more than this: prominences and inner corona lost


# ============================================================================ small helpers
def _med(vals) -> float:
    v = np.asarray([x for x in vals if x is not None], float)
    v = v[np.isfinite(v)]
    return float(np.median(v)) if v.size else float("nan")


def nice_seconds(s: float, up: bool = True) -> float:
    """The next (or previous) round sub length: 1, 2, 3 ... 30, 40, 45, 60, 90, 120 ... s."""
    if not math.isfinite(s) or s <= 0:
        return s
    if s < 1:
        return round(s, 2)
    if up:
        return float(next((x for x in NICE_S if x >= s * 0.97), round(s)))
    return float(next((x for x in reversed(NICE_S) if x <= s * 1.03), NICE_S[0]))


def pct(x: float, digits: int = 0) -> str:
    """'68 %'."""
    return f"{100 * x:.{digits}f} %" if math.isfinite(x) else "?"


def fmt_s(s: float) -> str:
    """'45 s', '2 min', '1.5 min', '1/250 s'."""
    if not math.isfinite(s):
        return "?"
    if s < 1:
        return f"1/{round(1 / s):.0f} s" if s > 0 else "0 s"
    if s < 90:
        return f"{s:.0f} s"
    m = s / 60
    return f"{m:.0f} min" if abs(m - round(m)) < 0.05 else f"{m:.1f} min"


def item(kind: str, level: str, topic: str, message: str, group: str = "", **numbers) -> dict:
    a = {"kind": kind, "level": level, "topic": topic, "group": group, "message": message}
    a.update({k: (round(v, 4) if isinstance(v, float) else v) for k, v in numbers.items()})
    return a


# ============================================================================ sampling (shared with astroplan)
def sampling(px_per_fwhm: float, fwhm_arcsec: float | None = None, scale: float | None = None,
             measured: bool = True) -> dict:
    """The sampling of a star size (measured: the stars' FWHM; or the seeing setting, before
    shooting) in pixels. {"verdict" ("under", "well", "over"), "px", "factor" (the focal length
    change that would give TARGET_PX), "text" (one phrase), "advice" (what to change, or "")}."""
    px = _f(px_per_fwhm)
    if not math.isfinite(px) or px <= 0:
        return {"verdict": None, "px": None, "factor": None, "text": "", "advice": ""}
    what = "stars span" if measured else (f"{fwhm_arcsec:.1f}\" seeing spans" if fwhm_arcsec else "the seeing spans")
    detail = f" ({fwhm_arcsec:.1f}\" at {scale:.2f}\"/px)" if measured and fwhm_arcsec and scale else ""
    factor = TARGET_PX / px
    if px < UNDER:
        verdict = "under"
        advice = (f"stars come out blocky; a longer focal length (about {factor:.1f}x, a Barlow or another "
                  "telescope), or drizzle with dithered frames, shows finer detail")
        if measured and px < MEASURE_FLOOR_PX:
            advice += " (star sizes this small are measured at half resolution, so roughly)"
    elif px > OVER:
        verdict = "over"
        advice = (f"the seeing and the optics, not the pixels, set the detail; 2x2 binning, or a focal reducer "
                  f"of about {factor:.2f}x, gives the same detail with more signal per pixel and a wider field")
    else:
        verdict, advice = "well", ""
    word = {"under": "undersampled", "well": "well sampled", "over": "oversampled"}[verdict]
    return {"verdict": verdict, "px": round(px, 2), "factor": round(factor, 3),
            "text": f"{word}: {what} {px:.1f} px{detail}", "advice": advice}


def lucky_sampling(f_ratio: float | None, pixel_um: float | None, focal_mm: float | None = None) -> dict:
    """A lucky-imaging setup's f-ratio against its pixel size: 3-5x the pixel size in um samples
    planets, the Sun and the Moon best (a 3.75 um camera: f/11-f/19). {"verdict", "ratio",
    "best" ([lo, hi] f-ratios), "text", "advice"}."""
    fr, p = _f(f_ratio), _f(pixel_um)
    if not (fr > 0 and p > 0):
        return {"verdict": None, "ratio": None, "best": None, "text": "", "advice": ""}
    lo, hi = F_LO * p, F_HI * p
    ratio = fr / p
    text = f"f/{fr:.1f} with {p:g} um pixels ({ratio:.1f}x the pixel size; f/{lo:.0f}-f/{hi:.0f} samples best)"
    if ratio < F_LO:
        verdict = "under"
        k = (lo + hi) / 2 / fr
        advice = (f"a Barlow of about {k:.1f}x (to about f/{fr * k:.0f}) resolves "
                  "what the aperture can show")
    elif ratio > F_HI:
        verdict = "over"
        k = (lo + hi) / 2 / fr
        advice = (f"above f/{hi:.0f} the light is spread thinner with no more detail, so each frame "
                  f"needs more gain or a longer exposure; about {k:.2f}x the focal length (to about f/{fr * k:.0f}) "
                  "does as well: a weaker Barlow, or none")
    else:
        verdict, advice = "well", ""
    out = {"verdict": verdict, "ratio": round(ratio, 2), "best": [round(lo, 1), round(hi, 1)], "text": text,
           "advice": advice}
    if focal_mm:
        out["focal_mm"] = round(float(focal_mm), 1)
    return out


# ============================================================================ sub length (deep sky)
def sub_length(exposure_s: float, sky_noise: float, read_noise: float, sky_frac: float = float("nan"),
               elongation: float = float("nan"), group: str = "", floor_from: str = "bias",
               max_s: float | None = None, max_why: str = "") -> dict | None:
    """The sub length against the read noise. sky_noise: a calibrated frame's noise (its sky's shot
    noise and the read noise together); read_noise: the read noise in the same units (from the
    group's master bias or dark); sky_frac: the sky's level as a share of full scale; max_s: the
    longest sub something else allows (a comet's motion), with max_why saying what."""
    e, n, r0 = _f(exposure_s), _f(sky_noise), _f(read_noise)
    if not (e > 0 and n > 0 and r0 > 0):
        return None
    ratio = max(n * n - r0 * r0, 0.0) / (r0 * r0)        # the sky's noise variance over the read noise's
    added = math.sqrt(1 + 1 / ratio) - 1 if ratio > 0 else float("inf")
    eff = ratio / (1 + ratio)                             # the share of each sub's time that counts
    nums = dict(exposure_s=e, sky_noise=n, read_noise=r0, sky_to_read_variance=ratio, read_noise_adds=added,
                efficiency=eff, sky_frac=_f(sky_frac), read_noise_from=floor_from)
    std_ratio = math.sqrt(ratio)
    head = f"subs of {fmt_s(e)}: the sky's noise is {std_ratio:.1f}x the read noise"
    if ratio >= SWAMP_HIGH:
        short = nice_seconds(e * SWAMP / ratio, up=True)
        msg = (f"{head}, so read noise adds only {pct(added)}: sky-limited. Longer subs gain nothing; subs as short "
               f"as {fmt_s(short)} would cost almost nothing in noise and lose less to wind, planes and trailing")
        return item("sub_length", OK, "sub length", msg, group, suggested_s=short, **nums)
    if ratio >= SWAMP:
        msg = f"{head}, so read noise adds only {pct(added)}: the sky is well above it, keep this sub length"
        return item("sub_length", OK, "sub length", msg, group, **nums)
    factor = SWAMP / max(ratio, 1e-3)
    cap = []
    if math.isfinite(sky_frac) and sky_frac > 0 and factor * sky_frac > SKY_CAP:
        factor, why = max(1.0, SKY_CAP / sky_frac), "keeping the sky below 15 % of full scale"
        cap.append(why)
    if factor > MAX_FACTOR:
        factor = MAX_FACTOR
        cap.append(f"at most {MAX_FACTOR:.0f}x at once")
    new = nice_seconds(e * factor, up=not cap)                # a capped length is rounded down, never past the cap
    if max_s and math.isfinite(max_s) and new > max_s:
        new = max(e, nice_seconds(max_s, up=False))
        cap.append(max_why or f"at most {fmt_s(new)}")
    if new <= e * 1.15:
        msg = (f"{head} and the sky already sits near the top of what leaves room for stars; read noise adds {pct(added)}: "
               "a higher ISO (or gain) lowers the read noise instead")
        return item("sub_length", CHANGE if ratio < SWAMP_LOW else INFO, "sub length", msg, group, **nums)
    r_new = ratio * new / e
    gain = (r_new / (1 + r_new)) / eff - 1
    limited = "read-noise limited" if ratio < SWAMP_LOW else "nearly sky-limited"
    lift = ("lift the sky clear of it" if r_new >= 0.9 * SWAMP else
            f"lift the sky's noise to {math.sqrt(r_new):.1f}x the read noise")
    msg = (f"{head} ({limited}), so read noise adds {pct(added)} to each frame's noise. Subs of {fmt_s(new)} would "
           f"{lift}: the same hours would count as about {pct(gain)} more exposure"
           + (f" ({', '.join(cap)})" if cap else "")
           + "; or a higher ISO (or gain)")
    if math.isfinite(elongation) and elongation >= ELONG_TRACKING:
        msg += (f". The stars are already elongated ({elongation:.2f}): longer subs need better tracking (polar "
                "alignment, guiding), so a higher ISO may be the easier change")
    level = CHANGE if gain >= WORTH_GAIN else INFO           # under 15 % to gain: worth knowing, not a change
    return item("sub_length", level, "sub length", msg, group, suggested_s=new, gain=gain, **nums)


# ============================================================================ dithering
def dither_amount(fwhm_px: float) -> int:
    f = _f(fwhm_px)
    want = max(DITHER_MIN_PX, math.ceil(DITHER_STARS * f)) if math.isfinite(f) else DITHER_MIN_PX
    return int(min(DITHER_MAX_PX, want))


def dither(xs, ys, ts, fwhm_px: float = float("nan"), group: str = "") -> dict | None:
    """Whether the frames were dithered, from where the stars sat on the sensor (registration),
    and by how much to dither. Jumps (re-framing, a meridian flip) split the night; the longest
    stretch decides, as in astrocore.health."""
    xs, ys, ts = (np.asarray(v, float) for v in (xs, ys, ts))
    ok = np.isfinite(xs) & np.isfinite(ys) & np.isfinite(ts)
    xs, ys, ts = xs[ok], ys[ok], ts[ok]
    if xs.size < 6:
        return None
    o = np.argsort(ts)
    xs, ys, ts = xs[o], ys[o], ts[o]
    steps = np.hypot(np.diff(xs), np.diff(ys))
    usual = float(np.median(steps)) if steps.size else 0.0
    cuts = [i + 1 for i, s in enumerate(steps) if s > max(25.0, 6 * usual)]
    bounds = [0] + cuts + [len(xs)]
    a, b = max(zip(bounds[:-1], bounds[1:], strict=True), key=lambda ab: ab[1] - ab[0])
    if b - a < 6 or np.ptp(ts[a:b]) <= 0:
        return None
    sx, sy, st = xs[a:b], ys[a:b], ts[a:b]
    px, py = np.polyfit(st, sx, 1), np.polyfit(st, sy, 1)
    scatter = float(np.sqrt(np.mean((sx - np.polyval(px, st)) ** 2 + (sy - np.polyval(py, st)) ** 2)))
    drift = float(math.hypot(px[0], py[0]) * np.ptp(st))
    want = dither_amount(fwhm_px)
    nums = dict(scatter_px=scatter, drift_px=drift, suggested_px=want, fwhm_px=_f(fwhm_px))
    stars = f" for stars of {fwhm_px:.1f} px" if math.isfinite(_f(fwhm_px)) else ""
    if scatter <= DITHER_NONE_PX:
        moved = (f"the frames drifted {drift:.0f} px one way and were never dithered" if drift >= 20 else
                 f"the frames hardly moved on the sensor ({drift:.0f} px)")
        msg = (f"{moved}: dither by about {want} px between subs{stars} (every frame, or every 2-3 frames for short "
               "subs), so the sensor's fixed pattern averages away instead of leaving walking noise or streaks")
        return item("dither", CHANGE, "dithering", msg, group, **nums)
    if scatter < 0.5 * want:
        msg = (f"dithered, but only about {scatter:.0f} px{stars}: about {want} px averages the sensor's pattern "
               "away better")
        return item("dither", CHANGE, "dithering", msg, group, **nums)
    msg = f"dithered about {scatter:.0f} px between subs{stars}: enough"
    return item("dither", OK, "dithering", msg, group, **nums)


# ============================================================================ nights (deep sky, comets)
def _manifest(out: Path) -> list[dict]:
    try:
        with open(Path(out) / "manifest.csv", newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))
    except OSError:
        return []


def _read(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def read_noise_floor(out: Path) -> dict[str, dict]:
    """Per light group, the read noise in a calibrated frame's units (raw ADU, divided by the flat's
    typical level), from the group's master bias (else its dark, which adds its dark current) in
    calibration\\calibration.json: {"noise", "from", "frames"}."""
    from .sessions import resolve_calibration
    cal = resolve_calibration(Path(out)) or Path(out) / "calibration"
    idx = _read(cal / "calibration.json")
    masters = idx.get("masters") or {}
    by_file = {str(e.get("file")): e for e in masters.values()}
    res: dict[str, dict] = {}
    for g, info in (idx.get("groups") or {}).items():
        pick = None
        for role in ("bias", "dark"):
            e = by_file.get(str(info.get(role) or ""))
            if e and _f((e.get("stats") or {}).get("pixel_noise")) > 0:
                pick = (role, e)
                break
        if pick is None:
            continue
        role, e = pick
        st = e["stats"]
        n = max(int(_f(st.get("frames"), e.get("frames_used") or 1)), 1)
        # one frame's read noise and the master's own (subtracted from each frame); a dark's noise
        # includes its dark current, so it overstates the read noise a little (advice errs long)
        noise = _f(st["pixel_noise"]) * math.sqrt(1 + 1 / n)
        fe = by_file.get(str(info.get("flat") or ""))
        fl = _f((fe or {}).get("stats", {}).get("median"), 1.0) if fe else 1.0
        if 0.2 < fl < 5:
            noise /= fl
        res[g] = {"noise": noise, "from": role, "frames": n}
    return res


def _group_rows(man: list[dict]) -> dict[str, list[dict]]:
    by: dict[str, list[dict]] = {}
    for r in man:
        if r.get("cls") == "light" and r.get("group"):
            by.setdefault(r["group"], []).append(r)
    return by


def _scale_of(gear: dict, group: str, report: dict | None = None) -> float | None:
    rep = report or {}
    s = _f(rep.get("image_scale_arcsec_px"))
    if s > 0:
        return s
    g = (gear.get("groups") or {}).get(group) if gear.get("groups") else gear
    g = g or {}
    for k in ("measured_scale_arcsec_px", "expected_scale_arcsec_px"):
        s = _f(g.get(k))
        if s > 0:
            return s
    return None


def night_group_advice(group: str, frames: list[dict], lights: list[dict], floor: dict | None,
                       scale: float | None, fwhm_px: float, elongation: float, motion: dict | None = None) -> list[dict]:
    """The advice for one light group. frames: registered frames {"noise" (the calibrated frame's
    noise, raw ADU), "x", "y", "t"}; lights: its manifest rows; floor: read_noise_floor's entry."""
    out: list[dict] = []
    exp = _med(_f(r.get("exposure_s")) for r in lights)
    sky = _med(_f(r.get("sky")) for r in lights)
    # a comet's own motion limits the sub length
    sp = _f((motion or {}).get("speed_px_min"))
    longest = COMET_SMEAR * fwhm_px / sp * 60.0 if sp > 0 and math.isfinite(_f(fwhm_px)) else None
    # sub length
    noise = _med(f.get("noise") for f in frames)
    if floor and math.isfinite(noise):
        a = sub_length(exp, noise, floor["noise"], sky, elongation, group, floor["from"], longest,
                       "the comet's motion allows no longer")
        if a:
            out.append(a)
    elif math.isfinite(exp):
        out.append(item("read_noise_unknown", INFO, "sub length",
                        "no master bias or dark for this ISO, so the read noise couldn't be measured: shoot about 20 "
                        "bias frames (the shortest exposure, lens capped) at this ISO and the advisor can judge the "
                        "sub length", group, exposure_s=exp))
    # dithering
    d = dither([f.get("x") for f in frames], [f.get("y") for f in frames], [f.get("t") for f in frames], fwhm_px, group)
    if d:
        out.append(d)
    # sampling
    if math.isfinite(_f(fwhm_px)) and fwhm_px > 0:
        fa = fwhm_px * scale if scale else None
        s = sampling(fwhm_px, fa, scale, measured=True)
        level = OK if s["verdict"] == "well" else CHANGE
        msg = s["text"] + (f": {s['advice']}" if s["advice"] else "")
        out.append(item("sampling", level, "sampling", msg, group, fwhm_px=float(fwhm_px), fwhm_arcsec=fa,
                        scale_arcsec_px=scale, verdict=s["verdict"], factor=s["factor"]))
    # a comet's own motion
    if longest and math.isfinite(exp):
        moved = sp * exp / 60.0
        nums = dict(speed_px_min=sp, moved_px=moved, longest_s=longest, exposure_s=exp, fwhm_px=float(fwhm_px))
        if moved > COMET_SMEAR * fwhm_px:
            msg = (f"the comet moved {moved:.1f} px in each {fmt_s(exp)} sub against stars of {fwhm_px:.1f} px, so its "
                   f"inner coma smears in each frame: subs of {fmt_s(nice_seconds(longest, up=False))} or less "
                   "(more of them) keep it sharp")
            out.append(item("comet_motion", CHANGE, "the comet's motion", msg, group, **nums))
        else:
            msg = (f"the comet moved {moved:.1f} px in each {fmt_s(exp)} sub: subs up to about "
                   f"{fmt_s(nice_seconds(longest, up=False))} keep its coma sharp")
            out.append(item("comet_motion", OK, "the comet's motion", msg, group, **nums))
    return out


def night_report(out: Path, tool: str, title: str = "") -> dict:
    """The capture advice of a night's run folder: deepskyproc's (after stacking: each stack's
    report.json) or cometproc's (after locate: locate.json)."""
    from . import health
    out = Path(out)
    man = _manifest(out)
    lights = _group_rows(man)
    floors = read_noise_floor(out)
    gear = _read(out / "gear.json")
    rows, _t0, _counts = health.night_rows(out)
    reg = {r["name"]: r for r in rows}
    advice: list[dict] = []
    groups: list[dict] = []
    loc = _read(out / "locate.json") if (out / "locate.json").is_file() else {}
    stacks = [] if loc else sorted((out / "stacks").glob("*/report.json"))
    if stacks:                                                # deepskyproc
        for rp in stacks:
            rep = _read(rp)
            g = rep.get("group") or rp.parent.name
            frames = []
            for f in rep.get("frames") or []:
                name = Path(str(f.get("path") or "")).name
                k = _f(f.get("k"))
                r = reg.get(name, {})
                frames.append({"noise": _f(f.get("noise_norm")) / k if k > 0 else float("nan"),
                               "x": r.get("x"), "y": r.get("y"), "t": r.get("t")})
            ls = lights.get(g, [])
            elong = _med(_f(r.get("elong")) for r in ls)
            fwhm = _f(rep.get("fwhm_px_median"))
            scale = _scale_of(gear, g, rep)
            advice += night_group_advice(g, frames, ls, floors.get(g), scale, fwhm, elong)
            groups.append(_group_summary(g, ls, frames, floors.get(g), scale, fwhm))
    else:                                                     # cometproc
        if loc:
            fl = loc.get("frame_list") or []
            named = [f.get("group") for f in fl if f.get("group")]
            g = max(set(named), key=named.count) if named else (max(lights, key=lambda k: len(lights[k])) if lights else "")
            frames = []
            for f in fl:
                if f.get("group") and f.get("group") != g:
                    continue
                name = Path(str(f.get("path") or "")).name
                r = reg.get(name, {})
                nz = _med(_f(x) for x in (f.get("noise") or [])) if isinstance(f.get("noise"), list) else _f(f.get("noise"))
                frames.append({"noise": nz if nz > 0 else float("nan"),
                               "x": r.get("x"), "y": r.get("y"), "t": r.get("t")})
            ls = lights.get(g, [])
            fwhm = _f(loc.get("fwhm_px"))
            if not math.isfinite(fwhm):
                fwhm = _med(_f(r.get("fwhm_px")) for r in ls)
            elong = _med(_f(r.get("elong")) for r in ls)
            scale = _scale_of(gear, g, {"image_scale_arcsec_px": (loc.get("sky") or {}).get("measured_scale_arcsec_px")})
            advice += night_group_advice(g, frames, ls, floors.get(g), scale, fwhm, elong, loc.get("motion"))
            groups.append(_group_summary(g, ls, frames, floors.get(g), scale, fwhm))
    return report(tool, "night", title, advice, groups,
                  basis=("each calibrated frame's noise against the read noise of the group's master bias or dark, "
                         "the registration's drift, the measured star size and the image scale"))


def _group_summary(g, ls, frames, floor, scale, fwhm) -> dict:
    return {"group": g, "frames": len(ls), "exposure_s": _med(_f(r.get("exposure_s")) for r in ls),
            "iso": _med(_f(r.get("iso")) for r in ls), "sky_frac": _med(_f(r.get("sky")) for r in ls),
            "frame_noise": _med(f.get("noise") for f in frames),
            "read_noise": (floor or {}).get("noise"), "read_noise_from": (floor or {}).get("from"),
            "fwhm_px": fwhm, "scale_arcsec_px": scale}


def night(out: Path, tool: str, reporter=None, title: str = "") -> dict:
    """Build, write and log a night's advice (deepskyproc after stacking, cometproc after locate).
    Never fails a run: on an error it logs a note and returns {}."""
    try:
        rep = night_report(out, tool, title)
        if not rep["advice"]:
            return {}
        paths = write(out, rep)
        log(rep, reporter, f"{title}: " if title else "")
        return {**rep, "outputs": paths}
    except Exception as e:  # noqa: BLE001 - advice must not stop processing
        if reporter is not None:
            reporter.info(f"capture advice not written ({type(e).__name__}: {e})")
        return {}


# ============================================================================ lucky-imaging captures
def _disc_fill(fs) -> float | None:
    """A whole disc's diameter as a share of the frame's short side (None for a close-up)."""
    try:
        if fs is None or getattr(fs, "surface", False):
            return None
        d, shape = float(fs.diameter), tuple(fs.frame_shape or ())
        return d / float(min(shape[:2])) if d > 0 and len(shape) >= 2 and min(shape[:2]) > 0 else None
    except (AttributeError, TypeError, ValueError):
        return None


def _the(target: str, default: str) -> str:
    """A target as a sentence names it: "Jupiter", "the Moon", "the Sun", or "the planet" when it is unknown."""
    if not target:
        return f"the {default}"
    return f"the {target}" if target.lower() in ("sun", "moon", "planet", "target") else target


def capture_advice(fs=None, result: dict | None = None, rec: dict | None = None, target: str = "") -> list[dict]:
    """The advice for one capture (planetproc, solarproc, lunarproc). fs: its FrameSet (each
    frame's level, the camera's full scale); result: the capture's report (gear, extract, stack,
    post); rec: the catalogue's record (exposure_ms, gain, fps, n_frames, duration_s)."""
    res, rec = result or {}, rec or {}
    gear = res.get("gear") or {}
    out: list[dict] = []
    # the f-ratio against the pixel size
    pix = _f(gear.get("pixel_um"))
    focal = _f(gear.get("implied_focal_mm"), _f(gear.get("focal_mm")))
    ap = _f(gear.get("aperture_mm"))
    fr = focal / ap if focal > 0 and ap > 0 else float("nan")
    ls = lucky_sampling(fr, pix, focal if focal > 0 else None)
    if ls["verdict"]:
        word = {"under": "undersampled", "well": "well matched", "over": "oversampled"}[ls["verdict"]]
        level, adv = (OK if ls["verdict"] == "well" else CHANGE), ls["advice"]
        fill = _disc_fill(fs)
        if ls["verdict"] == "under" and fill:
            k = (ls["best"][0] + ls["best"][1]) / 2 / fr
            if k * fill > DISC_FILL_MAX:                       # a whole disc that a Barlow would no longer fit
                level = INFO
                adv = (f"the whole disc already spans {pct(fill)} of the frame's short side, so finer sampling (about "
                       f"{k:.1f}x) needs a mosaic or close-ups")
        out.append(item("f_ratio", level, "image scale", ls["text"] + f": {word}" + (f"; {adv}" if adv else ""),
                        f_ratio=fr, pixel_um=pix, ratio=ls["ratio"], best=ls["best"], verdict=ls["verdict"],
                        disc_fill=fill))
    elif pix > 0 and not ap > 0:
        out.append(item("f_ratio", INFO, "image scale",
                        "the f-ratio couldn't be judged: add the telescope's aperture to its optic in the Gear tab",
                        pixel_um=pix))
    # the seeing the stack measured: did the night need that f-ratio?
    post = res.get("post") or res.get("finish") or {}          # planetproc's finish; solarproc's, lunarproc's
    dz = (res.get("stack") or {}).get("drizzle")
    scale = _f((res.get("linear") or {}).get("scale"), _f(dz, 1.0)) or 1.0
    sig = _f(post.get("psf_sigma_px"))
    if sig > 0 and fr > 0:
        fw = 2.3548 * sig / max(scale, 1e-6)                  # the stack's blur, FWHM in the camera's pixels
        if fw > SEEING_PX and ls["verdict"] in ("well", "over"):
            k = TARGET_PX * 1.2 / fw
            msg = (f"the stack's blur spans {fw:.1f} px: the seeing set the detail, not the f-ratio. On a night like "
                   f"this about f/{fr * k:.0f} would hold the same detail with brighter frames and shorter exposures")
            out.append(item("seeing", INFO, "image scale", msg, blur_fwhm_px=fw, f_ratio=fr, suggested_f=fr * k))
    # exposure and clipping
    ext = res.get("extract") or {}
    sat = _f(ext.get("median_saturated_fraction"), 0.0)
    exp_ms = _f(rec.get("exposure_ms"), _f(res.get("exposure_ms")))
    level = float("nan")
    if fs is not None:
        try:
            ok = np.asarray(fs.ok, bool)
            lv = np.asarray(fs.level, float)[ok]
            # a 16-bit container (SER, FITS, TIFF) may hold 12- or 14-bit data: its full scale is
            # unknown, so the level is judged only where the white level is (8-bit, a camera raw)
            if lv.size and fs.max_value and int(fs.max_value) != 65535:
                level = float(np.median(lv)) / float(fs.max_value)
        except (AttributeError, TypeError, ValueError):
            level = float("nan")
    files = [str(f).lower() for f in (rec.get("files") or res.get("files") or [])]
    lossy = any(f.endswith((".mp4", ".mov", ".jpg", ".jpeg", ".m4v")) for f in files)
    if sat > CLIPPED:
        out.append(item("clipped", CHANGE, "exposure",
                        f"{pct(sat)} of the disc was clipped in a typical frame: lower the gain (or the exposure) until "
                        "the brightest part sits around 70-80 % of full scale; clipped detail can't be recovered",
                        saturated_fraction=sat, exposure_ms=exp_ms))
    elif math.isfinite(level) and level < DIM_LEVEL and not lossy:
        more = "more gain" + (" or a longer exposure" if not (exp_ms > LONG_EXPOSURE_MS * 0.5) else "")
        out.append(item("dim", CHANGE, "exposure",
                        f"{_the(target, 'target')} sat at about {pct(level)} of full scale (its typical brightness): {more} "
                        "would use more of the camera's range (aim for the brightest part around 70-80 %)",
                        brightness=level, exposure_ms=exp_ms))
    if exp_ms > LONG_EXPOSURE_MS:
        out.append(item("long_exposure", CHANGE, "exposure",
                        f"frames of {exp_ms:.0f} ms are long enough for the seeing to blur each one: 5-15 ms with more "
                        "gain freezes it better (the noise of more gain averages out over the frames)",
                        exposure_ms=exp_ms))
    # frames, frame rate
    st = res.get("stack") or {}
    used = int(_f(st.get("frames_contributing"), 0))
    total = int(_f(st.get("frames_total"), _f(rec.get("n_frames"), 0)))
    rot = st.get("rotation") or {}
    window = _f(rot.get("max_window_s"))
    span = _f(rot.get("capture_span_s"), _f(rec.get("duration_s")))
    if 0 < used < FEW_FRAMES:
        how = (f"a longer capture (up to {fmt_s(window)} for this target at this scale)" if window > 0 and
               not (span > ROTATION_OVER * window) else "a longer capture")
        out.append(item("frames", CHANGE, "frames",
                        f"only {used} of {total} frames went into the stack: {how}, or a higher frame rate, gives the "
                        "selection more good frames to choose from", frames_used=used, frames_total=total))
    dur = _f(rec.get("duration_s"), _f(res.get("duration_s")))
    n = _f(rec.get("n_frames"), total)
    if dur > 0 and n > 0 and exp_ms > 0:
        fps = n / dur
        top = 1000.0 / exp_ms
        if fps < SLOW_FPS * top and top > 10:
            out.append(item("frame_rate", INFO, "frames",
                            f"the camera ran at {fps:.0f} frames a second with {exp_ms:g} ms exposures (up to {top:.0f} "
                            "would fit): a smaller region of interest, 8-bit capture or a faster USB port gives more "
                            "frames in the same time", fps=fps, exposure_ms=exp_ms))
    # the rotation limit (planets)
    if window > 0 and span > 0:
        nums = dict(capture_span_s=span, max_window_s=window, window_used_s=_f(rot.get("window_used_s")))
        if span > ROTATION_OVER * window:
            out.append(item("rotation", CHANGE, "capture length",
                            f"the capture ran {fmt_s(span)}, but {_the(target, 'planet')} turns enough to smear detail "
                            f"beyond {fmt_s(window)} at this scale, so only the best {fmt_s(window)} were used: captures "
                            f"of about {fmt_s(nice_seconds(window, up=False))} (several, to combine) use every frame",
                            **nums))
        elif span < ROTATION_SHORT * window and 0 < used < 5 * FEW_FRAMES:
            out.append(item("rotation", INFO, "capture length",
                            f"the capture ran {fmt_s(span)} of the {fmt_s(window)} {_the(target, 'planet')}'s rotation "
                            "allows at this scale: a longer capture gives more frames to choose from", **nums))
        else:
            out.append(item("rotation", OK, "capture length",
                            f"the capture ran {fmt_s(span)}, within the {fmt_s(window)} the rotation allows", **nums))
    return out


def capture_report(fs, result: dict, rec: dict, tool: str, title: str = "", target: str = "") -> dict:
    return report(tool, "capture", title, capture_advice(fs, result, rec, target), [],
                  basis="the setup's f-ratio and pixel size, the stack's measured blur, each frame's level and "
                        "clipping, the frame count and the capture's length")


def capture(fs, result: dict, rec: dict, out: Path, tool: str, log=None, target: str = "") -> dict:
    """Build and write a capture's advice beside its results; returns {"summary", "advice"} for its
    report.json (or {"error"}). Never fails a run."""
    try:
        rep = capture_report(fs, result, rec, tool, Path(out).name.split("_processed")[0], target)
        write(out, rep)
        if log is not None:
            log(f"    capture advice: {rep['summary']}")
            for a in rep["advice"]:
                if a["level"] == CHANGE:
                    log(f"      {a['message']}")
        return {"summary": rep["summary"], "advice": rep["advice"]}
    except Exception as e:  # noqa: BLE001 - advice must not stop processing
        return {"error": f"{type(e).__name__}: {e}"}


# ============================================================================ eclipses
def eclipse_advice(man: list[dict]) -> list[dict]:
    """The advice for an eclipse session from eclipseproc's manifest rows: the filtered partial
    phases' exposure, and the totality bracket's span."""
    out: list[dict] = []

    def level(r):                    # eclipseproc's brightness is normalised: 0 black, 1 clipped
        return _f(r.get("p99_9"))

    part = [r for r in man if r.get("cls") in ("partial", "annular") and _f(r.get("exposure_s")) > 0]
    if part:
        sat = np.array([_f(r.get("sat_frac"), 0.0) for r in part])
        lv = np.array([level(r) for r in part])
        clipped = int((sat > PARTIAL_CLIPPED).sum())
        med_l = _med(lv)
        if clipped > 0.2 * len(part):
            out.append(item("partial_exposure", CHANGE, "partial phases",
                            f"{clipped} of {len(part)} partial-phase frames clipped part of the Sun: a shorter exposure "
                            "(or a lower ISO) keeps sunspots and the limb", clipped=clipped, frames=len(part)))
        elif math.isfinite(med_l) and med_l < PARTIAL_DIM:
            stops = math.log2(0.7 / max(med_l, 1e-3))
            out.append(item("partial_exposure", CHANGE, "partial phases",
                            f"the Sun's brightest part sat at about {pct(med_l)} of full scale in the partial phases: "
                            f"about {stops:.1f} stops more exposure (or ISO) uses the camera's range and lowers the noise",
                            brightness=med_l, frames=len(part)))
        else:
            out.append(item("partial_exposure", OK, "partial phases",
                            f"the partial phases were well exposed (the Sun at about {pct(med_l)} of full scale, "
                            f"{clipped} frames clipped)", brightness=med_l, frames=len(part)))
    tot = [r for r in man if r.get("cls") == "totality" and _f(r.get("exposure_s")) > 0]
    if tot:
        exps = sorted({_f(r.get("exposure_s")) for r in tot})
        lo, hi = exps[0], exps[-1]
        span = math.log2(hi / lo) if hi > lo else 0.0
        shortest = [r for r in tot if _f(r.get("exposure_s")) == lo]
        s_sat = _med(_f(r.get("sat_frac"), 0.0) for r in shortest)
        nums = dict(shortest_s=lo, longest_s=hi, span_ev=span, exposures=len(exps), shortest_clipped=s_sat)
        bits = []
        if span < TOTALITY_EV - 0.1:
            bits.append(f"the bracket spanned {span:.1f} stops ({fmt_s(lo)} to {fmt_s(hi)}); the corona's brightness "
                        "falls over about 12 stops from the prominences to its outer streamers, so a wider bracket "
                        "(about 1/4000 s to 2 s at ISO 100-400, one stop apart) gives the HDR corona more to work with")
        if hi < TOTALITY_LONG_S and span >= TOTALITY_EV - 0.1:
            bits.append(f"the longest frame was {fmt_s(hi)}: a second or two more shows the outer corona")
        if s_sat > TOTALITY_SHORT_SAT:
            bits.append(f"even the shortest frame ({fmt_s(lo)}) clipped {pct(s_sat, 1)}: one or two stops shorter keeps "
                        "the prominences and the inner corona")
        if bits:
            out.append(item("totality_bracket", CHANGE, "totality", "; ".join(bits), **nums))
        else:
            out.append(item("totality_bracket", OK, "totality",
                            f"the totality bracket spanned {span:.1f} stops ({fmt_s(lo)} to {fmt_s(hi)}): enough for "
                            "the HDR corona", **nums))
    return out


def eclipse(out: Path, tool: str = "eclipseproc", reporter=None, title: str = "") -> dict:
    """Build, write and log an eclipse session's advice beside its manifest. Never fails a run;
    returns its outputs."""
    try:
        man = _manifest(out)
        adv = eclipse_advice(man)
        if not adv:
            return {}
        rep = report(tool, "eclipse", title or Path(out).name.split("_processed")[0], adv, [],
                     basis="each light's exposure, clipping and brightest part (the partial phases) and the totality "
                           "bracket's exposures")
        paths = write(out, rep)
        log(rep, reporter)
        return paths
    except Exception as e:  # noqa: BLE001
        if reporter is not None:
            reporter.info(f"capture advice not written ({type(e).__name__}: {e})")
        return {}


# ============================================================================ report and files
def report(tool: str, kind: str, title: str, advice: list[dict], groups: list[dict], basis: str = "") -> dict:
    n = sum(a["level"] == CHANGE for a in advice)
    if n:
        summary = f"{n} thing{'s' if n > 1 else ''} to change next time."
    elif advice:
        summary = "Nothing to change: what could be judged was fine."
    else:
        summary = "Nothing could be judged from these frames."
    return clean({"format": FORMAT, "tool": tool, "kind": kind, "title": title, "groups": groups,
                  "advice": advice, "summary": summary, "basis": basis})


def markdown(rep: dict) -> str:
    """capture_advice.md: the advice to read, what to change first."""
    lines = [f"# Capture advice: {rep.get('title') or rep.get('kind')}", "", rep["summary"], ""]
    multi = len({a.get("group") for a in rep["advice"]}) > 1
    for level, head in ((CHANGE, "To change next time"), (INFO, "Worth knowing"), (OK, "Fine as it was")):
        got = [a for a in rep["advice"] if a["level"] == level]
        if not got:
            continue
        lines += [f"## {head}", ""]
        for a in got:
            grp = f" ({a['group']})" if multi and a.get("group") else ""
            lines.append(f"- **{a['topic'].capitalize()}**{grp}: {a['message']}")
        lines.append("")
    if rep.get("groups"):
        lines += ["## The numbers behind it", "",
                  "| group | frames | sub | sky (of full scale) | frame noise (ADU) | read noise (ADU) | star size (px) | scale (\"/px) |",
                  "|---|---|---|---|---|---|---|---|"]
        for g in rep["groups"]:
            def v(k, fmt):
                x = g.get(k)  # noqa: B023 (used in this iteration)
                return format(x, fmt) if isinstance(x, (int, float)) and math.isfinite(x) else "–"
            sub = fmt_s(g["exposure_s"]) if isinstance(g.get("exposure_s"), (int, float)) else "–"
            lines.append(f"| {g['group']} | {g['frames']} | {sub} | {v('sky_frac', '.3f')} | {v('frame_noise', '.2f')} | "
                         f"{v('read_noise', '.2f')}{' (' + g['read_noise_from'] + ')' if g.get('read_noise_from') else ''} | "
                         f"{v('fwhm_px', '.2f')} | {v('scale_arcsec_px', '.2f')} |")
        lines.append("")
    lines += [f"From {rep.get('basis')}." if rep.get("basis") else "",
              "Rule-based (astrocore.advisor); advice only: no result changes. The same advice is in "
              f"{FILE_JSON}.", ""]
    return "\n".join(lines)


def write(out_dir: Path, rep: dict) -> dict:
    """Write capture_advice.json and .md into out_dir; returns their paths (the outputs)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / FILE_JSON, rep)
    (out_dir / FILE_MD).write_text(markdown(rep), encoding="utf-8")
    return {"capture_advice": str(out_dir / FILE_MD), "capture_advice_json": str(out_dir / FILE_JSON)}


def log(rep: dict, reporter, prefix: str = "") -> None:
    """One info line for the log, with each thing to change."""
    if reporter is None:
        return
    reporter.info(f"{prefix}capture advice: {rep['summary']}" + (f" ({FILE_MD})" if rep.get("advice") else ""))
    multi = len({a.get("group") for a in rep.get("advice") or []}) > 1
    for a in rep.get("advice") or []:
        if a["level"] == CHANGE:
            grp = f" [{a['group']}]" if multi and a.get("group") else ""
            reporter.info(f"  {a['topic']}: {a['message']}{grp}")
