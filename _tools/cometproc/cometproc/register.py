"""Star alignment between frames: matching star lists (triangle patterns via astrocore.stars,
phase correlation of rendered star positions, a comet-guided windowed cross-correlation with
an optional rotation scan), sensor-artifact removal and the comet's path fit in time."""
from __future__ import annotations

import math

import numpy as np

from astrocore import stars as _stars

# --------------------------------------------------------------------------- star alignment helpers

def _st(d: dict) -> dict:
    out = {k: (np.asarray(v) if isinstance(v, list) else v) for k, v in d.items()}
    if "sat" in out:
        out["sat"] = np.asarray(out["sat"], bool)
    return out


def _pairs(src_xy: np.ndarray, dst_xy: np.ndarray, m: np.ndarray, tol: float) -> np.ndarray:
    from scipy.spatial import cKDTree
    if len(src_xy) == 0 or len(dst_xy) == 0:
        return np.zeros((0, 2), int)
    proj = _stars.apply(m, src_xy)
    dist, j = cKDTree(dst_xy).query(proj, distance_upper_bound=tol)
    ok = np.isfinite(dist)
    order = np.argsort(dist[ok])
    si, dj = np.nonzero(ok)[0][order], j[ok][order]
    _, first = np.unique(dj, return_index=True)
    return np.column_stack([si[first], dj[first]])


def refine(src_xy: np.ndarray, dst_xy: np.ndarray, m: np.ndarray, tol: float, min_pairs: int,
           allow_rotation: bool = True) -> tuple[np.ndarray | None, int, float]:
    """Improve a rough src->dst transform with the nearest stars; (m, pairs, rms) or (None, pairs, nan)."""
    pairs = np.zeros((0, 2), int)
    for _ in range(4):
        pairs = _pairs(src_xy, dst_xy, m, tol)
        if len(pairs) < max(2, min_pairs):
            return None, int(len(pairs)), float("nan")
        s, d = src_xy[pairs[:, 0]], dst_xy[pairs[:, 1]]
        if allow_rotation and len(pairs) >= 3:
            m = _stars.similarity_lsq(s, d)
        else:
            a = m[:, :2]
            m = np.hstack([a, (d - s @ a.T).mean(axis=0)[:, None]])
        tol = max(tol * 0.6, 1.5)
    res = np.hypot(*(_stars.apply(m, src_xy[pairs[:, 0]]) - dst_xy[pairs[:, 1]]).T)
    sc = _stars.scale_of(m)
    if not 0.97 <= sc <= 1.03:
        return None, int(len(pairs)), float("nan")
    return m, int(len(pairs)), float(np.sqrt(np.mean(res ** 2)))


def chance_limit(src_xy: np.ndarray, dst_xy: np.ndarray, m: np.ndarray, shape: tuple[int, int], r: float,
                 trials: float, alpha: float = 0.01) -> tuple[int, int]:
    """(stars matched within r, the fewest that two unrelated star fields would reach by chance only
    with probability alpha over the whole search).

    Two unrelated fields placed at a random offset share about lam = n_src * n_dst / area * pi r^2
    stars by chance (n_src counting the source stars that land inside the frame). A search over
    `trials` independent offsets and rotations keeps the best of them, so the limit is the smallest
    k with trials * P(Poisson(lam) >= k) <= alpha. Sparse fields need only a few stars (lam is
    tiny); dense fields searched far need many, and a real match of the same field has far more."""
    from scipy.stats import poisson
    h, w = shape
    n = int(len(_pairs(src_xy, dst_xy, m, r)))
    if len(src_xy) == 0 or len(dst_xy) == 0:
        return n, 1
    proj = _stars.apply(m, src_xy)
    inside = int(((proj[:, 0] >= 0) & (proj[:, 0] < w) & (proj[:, 1] >= 0) & (proj[:, 1] < h)).sum())
    lam = inside * len(dst_xy) / float(h * w) * math.pi * r * r
    if lam <= 0:
        return n, 1
    q = min(1.0, alpha / max(trials, 1.0))
    return n, int(poisson.isf(q, lam)) + 1


def guided_trials(win: float, r: float, rotations: int = 1, shape: tuple[int, int] | None = None) -> float:
    """Independent offsets in a +-win search window at match radius r (times the rotations tried);
    with the frame's shape, only offsets at which the two frames overlap at all are counted."""
    wx = wy = 2.0 * win
    if shape is not None:
        wx, wy = min(wx, 2.0 * shape[1]), min(wy, 2.0 * shape[0])
    return max(1, rotations) * max(1.0, wx * wy / (math.pi * r * r))


def unguided_trials(shape: tuple[int, int], r: float, scale_span: float = 0.06) -> float:
    """Independent offsets, rotations and scales of a search over the whole frame at match radius r."""
    h, w = shape
    step = r / (0.5 * max(h, w))                              # the angle (and scale) one star spacing makes
    return (h * w / (math.pi * r * r)) * (2 * math.pi / step) * max(1.0, scale_span / step)


def _render(xs, ys, peaks, shape, sigma=1.5) -> np.ndarray:
    img = np.zeros(shape, np.float32)
    h, w = shape
    for x, y, p in zip(xs, ys, peaks, strict=True):
        xi, yi = int(round(x)), int(round(y))
        if 0 <= xi < w and 0 <= yi < h:
            img[yi, xi] += float(min(max(p, 1.0), 400.0)) ** 0.5
    from scipy import ndimage
    return ndimage.gaussian_filter(img, sigma)


def phase_shift(src: dict, dst: dict, shape: tuple[int, int], tol: float, min_pairs: int):
    """Translation src->dst from the cross-correlation of the two star patterns, then refined."""
    import cv2
    if src["count"] < 2 or dst["count"] < 2:
        return None, 0, float("nan")
    a = _render(src["x"], src["y"], src["peak"], shape)
    b = _render(dst["x"], dst["y"], dst["peak"], shape)
    (dx, dy), _ = cv2.phaseCorrelate(a.astype(np.float64), b.astype(np.float64))
    s_xy = np.column_stack([src["x"], src["y"]])
    d_xy = np.column_stack([dst["x"], dst["y"]])
    best = (None, 0, float("nan"))
    for sgn in (1.0, -1.0):
        m0 = np.array([[1, 0, sgn * dx], [0, 1, sgn * dy]], np.float64)
        r = refine(s_xy, d_xy, m0, 2 * tol, min_pairs)
        if r[0] is not None and r[1] > best[1]:
            best = r
    return best


def drop_sensor_artifacts(st: dict, paths: list[str], tol: float = 1.0, frac: float = 0.2) -> int:
    """Remove detections that sit at the same place on the sensor in many frames.

    Warm pixels, dark residue and pattern noise stay put on the sensor; stars move across it
    (drift, re-centring, and against a comet that is being followed). With few real stars in
    the field, such artifacts would otherwise win the star matching and tie every frame to the
    sensor, i.e. to the comet. Returns how many sensor positions were dropped."""
    from scipy.spatial import cKDTree
    pts, owner = [], []
    for i, p in enumerate(paths):
        if st[p]["count"]:
            pts.append(np.column_stack([st[p]["x"], st[p]["y"]]))
            owner.append(np.full(st[p]["count"], i))
    if len(pts) < 5:
        return 0
    xy, own = np.vstack(pts), np.concatenate(owner)
    tree = cKDTree(xy)
    need = max(4, int(math.ceil(frac * len(paths))))
    bad = np.zeros(len(xy), bool)
    for j, nb in enumerate(tree.query_ball_point(xy, r=tol)):
        if len(nb) >= need and len(set(own[nb].tolist())) >= need:
            bad[j] = True
    positions = 0
    start = 0
    for _i, p in enumerate(paths):
        n = st[p]["count"]
        if not n:
            continue
        keep = ~bad[start:start + n]
        positions += int((~keep).sum())
        for k, v in list(st[p].items()):
            if isinstance(v, np.ndarray) and v.shape[:1] == (n,):
                st[p][k] = v[keep]
        st[p]["count"] = int(keep.sum())
        start += n
    return positions


_FFT_CACHE: dict = {}


def guided_shift(src: dict, dst: dict, shape: tuple[int, int], d0: np.ndarray, win: float, tol: float,
                 min_pairs: int, centre: np.ndarray | None = None, rotations=(0.0,)):
    """Transform src -> dst near a shift d0 (within +-win): cross-correlation of the two star patterns
    restricted to that window, then refined on the nearest stars. With several rotations (degrees,
    about `centre`, the comet) the best one is used: an unguided (alt-az) mount turns the field.
    Returns (m, pairs, rms) or (None, 0, nan)."""
    if src["count"] < 2 or dst["count"] < 2:
        return None, 0, float("nan")
    f = 2                                                    # correlate at quarter resolution
    hs, ws = shape[0] // f + 1, shape[1] // f + 1
    H, W = 2 * hs, 2 * ws
    # cached per star list: the list itself is kept with its FFT, so that its id can't be reused by
    # another list (of a later night) while the entry stands, and is checked on every hit
    key = (id(dst), H, W)
    hit = _FFT_CACHE.get(key)
    if hit is not None and hit[0] is dst:
        fb = hit[1]
    else:
        b = _render(np.asarray(dst["x"]) / f, np.asarray(dst["y"]) / f, dst["peak"], (hs, ws), 1.0)
        fb = np.fft.rfft2(b, (H, W))
        if len(_FFT_CACHE) > 64:
            _FFT_CACHE.clear()
        _FFT_CACHE[key] = (dst, fb)
    s_xy0 = np.column_stack([src["x"], src["y"]])
    c0 = centre if centre is not None else np.array([shape[1] / 2, shape[0] / 2])
    best = None
    for rot in rotations:
        th = math.radians(rot)
        A = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
        s_rot = (s_xy0 - c0) @ A.T + c0
        a = _render(s_rot[:, 0] / f, s_rot[:, 1] / f, src["peak"], (hs, ws), 1.0)
        cc = np.fft.irfft2(np.conj(np.fft.rfft2(a, (H, W))) * fb, (H, W))
        cx, cy, r = d0[0] / f, d0[1] / f, win / f
        xs = np.arange(int(np.floor(cx - r)), int(np.ceil(cx + r)) + 1)
        ys = np.arange(int(np.floor(cy - r)), int(np.ceil(cy + r)) + 1)
        sub = cc[np.ix_(ys % H, xs % W)]
        k = int(np.argmax(sub))
        if best is None or sub.flat[k] > best[0]:
            iy, ix = divmod(k, sub.shape[1])
            best = (float(sub.flat[k]), xs[ix] * f, ys[iy] * f, A, c0)
    _, dx, dy, A, c0 = best
    s_xy = np.column_stack([src["x"], src["y"]])
    d_xy = np.column_stack([dst["x"], dst["y"]])
    # src -> rotated about c0 -> shifted
    m0 = np.hstack([A, (c0 - A @ c0 + np.array([dx, dy]))[:, None]])
    return refine(s_xy, d_xy, m0, 1.5 * f + tol, min_pairs)



def fit_track(t: np.ndarray, xy: np.ndarray, degree: int, reject: float):
    """Robust polynomial fit of positions against time; (coef_x, coef_y, inlier mask, degree)."""
    n = len(t)
    use = np.ones(n, bool)
    deg = int(max(0, min(degree, n - 2)))
    span_all = float(np.ptp(t)) if n else 0.0
    cx = cy = None
    for _ in range(8):
        if use.sum() < 2:
            return None
        d = int(min(deg, use.sum() - 2)) if use.sum() > 2 else 0
        # extrapolating far beyond the frames used: keep it straight
        if span_all > 0 and np.ptp(t[use]) < 0.5 * span_all:
            d = min(d, 1)
        cx = np.polyfit(t[use], xy[use, 0], d)
        cy = np.polyfit(t[use], xy[use, 1], d)
        res = np.hypot(np.polyval(cx, t) - xy[:, 0], np.polyval(cy, t) - xy[:, 1])
        sc = 1.4826 * float(np.median(res[use])) if use.sum() > 3 else 0.0
        new = res <= max(reject, 3.0 * sc)
        if (new == use).all():
            break
        use = new
    return cx, cy, use, d
