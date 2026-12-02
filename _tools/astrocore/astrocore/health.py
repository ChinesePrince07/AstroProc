"""Session health report: what happened during a night or a capture, as a timeline.

The tools already measure every frame: star count, star size, elongation and sky level (the
inventory), the drift and the stars' brightness (registration), a lucky-imaging capture's
sharpness, brightness and position. Rejecting frames on those numbers says *which* frames were
bad; this module says *what happened*, in time order and in plain words:

  "star count fell 45 % and the sky rose 1.8x from 02:10 to 02:40: cloud or haze"
  "stars elongated from 02:14 to 02:31 (up to 1.9): trailing, wind or a cable snag"
  "star size fell for the first 50 minutes, then settled: the optics were still cooling"
  "frames drifted one way all night (85 px) and were never dithered: dither next time"

It is rule-based, from the grading limits that exist (star size 1.5x, elongation 1.6 or 1.3x,
star count, sky 2.5x) and a few of its own (below), and it changes nothing: the findings are only
reported. Three kinds of session:

  night    deepskyproc and cometproc: the lights of one night, per light group (same optics, ISO
           and exposure), from manifest.csv; after registration also the drift and the stars'
           brightness (deepskyproc's stacks\\<group>\\report.json, cometproc's locate.json)
  capture  planetproc, solarproc, lunarproc: one video or burst, from its frames' grades,
           brightness above the sky, position in the frame and whether the target was found
  eclipse  eclipseproc: the eclipse's lights, from manifest.csv (cloud from the Sun's brightness per
           second of exposure in the filtered partial phases; gaps)

A finding has the calibration check's shape (astrocore.calcheck): {"kind", "level" ("info"),
"group", "message", numbers}, plus "start" and "end" (clock times, or m:ss into a capture),
"t_start" and "t_end" (seconds from the session's first frame) and "frames". `write` puts the
report in session_health.json (structured, for AstroProc and the optional AI layer) and
session_health.md (to read), beside the tool's other outputs of that stage.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
from pathlib import Path

import numpy as np

from .events import clean, write_json
from .values import finite_float as _f

FILE_JSON = "session_health.json"
FILE_MD = "session_health.md"
FORMAT = 1

MIN_FRAMES = 6              # a group with fewer frames gets no timeline
MIN_RUN = 3                 # an event lasts at least this many frames (after smoothing)
STAR_DROP = 0.6             # star count below 60 % of the group's clear level (a 40 % fall)
SKY_RISE = 1.5              # sky 1.5x its dark level ...
SKY_REJECT = 2.5            # ... (the inventory rejects at inventory.reject_background_ratio, 2.5x)
TRANSPARENCY_DROP = 0.7     # the stars' brightness below 70 % of the clearest frames' (registration)
FWHM_RISE = 1.5             # star size this much above the group's sharp level (inventory.reject_fwhm_ratio)
ELONG_MIN = 1.6             # elongation above this ... (inventory.reject_elongation)
ELONG_RATIO = 1.3           # ... or 1.3x the group's usual, whichever is larger (reject_elongation_ratio)
COOLING_RATIO = 1.2         # the first frames' star size this much above the settled size ...
COOLING_MIN_S = 600         # ... falling over at least 10 minutes: the optics were cooling
FOCUS_DRIFT = 0.2           # star size up 20 % steadily over the night ...
FOCUS_MIN_S = 3600          # ... of at least an hour ...
TREND_R = 0.6               # ... with this correlation against time at least
GAP_MIN_S = 300             # no frames for at least 5 minutes ...
GAP_CADENCE = 5             # ... and 5x the usual time between frames
ECLIPSE_GAP_MIN_S = 1200    # an eclipse's partial phases are shot minutes apart: 20 minutes
DRIFT_MIN_PX = 20           # frames moved at least this far one way (full-resolution pixels)
DITHER_PX = 3.0             # scatter about a steady drift below this: not dithered
JUMP_PX = 25.0              # a step between frames this large (and 6x the usual): re-framed or bumped
LEVEL_DROP = 0.7            # a capture's target (or the eclipse's Sun) below 70 % of its usual brightness
QUALITY_DROP = 0.75         # a capture's sharpness grade below 75 % of its usual, for a stretch
QUALITY_TREND = 0.25        # sharpness changing 25 % steadily through a capture
CAPTURE_DRIFT = 0.1         # a capture's target moving a tenth of the frame or more


# ============================================================================ small helpers
def _time(text) -> dt.datetime | None:
    if isinstance(text, dt.datetime):
        return text
    if not text:
        return None
    try:
        return dt.datetime.fromisoformat(str(text))
    except ValueError:
        pass
    import re        # Python 3.10 reads only 3 or 6 digits of a second's fraction
    try:
        return dt.datetime.fromisoformat(re.sub(r"\.(\d+)", lambda m: "." + (m.group(1) + "000000")[:6], str(text), count=1))
    except ValueError:
        return None


def smooth(v: np.ndarray, width: int) -> np.ndarray:
    """Running median over `width` frames (odd), ignoring missing values (NaN stays NaN where all are)."""
    v = np.asarray(v, float)
    n, h = len(v), max(0, width // 2)
    out = np.full(n, np.nan)
    for i in range(n):
        w = v[max(0, i - h):i + h + 1]
        w = w[np.isfinite(w)]
        if w.size:
            out[i] = float(np.median(w))
    return out


def window(n: int) -> int:
    """The smoothing width for n frames: 3 for short series, up to 9 (odd)."""
    w = int(max(3, min(9, n // 12)))
    return w if w % 2 else w + 1


def runs(mask, min_run: int = MIN_RUN) -> list[tuple[int, int]]:
    """Index runs (first, last) where `mask` is true for at least min_run frames in a row."""
    out, start = [], None
    m = list(bool(x) for x in mask) + [False]
    for i, x in enumerate(m):
        if x and start is None:
            start = i
        elif not x and start is not None:
            if i - start >= min_run:
                out.append((start, i - 1))
            start = None
    return out


def _overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def _pct(v, q) -> float:
    v = np.asarray(v, float)
    v = v[np.isfinite(v)]
    return float(np.percentile(v, q)) if v.size else float("nan")


def duration(seconds: float) -> str:
    """'12 min', '1.5 h', '40 s'."""
    s = abs(float(seconds))
    if s < 90:
        return f"{s:.0f} s"
    if s < 5400:
        return f"{s / 60:.0f} min"
    return f"{s / 3600:.1f} h"


def direction(dx: float, dy: float) -> str:
    """Where a movement (image x right, y down) points: 'the top-right', 'the left' ..."""
    a = math.degrees(math.atan2(-dy, dx)) % 360          # 0 = right, 90 = up
    names = ("right", "top-right", "top", "top-left", "left", "bottom-left", "bottom", "bottom-right")
    return "the " + names[int(((a + 22.5) % 360) // 45)]


def trend(t: np.ndarray, v: np.ndarray) -> tuple[float, float]:
    """(change over the span as a share of the median, correlation) of a straight-line fit of v on t."""
    ok = np.isfinite(t) & np.isfinite(v)
    if ok.sum() < MIN_FRAMES or np.ptp(t[ok]) <= 0 or np.std(v[ok]) <= 0:
        return 0.0, 0.0
    tt, vv = t[ok], v[ok]
    slope = float(np.polyfit(tt, vv, 1)[0])
    r = float(np.corrcoef(tt, vv)[0, 1])
    return slope * float(np.ptp(tt)) / max(float(np.median(vv)), 1e-12), r


class Clock:
    """Time labels for a session: clock times for a night ("02:10"), m:ss into a capture ("1:05")."""

    def __init__(self, start: dt.datetime | None = None, seconds: bool = False):
        self.start, self.seconds = start, seconds

    def label(self, t: float) -> str:
        if self.start is not None:
            return (self.start + dt.timedelta(seconds=float(t))).strftime("%H:%M:%S" if self.seconds else "%H:%M")
        t = max(0.0, float(t))
        return f"{int(t // 60)}:{int(round(t % 60)):02d}" if t < 3600 else f"{t / 3600:.1f} h"


def finding(kind: str, message: str, group: str = "", t: np.ndarray | None = None, span=None,
            clock: Clock | None = None, **numbers) -> dict:
    f = {"kind": kind, "level": "info", "group": group, "message": message}
    if t is not None and span is not None:
        i0, i1 = span
        f.update(t_start=round(float(t[i0]), 1), t_end=round(float(t[i1]), 1), frames=int(i1 - i0 + 1))
        if clock is not None:
            f.update(start=clock.label(t[i0]), end=clock.label(t[i1]))
    f.update({k: (round(v, 3) if isinstance(v, float) else v) for k, v in numbers.items()})
    return f


def _when(t, span, clock: Clock, n: int) -> str:
    """'from 02:10 to 02:40' / 'from 04:50 to the end' / 'from the start to 21:30'."""
    i0, i1 = span
    a = "the start" if i0 == 0 else clock.label(t[i0])
    b = "the end" if i1 == n - 1 else clock.label(t[i1])
    if i0 == 0 and i1 == n - 1:
        return "all session"
    return f"from {a} to {b}"


# ============================================================================ nights (deep sky, comets)
def night_findings(rows: list[dict], group: str, clock: Clock, limits: dict | None = None) -> tuple[list[dict], dict]:
    """The timeline of one light group. rows: {"t" (s from the session's start), "stars", "fwhm",
    "elong", "sky", and after registration "transparency" (1 = the clearest), "x", "y" (where the
    stars were on the sensor against the reference, full-resolution px), "rotation" (degrees)},
    sorted by time. Returns (findings, the group's clear levels)."""
    lim = {"fwhm": FWHM_RISE, "elong": ELONG_MIN, "elong_ratio": ELONG_RATIO, **(limits or {})}
    n = len(rows)
    t = np.array([r["t"] for r in rows], float)
    col = {k: np.array([_f(r.get(k)) for r in rows]) for k in ("stars", "fwhm", "elong", "sky", "transparency")}
    w = window(n)
    sm = {k: smooth(v, w) for k, v in col.items()}
    clear = {"stars": _pct(col["stars"], 80), "fwhm_px": _pct(col["fwhm"], 25),
             "elongation": _pct(col["elong"], 50), "sky": _pct(col["sky"][col["sky"] > 0], 20)}
    out: list[dict] = []
    if n < MIN_FRAMES:
        return out, clear

    def mask(k, test):
        v = sm[k]
        return np.isfinite(v) & test(v)

    base_s, base_f, base_e, base_k = clear["stars"], clear["fwhm_px"], clear["elongation"], clear["sky"]
    base_t = _pct(col["transparency"], 80)
    m_stars = mask("stars", lambda v: v < STAR_DROP * base_s) if base_s > 0 else np.zeros(n, bool)
    m_sky = mask("sky", lambda v: v > SKY_RISE * base_k) if base_k > 0 else np.zeros(n, bool)
    m_tr = mask("transparency", lambda v: v < TRANSPARENCY_DROP * base_t) if base_t > 0 else np.zeros(n, bool)
    m_fw = mask("fwhm", lambda v: v > lim["fwhm"] * base_f) if base_f > 0 else np.zeros(n, bool)
    e_lim = max(lim["elong"], lim["elong_ratio"] * base_e) if math.isfinite(base_e) else lim["elong"]
    m_el = mask("elong", lambda v: v > e_lim)
    r_sky, r_tr, r_fw, r_el = runs(m_sky), runs(m_tr), runs(m_fw), runs(m_el)
    used: set[tuple[str, tuple[int, int]]] = set()

    def peak(k, span, worst):
        v = sm[k][span[0]:span[1] + 1]
        v = v[np.isfinite(v)]
        return float(worst(v)) if v.size else float("nan")

    events: list[tuple[int, dict]] = []
    for sp in runs(m_stars):
        fall = 1 - peak("stars", sp, np.min) / base_s
        sky = [r for r in r_sky if _overlap(r, sp)]
        tr = [r for r in r_tr if _overlap(r, sp)]
        el = [r for r in r_el if _overlap(r, sp)]
        fw = [r for r in r_fw if _overlap(r, sp)]
        when = _when(t, sp, clock, n)
        if el:
            used.update(("elong", r) for r in el)
            e = peak("elong", sp, np.max)
            msg = (f"stars elongated (up to {e:.2f}, usually {base_e:.2f}) and {fall:.0%} fewer were found {when}: "
                   "trailing, wind or a cable snag")
            events.append((sp[0], finding("trailing", msg, group, t, sp, clock, elongation_max=e, star_fall=fall)))
            continue
        if sky or tr:
            used.update([("sky", r) for r in sky] + [("transparency", r) for r in tr])
            bits = [f"star count fell {fall:.0%}"]
            nums = {"star_fall": fall}
            if sky:
                rise = peak("sky", sp, np.max) / base_k
                bits.append(f"the sky rose {rise:.1f}x")
                nums["sky_rise"] = rise
            if tr:
                dim = 1 - peak("transparency", sp, np.min) / base_t
                bits.append(f"the stars dimmed {dim:.0%}")
                nums["dimming"] = dim
            msg = " and ".join([", ".join(bits[:-1]), bits[-1]] if len(bits) > 2 else bits) + f" {when}: cloud or haze"
            events.append((sp[0], finding("cloud", msg, group, t, sp, clock, **nums)))
            continue
        if fw:
            used.update(("fwhm", r) for r in fw)
            g = peak("fwhm", sp, np.max) / base_f
            msg = (f"stars swelled {g:.1f}x and {fall:.0%} fewer were found {when}: the focus slipped, dew on the "
                   "optics, or poor seeing")
            events.append((sp[0], finding("soft", msg, group, t, sp, clock, fwhm_rise=g, star_fall=fall)))
            continue
        msg = (f"star count fell {fall:.0%} {when}, with the sky unchanged: thin high cloud, dew on the optics, "
               "or the target sinking low")
        events.append((sp[0], finding("fewer_stars", msg, group, t, sp, clock, star_fall=fall)))
    for sp in r_sky:
        if ("sky", sp) in used:
            continue
        rise = peak("sky", sp, np.max) / base_k
        why = ("dawn, the Moon rising, or a light nearby" if sp[1] == n - 1 else
               "the Moon, a light nearby, or cloud lit by the town" if sp[0] > 0 else
               "twilight not yet over, or the Moon setting")
        msg = (f"the sky brightened {rise:.1f}x {_when(t, sp, clock, n)}: {why}"
               + (" (frames above 2.5x are rejected)" if rise > SKY_REJECT else ""))
        events.append((sp[0], finding("sky", msg, group, t, sp, clock, sky_rise=rise)))
    for sp in r_tr:
        if ("transparency", sp) in used:
            continue
        dim = 1 - peak("transparency", sp, np.min) / base_t
        msg = f"the stars dimmed {dim:.0%} {_when(t, sp, clock, n)}, the star count holding: thin cloud or haze"
        events.append((sp[0], finding("haze", msg, group, t, sp, clock, dimming=dim)))
    for sp in r_el:
        if ("elong", sp) in used:
            continue
        e = peak("elong", sp, np.max)
        msg = (f"stars elongated {_when(t, sp, clock, n)} (up to {e:.2f}, usually {base_e:.2f}): trailing, wind "
               "or a cable snag")
        events.append((sp[0], finding("trailing", msg, group, t, sp, clock, elongation_max=e)))
    for sp in r_fw:
        if ("fwhm", sp) in used:
            continue
        g = peak("fwhm", sp, np.max) / base_f
        msg = f"star size up {g:.1f}x {_when(t, sp, clock, n)}: the seeing worsened, the focus slipped, or dew"
        events.append((sp[0], finding("soft", msg, group, t, sp, clock, fwhm_rise=g)))
    events.sort(key=lambda e: e[0])
    out += [e for _i, e in events]
    busy = [(f["t_start"], f["t_end"]) for f in out if "t_start" in f]

    # cooling: star size falling over the first part of the night, then settling
    fw = sm["fwhm"]
    half = fw[n // 2:]
    settled = float(np.nanmedian(half)) if np.isfinite(half).any() else float("nan")
    if math.isfinite(settled) and settled > 0 and math.isfinite(fw[0]) and fw[0] >= COOLING_RATIO * settled:
        k = next((i for i in range(n) if math.isfinite(fw[i]) and fw[i] <= 1.05 * settled), None)
        if k is not None and k >= MIN_RUN and k <= 0.6 * n and t[k] - t[0] >= COOLING_MIN_S:
            msg = (f"star size fell from {fw[0]:.1f} to {settled:.1f} px over the first {duration(t[k] - t[0])}, "
                   "then settled: the optics were still cooling (set the telescope out an hour earlier, or "
                   "refocus once it has settled)")
            out.insert(0, finding("cooling", msg, group, t, (0, k), clock, fwhm_start=float(fw[0]),
                                  fwhm_settled=settled))
            busy.append((t[0], t[k]))
    # focus drift: star size rising steadily, away from the events above
    keep = np.array([not any(a <= x <= b for a, b in busy) for x in t])
    if keep.sum() >= MIN_FRAMES and np.ptp(t[keep]) >= FOCUS_MIN_S:
        rise, r = trend(t[keep], col["fwhm"][keep])
        if rise >= FOCUS_DRIFT and r >= TREND_R:
            v = col["fwhm"][keep]
            msg = (f"star size grew steadily, {rise:.0%} over {duration(np.ptp(t[keep]))}: the focus drifting as the "
                   "telescope cools; refocus every hour or so, or after the temperature drops a degree or two")
            out.append(finding("focus_drift", msg, group, t, (int(np.argmax(keep)), n - 1 - int(np.argmax(keep[::-1]))),
                               clock, rise=rise, correlation=r, fwhm_first=_pct(v[:max(3, len(v) // 5)], 50),
                               fwhm_last=_pct(v[-max(3, len(v) // 5):], 50)))
    # drift and dithering (after registration)
    out += drift_findings(rows, group, clock, t)
    return out, clear


def drift_findings(rows: list[dict], group: str, clock: Clock, t: np.ndarray) -> list[dict]:
    """How the stars moved on the sensor through the night: jumps (re-framed, a meridian flip, a
    bump), a steady drift without dithering, or dithering."""
    have = [i for i, r in enumerate(rows) if math.isfinite(_f(r.get("x"))) and math.isfinite(_f(r.get("y")))]
    if len(have) < MIN_FRAMES:
        return []
    xs = np.array([_f(rows[i]["x"]) for i in have])
    ys = np.array([_f(rows[i]["y"]) for i in have])
    rot = np.array([_f(rows[i].get("rotation"), 0.0) for i in have])
    tt = t[have]
    out = []
    steps = np.hypot(np.diff(xs), np.diff(ys))
    usual = float(np.median(steps)) if steps.size else 0.0
    cuts = [i + 1 for i, s in enumerate(steps) if s > max(JUMP_PX, 6 * usual)]
    for c in cuts:
        turn = abs(((rot[c] - rot[c - 1]) + 180) % 360 - 180)
        what = "a meridian flip" if turn > 150 else "re-framed, or the mount was bumped"
        out.append(finding("jump", f"the frames jumped {steps[c - 1]:.0f} px at {clock.label(tt[c])}: {what}",
                           group, tt, (c, c), clock, px=float(steps[c - 1]), rotation_deg=float(turn)))
    # the longest stretch between jumps decides drift against dithering
    bounds = [0] + cuts + [len(xs)]
    a, b = max(zip(bounds[:-1], bounds[1:], strict=True), key=lambda ab: ab[1] - ab[0])
    if b - a < MIN_FRAMES:
        return out
    sx, sy, st = xs[a:b], ys[a:b], tt[a:b]
    if np.ptp(st) <= 0:
        return out
    px = np.polyfit(st, sx, 1)
    py = np.polyfit(st, sy, 1)
    span = float(np.ptp(st))
    dx, dy = float(px[0] * span), float(py[0] * span)
    net = math.hypot(dx, dy)
    scatter = float(np.sqrt(np.mean((sx - np.polyval(px, st)) ** 2 + (sy - np.polyval(py, st)) ** 2)))
    whole = "all session" if (a == 0 and b == len(xs)) else f"from {clock.label(st[0])} to {clock.label(st[-1])}"
    if scatter <= DITHER_PX and net >= DRIFT_MIN_PX:
        rate = net / span * 3600
        msg = (f"the stars drifted one way {whole}: {net:.0f} px toward {direction(dx, dy)} of the frame over "
               f"{duration(span)} (about {rate:.0f} px an hour), never dithered: dither by 10-20 px every few frames "
               "next time, so the sensor's fixed pattern can be measured and no walking noise or streaks are left")
        out.append(finding("drift", msg, group, tt, (a, b - 1), clock, drift_px=net, px_per_hour=rate,
                           scatter_px=scatter))
    elif scatter <= DITHER_PX:
        msg = (f"the frames hardly moved on the sensor ({net:.0f} px {whole}): dither by 10-20 px every few frames "
               "next time, or the sensor's fixed pattern stays in the stack")
        out.append(finding("no_dither", msg, group, tt, (a, b - 1), clock, drift_px=net, scatter_px=scatter))
    elif scatter >= 2 * DITHER_PX:
        msg = f"the frames were dithered (about {scatter:.0f} px around a {net:.0f} px drift {whole}): good"
        out.append(finding("dithered", msg, group, tt, (a, b - 1), clock, drift_px=net, scatter_px=scatter))
    return out


def gap_findings(t: np.ndarray, clock: Clock, group: str = "", min_s: float = GAP_MIN_S) -> list[dict]:
    """Stretches with no frames: 'no frames from 01:12 to 01:48 (36 min)'."""
    t = np.sort(np.asarray(t, float))
    if t.size < MIN_FRAMES:
        return []
    d = np.diff(t)
    usual = float(np.median(d)) if d.size else 0.0
    out = []
    for i, g in enumerate(d):
        if g >= max(min_s, GAP_CADENCE * usual):
            out.append(finding("gap", f"no frames from {clock.label(t[i])} to {clock.label(t[i + 1])} "
                                      f"({duration(g)}): cloud, a break, or the capture stopped", group,
                               t, (i, i + 1), clock, seconds=float(g)))
    return out


def night_rows(out: Path) -> tuple[list[dict], dt.datetime | None, dict]:
    """The lights of a night (light and reject rows of manifest.csv), with what registration adds:
    deepskyproc's stacks\\*\\report.json frames, cometproc's locate.json frame_list."""
    out = Path(out)
    try:
        with open(out / "manifest.csv", newline="", encoding="utf-8") as fh:
            man = list(csv.DictReader(fh))
    except OSError:
        return [], None, {}
    # lights and rejected lights (not the 'darks' that caught light, which the inventory rejects too)
    lights = [r for r in man if r.get("cls") in ("light", "reject") and _time(r.get("timestamp"))
              and "not used as a dark" not in (r.get("notes") or "")]
    if not lights:
        return [], None, {}
    t0 = min(_time(r["timestamp"]) for r in lights)
    reg = registration(out)
    rows = []
    for r in lights:
        name = Path(r["path"]).name
        g = reg.get(name, {})
        rows.append({"name": name, "group": r.get("group") or "", "cls": r.get("cls"),
                     "t": (_time(r["timestamp"]) - t0).total_seconds(),
                     "stars": _f(r.get("stars")), "fwhm": _f(r.get("fwhm_px")), "elong": _f(r.get("elong")),
                     "sky": _f(r.get("sky")), **g})
    counts = {"lights": sum(r["cls"] == "light" for r in lights), "rejected": sum(r["cls"] == "reject" for r in lights),
              "registered": sum(1 for r in rows if "x" in r)}
    return sorted(rows, key=lambda r: r["t"]), t0, counts


def registration(out: Path) -> dict[str, dict]:
    """Per frame name: transparency (1/k, the brightness scale to the reference, as a share of the
    clearest), x, y (the stars' shift on the sensor against the reference) and rotation."""
    out = Path(out)
    frames: list[dict] = []
    for rp in sorted((out / "stacks").glob("*/report.json")):
        try:
            frames += json.loads(rp.read_text(encoding="utf-8")).get("frames") or []
        except (OSError, ValueError):
            pass
    lj = out / "locate.json"
    if lj.is_file():
        try:
            for f in json.loads(lj.read_text(encoding="utf-8")).get("frame_list") or []:
                frames.append({"path": f.get("path"), "m": f.get("m_star"), "k": f.get("k")})
        except (OSError, ValueError):
            pass
    res: dict[str, dict] = {}
    for f in frames:
        m, k = f.get("m"), _f(f.get("k"))
        d: dict = {}
        if m is not None:
            try:
                m = np.asarray(m, float)
                # m maps a frame onto the reference: a star at p in the frame is at p + t there,
                # so the stars sat at -t on the sensor, relative to the reference
                d.update(x=-float(m[0][2]), y=-float(m[1][2]),
                         rotation=math.degrees(math.atan2(float(m[1][0]), float(m[0][0]))))
            except (TypeError, ValueError, IndexError):
                pass
        if math.isfinite(k) and k > 0:
            d["transparency"] = 1.0 / k
        if f.get("path"):
            res[Path(str(f["path"])).name] = d
    tr = [d["transparency"] for d in res.values() if "transparency" in d]
    if tr:
        top = _pct(tr, 90)
        for d in res.values():
            if "transparency" in d:
                d["transparency"] = d["transparency"] / top
    return res


def night_report(out: Path, tool: str, stage: str, title: str = "", settings: dict | None = None) -> dict:
    """The session health report of a night's run folder (deepskyproc, cometproc), from its
    manifest.csv and, once registered, the stacks' reports or locate.json."""
    rows, t0, counts = night_rows(out)
    inv = (settings or {}).get("inventory", {})
    limits = {"fwhm": _f(inv.get("reject_fwhm_ratio"), FWHM_RISE), "elong": _f(inv.get("reject_elongation"), ELONG_MIN),
              "elong_ratio": _f(inv.get("reject_elongation_ratio"), ELONG_RATIO)}
    clock = Clock(t0)
    findings, groups = [], []
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["group"], []).append(r)
    for g, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        f, clear = night_findings(rs, g, clock, limits)
        findings += f
        groups.append({"group": g, "frames": len(rs), "rejected": sum(r["cls"] == "reject" for r in rs),
                       "start": clock.label(rs[0]["t"]), "end": clock.label(rs[-1]["t"]),
                       "clear": {k: (round(v, 3) if math.isfinite(v) else None) for k, v in clear.items()}})
    findings += gap_findings(np.array([r["t"] for r in rows]), clock)
    findings.sort(key=lambda f: f.get("t_start", 0))
    span = rows[-1]["t"] if rows else 0.0
    return report(tool, stage, "night", title, findings, groups, {
        "start": t0.isoformat() if t0 else None,
        "end": (t0 + dt.timedelta(seconds=span)).isoformat() if t0 else None,
        "duration_s": round(span, 1), **counts},
        basis=("the inventory's numbers per frame (star count, star size, elongation, sky level)"
               + ("; the registration's drift and the stars' brightness" if counts.get("registered") else
                  "; the drift and the stars' brightness are added once the frames are registered")))


# ============================================================================ lucky-imaging captures
def capture_report(fs, tool: str, title: str = "", times=None, fps: float | None = None) -> dict:
    """The session health report of one capture (planetproc, solarproc, lunarproc) from its
    FrameSet: each frame's grade (sharpness), brightness above the sky, position in the frame and
    whether the target was found. `times` (seconds, one per frame) when the frameset has none."""
    n = int(fs.n)
    tm = fs.times if getattr(fs, "times", None) is not None else times
    if tm is not None and len(tm) >= n and np.isfinite(np.asarray(tm[:n], float)).all():
        t = np.asarray(tm[:n], float)
        t = t - t[0]
    else:
        t = np.arange(n, dtype=float) / float(fps or 30.0)
    ok = np.asarray(fs.ok[:n], bool)
    q = np.where(ok, np.asarray(fs.quality[:n], float), np.nan)
    lv = np.where(ok, np.asarray(fs.level[:n], float), np.nan)
    x = np.where(ok, np.asarray(fs.x0[:n], float), np.nan)
    y = np.where(ok, np.asarray(fs.y0[:n], float), np.nan)
    frame = tuple(getattr(fs, "frame_shape", ()) or ())
    findings = capture_findings(t, ok, q, lv, x, y, frame[:2] if len(frame) >= 2 else None,
                                surface=bool(getattr(fs, "surface", False)))
    return report(tool, "stack", "capture", title, findings, [], {
        "frames": n, "found": int(ok.sum()), "duration_s": round(float(t[-1]) if n else 0.0, 2)},
        basis="each frame's sharpness grade, brightness, position in the frame and whether the target was found")


def capture_findings(t, ok, quality, level, x, y, frame=None, surface: bool = False) -> list[dict]:
    """The timeline of a capture (seconds from its start); see capture_report."""
    n = len(t)
    clock = Clock(None)
    out: list[dict] = []
    if n < MIN_FRAMES:
        return out
    w = int(max(5, min(51, n // 20))) | 1
    lost_min = max(MIN_RUN, int(0.02 * n))
    for sp in runs(~np.asarray(ok, bool), lost_min):
        msg = (f"the target was not found in {sp[1] - sp[0] + 1} frames {_when(t, sp, clock, n)}: it left the "
               "frame, or cloud covered it")
        out.append(finding("lost", msg, "", t, sp, clock))
    lvs, qs = smooth(level, w), smooth(quality, w)
    base_l, base_q = _pct(lvs, 80), _pct(qs, 50)
    r_cloud = runs(np.isfinite(lvs) & (lvs < LEVEL_DROP * base_l), max(MIN_RUN, w)) if base_l > 0 else []
    for sp in r_cloud:
        dim = 1 - float(np.nanmin(lvs[sp[0]:sp[1] + 1])) / base_l
        msg = (f"the target dimmed {dim:.0%} {_when(t, sp, clock, n)}: cloud passing (those frames grade lower, "
               "so few of them are kept)")
        out.append(finding("cloud", msg, "", t, sp, clock, dimming=dim))
    if base_q > 0:
        for sp in runs(np.isfinite(qs) & (qs < QUALITY_DROP * base_q), max(MIN_RUN, w)):
            if any(_overlap(sp, c) for c in r_cloud):
                continue
            fall = 1 - float(np.nanmin(qs[sp[0]:sp[1] + 1])) / base_q
            msg = f"sharpness fell {fall:.0%} {_when(t, sp, clock, n)}: the seeing worsened for a while"
            out.append(finding("seeing", msg, "", t, sp, clock, sharpness_fall=fall))
        ch, r = trend(t, quality)
        if abs(ch) >= QUALITY_TREND and abs(r) >= 0.5 * TREND_R:
            word = "fell" if ch < 0 else "rose"
            why = ("the seeing worsened, or the target sank lower" if ch < 0 else
                   "the seeing improved, or the target rose higher")
            msg = f"sharpness {word} steadily, {abs(ch):.0%} through the capture ({duration(t[-1])}): {why}"
            out.append(finding("seeing_trend", msg, "", t, (0, n - 1), clock, change=ch, correlation=r))
    if not surface and frame:
        good = np.isfinite(x) & np.isfinite(y)
        if good.sum() >= MIN_FRAMES and np.ptp(t[good]) > 0:
            gx, gy, gt = x[good], y[good], t[good]
            steps = np.hypot(np.diff(gx), np.diff(gy))
            usual = float(np.median(steps)) if steps.size else 0.0
            size = float(min(frame))
            for i, s in enumerate(steps):
                if s > max(0.05 * size, 8 * usual, 10.0):
                    out.append(finding("jump", f"the target jumped {s:.0f} px at {clock.label(gt[i + 1])}: the mount "
                                               "was nudged or re-centred", "", gt, (i + 1, i + 1), clock, px=float(s)))
            dx, dy = float(gx[-1] - gx[0]), float(gy[-1] - gy[0])
            net = math.hypot(dx, dy)
            if net >= CAPTURE_DRIFT * size:
                rate = net / max(float(np.ptp(gt)), 1e-9) * 60
                msg = (f"the target drifted {net:.0f} px toward {direction(dx, dy)} of the frame in "
                       f"{duration(np.ptp(gt))} (about {rate:.0f} px a minute): tracking or polar alignment; "
                       "a longer capture would lose it off the edge")
                out.append(finding("drift", msg, "", gt, (0, len(gt) - 1), clock, drift_px=net, px_per_minute=rate,
                                   frame_px=size))
    out.sort(key=lambda f: f.get("t_start", 0))
    return out


# ============================================================================ eclipses
def eclipse_report(out: Path, tool: str = "eclipseproc", title: str = "") -> dict:
    """The session health report of an eclipse session (eclipseproc's manifest.csv): cloud from the
    Sun's brightness per second of exposure in the filtered partial phases, and gaps. (No drift: the
    manifest has the bright region's centre, which moves with the phase as the crescent changes, not
    the disc's.)"""
    out = Path(out)
    try:
        with open(out / "manifest.csv", newline="", encoding="utf-8") as fh:
            man = list(csv.DictReader(fh))
    except OSError:
        man = []
    lights = sorted((r for r in man if r.get("cls") in ("partial", "contact", "totality", "annular", "lunar")
                     and _time(r.get("timestamp"))), key=lambda r: _time(r["timestamp"]))
    if not lights:
        return report(tool, "inventory", "eclipse", title, [], [], {"frames": 0}, basis="no light frames")
    t0 = _time(lights[0]["timestamp"])
    clock = Clock(t0)
    t_all = np.array([(_time(r["timestamp"]) - t0).total_seconds() for r in lights])
    findings = gap_findings(t_all, clock, min_s=ECLIPSE_GAP_MIN_S)
    part = [r for r in lights if r.get("cls") in ("partial", "annular")
            and _f(r.get("sat_frac"), 1.0) < 0.001 and _f(r.get("exposure_s")) > 0]
    if len(part) >= MIN_FRAMES:
        tp = np.array([(_time(r["timestamp"]) - t0).total_seconds() for r in part])
        lv = np.array([(_f(r.get("p99_9")) - _f(r.get("black"), 0.0))
                       / (_f(r.get("exposure_s")) * max(_f(r.get("iso"), 100.0), 1.0)) for r in part])
        s = smooth(lv, 3)
        base = _pct(s, 80)
        if base > 0:
            for sp in runs(np.isfinite(s) & (s < LEVEL_DROP * base)):
                dim = 1 - float(np.nanmin(s[sp[0]:sp[1] + 1])) / base
                msg = (f"the Sun dimmed {dim:.0%} for its exposure {_when(tp, sp, clock, len(tp))}: cloud or haze "
                       "passing (a partial-phase frame there may look soft or uneven)")
                findings.append(finding("cloud", msg, "", tp, sp, clock, dimming=dim))
    findings.sort(key=lambda f: f.get("t_start", 0))
    span = float(t_all[-1])
    return report(tool, "inventory", "eclipse", title, findings, [], {
        "start": t0.isoformat(), "end": (t0 + dt.timedelta(seconds=span)).isoformat(), "duration_s": round(span, 1),
        "frames": len(lights), "partial_frames_measured": len(part)},
        basis="each light's time and the Sun's brightness per second of exposure (filtered partial phases)")


# ============================================================================ report and files
def report(tool: str, stage: str, kind: str, title: str, findings: list[dict], groups: list[dict],
           session: dict, basis: str = "") -> dict:
    notable = [f for f in findings if f["kind"] != "dithered"]
    if notable:
        summary = f"{len(notable)} thing{'s' if len(notable) > 1 else ''} worth knowing, in time order."
    else:
        summary = {"night": "A steady night: nothing in the frames' numbers points to cloud, trailing, soft "
                            "stars or drift.",
                   "capture": "A steady capture: no cloud, lost frames, seeing change or drift worth noting.",
                   "eclipse": "Nothing in the frames' numbers points to cloud or gaps."}.get(kind, "Nothing found.")
    return clean({"format": FORMAT, "tool": tool, "stage": stage, "kind": kind, "title": title, "session": session,
                  "groups": groups, "findings": findings, "summary": summary, "basis": basis})


def markdown(rep: dict) -> str:
    """session_health.md: the report to read."""
    s = rep.get("session") or {}
    lines = [f"# Session health: {rep.get('title') or rep.get('kind')}", ""]
    if rep["kind"] == "night" and s.get("start"):
        lines.append(f"**Night:** {str(s['start'])[:16].replace('T', ' ')} to {str(s.get('end') or '')[11:16]} "
                     f"({duration(s.get('duration_s') or 0)}), {s.get('lights', 0) + s.get('rejected', 0)} lights, "
                     f"{s.get('rejected', 0)} rejected.")
    elif rep["kind"] == "capture":
        lines.append(f"**Capture:** {s.get('frames', 0)} frames over {duration(s.get('duration_s') or 0)}, the target "
                     f"found in {s.get('found', 0)}.")
    elif rep["kind"] == "eclipse" and s.get("start"):
        lines.append(f"**Session:** {str(s['start'])[:16].replace('T', ' ')} to {str(s.get('end') or '')[11:16]} "
                     f"({duration(s.get('duration_s') or 0)}), {s.get('frames', 0)} lights.")
    lines += ["", rep["summary"], ""]
    if rep["findings"]:
        lines += ["## Timeline", ""]
        for f in rep["findings"]:
            when = f.get("start", "")
            if f.get("end") and f.get("end") != when:
                when += f"–{f['end']}"
            grp = f" ({f['group']})" if f.get("group") and len(rep.get("groups") or []) > 1 else ""
            lines.append(f"- **{when}**{grp} {f['message']}" if when else f"- {f['message']}{grp}")
        lines.append("")
    if rep.get("groups"):
        lines += ["## The clear-sky level of each group", "",
                  "| group | frames | rejected | from | to | stars | star size (px) | elongation | sky |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for g in rep["groups"]:
            c = g.get("clear") or {}

            def v(k, fmt):
                return format(c[k], fmt) if c.get(k) is not None else "–"  # noqa: B023 (used in this iteration)
            lines.append(f"| {g['group']} | {g['frames']} | {g['rejected']} | {g['start']} | {g['end']} | "
                         f"{v('stars', '.0f')} | {v('fwhm_px', '.2f')} | {v('elongation', '.2f')} | {v('sky', '.4f')} |")
        lines.append("")
    lines += [f"From {rep.get('basis')}." if rep.get("basis") else "",
              "Rule-based (astrocore.health); it only reports: no result changes. The same findings are in "
              f"{FILE_JSON}.", ""]
    return "\n".join(lines)


def write(out_dir: Path, rep: dict) -> dict:
    """Write session_health.json and .md into out_dir; returns their paths (the outputs)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / FILE_JSON, rep)
    (out_dir / FILE_MD).write_text(markdown(rep), encoding="utf-8")
    return {"session_health": str(out_dir / FILE_MD), "session_health_json": str(out_dir / FILE_JSON)}


def log(rep: dict, reporter, prefix: str = "") -> None:
    """One info line for the log, with each finding (the readable output and AstroProc's log)."""
    if reporter is None:
        return
    f = rep.get("findings") or []
    reporter.info(f"{prefix}session health: {rep['summary']}" + (f" ({FILE_MD})" if f else ""))
    for x in f:
        when = x.get("start", "")
        if x.get("end") and x["end"] != when:
            when += f"-{x['end']}"
        grp = f" [{x['group']}]" if x.get("group") and len(rep.get("groups") or []) > 1 else ""
        reporter.info(f"  {when + ' ' if when else ''}{x['message']}{grp}")


def night(out: Path, tool: str, stage: str, reporter=None, title: str = "", settings: dict | None = None) -> dict:
    """Build, write and log a night's report (deepskyproc, cometproc). Never fails a run: on an
    error it logs a note and returns {}."""
    try:
        rep = night_report(out, tool, stage, title, settings)
        if not rep["session"].get("lights") and not rep["session"].get("rejected"):
            return {}
        paths = write(out, rep)
        log(rep, reporter, f"{title}: " if title else "")
        return {**rep, "outputs": paths}
    except Exception as e:  # noqa: BLE001 - a report must not stop processing
        if reporter is not None:
            reporter.info(f"session health not written ({type(e).__name__}: {e})")
        return {}
