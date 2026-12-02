"""The truth test made to look like one real capture, and what it says about stacking that capture.

A simulated capture speaks for a real one only when it is like it: as blurred, as noisy, its seeing
spread across the disc as unevenly. This tool measures a capture, finds the simulated seeing and light
that match it, and at those settings tries the ways of stacking it against the known answer.

1. measure: the capture is extracted and stacked with alignment points split (stack.split_alignment),
   which measures every shift twice on independent halves of the light; from that stack:
   - the shift noise of one half, for the whole disc and for the alignment points, and the points'
     own motion (stack.split_shrink): how noisy each frame is, and how unevenly the seeing moves the
     disc;
   - the stack's blur against the planet's Hubble curve (faithful.blur_from_balance) at 0.07 and 0.11
     cycles/px: how sharp the frames kept are;
   - its signal-to-noise at 0.11 cycles/px per frame kept;
   and its disc, image scale (from the ephemeris), frame count.
2. fit: captures like it (the same planet and year, disc size, image scale) are simulated on a grid of
   the seeing (r0), the light per frame (peak electrons) and the share of the turbulence at the
   ground (the rest 1.5 km up: the more of it there, the more the seeing differs across the disc),
   each measured as the capture was; the nearest by those measurements (log ratios) is the match.
3. verdict: at the match, with several seeds and the capture's own frame count: global alignment,
   alignment points, and the split, each through the faithful finish and compared with the answer
   (truth_test.detail_error, 4-20 px). Which holds the planet best on a capture like this one, and
   by how much against the spread between seeds.

    python tools/truth_calibrate.py <OPAL maps folder> <capture (SER or AVI)> --planet Jupiter
        --time 2022-10-21T02:12 [--aperture-mm 90] [--seeds 3] [--grid-frames 300] [--workers 2]
        [--out folder]

or in two steps, the first where the capture is, the second anywhere (the OPAL maps):

    python tools/truth_calibrate.py measure <capture> --planet Jupiter --time 2022-10-21T02:12 --out m.json
    python tools/truth_calibrate.py <OPAL maps folder> m.json [...]

Writes calibration.json in --out. Slow (tens of simulated captures: about an hour on two cores); for
deciding settings for a night's captures, not for every run. Needs raw Bayer frames (the split).
"""
from __future__ import annotations

import argparse
import datetime as dt
import itertools
import json
import math
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import truth_test as tt  # noqa: E402
from planetproc import config, ephem, faithful, post, stack  # noqa: E402
from astrocore.lucky import sources  # noqa: E402
from planetproc.detect import disc_mask  # noqa: E402

GRID = {"r0": (0.011, 0.013, 0.015, 0.018, 0.022), "peak_e": (150, 400, 1000), "ground": (0.5, 0.85)}
FEATURES = ("disc_noise", "points_noise", "points_motion", "blur07", "blur11", "snr11_per_frame")
WEIGHTS = {"disc_noise": 1.0, "points_noise": 1.0, "points_motion": 1.0, "blur07": 2.0, "blur11": 2.0,
           "snr11_per_frame": 1.0}
MODES = {"global": {"local_align": False}, "points": {"local_align": "force"},
         "split": {"local_align": "force", "split_alignment": True}}
F07, F11 = 3, 5            # post._F_CENTERS index of 0.07 and 0.11 cycles/px


def features(sres, info, planet, year):
    """What a split stack tells about its capture (see the module's text), and the disc's size."""
    im = sres["image"].astype(np.float32).copy()
    m0 = disc_mask(post.to_lum(im), rel=0.12, dilate=0)
    bg = cv2.dilate(m0, np.ones((9, 9), np.uint8)) == 0
    for c in range(3):
        im[..., c] -= float(np.median(im[..., c][bg]))
    lum = post.to_lum(im)
    geo = post.geometry(lum, m0)
    inner, win = faithful.disc_window(geo["sd"], geo["diameter"], geo["sigma"] or 2.0)
    E, C = post._F_EDGES, post._F_CENTERS
    ps = faithful.disc_spectrum(lum, geo["sd"], geo["diameter"], E, inner, win)
    pn = faithful.disc_spectrum(post.to_lum(sres["noise"].astype(np.float32)), geo["sd"], geo["diameter"], E,
                                inner, win)
    snr, share = faithful.snr_curve(ps, pn, C)
    d_true = faithful.true_diameter(planet, geo["diameter"])
    h = faithful.blur_from_balance(planet, C, ps, pn * share, d_true, year)
    sh = info.get("split_shrink") or {}
    kept = max(int(info.get("frames_contributing") or 1), 1)
    return {"disc_noise": sh.get("disc_noise_px"), "points_noise": sh.get("points_noise_px"),
            "points_motion": sh.get("points_seeing_px"),
            "blur07": None if h is None else float(h[F07]), "blur11": None if h is None else float(h[F11]),
            "snr11_per_frame": float(snr[F11]) / kept, "kept": kept,
            "disc_px": float(geo["diameter"]), "true_diameter_px": float(d_true)}


def measure(path, planet, when):
    """The capture's measurements (features) and what a simulation of it needs."""
    cfg = config.load_config(None, {})
    work = Path(tempfile.mkdtemp(prefix="calib_"))
    fs, _ = stack.extract(sources.open_source(str(path)), work, cfg, lambda *a: None)
    if not fs.bayer:
        raise SystemExit("the split needs raw Bayer frames; this capture has none")
    c = config.load_config(None, {"stack": MODES["split"]})
    sres, info = stack.stack(fs, c, config.planet_profile(c, planet), lambda *a: None)
    t = dt.datetime.fromisoformat(when).replace(tzinfo=dt.timezone.utc)
    m = features(sres, info, planet, t.year)
    ang = ephem.angular_diameter(planet, t, use_horizons=False)["ang_diam"]
    m.update({"capture": str(path), "planet": planet, "time": when, "year": t.year, "frames": int(fs.n),
              "arcsec_px": ang / m["true_diameter_px"]})
    return m


def simulate_like(meas, maps, r0, peak_e, ground, seed, frames, modes, aperture_mm=90.0):
    """A capture like `meas` at these settings: its features (from the split stack) and, for each of
    `modes`, the faithful finish's detail error against the answer."""
    rng = np.random.default_rng(seed)
    d = int(round(meas["true_diameter_px"]))
    scale = meas["arcsec_px"]
    truth2x = tt.truth_image(maps, meas["planet"], meas["year"], 0, 2 * d)
    opt = tt.Optics(aperture_mm / 1000.0, scale / 2.0)
    fp = int(d * 2.2) // 2 * 2
    work = Path(tempfile.mkdtemp(prefix="calib_sim_"))
    ser = work / "sim.ser"
    sources.write_ser(ser, tt.simulate(truth2x, opt, frames, r0, 0.3, 1.5, 0.0, peak_e, 3.0, rng, fp,
                                       layer_km=1.5, ground=ground), bayer="RGGB")
    ideal = np.dstack([cv2.resize(tt._convolve(truth2x[..., c], opt.diffraction(tt.CHANNEL_UM[n] * 1e-6)),
                                  (truth2x.shape[1] // 2, truth2x.shape[0] // 2), interpolation=cv2.INTER_AREA)
                       for c, n in enumerate("BGR")])
    fs, _ = stack.extract(sources.open_source(str(ser)), work / "w", config.load_config(None, {}), lambda *a: None)
    out = {"r0": r0, "peak_e": peak_e, "ground": ground, "seed": seed, "frames": frames, "detail": {}}
    optics = {"aperture_mm": aperture_mm, "arcsec_px": scale, "year": meas["year"]}
    for mode in sorted(set(modes) | {"split"}):
        c = config.load_config(None, {"stack": MODES[mode]})
        q = fs.quality.copy()
        sres, info = stack.stack(fs, c, config.planet_profile(c, meas["planet"]), lambda *a: None)
        fs.quality = q
        if mode == "split":
            out["features"] = features(sres, info, meas["planet"], meas["year"])
        if mode in modes:
            pc = config.load_config(None, {"post": {"style": "faithful"}})
            o, _ = post.process(sres["image"].copy(), sres["noise"].copy(), config.planet_profile(pc, meas["planet"]),
                                pc, float(sres["scale"]), lambda *a: None, False, meas["planet"], optics=optics)
            out["detail"][mode] = tt.detail_error(o, ideal, d)
    return out


def distance(a, b):
    """How unlike two captures' features are (weighted squared log ratios)."""
    s = 0.0
    for k in FEATURES:
        x, y = a.get(k), b.get(k)
        if x is None or y is None:
            continue
        s += WEIGHTS[k] * math.log(max(x, 1e-4) / max(y, 1e-4)) ** 2
    return s


def _job(a):
    return simulate_like(*a)


def calibrate(maps, path, planet, when, seeds=3, grid_frames=300, workers=2, aperture_mm=90.0, log=print):
    """`path`: the capture, or the JSON its `measure` step wrote."""
    if str(path).lower().endswith(".json"):
        meas = json.loads(Path(path).read_text(encoding="utf-8"))
    else:
        meas = measure(path, planet, when)
    log("capture: " + json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in meas.items()}))
    modes = tuple(MODES)
    jobs = [(meas, maps, r0, pe, g, 1, grid_frames, modes, aperture_mm)
            for r0, pe, g in itertools.product(GRID["r0"], GRID["peak_e"], GRID["ground"])]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        grid = list(ex.map(_job, jobs))
    for g in grid:
        g["distance"] = distance(g["features"], meas)
    grid.sort(key=lambda g: g["distance"])
    best = grid[0]
    log(f"match: r0 {best['r0']} m, {best['peak_e']} e- at the brightest, {best['ground']:.0%} of the "
        f"turbulence at the ground (distance {best['distance']:.2f})")
    frames = min(meas["frames"], 1000)
    jobs = [(meas, maps, best["r0"], best["peak_e"], best["ground"], s, frames, modes, aperture_mm)
            for s in range(2, 2 + seeds)]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        runs = list(ex.map(_job, jobs))
    verdict = {}
    for mode in modes:
        v = np.array([r["detail"][mode] for r in runs])
        verdict[mode] = {"mean": float(v.mean()), "spread": float(v.std(ddof=1)) if len(v) > 1 else 0.0,
                         "runs": [float(x) for x in v]}
    # against global alignment, seed by seed (the seeds are the same captures stacked three ways)
    for mode in modes:
        dlt = np.array([r["detail"][mode] - r["detail"]["global"] for r in runs])
        verdict[mode]["vs_global"] = float(dlt.mean())
        verdict[mode]["vs_global_spread"] = float(dlt.std(ddof=1)) if len(dlt) > 1 else 0.0
    order = sorted(modes, key=lambda m: verdict[m]["mean"])
    for m in order:
        v = verdict[m]
        log(f"  {m:7s} detail error {v['mean']:.3f} (seeds {', '.join('%.3f' % x for x in v['runs'])}); "
            f"against global {v['vs_global']:+.3f} +- {v['vs_global_spread']:.3f}")
    return {"capture": meas, "grid": grid, "match": {k: best[k] for k in ("r0", "peak_e", "ground", "distance")},
            "match_features": best["features"], "runs": runs, "verdict": verdict, "best": order[0]}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "measure":
        p = argparse.ArgumentParser(description="measure a capture for the calibration")
        p.add_argument("capture")
        p.add_argument("--planet", default="Jupiter")
        p.add_argument("--time", required=True, help="UTC, e.g. 2022-10-21T02:12")
        p.add_argument("--out", default="measured.json")
        a = p.parse_args(argv[1:])
        m = measure(a.capture, a.planet, a.time)
        Path(a.out).write_text(json.dumps(m, indent=1, default=float))
        print(json.dumps(m, default=float))
        return
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("maps")
    p.add_argument("capture")
    p.add_argument("--planet", default="Jupiter")
    p.add_argument("--time", help="UTC, e.g. 2022-10-21T02:12 (not needed with a measured JSON)")
    p.add_argument("--aperture-mm", type=float, default=90.0)
    p.add_argument("--seeds", type=int, default=3)
    p.add_argument("--grid-frames", type=int, default=300)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--out", default=".")
    a = p.parse_args(argv)
    res = calibrate(a.maps, a.capture, a.planet, a.time, a.seeds, a.grid_frames, a.workers, a.aperture_mm)
    out = Path(a.out) / "calibration.json"
    out.write_text(json.dumps(res, indent=1, default=float))
    print("wrote", out)


if __name__ == "__main__":
    main()
