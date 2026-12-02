"""Mosaics: panels registered on their overlaps, brightness matched, seams blended.

For solarproc and lunarproc first (a full disc of the Sun or the Moon from close-up panels), and
meant for deep-sky mosaics later: nothing here knows about discs except check_disc.

A panel is one finished picture (a stacked video or burst, a single frame), mono (H, W) or colour
(H, W, 3), with an optional valid mask (where the panel has data) and weight map (how much to trust
each pixel, e.g. a stack's frame count). Which captures are the panels of one mosaic is the tools'
decision.

Steps (assemble runs them all; each is a function of its own):

find_pairs     every pair of panels registered on its high-passed detail at a coarse scale: a
               zero-padded correlation with no window (the overlap is at the panels' edges, where a
               window would take it away), the best few peaks checked by their normalised
               correlation on the overlap, then refined at full resolution (shift and rotation:
               Gauss-Newton on the overlap). A pair counts above min_overlap and min_ncc. Optional
               rough positions (hints) narrow the search, for repetitive texture.
solve_poses    every panel's angle and place from all pairs at once (weighted least squares, one
               panel fixed); each pair's misfit is kept, and a pair that disagrees with the rest is
               dropped; a panel joined to no other is left out, by name.
match_brightness
               a gain and an offset per panel and colour (and optionally a gradient), fitted on all
               overlaps at once with robust clipping, one panel fixed.
blend          feathered by the distance to each panel's edge, or multi-band (Laplacian pyramid,
               each pixel's own panel at the fine scales, a wide blend at the coarse ones), so a
               seam between panels of different sharpness or noise doesn't show.
seam_report    each overlap's brightness step before and after matching, flagged above seam_warn.
check_disc     fit_limb on the assembled picture against the radius the ephemeris and the image
               scale give (expected_radius_px).

Poses map a panel's pixel (x, y) to the mosaic: X = R(theta) (x, y) + (tx, ty).
Needs numpy and OpenCV.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from .lucky.align import highpass
from .lucky.imgutil import to_lum

COARSE_SIZE = 512          # px: the longest side of the panels for the pair search
PEAKS = 8                  # correlation peaks checked per pair
MIN_OVERLAP = 0.03         # share of the smaller panel's valid area
COMPRESS = 6.0            # the coarse search's detail squeezed beyond this many spreads
MIN_NCC = 0.3              # normalised correlation of the high-passed overlap
EDGE = 3                   # px kept off each panel's edge when sampling (interpolation)
SEAM_WARN = 0.01           # a seam step above this share of the mosaic's range is flagged
DISC_TOL = 0.02            # check_disc: radius against the expected


# ---------------------------------------------------------------------------------------------
# panels

def _as_panels(panels, masks, weights):
    out = []
    for k, p in enumerate(panels):
        img = np.asarray(p, np.float32)
        if img.ndim not in (2, 3):
            raise ValueError(f"panel {k}: an image (H, W) or (H, W, C) is needed")
        h, w = img.shape[:2]
        m = np.isfinite(img if img.ndim == 2 else img.sum(axis=2))
        if masks is not None and masks[k] is not None:
            mk = np.asarray(masks[k], bool)
            if mk.shape != (h, w):
                raise ValueError(f"panel {k}: the mask's shape {mk.shape} is not the panel's {(h, w)}")
            m &= mk
        img = np.where(m[..., None] if img.ndim == 3 else m, img, 0).astype(np.float32)
        wt = None
        if weights is not None and weights[k] is not None:
            wt = np.asarray(weights[k], np.float32)
            if wt.shape != (h, w):
                raise ValueError(f"panel {k}: the weight map's shape {wt.shape} is not the panel's {(h, w)}")
        out.append({"img": img, "mask": m, "weight": wt, "h": h, "w": w})
    chans = {1 if q["img"].ndim == 2 else q["img"].shape[2] for q in out}
    if len(chans) > 1:
        raise ValueError("the panels must all be mono or all have the same number of colours")
    return out


def _detail(lum, mask, sigma, blur=0.0, compress=None):
    """High-passed and scaled to unit robust spread, zero outside the mask (the edges of the mask
    don't make a step: the invalid part is filled with the valid median before the blur). blur:
    smoothed afterwards (a band-pass), so a small rotation or sharp stars don't break the match;
    compress: values beyond about this many spreads squeezed (asinh), so one bright star or a limb
    doesn't outweigh everything else."""
    lum = lum.astype(np.float32)
    if mask.any():
        med = float(np.median(lum[mask]))
        lum = np.where(mask, lum, med)
    d = highpass(lum, sigma)
    if blur:
        d = cv2.GaussianBlur(d, (0, 0), blur)
    d[~mask] = 0
    v = d[mask]
    s = float(1.4826 * np.median(np.abs(v - np.median(v)))) if v.size else 0.0
    d = d / (s + 1e-12) if s > 0 else d
    if compress:
        d = (compress * np.arcsinh(d / compress)).astype(np.float32)
    return d


def _rot(theta):
    c, s = math.cos(theta), math.sin(theta)
    return np.array([[c, -s], [s, c]])


# ---------------------------------------------------------------------------------------------
# pairs

def _peaks(cc, n, guard):
    """The n highest local maxima of cc, at least guard px apart (wrapped coordinates)."""
    c = cc.copy()
    out = []
    for _ in range(n):
        r, q = np.unravel_index(int(np.argmax(c)), c.shape)
        if not np.isfinite(c[r, q]) or c[r, q] <= 0:
            break
        out.append((int(r), int(q)))
        rows = np.arange(r - guard, r + guard + 1) % c.shape[0]
        cols = np.arange(q - guard, q + guard + 1) % c.shape[1]
        c[np.ix_(rows, cols)] = -np.inf
    return out


def _overlap_ncc(A, mA, B, mB, dy, dx):
    """Normalised correlation of A and B with B's pixel (x, y) at A's (x + dx, y + dy) (integers),
    on the pixels both cover. Returns (ncc, n_pixels)."""
    ha, wa = A.shape
    hb, wb = B.shape
    y0, y1 = max(0, dy), min(ha, hb + dy)
    x0, x1 = max(0, dx), min(wa, wb + dx)
    if y1 - y0 < 4 or x1 - x0 < 4:
        return -1.0, 0
    a = A[y0:y1, x0:x1]
    b = B[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    m = mA[y0:y1, x0:x1] & mB[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    n = int(m.sum())
    if n < 16:
        return -1.0, n
    a, b = a[m].astype(np.float64), b[m].astype(np.float64)
    a -= a.mean()
    b -= b.mean()
    den = math.sqrt(float((a * a).sum() * (b * b).sum())) + 1e-12
    return float((a * b).sum() / den), n


def _coarse_shift(A, mA, B, mB, min_px, hint=None, hint_tol=None, whiten=0.5):
    """B's place in A's frame (integer px at this scale): (dx, dy, ncc, n) or None."""
    ha, wa = A.shape
    hb, wb = B.shape
    H = cv2.getOptimalDFTSize(ha + hb)
    W = cv2.getOptimalDFTSize(wa + wb)
    pa = np.zeros((H, W), np.float32)
    pb = np.zeros((H, W), np.float32)
    pa[:ha, :wa] = A
    pb[:hb, :wb] = B
    X = np.fft.rfft2(pa) * np.conj(np.fft.rfft2(pb))
    X /= np.abs(X) ** whiten + 1e-12
    cc = np.fft.irfft2(X, s=(H, W)).astype(np.float32)
    # shifts that leave no overlap at all are impossible
    dys = np.arange(H)
    dys = np.where(dys > H // 2, dys - H, dys)
    dxs = np.arange(W)
    dxs = np.where(dxs > W // 2, dxs - W, dxs)
    ok = ((dys > -hb + 4) & (dys < ha - 4))[:, None] & ((dxs > -wb + 4) & (dxs < wa - 4))[None, :]
    if hint is not None:
        tol = hint_tol if hint_tol is not None else 0.25 * min(ha, wa, hb, wb)
        ok &= (np.hypot(dys[:, None] - hint[1], dxs[None, :] - hint[0]) <= tol)
    cc[~ok] = -np.inf
    best = None
    for r, q in _peaks(cc, PEAKS, guard=3):
        dy, dx = int(dys[r]), int(dxs[q])
        for ddy in (-1, 0, 1):                      # the peak's neighbours (whitening spreads it)
            for ddx in (-1, 0, 1):
                ncc, n = _overlap_ncc(A, mA, B, mB, dy + ddy, dx + ddx)
                if n >= min_px and (best is None or ncc > best[2]):
                    best = (dx + ddx, dy + ddy, ncc, n)
    return best


def _refine(A, mA, B, mB, theta, tx, ty, rotate=True, iters=30):
    """Gauss-Newton on the overlap: the pose of B in A's frame, x_A = R(theta) x_B + t, refined
    from a start within a few px. A and B are detail images (_detail). Returns (theta, tx, ty,
    ncc, n) or None (no overlap left)."""
    ha, wa = A.shape
    gy, gx = np.gradient(B.astype(np.float32))
    yy, xx = np.mgrid[0:ha, 0:wa].astype(np.float32)
    mBf = mB.astype(np.float32)
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (2 * EDGE + 1, 2 * EDGE + 1))
    mA_in = cv2.erode(mA.astype(np.uint8), k).astype(bool)
    last = None
    for _ in range(iters):
        # x_B = R(-theta) (x_A - t)
        c, s = math.cos(theta), math.sin(theta)
        u = (c * (xx - tx) + s * (yy - ty)).astype(np.float32)
        v = (-s * (xx - tx) + c * (yy - ty)).astype(np.float32)
        Bw = cv2.remap(B, u, v, cv2.INTER_LINEAR, borderValue=0)
        mw = cv2.remap(mBf, u, v, cv2.INTER_LINEAR, borderValue=0) > 0.999
        sel = mA_in & mw
        sel[[0, -1], :] = False
        sel[:, [0, -1]] = False
        n = int(sel.sum())
        if n < 64:
            return None
        Gx = cv2.remap(gx, u, v, cv2.INTER_LINEAR, borderValue=0)[sel].astype(np.float64)
        Gy = cv2.remap(gy, u, v, cv2.INTER_LINEAR, borderValue=0)[sel].astype(np.float64)
        a, b = A[sel].astype(np.float64), Bw[sel].astype(np.float64)
        g = float((a * b).sum() / ((b * b).sum() + 1e-12))
        e = a - g * b
        # d Bw / d(tx, ty, theta) through u, v
        du_dtx, du_dty = -c, -s
        dv_dtx, dv_dty = s, -c
        X, Y = xx[sel].astype(np.float64) - tx, yy[sel].astype(np.float64) - ty
        du_dth = -s * X + c * Y
        dv_dth = -c * X - s * Y
        J = [g * (Gx * du_dtx + Gy * dv_dtx), g * (Gx * du_dty + Gy * dv_dty)]
        if rotate:
            J.append(g * (Gx * du_dth + Gy * dv_dth))
        J = np.column_stack(J)
        step, *_ = np.linalg.lstsq(J, e, rcond=None)
        tx, ty = float(tx + step[0]), float(ty + step[1])
        if rotate:
            theta = float(theta + step[2])
        last = (a, b, n)
        if abs(step[0]) < 1e-3 and abs(step[1]) < 1e-3 and (not rotate or abs(step[2]) < 1e-6):
            break
    a, b, n = last
    a = a - a.mean()
    b = b - b.mean()
    ncc = float((a * b).sum() / (math.sqrt(float((a * a).sum() * (b * b).sum())) + 1e-12))
    return float(theta), float(tx), float(ty), ncc, n


def find_pairs(panels, masks=None, *, hints=None, hint_tol=None, rotate=True, min_overlap=MIN_OVERLAP,
               min_ncc=MIN_NCC, coarse_size=COARSE_SIZE, sigma=None, log=None):
    """Every overlapping pair of panels and B's pose in A's frame: a list of {"i", "j", "theta",
    "tx", "ty" (x_i = R(theta) x_j + t), "ncc", "overlap_px", "overlap_share"}. hints: rough
    (x, y) of each panel's top-left corner in one frame (px of the panels), or None for a panel
    with none; with them a pair is searched only near where its hints put it (hint_tol px)."""
    P = _as_panels(panels, masks, None) if not (panels and isinstance(panels[0], dict)) else panels
    n = len(P)
    big = max(max(p["h"], p["w"]) for p in P)
    s = min(1.0, coarse_size / big)
    sig_c = sigma * s if sigma else 3.0                # coarse detail scale (coarse px)
    sig_f = sigma if sigma else max(3.0, 3.0 / s * 0.5)
    coarse, fine = [], []
    for p in P:
        lum = to_lum(p["img"])
        hc, wc = max(8, round(p["h"] * s)), max(8, round(p["w"] * s))
        lc = cv2.resize(lum, (wc, hc), interpolation=cv2.INTER_AREA) if s < 1 else lum
        mc = cv2.resize(p["mask"].astype(np.uint8), (wc, hc), interpolation=cv2.INTER_NEAREST).astype(bool) \
            if s < 1 else p["mask"]
        coarse.append((_detail(lc, mc, sig_c, blur=1.5, compress=COMPRESS), mc))
        fine.append((_detail(cv2.GaussianBlur(lum, (0, 0), 1.0), p["mask"], sig_f), p["mask"]))
    pairs = []
    for i in range(n):
        for j in range(i + 1, n):
            A, mA = coarse[i]
            B, mB = coarse[j]
            min_px = min_overlap * min(mA.sum(), mB.sum())
            hint = None
            if hints is not None and hints[i] is not None and hints[j] is not None:
                hint = ((hints[j][0] - hints[i][0]) * s, (hints[j][1] - hints[i][1]) * s)
                # with hints, pairs the hints keep apart aren't searched
                tol = (hint_tol * s) if hint_tol else 0.25 * min(mA.shape + mB.shape)
                if not (-mB.shape[1] - tol < hint[0] < mA.shape[1] + tol
                        and -mB.shape[0] - tol < hint[1] < mA.shape[0] + tol):
                    continue
            c = _coarse_shift(A, mA, B, mB, max(16, min_px), hint=hint,
                              hint_tol=hint_tol * s if hint_tol else None)
            if c is None or c[2] < min_ncc:
                continue
            dx, dy = c[0] / s, c[1] / s
            r = _refine(fine[i][0], fine[i][1], fine[j][0], fine[j][1], 0.0, dx, dy, rotate=rotate)
            if r is None:
                continue
            theta, tx, ty, ncc, npx = r
            share = npx / max(1, min(int(P[i]["mask"].sum()), int(P[j]["mask"].sum())))
            if ncc < min_ncc or share < min_overlap or math.hypot(tx - dx, ty - dy) > 4.0 / s + 4:
                if log:
                    log(f"mosaic: panels {i} and {j}: no match (ncc {ncc:.2f}, overlap {share:.1%})")
                continue
            pairs.append({"i": i, "j": j, "theta": theta, "tx": tx, "ty": ty, "ncc": round(ncc, 4),
                          "overlap_px": int(npx), "overlap_share": round(share, 4)})
            if log:
                log(f"mosaic: panels {i} and {j} overlap {share:.1%} (ncc {ncc:.2f})")
    return pairs


# ---------------------------------------------------------------------------------------------
# poses

def _components(n, pairs):
    parent = list(range(n))

    def root(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for p in pairs:
        parent[root(p["i"])] = root(p["j"])
    groups = {}
    for k in range(n):
        groups.setdefault(root(k), []).append(k)
    return sorted(groups.values(), key=lambda g: (-len(g), g[0]))


def _solve(n, pairs, ref, rotate):
    idx = {}
    for p in pairs:
        for k in (p["i"], p["j"]):
            if k != ref and k not in idx:
                idx[k] = len(idx)
    m = len(idx)
    w = np.array([max(p["ncc"], 0.05) ** 2 * math.sqrt(p["overlap_px"]) for p in pairs])
    theta = np.zeros(n)
    if rotate and m:
        A = np.zeros((len(pairs), m))
        b = np.zeros(len(pairs))
        for r, p in enumerate(pairs):
            if p["j"] != ref:
                A[r, idx[p["j"]]] += 1
            if p["i"] != ref:
                A[r, idx[p["i"]]] -= 1
            b[r] = p["theta"]
        sol, *_ = np.linalg.lstsq(A * w[:, None], b * w, rcond=None)
        for k, c in idx.items():
            theta[k] = sol[c]
    t = np.zeros((n, 2))
    if m:
        A = np.zeros((2 * len(pairs), 2 * m))
        b = np.zeros(2 * len(pairs))
        for r, p in enumerate(pairs):
            tij = _rot(theta[p["i"]]) @ np.array([p["tx"], p["ty"]])
            for d in (0, 1):
                if p["j"] != ref:
                    A[2 * r + d, 2 * idx[p["j"]] + d] += 1
                if p["i"] != ref:
                    A[2 * r + d, 2 * idx[p["i"]] + d] -= 1
                b[2 * r + d] = tij[d]
        ww = np.repeat(w, 2)
        sol, *_ = np.linalg.lstsq(A * ww[:, None], b * ww, rcond=None)
        for k, c in idx.items():
            t[k] = sol[2 * c:2 * c + 2]
    res = []
    for p in pairs:
        tij = _rot(theta[p["i"]]) @ np.array([p["tx"], p["ty"]])
        d = t[p["j"]] - t[p["i"]] - tij
        res.append((float(math.hypot(*d)), float(abs(theta[p["j"]] - theta[p["i"]] - p["theta"]))))
    return theta, t, res


def solve_poses(n, pairs, *, rotate=True, max_misfit=1.5, log=None):
    """Every panel's pose in the mosaic from the pairs (find_pairs): the largest group of joined
    panels, its first panel fixed. A pair whose misfit is above max_misfit px and three times the
    median is dropped (while the group stays joined) and the poses solved again.

    Returns {"poses": [(theta, tx, ty) or None], "used": [panel indices], "left_out": [{"panel",
    "reason"}], "pairs": the pairs used, each with its "misfit_px" and "misfit_deg", "dropped": the
    pairs dropped, "rms_px"}."""
    pairs = [dict(p) for p in pairs]
    dropped = []
    while True:
        groups = _components(n, pairs)
        group = groups[0]
        gp = [p for p in pairs if p["i"] in group]
        ref = group[0]
        theta, t, res = _solve(n, gp, ref, rotate)
        if not gp:
            break
        mis = np.array([r[0] for r in res])
        worst = int(np.argmax(mis))
        if mis[worst] <= max(max_misfit, 3 * float(np.median(mis))) or len(gp) < 3:
            break
        trial = [p for p in pairs if p is not gp[worst]]
        if len(_components(n, trial)[0]) < len(group):
            break
        dropped.append(dict(gp[worst], misfit_px=round(float(mis[worst]), 3)))
        if log:
            log(f"mosaic: pair {gp[worst]['i']}-{gp[worst]['j']} disagrees with the others by "
                f"{mis[worst]:.1f} px: left out")
        pairs = trial
    for p, r in zip(gp, res, strict=True):
        p["misfit_px"], p["misfit_deg"] = round(r[0], 3), round(math.degrees(r[1]), 4)
    used = sorted(group)
    poses = [None] * n
    for k in used:
        poses[k] = (float(theta[k]), float(t[k][0]), float(t[k][1]))
    left = [{"panel": k, "reason": "overlaps no other panel" if not any(k in (p["i"], p["j"]) for p in pairs)
             else "joined only to panels outside the main group"} for k in range(n) if k not in group]
    for L in left:
        if log:
            log(f"mosaic: panel {L['panel']} {L['reason']}: left out")
    rms = float(np.sqrt(np.mean([r[0] ** 2 for r in res]))) if res else 0.0
    return {"poses": poses, "used": used, "left_out": left, "pairs": gp, "dropped": dropped,
            "rms_px": round(rms, 3), "reference": ref}


# ---------------------------------------------------------------------------------------------
# panels on the mosaic

def _corners(h, w, pose):
    th, tx, ty = pose
    R = _rot(th)
    c = np.array([[0, 0], [w - 1, 0], [0, h - 1], [w - 1, h - 1]], float)
    return c @ R.T + [tx, ty]


def _place(P, poses, used, align=1):
    """Each used panel warped onto the mosaic's grid in its own box: {"y0", "x0", "img", "mask",
    "feather", "weight"}, and the mosaic's (H, W) and origin (the offset added to the poses)."""
    pts = np.vstack([_corners(P[k]["h"], P[k]["w"], poses[k]) for k in used])
    ox, oy = -math.floor(pts[:, 0].min()), -math.floor(pts[:, 1].min())
    W = int(math.ceil(pts[:, 0].max() + ox)) + 1
    H = int(math.ceil(pts[:, 1].max() + oy)) + 1
    k3 = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    placed = {}
    for k in used:
        p = P[k]
        th, tx, ty = poses[k]
        c = _corners(p["h"], p["w"], poses[k]) + [ox, oy]
        x0 = max(0, int(math.floor(c[:, 0].min())) - 1)
        y0 = max(0, int(math.floor(c[:, 1].min())) - 1)
        x0 -= x0 % align
        y0 -= y0 % align
        x1 = min(W, int(math.ceil(c[:, 0].max())) + 2)
        y1 = min(H, int(math.ceil(c[:, 1].max())) + 2)
        bw, bh = x1 - x0, y1 - y0
        if align > 1:
            bw += (-bw) % align
            bh += (-bh) % align
        R = _rot(th)
        M = np.hstack([R, [[tx + ox - x0], [ty + oy - y0]]]).astype(np.float64)
        img = cv2.warpAffine(p["img"], M, (bw, bh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)
        msk = cv2.warpAffine(p["mask"].astype(np.float32), M, (bw, bh), flags=cv2.INTER_LINEAR) > 0.999
        msk = cv2.erode(msk.astype(np.uint8), k3).astype(bool)   # the cubic's edge ring
        dist = cv2.distanceTransform(np.pad(p["mask"].astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1]
        feather = cv2.warpAffine(dist, M, (bw, bh), flags=cv2.INTER_LINEAR)
        wt = cv2.warpAffine(p["weight"], M, (bw, bh), flags=cv2.INTER_LINEAR) if p["weight"] is not None else None
        img[~msk] = 0
        placed[k] = {"y0": y0, "x0": x0, "img": img, "mask": msk, "feather": np.where(msk, feather, 0),
                     "weight": wt}
    return placed, (H, W), (ox, oy)


def _overlap(a, b):
    """The common box of two placed panels: (slice in a, slice in b, mask of both) or None."""
    y0, x0 = max(a["y0"], b["y0"]), max(a["x0"], b["x0"])
    y1 = min(a["y0"] + a["mask"].shape[0], b["y0"] + b["mask"].shape[0])
    x1 = min(a["x0"] + a["mask"].shape[1], b["x0"] + b["mask"].shape[1])
    if y1 - y0 < 2 or x1 - x0 < 2:
        return None
    sa = (slice(y0 - a["y0"], y1 - a["y0"]), slice(x0 - a["x0"], x1 - a["x0"]))
    sb = (slice(y0 - b["y0"], y1 - b["y0"]), slice(x0 - b["x0"], x1 - b["x0"]))
    m = a["mask"][sa] & b["mask"][sb]
    if m.sum() < 16:
        return None
    return sa, sb, m, (y0, x0)


def _chan(img, c):
    return img if img.ndim == 2 else img[..., c]


# ---------------------------------------------------------------------------------------------
# brightness

def _samples(placed, shape, max_per_pair=4000, smooth=2.0, seed=0):
    """Overlap samples per pair: (i, j, values_i (N, C), values_j (N, C), u, v (mosaic coords
    scaled to about +-1))."""
    rng = np.random.default_rng(seed)
    H, W = shape
    S = 0.5 * max(H, W)
    keys = sorted(placed)
    out = []
    for ai, i in enumerate(keys):
        for j in keys[ai + 1:]:
            ov = _overlap(placed[i], placed[j])
            if ov is None:
                continue
            sa, sb, m, (y0, x0) = ov
            ys, xs = np.nonzero(m)
            if len(ys) > max_per_pair:
                pick = rng.choice(len(ys), max_per_pair, replace=False)
                ys, xs = ys[pick], xs[pick]
            vals = []
            for k, sl in ((i, sa), (j, sb)):
                img = placed[k]["img"][sl]
                # smoothed, so seeing and noise don't drown the step (only from inside the overlap)
                mf = m.astype(np.float32)
                ch = []
                for c in range(1 if img.ndim == 2 else img.shape[2]):
                    a = _chan(img, c).astype(np.float32)
                    num = cv2.GaussianBlur(a * mf, (0, 0), smooth)
                    den = cv2.GaussianBlur(mf, (0, 0), smooth)
                    ch.append((num / np.maximum(den, 1e-6))[ys, xs])
                vals.append(np.stack(ch, axis=1))
            u = (xs + x0 - W / 2) / S
            v = (ys + y0 - H / 2) / S
            out.append((i, j, vals[0], vals[1], u.astype(np.float64), v.astype(np.float64)))
    return out


def match_brightness(placed, shape, ref, *, model="gain_offset", saturation=None, ridge=1e-2, log=None):
    """A gain and offset per panel and colour (model "gain_offset"), plus a gradient ("gradient"),
    or nothing ("none"), fitted on every overlap at once so the panels agree; ref is kept as it is.
    Three robust passes (samples off by more than 4 MADs of their pair dropped: a moving cloud, a
    sunspot changed between panels). saturation: samples at or above it are not used.

    Returns {panel: {"gain": [per colour], "offset": [...], "grad_u": [...], "grad_v": [...]}}."""
    keys = sorted(placed)
    nc = 1 if placed[keys[0]]["img"].ndim == 2 else placed[keys[0]]["img"].shape[2]
    ident = {k: {"gain": [1.0] * nc, "offset": [0.0] * nc, "grad_u": [0.0] * nc, "grad_v": [0.0] * nc}
             for k in keys}
    if model == "none" or len(keys) < 2:
        return ident
    if model not in ("gain_offset", "gradient"):
        raise ValueError(f"brightness model {model!r}: gain_offset, gradient or none")
    S = _samples(placed, shape)
    if not S:
        return ident
    others = [k for k in keys if k != ref]
    col = {k: c for c, k in enumerate(others)}
    npar = 4 if model == "gradient" else 2
    out = {k: dict(ident[k]) for k in keys}
    for k in keys:
        out[k] = {q: list(v) for q, v in ident[k].items()}
    for c in range(nc):
        allv = np.concatenate([np.r_[s[2][:, c], s[3][:, c]] for s in S])
        scale = float(np.percentile(allv, 99.5) - np.percentile(allv, 0.5)) or 1.0
        keep = [np.ones(len(s[4]), bool) for s in S]
        for _ in range(3):
            rows, rhs, wts = [], [], []
            for (i, j, vi, vj, u, v), kp in zip(S, keep, strict=True):
                a, b = vi[:, c] / scale, vj[:, c] / scale
                ok = kp.copy()
                if saturation is not None:
                    ok &= (vi[:, c] < saturation) & (vj[:, c] < saturation)
                if ok.sum() < 8:
                    continue
                a, b, uu, vv = a[ok], b[ok], u[ok], v[ok]
                N = len(a)
                A = np.zeros((N, npar * len(others)))
                y = np.zeros(N)
                # g_i a + o_i (+ gu_i u + gv_i v) - (g_j b + o_j + ...) = 0
                for k, val, sign in ((i, a, 1.0), (j, b, -1.0)):
                    if k == ref:
                        y -= sign * val
                    else:
                        base = npar * col[k]
                        A[:, base] += sign * val
                        A[:, base + 1] += sign
                        if npar == 4:
                            A[:, base + 2] += sign * uu
                            A[:, base + 3] += sign * vv
                rows.append(A)
                rhs.append(y)
                wts.append(np.full(N, 1.0 / math.sqrt(N)))
            if not rows:
                break
            A = np.vstack(rows)
            y = np.concatenate(rhs)
            w = np.concatenate(wts)
            # ridge towards "unchanged" (gain 1, no offset or gradient): settles what the overlaps
            # can't (an overlap all at one level can't tell a gain from an offset)
            lam = ridge * math.sqrt(len(rows))       # each pair weighs about 1 in all
            prior = np.zeros(A.shape[1])
            prior[0::npar] = 1.0
            Ar = np.vstack([A * w[:, None], lam * np.eye(A.shape[1])])
            yr = np.r_[y * w, lam * prior]
            sol, *_ = np.linalg.lstsq(Ar, yr, rcond=None)
            # robust: each pair's own outliers out
            new_keep = []
            for (i, j, vi, vj, u, v), kp in zip(S, keep, strict=True):
                gi, oi, ui, wi = _params(sol, col, i, ref, npar)
                gj, oj, uj, wj = _params(sol, col, j, ref, npar)
                r = (gi * vi[:, c] / scale + oi + ui * u + wi * v) - (gj * vj[:, c] / scale + oj + uj * u + wj * v)
                med = np.median(r[kp]) if kp.any() else 0.0
                mad = 1.4826 * np.median(np.abs(r[kp] - med)) if kp.any() else 0.0
                new_keep.append(np.abs(r - med) <= max(4 * mad, 1e-4))
            keep = new_keep
        for k in others:
            g, o, gu, gv = _params(sol, col, k, ref, npar)
            out[k]["gain"][c] = float(g)
            out[k]["offset"][c] = float(o * scale)
            out[k]["grad_u"][c] = float(gu * scale)
            out[k]["grad_v"][c] = float(gv * scale)
    if log:
        for k in others:
            log(f"mosaic: panel {k} brightness x{np.mean(out[k]['gain']):.3f} "
                f"{np.mean(out[k]['offset']):+.4g}")
    return out


def _params(sol, col, k, ref, npar):
    if k == ref:
        return 1.0, 0.0, 0.0, 0.0
    b = npar * col[k]
    return (sol[b], sol[b + 1], sol[b + 2] if npar == 4 else 0.0, sol[b + 3] if npar == 4 else 0.0)


def _apply_brightness(placed, shape, bright):
    H, W = shape
    S = 0.5 * max(H, W)
    for k, p in placed.items():
        b = bright[k]
        h, w = p["mask"].shape
        u = ((np.arange(w) + p["x0"] - W / 2) / S)[None, :]
        v = ((np.arange(h) + p["y0"] - H / 2) / S)[:, None]
        img = p["img"]
        chans = []
        for c in range(1 if img.ndim == 2 else img.shape[2]):
            a = _chan(img, c) * b["gain"][c] + b["offset"][c] + b["grad_u"][c] * u + b["grad_v"][c] * v
            chans.append(np.where(p["mask"], a, 0).astype(np.float32))
        p["img"] = chans[0] if img.ndim == 2 else np.stack(chans, axis=2)


def seam_report(placed, shape, *, warn=SEAM_WARN, scale=None):
    """Each overlap's brightness step: the median difference of the two panels there (smoothed) as
    a share of the mosaic's range (scale; by default the 0.5-99.5 % range of the overlaps), and its
    spread. Returns [{"i", "j", "step", "spread", "flag"}]."""
    S = _samples(placed, shape)
    if not S:
        return []
    if scale is None:
        allv = np.concatenate([np.r_[s[2].ravel(), s[3].ravel()] for s in S])
        scale = float(np.percentile(allv, 99.5) - np.percentile(allv, 0.5)) or 1.0
    out = []
    for i, j, vi, vj, _u, _v in S:
        d = (vi - vj) / scale
        step = float(np.max(np.abs(np.median(d, axis=0))))
        spread = float(np.max(1.4826 * np.median(np.abs(d - np.median(d, axis=0)), axis=0)))
        out.append({"i": i, "j": j, "step": round(step, 5), "spread": round(spread, 5), "flag": step > warn})
    return out


# ---------------------------------------------------------------------------------------------
# blending

def _blend_weights(p, feather):
    f = p["feather"] if feather is None else np.minimum(p["feather"], feather)
    w = np.where(p["mask"], np.maximum(f, 1e-3), 0).astype(np.float32)
    if p["weight"] is not None:
        w *= np.clip(p["weight"], 0, None)
    return w


def _feather(placed, shape, nc, feather):
    H, W = shape
    num = np.zeros((H, W, nc), np.float32)
    den = np.zeros((H, W), np.float32)
    for p in placed.values():
        h, w = p["mask"].shape
        wt = _blend_weights(p, feather)
        img = p["img"] if p["img"].ndim == 3 else p["img"][..., None]
        sl = (slice(p["y0"], p["y0"] + h), slice(p["x0"], p["x0"] + w))
        num[sl] += img * wt[..., None]
        den[sl] += wt
    out = num / np.maximum(den, 1e-12)[..., None]
    return out, den > 0


def _down(a):
    d = cv2.pyrDown(a)
    return d[..., None] if a.ndim == 3 and d.ndim == 2 else d


def _up(a, like):
    u = cv2.pyrUp(a, dstsize=(like.shape[1], like.shape[0]))
    return u[..., None] if a.ndim == 3 and u.ndim == 2 else u


def _fill(img, m, levels):
    """img (H, W, C) outside m filled from inside (push-pull), so a pyramid doesn't pull black in
    at the panel's edge."""
    b = m.astype(np.float32)
    stack = [(img * b[..., None], b)]
    for _ in range(levels + 2):
        a, b = stack[-1]
        if min(a.shape[:2]) < 4:
            break
        stack.append((_down(a), cv2.pyrDown(b)))
    a, b = stack[-1]
    cur = a / np.maximum(b, 1e-6)[..., None]
    for a, b in reversed(stack[:-1]):
        bb = np.clip(b, 0, 1)[..., None]
        prem = a / np.maximum(b, 1e-6)[..., None] * bb      # the level's own values, where it has them
        cur = prem + (1 - bb) * _up(cur, a)
    return cur


def _multiband(placed, shape, nc, feather, levels):
    H, W = shape
    Ha, Wa = H + (-H) % (1 << levels), W + (-W) % (1 << levels)
    # each pixel's own panel: the one deepest inside (largest weight)
    best = np.zeros((Ha, Wa), np.float32)
    owner = np.full((Ha, Wa), -1, np.int32)
    for k, p in placed.items():
        h, w = p["mask"].shape
        wt = _blend_weights(p, feather)
        sl = (slice(p["y0"], p["y0"] + h), slice(p["x0"], p["x0"] + w))
        cur = best[sl]
        take = wt > cur
        cur[take] = wt[take]
        owner[sl][take] = k
    shapes = [(Ha >> l, Wa >> l) for l in range(levels + 1)]
    num = [np.zeros((*s, nc), np.float32) for s in shapes]
    den = [np.zeros(s, np.float32) for s in shapes]
    pad = 1 << levels
    for k, p in placed.items():
        h, w = p["mask"].shape
        y0, x0 = p["y0"], p["x0"]                    # aligned to 2^levels by _place
        bh, bw = h + 2 * pad, w + 2 * pad
        by0, bx0 = y0 - pad, x0 - pad
        # the box with a margin, clipped to the mosaic (still aligned)
        cy0, cx0 = max(0, by0), max(0, bx0)
        cy1, cx1 = min(Ha, by0 + bh), min(Wa, bx0 + bw)
        img = np.zeros((cy1 - cy0, cx1 - cx0, nc), np.float32)
        m = np.zeros((cy1 - cy0, cx1 - cx0), bool)
        src = p["img"] if p["img"].ndim == 3 else p["img"][..., None]
        iy, ix = y0 - cy0, x0 - cx0
        img[iy:iy + h, ix:ix + w] = src
        m[iy:iy + h, ix:ix + w] = p["mask"]
        sel = (owner[cy0:cy1, cx0:cx1] == k).astype(np.float32)
        filled = _fill(img, m, levels)
        # Laplacian pyramid of the filled panel, Gaussian pyramid of its selection
        g = [filled]
        s = [sel]
        for _ in range(levels):
            g.append(_down(g[-1]))
            s.append(cv2.pyrDown(s[-1]))
        for l in range(levels + 1):
            lap = g[l] - _up(g[l + 1], g[l]) if l < levels else g[l]
            wl = s[l]
            ys, xs = cy0 >> l, cx0 >> l
            hh, ww = wl.shape
            num[l][ys:ys + hh, xs:xs + ww] += lap * wl[..., None]
            den[l][ys:ys + hh, xs:xs + ww] += wl
    out = None
    for l in range(levels, -1, -1):
        lev = num[l] / np.maximum(den[l], 1e-6)[..., None]
        if out is None:
            out = lev
        else:
            out = lev + _up(out, lev)
    covered = owner[:H, :W] >= 0
    return out[:H, :W], covered


def blend(placed, shape, *, method="multiband", feather=None, levels=None):
    """The panels (placed, brightness matched) as one picture: (image (H, W, C) float32, covered
    mask). method "feather": weights rising with the distance to each panel's edge (up to feather
    px; None: all the way in), times each panel's weight map; "multiband": the same weights pick
    each pixel's panel and a Laplacian pyramid blends the fine scales over a few px and the coarse
    ones widely (levels: by default from the size)."""
    nc = 1 if next(iter(placed.values()))["img"].ndim == 2 else next(iter(placed.values()))["img"].shape[2]
    if method == "feather":
        return _feather(placed, shape, nc, feather)
    if method != "multiband":
        raise ValueError(f"blend {method!r}: multiband or feather")
    if levels is None:
        levels = int(max(1, min(6, math.floor(math.log2(max(8, min(shape)) / 16)))))
    return _multiband(placed, shape, nc, feather, levels)


# ---------------------------------------------------------------------------------------------
# the disc

def expected_radius_px(body, t, arcsec_per_px, site=None):
    """The Sun's or the Moon's radius (px) at time t for an image scale (arcsec/px), from astrocore's
    ephemeris. Returns (radius_px, how)."""
    from . import sunmoon
    r_deg, how = sunmoon.apparent_radius_deg(body, t, site)
    return r_deg * 3600.0 / arcsec_per_px, how


def check_disc(image, mask=None, expected_r_px=None, tol=DISC_TOL):
    """The assembled disc's limb (disks.fit_limb) against the radius expected (expected_radius_px).
    Also how much of the disc the mosaic covers. Returns {"ok", "cx", "cy", "r", "expected_r",
    "ratio", "within", "disc_covered", "reason"}."""
    from . import disks
    lum = to_lum(np.asarray(image, np.float32))
    f = disks.fit_limb(lum, r_range=(0.7 * expected_r_px, 1.3 * expected_r_px) if expected_r_px else None)
    if not f.get("ok"):
        return {"ok": False, "reason": f.get("reason", "no disc found")}
    out = {"ok": True, "cx": round(f["cx"], 2), "cy": round(f["cy"], 2), "r": round(f["r"], 2),
           "span_deg": round(f["span_deg"], 1), "whole_disc": f["whole_disc"], "reason": ""}
    if mask is not None:
        h, w = lum.shape
        yy, xx = np.mgrid[0:h, 0:w]
        d = (xx - f["cx"]) ** 2 + (yy - f["cy"]) ** 2 < f["r"] ** 2
        out["disc_covered"] = round(float((np.asarray(mask, bool) & d).sum() / max(1, d.sum())), 4)
    if expected_r_px:
        ratio = f["r"] / expected_r_px
        out.update(expected_r=round(float(expected_r_px), 2), ratio=round(float(ratio), 5),
                   within=bool(abs(ratio - 1) <= tol))
        if not out["within"]:
            out["reason"] = (f"the disc measures {ratio - 1:+.1%} against the ephemeris: the panels' scale "
                             f"or a pose may be wrong, or the image scale")
    return out


# ---------------------------------------------------------------------------------------------
# everything

@dataclass
class Mosaic:
    image: np.ndarray                 # (H, W) or (H, W, C) float32, 0 where not covered
    mask: np.ndarray                  # covered
    coverage: np.ndarray              # how many panels cover each pixel
    poses: list                       # per panel (theta, tx, ty) on the mosaic, or None (left out)
    report: dict = field(default_factory=dict)


def assemble(panels, masks=None, weights=None, *, hints=None, hint_tol=None, rotate=True,
             brightness="gain_offset", blend_method="multiband", feather=None, saturation=None,
             min_overlap=MIN_OVERLAP, min_ncc=MIN_NCC, seam_warn=SEAM_WARN, coarse_size=COARSE_SIZE,
             sigma=None, expected_r_px=None, disc_tol=DISC_TOL, log=None) -> Mosaic:
    """Panels into one picture: find_pairs, solve_poses, match_brightness, blend, seam_report, and
    with expected_r_px (expected_radius_px) check_disc. rotate False: shifts only (an equatorial
    mount, panels minutes apart). brightness: "gain_offset", "gradient" or "none". The report is
    plain JSON values."""
    P = _as_panels(panels, masks, weights)
    n = len(P)
    if n == 0:
        raise ValueError("no panels")
    mono = P[0]["img"].ndim == 2
    if n == 1:
        pairs, sol = [], {"poses": [(0.0, 0.0, 0.0)], "used": [0], "left_out": [], "pairs": [], "dropped": [],
                          "rms_px": 0.0, "reference": 0}
    else:
        pairs = find_pairs(P, hints=hints, hint_tol=hint_tol, rotate=rotate, min_overlap=min_overlap,
                           min_ncc=min_ncc, coarse_size=coarse_size, sigma=sigma, log=log)
        sol = solve_poses(n, pairs, rotate=rotate, log=log)
    levels = None
    if blend_method == "multiband":
        pts = np.vstack([_corners(P[k]["h"], P[k]["w"], sol["poses"][k]) for k in sol["used"]])
        span = int(min(np.ptp(pts[:, 0]), np.ptp(pts[:, 1]))) + 1
        levels = int(max(1, min(6, math.floor(math.log2(max(8, span) / 16)))))
    placed, shape, (ox, oy) = _place(P, sol["poses"], sol["used"], align=1 << (levels or 0))
    seams_before = seam_report(placed, shape, warn=seam_warn)
    bright = match_brightness(placed, shape, sol["reference"], model=brightness, saturation=saturation, log=log)
    _apply_brightness(placed, shape, bright)
    scale = None
    if seams_before:
        S = _samples(placed, shape)
        if S:
            allv = np.concatenate([np.r_[s[2].ravel(), s[3].ravel()] for s in S])
            scale = float(np.percentile(allv, 99.5) - np.percentile(allv, 0.5)) or 1.0
    seams = seam_report(placed, shape, warn=seam_warn, scale=scale)
    img, covered = blend(placed, shape, method=blend_method, feather=feather,
                         levels=levels if blend_method == "multiband" else None)
    cov = np.zeros(shape, np.uint16)
    for p in placed.values():
        h, w = p["mask"].shape
        hh, ww = min(h, shape[0] - p["y0"]), min(w, shape[1] - p["x0"])
        cov[p["y0"]:p["y0"] + hh, p["x0"]:p["x0"] + ww] += p["mask"][:hh, :ww]
    img[~covered] = 0
    if mono:
        img = img[..., 0]
    poses = [None if q is None else (q[0], q[1] + ox, q[2] + oy) for q in sol["poses"]]
    before = {(s["i"], s["j"]): s for s in seams_before}
    report = {
        "panels": [{"panel": k, "used": poses[k] is not None,
                    "theta_deg": None if poses[k] is None else round(math.degrees(poses[k][0]), 4),
                    "x": None if poses[k] is None else round(poses[k][1], 3),
                    "y": None if poses[k] is None else round(poses[k][2], 3),
                    "brightness": None if k not in bright else {q: [round(v, 6) for v in vals]
                                                                for q, vals in bright[k].items()}}
                   for k in range(n)],
        "reference": sol["reference"], "left_out": sol["left_out"],
        "pairs": [{q: p[q] for q in ("i", "j", "ncc", "overlap_share", "misfit_px", "misfit_deg")}
                  for p in sol["pairs"]],
        "pairs_dropped": [{q: p[q] for q in ("i", "j", "ncc", "misfit_px")} for p in sol["dropped"]],
        "rms_px": sol["rms_px"],
        "seams": [dict(s, step_before=before.get((s["i"], s["j"]), {}).get("step")) for s in seams],
        "seams_flagged": [[s["i"], s["j"]] for s in seams if s["flag"]],
        "size": [int(shape[1]), int(shape[0])], "rotate": rotate, "brightness_model": brightness,
        "blend": blend_method,
    }
    if expected_r_px is not None:
        report["disc"] = check_disc(img, covered, expected_r_px, tol=disc_tol)
    if log:
        for s in seams:
            if s["flag"]:
                log(f"mosaic: the seam between panels {s['i']} and {s['j']} still steps {s['step']:.1%}")
    return Mosaic(image=img, mask=covered, coverage=cov, poses=poses, report=report)
