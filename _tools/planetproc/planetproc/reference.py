"""References: hand-processed results the automatic finish is steered by.

A reference is made from one or more pairs of an unsharpened stack and the picture someone made of it
by hand (AutoStakkert + RegiStax, say). `planetproc fit STACK RESULT --planet NAME` measures a pair:

* **the parameters** of planetproc's own finish (post.py: sharpening strength and cut-off, colour
  strength, black point) that reproduce the hand-made picture best, found by regression on the
  pixels (a bounded search that minimises the difference between the two pictures);
* **the look** of the hand-made picture in numbers that do not depend on the capture (look.py:
  fine-to-coarse contrast and belt contrast, in disc units), its colour (the disc's median R:G:B)
  and its brightness.

Several pairs are averaged. Finishing a capture of the reference's planet then starts from the
reference's parameters and moves them, per capture, towards the values with which *that* stack reaches
the reference's look (post.adapt_to_reference). Other planets get the reference's parameters as they
are: their belts and markings differ, so the look's numbers do not carry over.

A reference is a small JSON file (`post.reference` names it); BUILTIN holds the ones shipped with
planetproc.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

# Built-in references, one per planet. Jupiter: four hand-processed AutoStakkert + RegiStax 6 results (a 90 mm
# Maksutov and a ZWO ASI224MC), made with `planetproc fit` on each stack and its result.
BUILTIN: dict[str, dict] = {"jupiter": {'name': 'AutoStakkert + RegiStax 6 by hand: 90 mm Maksutov, ZWO ASI224MC',
 'planet': 'Jupiter',
 'made_with': 'planetproc 0.7.0',
 'params': {'strength': 1.5535,
            'cut': 0.7875,
            'chroma_strength': 1.7501,
            'chroma_cut': 0.6825,
            'black': 0.2437,
            'brightness': 0.6216},
 'targets': {'coarse': 0.06321, 'detail': 0.77587, 'fine': 0.55352, 'grain': 0.18},
 'wb_target': [1.019, 1.0, 0.922],
 'pairs': [{'stack': 'jupiter_1.png',
            'result': 'jupiter_1_result.png',
            'sigma_px': 5.13,
            'disc_px': 90.0,
            'params': {'strength': 2.6,
                       'cut': 0.54,
                       'chroma_strength': 2.8567,
                       'chroma_cut': 0.468,
                       'black': 0.325,
                       'brightness': 0.5447},
            'look': {'coarse': 0.07274, 'detail': 0.81379, 'fine': 0.51279},
            'wb_target': [0.984, 1.0, 0.928],
            'difference': 0.2795,
            'difference_unfitted': 0.4507,
            'at_limit': []},
           {'stack': 'jupiter_2.png',
            'result': 'jupiter_2_result.png',
            'sigma_px': 4.79,
            'disc_px': 64.0,
            'params': {'strength': 1.1462,
                       'cut': 0.99,
                       'chroma_strength': 1.1395,
                       'chroma_cut': 0.858,
                       'black': 0.2,
                       'brightness': 0.612},
            'look': {'coarse': 0.06093, 'detail': 0.78331, 'fine': 0.58496},
            'wb_target': [1.04, 1.0, 0.843],
            'difference': 0.2688,
            'difference_unfitted': 0.308,
            'at_limit': []},
           {'stack': 'jupiter_3.png',
            'result': 'jupiter_3_result.png',
            'sigma_px': 4.88,
            'disc_px': 63.0,
            'params': {'strength': 1.0,
                       'cut': 0.99,
                       'chroma_strength': 1.2143,
                       'chroma_cut': 0.858,
                       'black': 0.35,
                       'brightness': 0.6489},
            'look': {'coarse': 0.06967, 'detail': 0.7852, 'fine': 0.54515},
            'wb_target': [1.009, 1.0, 0.952],
            'difference': 0.2418,
            'difference_unfitted': 0.2884,
            'at_limit': []},
           {'stack': 'jupiter_4.png',
            'result': 'jupiter_4_result.png',
            'sigma_px': 5.51,
            'disc_px': 135.0,
            'params': {'strength': 1.9542,
                       'cut': 0.63,
                       'chroma_strength': 2.373,
                       'chroma_cut': 0.546,
                       'black': 0.1,
                       'brightness': 0.6808},
            'look': {'coarse': 0.0517, 'detail': 0.72399, 'fine': 0.57405},
            'wb_target': [1.042, 1.0, 0.967],
            'difference': 0.166,
            'difference_unfitted': 0.2467,
            'at_limit': []}]},
 # Saturn: a hand-processed AutoStakkert + RegiStax 6 result of a phone video through the same telescope,
 # made with `planetproc fit --lossy`. One pair, from a lossy source:
 # phone and other compressed captures use it as it is (no quarter-strength rule, see post.py).
 "saturn": {'name': 'AutoStakkert + RegiStax 6 by hand: 90 mm Maksutov, phone through the eyepiece',
  'planet': 'Saturn',
  'made_with': 'planetproc 0.8.2',
  'params': {'strength': 0.8187,
             'cut': 0.69,
             'chroma_strength': 0.9942,
             'chroma_cut': 0.598,
             'black': 0.45,
             'brightness': 0.4818},
  'targets': {'coarse': 0.06053, 'detail': 0.97216, 'fine': 0.88298, 'grain': 0.54361},
  'wb_target': [1.202, 1.0, 0.768],
  'pairs': [{'stack': 'saturn_1.png',
             'result': 'saturn_1_result.png',
             'sigma_px': 3.39,
             'disc_px': 87.0,
             'params': {'strength': 0.8187,
                        'cut': 0.69,
                        'chroma_strength': 0.9942,
                        'chroma_cut': 0.598,
                        'black': 0.45,
                        'brightness': 0.4818},
             'look': {'coarse': 0.06053, 'detail': 0.97216, 'fine': 0.88298, 'grain': 0.54361},
             'look_of_fit': {'coarse': 0.06015,
                             'detail': 1.01146,
                             'fine': 0.92454,
                             'grain': 0.57334},
             'wb_target': [1.202, 1.0, 0.768],
             'difference': 0.1038,
             'difference_unfitted': 0.2394,
             'at_limit': [],
             'offset_px': [0.01, -0.27],
             'lossy': True}],
  'lossy': True}}

PARAM_KEYS = ("strength", "cut", "chroma_strength", "chroma_cut", "black", "brightness")
# the search's limits: (low, high) per fitted parameter
BOUNDS = {"strength": (0.3, 5.0), "cut": (0.5, 1.2), "chroma_ratio": (0.4, 3.0), "black": (0.0, 0.45)}


def resolve(spec, planet):
    """(reference or None, whether it was made for `planet`). spec: 'auto' (the built-in reference
    of the planet; without one, Jupiter's parameters), 'none', or a reference file."""
    spec = "auto" if spec in (None, "") else str(spec)
    name = (planet or "").strip().lower()
    if spec.lower() == "none":
        return None, False
    if spec.lower() == "auto":
        if name in BUILTIN:
            return BUILTIN[name], True
        if BUILTIN:
            return next(iter(BUILTIN.values())), False
        return None, False
    ref = load(spec)
    return ref, str(ref.get("planet", "")).strip().lower() == name and bool(name)


def load(path) -> dict:
    p = Path(path)
    try:
        ref = json.loads(p.read_text(encoding="utf-8"))
    except OSError as e:
        raise ValueError(f"reference file {p}: {e.strerror or e}") from None
    except ValueError as e:
        raise ValueError(f"reference file {p} is not valid JSON: {e}") from None
    if not isinstance(ref, dict) or not isinstance(ref.get("params"), dict):
        raise ValueError(f"reference file {p} has no 'params' (make one with: planetproc fit STACK RESULT)")
    missing = [k for k in PARAM_KEYS if k not in ref["params"]]
    if missing:
        raise ValueError(f"reference file {p}: 'params' lacks {', '.join(missing)}")
    return ref


def save(ref: dict, path) -> None:
    Path(path).write_text(json.dumps(ref, indent=2) + "\n", encoding="utf-8")


def combine(pairs: list[dict], planet: str, name: str, version: str) -> dict:
    """One reference from its pairs: strengths and the look's numbers are averaged as ratios
    (geometric mean), the rest plainly."""
    def gmean(vals):
        return float(np.exp(np.mean(np.log(np.maximum(vals, 1e-9)))))
    par = {}
    for k in PARAM_KEYS:
        vals = [p["params"][k] for p in pairs]
        par[k] = round(gmean(vals) if k in ("strength", "chroma_strength") else float(np.mean(vals)), 4)
    targets = {}
    for k in ("coarse", "detail", "fine", "grain"):
        vals = [p["look"][k] for p in pairs if p.get("look") and p["look"].get(k)]
        if vals:
            targets[k] = round(gmean(vals), 5)
    wb = [p["wb_target"] for p in pairs if p.get("wb_target")]
    lossy = [bool(p.get("lossy")) for p in pairs]
    return {"name": name, "planet": planet, "made_with": f"planetproc {version}",
            "lossy": all(lossy) if lossy else False,
            "params": par, "targets": targets,
            "wb_target": [round(float(x), 3) for x in np.mean(wb, axis=0)] if wb else None,
            "pairs": pairs}


# ---------------------------------------------------------------------------------------- one pair
def _read(path):
    from astrocore.lucky import sources
    img = sources._imread(str(path))
    if img is None:
        raise ValueError(f"cannot read {path}")
    a = img.astype(np.float32) / (65535.0 if img.dtype == np.uint16 else 255.0)
    if a.ndim == 3 and a.shape[2] == 4:
        a = a[..., :3]
    return a


def _bandpass(lum):
    return (cv2.GaussianBlur(lum, (0, 0), 2.0) - cv2.GaussianBlur(lum, (0, 0), 6.0)).astype(np.float32)


def align_result(stack, result):
    """The hand-made picture in the stack's frame: (picture, valid mask). It may be a crop of the
    stack's frame and shifted by a fraction of a pixel, but must have the stack's scale and
    orientation (not resized, rotated or mirrored)."""
    from astrocore.lucky.imgutil import to_lum
    if (stack.ndim == 3) != (result.ndim == 3):
        result = np.dstack([result] * 3) if stack.ndim == 3 else to_lum(result)
    sl, rl = to_lum(stack), to_lum(result)
    h, w = sl.shape
    rh, rw = rl.shape
    if rh > h or rw > w:
        raise ValueError(f"the result ({rw}x{rh}) is larger than the stack ({w}x{h}): it has been resized; "
                         f"a reference needs the result at the stack's own scale")
    x0 = y0 = 0
    if (rh, rw) != (h, w):
        # a crop: find where it sits. Sharpening changes the fine detail, not the smoothed outline
        res = cv2.matchTemplate(cv2.GaussianBlur(sl, (0, 0), 3.0), cv2.GaussianBlur(rl, (0, 0), 3.0),
                                cv2.TM_CCOEFF_NORMED)
        _, score, _, (x0, y0) = cv2.minMaxLoc(res)
        if score < 0.9:
            raise ValueError(f"the result does not match the stack (best match {score:.2f}): is it this stack's, "
                             f"at the same scale and orientation?")
    full = np.zeros_like(stack, dtype=np.float32)
    full[y0:y0 + rh, x0:x0 + rw] = result
    valid = np.zeros((h, w), bool)
    valid[y0:y0 + rh, x0:x0 + rw] = True
    (dx, dy), _ = cv2.phaseCorrelate(_bandpass(sl) * valid, _bandpass(to_lum(full)) * valid)
    if abs(dx) > 3 or abs(dy) > 3:
        raise ValueError(f"the result is shifted by ({dx:.1f}, {dy:.1f}) px against the stack: is it this stack's?")
    m = np.float32([[1, 0, -dx], [0, 1, -dy]])
    full = cv2.warpAffine(full, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return full, valid, (float(dx + x0), float(dy + y0))


def _difference(ours, theirs, where):
    """rms difference of two pictures over `where`, after matching their middle brightness, as a share
    of the hand-made picture's own contrast there."""
    from astrocore.lucky.imgutil import to_lum
    k = float(np.median(to_lum(theirs)[where])) / max(float(np.median(to_lum(ours)[where])), 1e-6)
    d = (k * ours - theirs)[where]
    return float(np.sqrt(np.mean(d ** 2)) / max(float(np.std(theirs[where])), 1e-6))


def fit_pair(stack_path, result_path, planet, cfg, log=print) -> dict:
    """Measure one pair (see the module text). Returns the pair's record for combine()."""
    from . import look, post
    from .config import planet_profile
    from .detect import disc_mask
    from astrocore.lucky.imgutil import to_lum
    stack, result = _read(stack_path), _read(result_path)
    result, valid, offset = align_result(stack, result)
    color = stack.ndim == 3
    # work on the planet's box only (faster; the sky holds nothing to fit)
    mask = disc_mask(to_lum(stack), rel=0.12, dilate=0)
    ys, xs = np.nonzero(mask)
    if len(xs) < 200:
        raise ValueError("no planet found in the stack")
    pad = int(0.3 * max(np.ptp(xs), np.ptp(ys))) + 16
    y0, y1 = max(0, ys.min() - pad), min(stack.shape[0], ys.max() + pad + 1)
    x0, x1 = max(0, xs.min() - pad), min(stack.shape[1], xs.max() + pad + 1)
    stack, result, valid = stack[y0:y1, x0:x1], result[y0:y1, x0:x1], valid[y0:y1, x0:x1]
    # the stack's geometry, as process() will see it
    lum = to_lum(stack)
    mask = disc_mask(lum, rel=0.12, dilate=0)
    bgm = cv2.dilate(mask, np.ones((9, 9), np.uint8)) == 0
    geo = post.geometry(lum - (float(np.median(lum[bgm])) if bgm.sum() > 100 else 0.0), mask)
    inner = geo["inner"] & valid
    where = geo["look"] & valid
    if inner.sum() < 200:
        raise ValueError("too little of the planet's disc is in the result")
    rl = to_lum(result)
    core = (cv2.erode(mask, np.ones((5, 5), np.uint8)) > 0) & valid
    wb = None
    if color:
        med = [float(np.median(result[..., c][core])) for c in range(3)]          # B, G, R
        wb = [round(med[2] / med[1], 3), 1.0, round(med[0] / med[1], 3)]
    brightness = float(np.median(rl[geo["deep"] & valid]))
    prof = dict(planet_profile(cfg, planet))
    base = {"cut": post.FIT["cut"], "chroma_cut": post.FIT["chroma_cut"], "brightness": brightness,
            "wb_target": wb}

    def finish(q):
        par = dict(base, strength=q["strength"], cut=q["cut"], black=q["black"],
                   chroma_strength=q["strength"] * q["chroma_ratio"],
                   chroma_cut=q["cut"] * post.FIT["chroma_cut"] / post.FIT["cut"])
        out, _ = post.process(stack, None, prof, cfg, 1.0, lambda *a: None, False, planet, par, True)
        return out, par

    def cost(q):
        return _difference(finish(q)[0], result, inner)
    # bounded pattern search: each parameter in turn, steps halved when nothing improves
    q = {"strength": post.FIT["strength"], "cut": post.FIT["cut"],
         "chroma_ratio": post.FIT["chroma_strength"] / post.FIT["strength"], "black": post.FIT["black"]}
    keys = ["strength", "black", "cut", "chroma_ratio"] if color else ["strength", "black", "cut"]
    step = {"strength": 0.4, "cut": 0.12, "chroma_ratio": 0.4, "black": 0.1}     # log steps but for black, cut
    start = cost(q)
    # a coarse grid first (strength x black point: the two that matter most), then refine from its best
    trials = [(start, dict(q))]
    for st in (1.0, 1.6, 2.6):
        for bl in (0.05, 0.2, 0.35):
            t = dict(q, strength=st, black=bl)
            trials.append((cost(t), t))
    best, q = min(trials, key=lambda x: x[0])
    n = len(trials)
    for _ in range(5):
        moved = False
        for kname in keys:
            for sign in (1, -1):
                t = dict(q)
                if kname in ("strength", "chroma_ratio"):
                    t[kname] = q[kname] * float(np.exp(sign * step[kname]))
                else:
                    t[kname] = q[kname] + sign * step[kname]
                t[kname] = float(np.clip(t[kname], *BOUNDS[kname]))
                if t[kname] == q[kname]:
                    continue
                c = cost(t)
                n += 1
                if c < best - 1e-4:
                    q, best, moved = t, c, True
                    break
        if not moved:
            step = {k2: v / 2 for k2, v in step.items()}
    out, par = finish(q)
    at_limit = [k2 for k2 in keys if q[k2] in BOUNDS[k2]]
    log(f"    {Path(result_path).name}: strength {q['strength']:.2f}, cut {q['cut']:.2f}, black point "
        f"{q['black']:.2f}, colour x{q['chroma_ratio']:.2f}; difference {best:.0%} of the result's contrast "
        f"(the unfitted look: {start:.0%}; {n} trials)")
    return {"stack": Path(stack_path).name, "result": Path(result_path).name,
            "sigma_px": round(geo["sigma"], 2), "disc_px": round(geo["diameter"], 1),
            "params": {k2: round(float(par[k2]), 4) for k2 in PARAM_KEYS},
            "look": {k2: round(v, 5) for k2, v in (look.metrics(rl, where, geo["diameter"]) or {}).items()},
            "look_of_fit": {k2: round(v, 5) for k2, v in
                            (look.metrics(to_lum(out), where, geo["diameter"]) or {}).items()},
            "wb_target": wb, "difference": round(best, 4), "difference_unfitted": round(start, 4),
            "at_limit": at_limit, "offset_px": [round(offset[0], 2), round(offset[1], 2)]}
