"""Sun-fixed registration of totality frames.

Matrices are 3x3 homogeneous maps from REFERENCE coordinates to FRAME
coordinates (what cv2.findTransformECC estimates, and what cv2.warpAffine
needs with WARP_INVERSE_MAP to resample a frame onto the reference grid).

Registration images are exposure-independent: log brightness with the
large-scale glow removed (high-pass), so a 1/4000 s and a 1 s frame show the
same structure wherever both are properly exposed. Masks exclude the Moon (it
moves against the Sun), saturated pixels, noise and areas outside the image
circle.
"""
from __future__ import annotations

import math

import cv2
import numpy as np
from scipy import ndimage

from .imaging import disk_mask


def to3(m) -> np.ndarray:
    m = np.asarray(m, np.float64)
    return m if m.shape == (3, 3) else np.vstack([m, [0.0, 0.0, 1.0]])


def scale_matrix(s: float, o: float) -> np.ndarray:
    """Map from a coarse grid u to a fine grid x: x = s*u + o (both axes)."""
    return np.array([[s, 0, o], [0, s, o], [0, 0, 1]], np.float64)


def convert(m_coarse: np.ndarray, s: float, o: float) -> np.ndarray:
    t = scale_matrix(s, o)
    return t @ to3(m_coarse) @ np.linalg.inv(t)


def rotation_deg(m: np.ndarray) -> float:
    return math.degrees(math.atan2(m[1, 0], m[0, 0]))


def reg_image(lum: np.ndarray, valid: np.ndarray, moon: tuple | None, noise: float,
              s1: float = 1.5, s2: float = 10.0, moon_margin: float = 0.12,
              kind: str = "bandpass") -> tuple[np.ndarray, np.ndarray]:
    """Band-passed log brightness weighted by signal-to-noise, plus a validity mask.

    The Moon is NOT blanked here: blanking would create a sharp circular edge
    that moves with the Moon. Instead it is left out of the mask, and each pair
    of images is compared only where both masks are valid (shared, feathered).
    """
    floor = max(3 * noise, 1e-6)
    use = valid & (lum > 2 * noise)
    b = int(2 * s2)                      # frame borders: content shifts in and out there
    use[:b, :] = use[-b:, :] = False
    use[:, :b] = use[:, -b:] = False
    if moon is not None:
        use &= ~disk_mask(lum.shape, moon[0], moon[1], moon[2] * (1 + 0.5 * moon_margin))
    w = use.astype(np.float32)

    def nconv(x, sigma):
        # normalised convolution: excluded pixels (Moon, saturated, invalid)
        # do not leak into their neighbours, so their edges create no features
        num = ndimage.gaussian_filter(x * w, sigma)
        den = ndimage.gaussian_filter(w, sigma)
        return num / np.maximum(den, 1e-3), den

    lg = np.log(np.maximum(lum, floor))
    sm1, d1 = nconv(lg, s1)
    sm2, d2 = nconv(lg, s2)
    if kind == "log":
        # log brightness itself: exposure only adds a constant, which ECC's
        # zero-mean normalised correlation ignores, and the corona's radial
        # gradient constrains position in every direction
        bp = sm1
        snr_w = np.ones_like(lum)
    else:
        bp = sm1 - sm2
        snr_w = np.clip(lum / (30 * noise + 1e-12), 0, 1)
    # keep away from excluded regions by about the filter width, where
    # one-sided smoothing distorts the band-pass
    mask = ndimage.binary_erosion(use, iterations=int(round(0.6 * s2))) & (lum > (10 if kind == "log" else 5) * noise)
    if moon is not None:
        mask &= ~disk_mask(lum.shape, moon[0], moon[1], moon[2] * (1 + moon_margin))
    img = (bp * snr_w).astype(np.float32)
    if mask.any():
        img = np.where(mask, img - float(np.mean(img[mask])), 0.0).astype(np.float32)
    s = float(np.std(img[mask])) if mask.any() else 1.0
    return img / (s or 1.0), mask.astype(np.uint8)


def _warp_mask(mask: np.ndarray, m: np.ndarray, shape) -> np.ndarray:
    return cv2.warpAffine(mask.astype(np.uint8), to3(m)[:2].astype(np.float32), (shape[1], shape[0]),
                          flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP, borderValue=0)


def _feather(mask: np.ndarray, sigma: float = 4.0) -> np.ndarray:
    return ndimage.gaussian_filter(mask.astype(np.float32), sigma)


def phase_shift(ref: np.ndarray, img: np.ndarray, weight: np.ndarray) -> tuple[np.ndarray, float]:
    win = cv2.createHanningWindow((ref.shape[1], ref.shape[0]), cv2.CV_32F) * weight.astype(np.float32)
    (dx, dy), resp = cv2.phaseCorrelate(ref.astype(np.float32), img.astype(np.float32), win)
    return np.array([[1, 0, dx], [0, 1, dy], [0, 0, 1]], np.float64), float(resp)


def _down(img: np.ndarray, mask: np.ndarray, f: int) -> tuple[np.ndarray, np.ndarray]:
    if f == 1:
        return img, mask
    h, w = (img.shape[0] // f) * f, (img.shape[1] // f) * f
    im = img[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3)).astype(np.float32)
    mk = (mask[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3)) > 0.5).astype(np.uint8)
    return im, mk


def _ecc(r_img, r_mask, i_img, i_mask, init, iterations, gauss):
    mask = (r_mask > 0) & (_warp_mask(i_mask, init, r_img.shape) > 0)
    if mask.sum() < 200:
        return None, float("nan"), int(mask.sum())
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, iterations, 1e-6)
    try:
        cc, w = cv2.findTransformECC(r_img, i_img, to3(init)[:2].astype(np.float32), cv2.MOTION_EUCLIDEAN,
                                     crit, mask.astype(np.uint8), gauss)
        return to3(w), float(cc), int(mask.sum())
    except cv2.error:
        return None, float("nan"), int(mask.sum())


def align_pair(ref: tuple[np.ndarray, np.ndarray], img: tuple[np.ndarray, np.ndarray],
               init: np.ndarray | None = None, levels: tuple = (4, 2, 1), iterations: int = 200) -> dict:
    """Euclidean transform (shift + rotation) mapping ref coords -> img coords.

    Coarse-to-fine ECC inside the shared mask. At the coarsest level the
    expected drift is only a few pixels, so ECC can start from no shift (or
    `init`). Phase correlation is a fallback when the coarse level fails.
    """
    m = to3(init) if init is not None else np.eye(3)
    method, cc, npx = "ecc", float("nan"), 0
    prev_f = None
    for f in levels:
        if prev_f is not None:
            m = convert(m, prev_f / f, (prev_f / f - 1) / 2)       # previous level -> this level
        else:
            m = convert(m, 1.0 / f, (1.0 / f - 1) / 2)             # full -> coarse
        r_img, r_mask = _down(*ref, f)
        i_img, i_mask = _down(*img, f)
        w, cc, npx = _ecc(r_img, r_mask, i_img, i_mask, m, iterations, 5 if f == 1 else 3)
        if w is None and prev_f is None:                           # coarse failure: try phase start
            common = (r_mask > 0) & (i_mask > 0)
            if common.sum() > 200:
                p, _ = phase_shift(r_img, i_img, _feather(common, 2.0))
                w, cc, npx = _ecc(r_img, r_mask, i_img, i_mask, p, iterations, 3)
                method = "phase+ecc"
        if w is not None:
            m = w
        elif prev_f is not None:
            method = f"ecc (stopped at 1/{prev_f} scale)"
            m = convert(m, 1.0, 0.0)
        prev_f = f
    if prev_f != 1:
        m = convert(m, prev_f, (prev_f - 1) / 2)
    return {"m": m, "cc": cc, "method": method if np.isfinite(cc) else "failed", "pixels": npx}


def chain_runs(order: list, ref_run, link) -> tuple[dict, dict]:
    """Global maps for each run's reference frame by linking exposure neighbours.

    order: run keys sorted by effective exposure. link(a, b) returns align_pair
    result for run-ref a (reference side) -> run-ref b. Returns
    ({run: M(global ref -> run ref)}, {run: link info}).
    """
    g = {ref_run: np.eye(3)}
    info = {ref_run: {"linked_to": None, "cc": 1.0, "method": "reference"}}
    i0 = order.index(ref_run)
    for direction in (1, -1):
        prev = ref_run
        i = i0 + direction
        while 0 <= i < len(order):
            k = order[i]
            res = link(prev, k)
            g[k] = res["m"] @ g[prev]
            info[k] = {"linked_to": prev, "cc": res["cc"], "method": res["method"],
                       "shift_px": [float(res["m"][0, 2]), float(res["m"][1, 2])],
                       "rotation_deg": rotation_deg(res["m"])}
            prev = k
            i += direction
    return g, info


# --------------------------------------------------------------------------- full solution

def _robust_line(t: np.ndarray, y: np.ndarray, iters: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """Huber-weighted straight-line fit y = a + b t; returns (coef, residuals)."""
    w = np.ones_like(t)
    a = np.column_stack([np.ones_like(t), t])
    coef = np.zeros(2)
    for _ in range(iters):
        coef, *_ = np.linalg.lstsq(a * w[:, None], y * w, rcond=None)
        res = y - a @ coef
        s = 1.4826 * np.median(np.abs(res)) + 1e-9
        w = np.sqrt(np.minimum(1.0, 1.5 * s / np.maximum(np.abs(res), 1e-12)))
    return coef, y - a @ coef


def _moon_based(theta_deg: float, p_global: np.ndarray, c_frame: np.ndarray) -> np.ndarray:
    """Rotation theta, translated so the predicted Moon lands on the measured one."""
    th = math.radians(theta_deg)
    m = np.array([[math.cos(th), -math.sin(th), 0], [math.sin(th), math.cos(th), 0], [0, 0, 1]])
    p = m @ np.array([p_global[0], p_global[1], 1.0])
    m[0, 2], m[1, 2] = c_frame[0] - p[0], c_frame[1] - p[1]
    return m


def solve(frames: list[dict], min_cc: float = 0.5, moon_tol: float = 1.5, log=None) -> dict:
    """Align all totality frames to one Sun-fixed reference (work-grid coords).

    frames: dicts with keys id, run, t (s), t_eff, reg (img, mask), moon
            ({ok, cx, cy, r}). Returns {"maps": {id: 3x3 ref->frame},
            "method": {id: str}, "moon_track": (p0, v, t_mid), "rot_track":
            (theta0, rate), "ref": id, "report": {...}}.
    """
    say = log or (lambda *_: None)
    runs: dict = {}
    for f in frames:
        runs.setdefault(f["run"], []).append(f)
    for fs in runs.values():
        fs.sort(key=lambda f: f["t"])
    run_ref = {k: fs[len(fs) // 2] for k, fs in runs.items()}
    area = {k: float(np.median([f["reg"][1].sum() for f in fs])) for k, fs in runs.items()}
    order = sorted(runs, key=lambda k: runs[k][0]["t_eff"])
    ref_run = max(order, key=lambda k: area[k])
    ref_id = run_ref[ref_run]["id"]
    maps, method, cc_of = {}, {}, {}

    # 1) within runs
    within = {}
    for k, fs in runs.items():
        r = run_ref[k]
        for f in fs:
            if f is r:
                within[f["id"]] = (np.eye(3), 1.0)
                continue
            res = align_pair(r["reg"], f["reg"])
            within[f["id"]] = (res["m"], res["cc"])

    # 2) runs linked to exposure neighbours
    def link(a, b):
        return align_pair(run_ref[a]["reg"], run_ref[b]["reg"])

    g, link_info = chain_runs(order, ref_run, link)
    for k, fs in runs.items():
        for f in fs:
            w, cc = within[f["id"]]
            maps[f["id"]] = w @ g[k]
            ok_link = np.isfinite(link_info[k]["cc"]) and link_info[k]["cc"] >= min_cc
            method[f["id"]] = "ecc" if (np.isfinite(cc) and cc >= min_cc and ok_link) else "pending"
            cc_of[f["id"]] = cc

    # 3) Moon and rotation tracks from trusted frames
    byid = {f["id"]: f for f in frames}

    def tracks(ids):
        ts, px, py, th = [], [], [], []
        for i in ids:
            f = byid[i]
            if not f["moon"]["ok"]:
                continue
            gm = np.linalg.inv(maps[i]) @ np.array([f["moon"]["cx"], f["moon"]["cy"], 1.0])
            ts.append(f["t"]); px.append(gm[0]); py.append(gm[1]); th.append(rotation_deg(maps[i]))
        return [np.array(v, float) for v in (ts, px, py, th)]

    trusted = [i for i, m in method.items() if m == "ecc"]
    ts, px, py, th = tracks(trusted)
    if len(ts) < 4:
        say("too few well-aligned frames to fit the Moon's track; using direct alignment only")
        return {"maps": maps, "method": method, "ref": ref_id, "moon_track": None, "rot_track": None,
                "report": {"link_info": link_info, "trusted": len(ts)}}
    t_mid = float(np.median(ts))
    cx, rx = _robust_line(ts - t_mid, px)
    cy, ry = _robust_line(ts - t_mid, py)
    ct, _ = _robust_line(ts - t_mid, th)

    # 4) check every frame against the Moon's predicted position
    resid = {}
    for f in frames:
        i = f["id"]
        if not f["moon"]["ok"]:
            if method[i] == "pending":
                method[i] = "unaligned"
            continue
        dt = f["t"] - t_mid
        p = np.array([cx[0] + cx[1] * dt, cy[0] + cy[1] * dt])
        c = np.array([f["moon"]["cx"], f["moon"]["cy"]])
        pred = maps[i] @ np.array([p[0], p[1], 1.0])
        resid[i] = float(np.hypot(*(pred[:2] - c)))
        if method[i] != "ecc" or resid[i] > moon_tol:
            maps[i] = _moon_based(ct[0] + ct[1] * dt, p, c)
            method[i] = "moon"
    # 5) frames with no usable Moon (e.g. overexposed even inside the Moon by
    #    scattered skylight): place them by the mount's drift, interpolated in
    #    time from the aligned frames, then try to refine each such run against
    #    the nearest aligned exposure
    placed = [i for i, m_ in method.items() if m_ in ("ecc", "moon")]
    time_info = {}
    if placed and any(m_ in ("unaligned", "pending") for m_ in method.values()):
        ts_p = np.array([byid[i]["t"] for i in placed])
        o = np.argsort(ts_p)
        ts_p = ts_p[o]
        tx_p = np.array([maps[placed[j]][0, 2] for j in o])
        ty_p = np.array([maps[placed[j]][1, 2] for j in o])
        th_p = np.array([rotation_deg(maps[placed[j]]) for j in o])

        def interp_map(t):
            th = math.radians(float(np.interp(t, ts_p, th_p)))
            return np.array([[math.cos(th), -math.sin(th), float(np.interp(t, ts_p, tx_p))],
                             [math.sin(th), math.cos(th), float(np.interp(t, ts_p, ty_p))], [0, 0, 1]])

        for k, fs in runs.items():
            todo = [f for f in fs if method[f["id"]] in ("unaligned", "pending")]
            if not todo:
                continue
            r = run_ref[k]
            if method[r["id"]] in ("ecc", "moon"):
                m_ref, how = maps[r["id"]], "within-run"
            else:
                m_ref, how = interp_map(r["t"]), "time"
                aligned_runs = [j for j in order if j != k and method[run_ref[j]["id"]] in ("ecc", "moon")]
                if aligned_runs:
                    j = min(aligned_runs, key=lambda j: abs(math.log(run_ref[j]["t_eff"] / r["t_eff"])))
                    mj = maps[run_ref[j]["id"]]
                    res = align_pair(run_ref[j]["reg"], r["reg"], init=m_ref @ np.linalg.inv(mj))
                    cand = res["m"] @ mj
                    moved = float(np.hypot(cand[0, 2] - m_ref[0, 2], cand[1, 2] - m_ref[1, 2]))
                    if np.isfinite(res["cc"]) and res["cc"] >= 0.3 and moved < 6.0:
                        m_ref, how = cand, "time+ecc"
                    time_info[str(k)] = {"refined_against": str(j), "cc": (float(res["cc"]) if np.isfinite(res["cc"]) else None), "moved_px": moved,
                                         "accepted": how == "time+ecc"}
            for f in todo:
                w, cc = within[f["id"]]
                if f is r:
                    maps[f["id"]] = m_ref
                elif np.isfinite(cc) and cc >= min_cc:
                    maps[f["id"]] = w @ m_ref
                else:
                    maps[f["id"]] = interp_map(f["t"])
                method[f["id"]] = how if how != "within-run" else "moon+within"
    counts = {m: sum(v == m for v in method.values()) for m in set(method.values())}
    rep = {"ref_run": str(ref_run), "ref_frame": ref_id, "methods": counts, "time_placed_runs": time_info,
           "moon_velocity_px_s": [float(cx[1]), float(cy[1])],
           "moon_track_rms_px": float(np.sqrt(np.mean(np.r_[rx, ry] ** 2))),
           "rotation_rate_deg_s": float(ct[1]), "rotation_at_mid_deg": float(ct[0]),
           "residual_px_median": float(np.median(list(resid.values()))) if resid else None,
           "link_info": {str(k): v for k, v in link_info.items()}}
    return {"maps": maps, "method": method, "ref": ref_id, "moon_track": (cx.tolist(), cy.tolist(), t_mid),
            "rot_track": ct.tolist(), "moon_resid": resid, "cc": cc_of, "report": rep}
