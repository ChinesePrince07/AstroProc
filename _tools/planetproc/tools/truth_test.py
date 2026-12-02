"""Test the finishes against a known answer: a planet from Hubble's OPAL maps, filmed through a
simulated telescope and atmosphere, run through planetproc, and compared with what a perfect
telescope of that aperture would show.

The simulation, frame by frame:
- the truth: the planet drawn from its OPAL maps as seen from Earth (tools/opal_balance.render),
  in red, green and blue, at twice the camera's sampling;
- the telescope: a Maksutov's pupil (aperture, central obstruction) and, for each frame, Kolmogorov
  phase screens with that frame's seeing (Fried parameter r0, varying from frame to frame as real
  seeing does), scaled to each colour's wavelength; the short-exposure point spread function of each
  colour from them;
- the seeing differs across the disc (--layer-km): half the turbulence at the ground, half in
  a layer 1.5 km up, which each part of the disc sees through a different patch, so one part is sharp
  while another is blurred and each moves on its own (what alignment points are for); PSFs on a 3 x 3
  grid over the disc, blended. --layer-km 0 puts the whole disc through one screen, as before, with
  a smooth warping across it (--warp) standing in for the parts' own motion;
- the whole image moving (tilt);
- the camera: summed to its pixels, a Bayer mosaic (RGGB), photon and read noise, 16 bits;
- written as a SER video and processed as a capture is: extraction, stacking (global alignment or
  alignment points), the finish (reference or faithful).

The answer: the truth seen through the perfect telescope (its diffraction alone, per colour), at the
camera's sampling. Each result is aligned to it and scaled (gain and offset per colour, as the
finishes set their own brightness), and compared ring by ring of spatial frequency on the disc:
- transfer: how much of the answer's detail at that scale the result holds (1 = all of it; above 1,
  exaggerated);
- error: how much else it holds (noise, artefacts, wrong detail), relative to the answer's detail.

    python tools/truth_test.py <OPAL maps folder> [--frames 400] [--year 2022] [--r0 0.015] ...

Prints the tables and writes truth_test.png (answer, stack and finishes side by side) in --out.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0]))
sys.path.insert(0, str(HERE))
from planetproc import config, ephem, faithful, post, stack  # noqa: E402
from astrocore.lucky import sources  # noqa: E402
import opal_balance  # noqa: E402

ARCSEC = 206264.8
CHANNEL_UM = {"B": 0.465, "G": 0.535, "R": 0.600}
OBSTRUCTION = 0.30


# --------------------------------------------------------------------------- the truth
def truth_image(maps_dir, planet, year, cm, d_px):
    """The planet (BGR float, its equatorial diameter d_px) from that year's OPAL maps."""
    f = sorted(Path(maps_dir).glob(f"{planet.lower()}_{year}*.npz"))
    if not f:
        raise SystemExit(f"no {planet} {year} maps in {maps_dir}")
    d = np.load(f[0])
    maps = [opal_balance._fill(d[c] * s) for c, s in zip("RGB", d["iof"], strict=True)]
    t = dt.datetime.fromisoformat(str(d["date"])[:19]).replace(tzinfo=dt.timezone.utc)
    b = ephem.sub_earth_latitude(planet, t)
    return opal_balance.render(maps, d["k"], planet, b, cm, d_px)


# --------------------------------------------------------------------------- the optics
def kolmogorov_screen(n, dx_m, r0_m, rng):
    """A Kolmogorov phase screen (radians at 550 nm) on an n x n grid of spacing dx_m."""
    fx = np.fft.fftfreq(n, dx_m)
    f = np.hypot(fx[:, None], fx[None, :])
    f[0, 0] = 1.0
    psd = 0.023 * r0_m ** (-5.0 / 3.0) * f ** (-11.0 / 3.0)
    psd[0, 0] = 0.0
    df = 1.0 / (n * dx_m)
    c = (rng.normal(size=(n, n)) + 1j * rng.normal(size=(n, n))) * np.sqrt(psd) * df
    return np.real(np.fft.ifft2(c)) * n * n


class Optics:
    """Short-exposure PSFs of a centrally obstructed aperture through a phase screen, sampled at
    `psf_arcsec` per pixel, per colour."""

    def __init__(self, aperture_m, psf_arcsec, n=128):
        self.D, self.n = aperture_m, n
        self.dth = psf_arcsec / ARCSEC
        self.screen_px = 96                        # the pupil's diameter on the screen grid

    def pupil_px(self, lam_m):
        return self.n * self.D * self.dth / lam_m          # the pupil's diameter on the FFT grid

    def psf(self, screen_550, lam_m):
        n = self.n
        npx = self.pupil_px(lam_m)
        m = int(math.ceil(npx)) + 2
        scr = cv2.resize(screen_550.astype(np.float32), (m, m), interpolation=cv2.INTER_LINEAR)
        y, x = np.mgrid[0:m, 0:m].astype(np.float64)
        r = np.hypot(x - (m - 1) / 2, y - (m - 1) / 2) / (npx / 2)
        pup = ((r <= 1) & (r >= OBSTRUCTION)).astype(np.float64)
        phase = scr * (0.55e-6 / lam_m)
        field = np.zeros((n, n), complex)
        field[:m, :m] = pup * np.exp(1j * phase)
        p = np.abs(np.fft.fft2(field)) ** 2
        p = np.fft.fftshift(p)
        return (p / p.sum()).astype(np.float32)

    def diffraction(self, lam_m):
        return self.psf(np.zeros((self.screen_px, self.screen_px)), lam_m)


def _convolve(img, psf):
    """Same-size convolution through the FFT (psf centred)."""
    h, w = img.shape
    ph, pw = psf.shape
    pad = max(ph, pw)
    a = np.zeros((h + pad, w + pad), np.float32)
    a[:h, :w] = img
    k = np.zeros_like(a)
    k[:ph, :pw] = psf
    k = np.roll(k, (-(ph // 2), -(pw // 2)), axis=(0, 1))
    out = np.real(np.fft.ifft2(np.fft.fft2(a) * np.fft.fft2(k)))
    return out[:h, :w].astype(np.float32)


def _warp_field(shape, rms_px, corr_px, rng):
    """A smooth random displacement field (px), rms `rms_px`, correlation length `corr_px`."""
    h, w = shape
    out = []
    for _ in range(2):
        f = cv2.GaussianBlur(rng.normal(size=(h, w)).astype(np.float32), (0, 0), corr_px)
        out.append(f / max(float(f.std()), 1e-9) * rms_px)
    return out


# --------------------------------------------------------------------------- the capture
HIGH_PX = 32          # the high layer's screen: samples across the pupil (the PSF resamples it anyway)


def _field_weights(shape, centres_y, centres_x):
    """Bilinear weights (tents) of a grid of field points over an image: [(k, weights)]."""
    h, w = shape
    out = []
    for iy in range(len(centres_y)):
        wy = np.interp(np.arange(h), centres_y, np.eye(len(centres_y))[iy])
        for ix in range(len(centres_x)):
            wx = np.interp(np.arange(w), centres_x, np.eye(len(centres_x))[ix])
            out.append(((iy, ix), (wy[:, None] * wx[None, :]).astype(np.float32)))
    return out


def simulate(truth2x, opt, n_frames, r0_med, r0_spread, tilt_px, warp_px, peak_e, read_e, rng,
             frame_px, layer_km=0.0, ground=0.5, grid=3):
    """Frames (uint16 Bayer RGGB) of the truth (BGR at twice the camera's sampling) through the
    optics and the atmosphere. Yields frames.

    layer_km 0: one phase screen per frame for the whole disc (isoplanatic). Above 0: the
    turbulence in two layers, a share `ground` (of r0^-5/3) at the telescope, the rest at layer_km,
    which each part of the disc sees through a different patch of (its angle times the height):
    the PSF differs across the disc, sharp in one place while blurred in another, and each part
    moves on its own (anisoplanatism, as a planet's 30-50" disc sees through real seeing). PSFs on a
    grid x grid of field points over the disc, blended bilinearly."""
    H, W = truth2x.shape[:2]
    lams = [CHANNEL_UM[c] * 1e-6 for c in "BGR"]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx = opt.D / opt.screen_px
    aniso = layer_km > 0 and grid > 1
    if aniso:
        lum = truth2x.mean(axis=2)
        ys, xs = np.nonzero(lum > 0.05 * lum.max())
        cy, cx = (ys.min() + ys.max()) / 2, (xs.min() + xs.max()) / 2
        rad = max(ys.max() - ys.min(), xs.max() - xs.min()) / 2
        offs = np.linspace(-rad, rad, grid)
        weights = _field_weights((H, W), cy + offs, cx + offs)
        dxh = opt.D / HIGH_PX
        m_per_px = opt.dth * layer_km * 1e3 / dxh            # the high screen's px per image px
        span = int(math.ceil(2 * rad * m_per_px)) + HIGH_PX + 2
    for _ in range(n_frames):
        r0 = r0_med * math.exp(rng.normal(0, r0_spread))
        if aniso:
            r0g = r0 * max(ground, 1e-6) ** (-3.0 / 5.0)
            r0h = r0 * max(1.0 - ground, 1e-6) ** (-3.0 / 5.0)
            gscr = kolmogorov_screen(opt.screen_px * 2, dx, r0g, rng)[:opt.screen_px, :opt.screen_px]
            hscr = kolmogorov_screen(span * 2, dxh, r0h, rng)[:span, :span]
            screens = {}
            for (iy, ix), _w in weights:
                oy = int(round((offs[iy] + rad) * m_per_px))
                ox = int(round((offs[ix] + rad) * m_per_px))
                sub = cv2.resize(hscr[oy:oy + HIGH_PX, ox:ox + HIGH_PX].astype(np.float32),
                                 (opt.screen_px, opt.screen_px), interpolation=cv2.INTER_CUBIC)
                screens[(iy, ix)] = gscr + sub
        else:
            scr = kolmogorov_screen(opt.screen_px * 2, dx, r0, rng)[:opt.screen_px, :opt.screen_px]
        tx, ty = rng.normal(0, tilt_px * 2, 2)
        wx, wy = _warp_field((H, W), warp_px * 2, H / 6, rng)
        mapx, mapy = (xx + tx + wx).astype(np.float32), (yy + ty + wy).astype(np.float32)
        chans = []
        for c, lam in enumerate(lams):
            img = cv2.remap(truth2x[..., c], mapx, mapy, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)
            if aniso:
                img = sum(wgt * _convolve(img, opt.psf(screens[k], lam)) for k, wgt in weights)
            else:
                img = _convolve(img, opt.psf(scr, lam))
            img = cv2.resize(img, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
            chans.append(img)
        bgr = np.dstack(chans)
        h, w = bgr.shape[:2]
        # into a frame of frame_px with the planet near the middle
        fr = np.zeros((frame_px, frame_px, 3), np.float32)
        oy, ox = (frame_px - h) // 2, (frame_px - w) // 2
        fr[oy:oy + h, ox:ox + w] = bgr
        raw = np.zeros((frame_px, frame_px), np.float32)
        raw[0::2, 0::2] = fr[0::2, 0::2, 2]
        raw[0::2, 1::2] = fr[0::2, 1::2, 1]
        raw[1::2, 0::2] = fr[1::2, 0::2, 1]
        raw[1::2, 1::2] = fr[1::2, 1::2, 0]
        e = rng.poisson(np.clip(raw, 0, None) * peak_e).astype(np.float32) + rng.normal(0, read_e, raw.shape)
        yield np.clip(e * (60000.0 / (peak_e * 1.2)) + 200, 0, 65535).astype(np.uint16)


# --------------------------------------------------------------------------- comparing
def _align_and_scale(out, ref):
    """out shifted onto ref (phase correlation on the brightness) and each channel scaled (gain,
    offset) to it on the disc."""
    lo, lr = post.to_lum(out).astype(np.float32), post.to_lum(ref).astype(np.float32)
    h = min(lo.shape[0], lr.shape[0])
    w = min(lo.shape[1], lr.shape[1])

    def centre(a, img):
        y0, x0 = (a.shape[0] - h) // 2, (a.shape[1] - w) // 2
        return img[y0:y0 + h, x0:x0 + w]
    lo, lr = centre(post.to_lum(out), lo), centre(post.to_lum(ref), lr)
    out_c, ref_c = centre(out, out), centre(ref, ref)
    win = cv2.createHanningWindow((w, h), cv2.CV_32F)
    (dx, dy), _ = cv2.phaseCorrelate(lr, lo, win)
    M = np.float32([[1, 0, -dx], [0, 1, -dy]])
    al = np.dstack([cv2.warpAffine(out_c[..., c].astype(np.float32), M, (w, h), flags=cv2.INTER_CUBIC)
                    for c in range(3)])
    disc = post.to_lum(ref_c) > 0.15 * post.to_lum(ref_c).max()
    res = np.zeros_like(al)
    for c in range(3):
        A = np.vstack([al[..., c][disc], np.ones(int(disc.sum()))]).T
        g, o = np.linalg.lstsq(A, ref_c[..., c][disc], rcond=None)[0]
        res[..., c] = al[..., c] * g + o
    return res, ref_c


EDGES = np.linspace(0, 0.5, 11)


def compare(out, ideal, d_px):
    """{transfer, error} per ring of EDGES on the disc (brightness), and the error overall."""
    o, r = _align_and_scale(out, ideal)
    lo, lr = post.to_lum(o), post.to_lum(r)
    reg = post.planet_region(lr)
    sd = post.signed_distance(reg)
    inner, win = faithful.disc_window(sd, d_px, 2.0)
    m = float(np.median(lr[inner]))
    # as faithful.disc_spectrum: the disc's large-scale shading leaks through the window into the finer
    # rings and would hide what was done there, so those rings are compared on both images less a blur
    # of them (the same for both, so the ratios are unchanged by it)
    s_hp = max(d_px / faithful.HIGHPASS, 1.0)
    hp = lambda x: (x - cv2.GaussianBlur(x, (0, 0), s_hp)) * win  # noqa: E731
    plain = (np.fft.fft2((lo - m) * win), np.fft.fft2((lr - m) * win))
    high = (np.fft.fft2(hp(lo)), np.fft.fft2(hp(lr)))
    f = np.hypot(np.fft.fftfreq(lo.shape[0])[:, None], np.fft.fftfreq(lo.shape[1])[None, :])
    ring = np.digitize(f, EDGES) - 1
    tr, er = [], []
    for k in range(len(EDGES) - 1):
        s = ring == k
        fk = 0.5 * (EDGES[k] + EDGES[k + 1])
        Fo, Fr = high if 1.0 - math.exp(-2.0 * math.pi ** 2 * s_hp ** 2 * fk ** 2) >= 0.8 else plain
        pr = float((np.abs(Fr[s]) ** 2).sum())
        tr.append(float(np.real((Fo[s] * np.conj(Fr[s])).sum()) / max(pr, 1e-30)))
        er.append(float((np.abs(Fo[s] - Fr[s]) ** 2).sum() / max(pr, 1e-30)))
    rms = float(np.sqrt(np.mean((lo - lr)[inner] ** 2)) / max(float(lr[inner].mean()), 1e-9))
    return {"transfer": tr, "error": er, "rms": rms}, o, r


DETAIL_BAND = (0.05, 0.25)   # cycles/px: 4-20 px, the scales a stack's detail lives at


def detail_error(out, ideal, d_px, band=DETAIL_BAND):
    """How far `out` is from the answer at the detail scales (DETAIL_BAND), as one number: the rms of
    their difference there over the answer's own, on the disc (0: the answer exactly; 1: as far as
    leaving the detail out altogether)."""
    o, r = _align_and_scale(out, ideal)
    lo, lr = post.to_lum(o), post.to_lum(r)
    sd = post.signed_distance(post.planet_region(lr))
    _, win = faithful.disc_window(sd, d_px, 2.0)
    f = np.hypot(np.fft.fftfreq(lo.shape[0])[:, None], np.fft.fftfreq(lo.shape[1])[None, :])
    b = (f >= band[0]) & (f < band[1])
    Fo, Fr = np.fft.fft2(lo * win), np.fft.fft2(lr * win)
    return float(np.sqrt((np.abs(Fo - Fr)[b] ** 2).sum() / max(float((np.abs(Fr)[b] ** 2).sum()), 1e-30)))


# --------------------------------------------------------------------------- one run
def run(args):
    rng = np.random.default_rng(args.seed)
    d2 = 2 * args.disc_px
    truth2x = truth_image(args.maps, args.planet, args.year, args.cm, d2)
    scale = args.arcsec_px
    opt = Optics(args.aperture_mm / 1000.0, scale / 2.0)
    frame_px = int(args.disc_px * 2.2) // 2 * 2
    work = Path(tempfile.mkdtemp(prefix="truth_test_"))
    ser = work / "sim.ser"
    sources.write_ser(ser, simulate(truth2x, opt, args.frames, args.r0, args.r0_spread, args.tilt, args.warp,
                                    args.peak_e, args.read_e, rng, frame_px, args.layer_km, args.ground),
                      bayer="RGGB")
    # the answer: the truth through the perfect telescope, at the camera's sampling
    ideal = np.dstack([cv2.resize(_convolve(truth2x[..., c], opt.diffraction(CHANNEL_UM[n] * 1e-6)),
                                  (truth2x.shape[1] // 2, truth2x.shape[0] // 2), interpolation=cv2.INTER_AREA)
                       for c, n in enumerate("BGR")])
    cfg0 = config.load_config(None, {})
    fs, _ = stack.extract(sources.open_source(str(ser)), work / "w", cfg0, lambda *a: None)
    results, images = {}, {"answer": ideal}
    optics = {"aperture_mm": args.aperture_mm, "arcsec_px": scale, "year": args.year}
    for align in args.align.split(","):
        # "split": alignment points with stack.split_alignment (each half of the pixels aligned by the other)
        cfg = config.load_config(None, {"stack": {"local_align": "force" if align in ("points", "split") else False,
                                                  "split_alignment": align == "split"}})
        sres, info = stack.stack(fs, cfg, config.planet_profile(cfg, args.planet), lambda *a: None)
        img, noise = sres["image"], sres["noise"]
        results[f"stack ({align})"] = compare(img, ideal, args.disc_px)[0]
        images[f"stack ({align})"] = img
        for style in args.styles.split(","):
            pc = config.load_config(None, {"post": {"style": style}})
            out, rep = post.process(img.copy(), noise.copy(), config.planet_profile(pc, args.planet), pc,
                                    float(sres["scale"]), lambda *a: None, False, args.planet, optics=optics)
            key = f"{style} ({align})"
            results[key] = compare(out, ideal, args.disc_px)[0]
            ff = rep.get("faithful") or {}
            if ff:
                results[key]["snr"] = ff.get("snr")
                results[key]["target_cutoff"] = ff.get("target_cutoff")
            images[key] = out
    return results, images


def table(results):
    mid = 0.5 * (EDGES[:-1] + EDGES[1:])
    lines = ["%-26s" % "cycles/px" + " ".join("%6.2f" % f for f in mid) + "   rms"]
    for key, r in results.items():
        lines.append("%-26s" % (key + " transfer") + " ".join("%6.2f" % x for x in r["transfer"]))
        lines.append("%-26s" % (key + " error") + " ".join("%6.2f" % x for x in r["error"])
                     + "   %.3f" % r["rms"])
    for key, r in results.items():
        if r.get("snr"):
            lines.append(f"{key}: SNR at 0.01, 0.07, 0.13, 0.19, ... cycles/px {r['snr']}; "
                         f"restoration eases off at {r['target_cutoff']}")
    return "\n".join(lines)


def mosaic(images, path, size=260):
    tiles = []
    for k, im in images.items():
        x = np.clip(im / max(float(np.percentile(im, 99.8)), 1e-9), 0, 1)
        x = cv2.resize((x * 255).astype(np.uint8), (size, size), interpolation=cv2.INTER_CUBIC)
        x = cv2.copyMakeBorder(x, 22, 0, 0, 0, cv2.BORDER_CONSTANT, value=(0, 0, 0))
        cv2.putText(x, k, (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1)
        tiles.append(x)
    cv2.imwrite(str(path), np.hstack(tiles))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("maps")
    p.add_argument("--planet", default="Jupiter")
    p.add_argument("--year", type=int, default=2022)
    p.add_argument("--cm", type=float, default=0.0, help="central meridian (deg)")
    p.add_argument("--disc-px", type=int, default=70)
    p.add_argument("--arcsec-px", type=float, default=0.70)
    p.add_argument("--aperture-mm", type=float, default=90.0)
    p.add_argument("--frames", type=int, default=400)
    p.add_argument("--r0", type=float, default=0.015,
                   help="median Fried parameter at 550 nm (m); 0.015 with --peak-e 150 is like a real 90 mm capture")
    p.add_argument("--r0-spread", type=float, default=0.3, help="frame-to-frame spread of log r0")
    p.add_argument("--tilt", type=float, default=1.5, help="image motion rms (camera px)")
    p.add_argument("--warp", type=float, default=0.0,
                   help="extra warping across the disc, rms (camera px); 0.4 with --layer-km 0")
    p.add_argument("--layer-km", type=float, default=1.5,
                   help="height of the upper turbulence layer (km): the seeing differs across the disc; "
                        "0: the whole disc through one screen (before 0.9.8)")
    p.add_argument("--ground", type=float, default=0.5, help="share of the turbulence at the ground")
    p.add_argument("--peak-e", type=float, default=400.0, help="electrons per pixel at the disc's brightest")
    p.add_argument("--read-e", type=float, default=3.0)
    p.add_argument("--align", default="global,points", help="global, points, split (comma-separated)")
    p.add_argument("--styles", default="reference,faithful")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out", default=".")
    args = p.parse_args(argv)
    results, images = run(args)
    print(table(results))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    mosaic(images, out / "truth_test.png")
    (out / "truth_test.json").write_text(json.dumps({"args": vars(args), "results": results}, indent=1))


if __name__ == "__main__":
    main()
