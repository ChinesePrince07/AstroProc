"""Writing images, and quick-look previews of linear stacks.

The linear float32 TIFF/FITS files are the real result: open them in Siril,
PixInsight, GraXpert etc. for the final processing. The previews are only an
automatic stretch to judge a stack by eye:

  preview      sky gradient (a plane by default) and colour cast removed, star-based white
               balance, then a screen-transfer-function stretch like Siril/PixInsight's
               auto-stretch (the sky lands at render.stf_target)
  preview_hdr  the same, with an asinh stretch that keeps bright cores (Orion's
               Trapezium region) from burning out
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import stars as _stars


# --------------------------------------------------------------------------- writers

def _bgr(rgb):
    return np.ascontiguousarray(rgb[..., ::-1]) if rgb.ndim == 3 else rgb


def write_tiff16(path: Path, rgb01: np.ndarray) -> str:
    import cv2
    cv2.imwrite(str(path), _bgr((np.clip(rgb01, 0, 1) * 65535 + 0.5).astype(np.uint16)))
    return str(path)


def write_jpeg(path: Path, rgb01: np.ndarray, quality: int = 95) -> str:
    import cv2
    cv2.imwrite(str(path), _bgr((np.clip(rgb01, 0, 1) * 255 + 0.5).astype(np.uint8)),
                [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    return str(path)


def write_float(path: Path, rgb: np.ndarray) -> str:
    import cv2
    cv2.imwrite(str(path), _bgr(np.nan_to_num(rgb).astype(np.float32)))
    return str(path)


class NpzData(dict):
    """The arrays of an .npz file, already read; `.files` lists their names like numpy's NpzFile."""

    @property
    def files(self) -> list[str]:
        return list(self)


def load_npz(path) -> NpzData:
    """Read every array of an .npz file and close it at once.

    numpy's np.load() keeps an .npz file open until the object is garbage-collected, and on
    Windows an open file can't be deleted or moved (a re-run's folders, a test's temp folder).
    """
    with np.load(path) as z:
        return NpzData((k, z[k]) for k in z.files)


def read_float(path: Path) -> np.ndarray:
    import cv2
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise OSError(f"cannot read {path}")
    return img[..., ::-1].astype(np.float32) if img.ndim == 3 else img.astype(np.float32)


def write_fits(path: Path, rgb: np.ndarray, header: dict | None = None) -> str:
    """32-bit float FITS, 3 planes (R, G, B), top row first (ROWORDER = TOP-DOWN, as Siril writes)."""
    h, w = rgb.shape[:2]
    cards = [("SIMPLE", True, ""), ("BITPIX", -32, "IEEE float"), ("NAXIS", 3, ""), ("NAXIS1", w, ""),
             ("NAXIS2", h, ""), ("NAXIS3", 3, "R, G, B"), ("BZERO", 0.0, ""), ("BSCALE", 1.0, ""),
             ("ROWORDER", "TOP-DOWN", "first row is the top of the image"), ("CTYPE3", "RGB", "")]
    for k, v in (header or {}).items():
        if v is None or (isinstance(v, float) and not math.isfinite(v)):
            continue
        cards.append((k.upper()[:8], v, ""))

    def card(k, v, c):
        if isinstance(v, bool):
            val = f"{'T' if v else 'F':>20}"
        elif isinstance(v, (int, np.integer)):
            val = f"{int(v):>20}"
        elif isinstance(v, (float, np.floating)):
            val = f"{float(v):>20.10G}"
        else:
            s = str(v).replace("'", "''")[:68]
            val = f"'{s:<8}'"
        txt = f"{k:<8}= {val}" + (f" / {c}" if c else "")
        return txt[:80].ljust(80)

    hdr = "".join(card(*c) for c in cards) + "END".ljust(80)
    hdr += " " * ((2880 - len(hdr) % 2880) % 2880)
    data = np.ascontiguousarray(np.moveaxis(np.nan_to_num(rgb).astype(">f4"), -1, 0)).tobytes()
    pad = b"\0" * ((2880 - len(data) % 2880) % 2880)
    with open(path, "wb") as fh:
        fh.write(hdr.encode("ascii"))
        fh.write(data)
        fh.write(pad)
    return str(path)


def read_fits(path: Path) -> np.ndarray:
    """Primary image of a FITS file as float32, (H, W, 3) for colour or (H, W).

    Handles BITPIX 8/16/32/-32/-64, BZERO/BSCALE, colour as 3 planes (NAXIS3 = 3) or
    pixel-interleaved (NAXIS1 = 3), and ROWORDER (bottom-up unless TOP-DOWN)."""
    raw = Path(path).read_bytes()
    hdr, pos = {}, 0
    while True:
        card = raw[pos:pos + 80].decode("ascii", "replace")
        pos += 80
        key = card[:8].strip()
        if key == "END":
            break
        if card[8:10] == "= ":
            val = card[10:].split("/", 1)[0].strip() if not card[10:].strip().startswith("'") else \
                card[10:].strip().split("'")[1]
            hdr[key] = val
        if pos > len(raw):
            raise ValueError("no END card")
    pos = ((pos + 2879) // 2880) * 2880
    bitpix = int(hdr["BITPIX"])
    naxis = int(hdr["NAXIS"])
    dims = [int(hdr[f"NAXIS{i}"]) for i in range(1, naxis + 1)]
    dt = {8: ">u1", 16: ">i2", 32: ">i4", -32: ">f4", -64: ">f8"}[bitpix]
    n = int(np.prod(dims))
    data = np.frombuffer(raw, dtype=dt, count=n, offset=pos).astype(np.float64)
    data = data * float(hdr.get("BSCALE", 1) or 1) + float(hdr.get("BZERO", 0) or 0)
    arr = data.reshape(dims[::-1])                      # (NAXIS3, NAXIS2, NAXIS1)
    if naxis == 3 and dims[2] == 3:                     # 3 planes -> (H, W, 3)
        arr = np.moveaxis(arr, 0, -1)
    elif naxis == 3 and dims[0] == 3:                   # interleaved: already (H, W, 3)
        arr = data.reshape(dims[2], dims[1], 3)
    if str(hdr.get("ROWORDER", "BOTTOM-UP")).strip().upper() != "TOP-DOWN":
        arr = arr[::-1]
    return np.ascontiguousarray(arr, dtype=np.float32)


# --------------------------------------------------------------------------- background and colour

def _grid_samples(lum: np.ndarray, valid: np.ndarray | None, n: int = 32):
    """Median sky level in a grid of boxes (boxes with too little valid area are skipped)."""
    h, w = lum.shape
    by, bx = max(1, h // n), max(1, w // n)
    ys, xs, vs = [], [], []
    for i in range(n):
        for j in range(n):
            sl = (slice(i * by, (i + 1) * by), slice(j * bx, (j + 1) * bx))
            blk = lum[sl]
            if valid is not None:
                vb = valid[sl]
                if vb.mean() < 0.8:
                    continue
                blk = blk[vb]
            if blk.size == 0:
                continue
            ys.append((i + 0.5) * by)
            xs.append((j + 0.5) * bx)
            vs.append(float(np.median(blk)))
    return np.array(ys), np.array(xs), np.array(vs)


def _poly_terms(y, x, h, w, degree):
    u, v = (x - w / 2) / w, (y - h / 2) / h
    terms = [np.ones_like(u)]
    if degree >= 1:
        terms += [u, v]
    if degree >= 2:
        terms += [u * u, u * v, v * v]
    return np.stack(terms, axis=-1)


def fit_background(ch: np.ndarray, valid: np.ndarray | None, degree: int) -> np.ndarray:
    """Smooth sky background of one channel: a low-order polynomial through grid medians,
    iteratively ignoring boxes brighter than the sky (nebulae, galaxies, star clusters)."""
    h, w = ch.shape
    ys, xs, vs = _grid_samples(ch, valid)
    if len(vs) < 6:
        return np.full_like(ch, float(np.median(ch)))
    a = _poly_terms(ys, xs, h, w, degree)
    keep = np.ones(len(vs), bool)
    # start from the darker half: a big nebula can cover much of the frame
    keep &= vs <= np.percentile(vs, 60)
    for _ in range(6):
        coef, *_ = np.linalg.lstsq(a[keep], vs[keep], rcond=None)
        res = vs - a @ coef
        s = 1.4826 * float(np.median(np.abs(res[keep] - np.median(res[keep])))) or 1e-9
        new = (res < 1.5 * s) & (res > -3.0 * s)
        if new.sum() < max(6, a.shape[1] * 2) or (new == keep).all():
            break
        keep = new
    yy, xx = np.mgrid[0:h, 0:w]
    return (_poly_terms(yy.astype(np.float32), xx.astype(np.float32), h, w, degree) @ coef).astype(np.float32)


def remove_background(rgb: np.ndarray, valid: np.ndarray | None, degree: int) -> np.ndarray:
    out = np.empty_like(rgb)
    small_f = max(1, rgb.shape[1] // 1200)
    for c in range(3):
        ch = rgb[..., c]
        if small_f > 1:
            from .frames import block_mean
            sm = block_mean(ch, small_f)
            sv = block_mean(valid.astype(np.float32), small_f) > 0.99 if valid is not None else None
            bg_s = fit_background(sm, sv, degree)
            import cv2
            bg = cv2.resize(bg_s, (ch.shape[1], ch.shape[0]), interpolation=cv2.INTER_LINEAR)
        else:
            bg = fit_background(ch, valid, degree)
        out[..., c] = ch - bg
    return out


def star_white_balance(rgb: np.ndarray, valid: np.ndarray | None = None) -> np.ndarray:
    """Channel gains that make the average star white (R/G and B/G of unsaturated star fluxes)."""
    lum = rgb.mean(axis=2)
    st = _stars.detect(lum, sigma=8, max_stars=200, valid=valid)
    if st["count"] < 10:
        return np.ones(3, np.float32)
    ratios = []
    r = 4
    for x, y in zip(st["x"][:150], st["y"][:150], strict=True):
        xi, yi = int(round(x)), int(round(y))
        box = rgb[yi - r:yi + r + 1, xi - r:xi + r + 1]
        if box.shape[:2] != (2 * r + 1, 2 * r + 1):
            continue
        ring = np.concatenate([rgb[yi - r - 2:yi + r + 3, xi - r - 2].reshape(-1, 3),
                               rgb[yi - r - 2:yi + r + 3, xi + r + 2].reshape(-1, 3)])
        f = (box - np.median(ring, axis=0)).reshape(-1, 3).sum(axis=0)
        if f[1] > 0 and f[0] > 0 and f[2] > 0:
            ratios.append(f / f[1])
    if len(ratios) < 8:
        return np.ones(3, np.float32)
    med = np.median(np.array(ratios), axis=0)
    g = 1.0 / np.clip(med, 0.2, 5.0)
    return (g / g[1]).astype(np.float32)


# --------------------------------------------------------------------------- stretches

def mtf(m: float, x: np.ndarray) -> np.ndarray:
    """Midtones transfer function (PixInsight/Siril): maps m to 0.5, keeps 0 and 1."""
    return ((m - 1) * x) / ((2 * m - 1) * x - m)


def _stats(lum: np.ndarray, valid: np.ndarray | None):
    v = lum[valid] if valid is not None else lum.ravel()
    v = v[::max(1, v.size // 2_000_000)]
    med = float(np.median(v))
    mad = 1.4826 * float(np.median(np.abs(v - med)))
    return med, mad, v


def stretch_stf(rgb: np.ndarray, valid: np.ndarray | None, target: float, shadows: float) -> np.ndarray:
    lum = rgb.mean(axis=2)
    med, mad, v = _stats(lum, valid)
    c0 = med - shadows * mad
    white = float(np.percentile(v, 99.995))
    x = np.clip((rgb - c0) / max(white - c0, 1e-12), 0, 1)
    x0 = (med - c0) / max(white - c0, 1e-12)
    m = x0 * (target - 1) / (2 * target * x0 - target - x0) if 0 < x0 < 1 else 0.5
    return mtf(float(np.clip(m, 1e-6, 0.999)), x).astype(np.float32)


def stretch_asinh(rgb: np.ndarray, valid: np.ndarray | None, target: float, shadows: float,
                  strength: float) -> np.ndarray:
    """Colour-preserving asinh stretch: luminance is compressed, the colour ratios kept."""
    lum = rgb.mean(axis=2)
    med, mad, v = _stats(lum, valid)
    c0 = med - shadows * mad
    top = float(np.max(v)) if v.size else 1.0
    x = np.clip((lum - c0) / max(top - c0, 1e-12), 0, None)
    x0 = max((med - c0) / max(top - c0, 1e-12), 1e-9)
    # choose the softening so the sky lands at the target level (bisection on log a)
    lo, hi = 0.0, 25.0
    for _ in range(60):
        a = math.exp((lo + hi) / 2)
        y0 = math.asinh(a * x0) / math.asinh(a)
        lo, hi = ((lo + hi) / 2, hi) if y0 < target else (lo, (lo + hi) / 2)
    a = max(math.exp((lo + hi) / 2), strength)
    y = np.arcsinh(a * x) / math.asinh(a)
    ratio = np.where(x[..., None] > 0, np.clip(rgb - c0, 0, None) / np.maximum(lum - c0, 1e-12)[..., None], 1.0)
    out = np.clip(y[..., None] * ratio / np.maximum(ratio.max(axis=2, keepdims=True), 1.0), 0, 1)
    return out.astype(np.float32)


def saturate(rgb01: np.ndarray, s: float) -> np.ndarray:
    if s == 1.0:
        return rgb01
    lum = rgb01.mean(axis=2, keepdims=True)
    return np.clip(lum + s * (rgb01 - lum), 0, 1)


def previews(rgb: np.ndarray, valid: np.ndarray | None, rs: dict, out_dir: Path, name: str,
             quality: int = 95, tiff16: bool = True, hdr: bool = True) -> dict:
    """Write <name>.jpg/.tif (auto-stretch) and <name>_hdr.jpg (asinh). Returns paths and what was done."""
    x = remove_background(rgb, valid, rs["gradient_degree"]) if rs["gradient_degree"] >= 0 else rgb.copy()
    gains = star_white_balance(x, valid)
    x = x * gains
    if valid is not None:
        x[~valid] = 0.0
    out = {"white_balance": [round(float(g), 4) for g in gains], "images": []}
    y = saturate(stretch_stf(x, valid, rs["stf_target"], rs["stf_shadows_mad"]), rs["colour_saturation"])
    if valid is not None:
        y[~valid] = 0.0
    out["images"].append(write_jpeg(out_dir / f"{name}.jpg", y, quality))
    if tiff16:
        out["images"].append(write_tiff16(out_dir / f"{name}.tif", y))
    if hdr:
        y = saturate(stretch_asinh(x, valid, rs["stf_target"], rs["stf_shadows_mad"], rs["hdr_strength"]),
                     rs["colour_saturation"])
        if valid is not None:
            y[~valid] = 0.0
        out["images"].append(write_jpeg(out_dir / f"{name}_hdr.jpg", y, quality))
    return out
