"""Stage 2: master calibration frames, and the Calibrator later stages use.

Reads calibration_plan.csv and calibration_sets.json (stage 1) and builds the
masters each light group needs:

  bias       raw ADU (includes the black level)
  dark       raw ADU (includes the bias; subtracted as bias + k x dark current, where k is fitted to
             each light from the hot/warm-pixel pattern (dark optimisation), else the exposure ratio)
  flat       calibrated by its dark flat (else bias, else the black level), each Bayer
             channel normalised to 1.0 at its 95th percentile, plus a mask of the usable field
  hot        hot pixels, from the dark (else from the lights themselves)

Each master is a sigma-clipped mean, computed in two streaming passes so
memory stays bounded however many frames there are. Masters from the
calibration library are built once and shared by every night that uses them
(<library>\\_processed\\_calibration\\<SHARED_CALIBRATION_DIR>\\masters\\, named by a hash of
their inputs, never overwritten); masters from a night's own frames stay in
that night's calibration folder. Calibrated lights are never written to disk:
the stack stage calibrates each frame in memory as it loads it.

Files (in <out>/calibration/):
  calibration.json      for each light group: the masters it uses; plus every master's statistics
  previews/*.png        stretched views of each master, for checking by eye
  *.npy                 masters built from this night's own frames, hot-pixel maps
"""
from __future__ import annotations

import hashlib
import json
import os
from concurrent.futures import as_completed
from pathlib import Path

import numpy as np
from scipy import ndimage

from . import frames as _frames
from . import workers as _workers
from .events import write_json
from . import program as _program, SHARED_CALIBRATION_DIR

CAL_DIR = "calibration"
MASTER_VERSION = 1          # bump when the way masters are made changes (invalidates the shared cache)


# --------------------------------------------------------------------------- combining

def channel_slices(cfa) -> dict[int, list[tuple[slice, slice]]]:
    out: dict[int, list] = {}
    for dy in (0, 1):
        for dx in (0, 1):
            out.setdefault(int(cfa[dy][dx]), []).append((slice(dy, None, 2), slice(dx, None, 2)))
    return out


def flat_normaliser(meta: dict):
    """Divide each Bayer colour by its 95th percentile (the flat keeps no colour cast)."""
    def norm(img: np.ndarray) -> np.ndarray:
        out = np.empty_like(img)
        groups = channel_slices(meta["cfa"])
        # both greens share one scale
        for c in (0, 1, 2):
            sl = groups.get(c, []) + (groups.get(3, []) if c == 1 else [])
            if not sl:
                continue
            vals = np.concatenate([img[s].ravel()[::7] for s in sl])
            scale = float(np.percentile(vals, 95)) or 1.0
            for s in sl:
                out[s] = img[s] / scale
        return out
    return norm


def combine(paths: list[str], clip_sigma: float, subtract: np.ndarray | float | None = None,
            normalise: bool = False, progress=None, read=None, full_meta: bool = False) -> tuple[np.ndarray, dict]:
    """Sigma-clipped mean of frames, two streaming passes (deepskyproc's and eclipseproc's masters).

    Pass 1: per-pixel mean and variance (Welford). Pass 2: mean of values within
    clip_sigma standard deviations. Pixels where every value was clipped fall
    back to the pass-1 mean.

    read(path) -> (mosaic, meta): the tool's own frame reader (default astrocore's). full_meta: the
    first frame's whole layout info in the result's "meta", not only black, white, cfa and clip.
    """
    read = read or _frames.read_mosaic
    n = 0
    mean = m2 = None
    meta0 = None
    total = 2 * len(paths)

    def load(p):
        img, meta = read(Path(p))
        if subtract is not None:
            img = img - subtract
        if normalise:
            img = flat_normaliser(meta)(img)
        return img, meta

    for i, p in enumerate(paths):
        img, meta = load(p)
        if mean is None:
            mean = np.zeros(img.shape, np.float64)
            m2 = np.zeros(img.shape, np.float64)
            meta0 = meta
        elif img.shape != mean.shape:
            raise ValueError(f"{p}: size {img.shape} differs from {mean.shape}")
        n += 1
        d = img - mean
        mean += d / n
        m2 += d * (img - mean)
        if progress:
            progress(i + 1, total)

    std = np.sqrt(m2 / max(n - 1, 1)).astype(np.float32)
    del m2
    lo = (mean - clip_sigma * std).astype(np.float32)
    hi = (mean + clip_sigma * std).astype(np.float32)
    acc = np.zeros(mean.shape, np.float64)
    cnt = np.zeros(mean.shape, np.uint16)
    for i, p in enumerate(paths):
        img, _ = load(p)
        keep = (img >= lo) & (img <= hi)
        acc += np.where(keep, img, 0.0)
        cnt += keep
        if progress:
            progress(len(paths) + i + 1, total)
    out = np.where(cnt > 0, acc / np.maximum(cnt, 1), mean).astype(np.float32)
    stats = {"frames": n, "median": float(np.median(out[::7, ::7])),
             "pixel_noise": float(np.median(std[::7, ::7])),
             "clipped_fraction": float(1 - cnt.mean() / max(n, 1))}
    return out, {"stats": stats, "meta": meta0 if full_meta else {k: meta0[k] for k in ("black", "white", "cfa", "clip")}}


# --------------------------------------------------------------------------- jobs

def _evenly(paths: list[str], k: int) -> list[str]:
    paths = sorted(paths)
    if k and len(paths) > k:
        idx = np.linspace(0, len(paths) - 1, k).round().astype(int)
        return [paths[i] for i in sorted(set(idx))]
    return paths


def master_key(kind: str, paths: list[str], cs: dict, under: str = "") -> str:
    h = hashlib.sha1()
    h.update(f"{MASTER_VERSION}|{kind}|{cs['clip_sigma']}|{under}".encode())
    for p in sorted(paths):
        try:
            st = os.stat(p)
            h.update(f"{p}|{st.st_size}|{int(st.st_mtime)}".encode())
        except OSError:
            h.update(p.encode())
    return h.hexdigest()[:12]


def _slug(text: str) -> str:
    keep = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in text).strip("_")
    return keep if len(keep) <= 80 else keep[-80:].split("_", 1)[-1]


def _build(kind: str, paths: list[str], dest: str, clip_sigma: float, under_file: str | None,
           flat_min_level: float) -> dict:
    """Runs in a worker process. Writes the master (.npy + .json) and returns its entry."""
    dest_p = Path(dest)
    notes = []
    subtract = None
    if kind == "flat":
        if under_file:
            subtract = np.load(under_file)
        else:
            _, meta = _frames.read_mosaic(Path(paths[0]))
            subtract = float(np.mean(meta["black"]))
            notes.append("no dark flat or bias: subtracted the camera black level")
    master, info = combine(paths, clip_sigma, subtract=subtract, normalise=(kind == "flat"))
    entry = {"kind": kind, "file": str(dest_p), "frames_used": info["stats"]["frames"], "stats": info["stats"],
             "cfa": info["meta"]["cfa"], "black": info["meta"]["black"], "clip": info["meta"]["clip"],
             "under": under_file, "notes": notes, "sources": paths}
    dest_p.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest_p.with_name(dest_p.stem + ".partial.npy")
    np.save(tmp, master)
    if kind == "flat":
        smooth = ndimage.uniform_filter(master, size=31)
        mask = smooth >= flat_min_level
        np.save(dest_p.with_name(dest_p.stem + "_mask.npy"), mask.astype(np.uint8))
        entry["mask_file"] = str(dest_p.with_name(dest_p.stem + "_mask.npy"))
        entry["stats"]["usable_fraction"] = float(mask.mean())
        entry["stats"]["corner_level"] = float(np.median(smooth[:64, :64]))
    os.replace(tmp, dest_p)
    write_json(dest_p.with_suffix(".json"), entry)
    return entry


def save_preview(img: np.ndarray, path: Path, kind: str) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    small = _frames.block_mean(img.astype(np.float32), max(1, img.shape[1] // 800))
    if kind == "flat":
        y = np.clip(small, 0, 1.2) / 1.2
    else:
        lo, hi = np.percentile(small, [1, 99.5])
        y = np.clip((small - lo) / max(hi - lo, 1e-6), 0, 1)
    Image.fromarray((y * 255).astype(np.uint8)).save(path)


# --------------------------------------------------------------------------- hot pixels

def hot_from_dark(dark: np.ndarray, cfa, sigma: float) -> np.ndarray:
    """Pixels whose dark signal stands far above the rest of their colour."""
    hot = np.zeros(dark.shape, bool)
    for _, sl in channel_slices(cfa).items():
        for s in sl:
            d = dark[s]
            med = float(np.median(d[::3, ::3]))
            mad = 1.4826 * float(np.median(np.abs(d[::3, ::3] - med))) or 1.0
            hot[s] |= d > med + sigma * mad
    return hot


def hot_from_lights(paths: list[str], calib_fn, cfa, sigma: float, n: int = 15) -> np.ndarray | None:
    """Hot pixels without a dark: in the median of several lights (stars drift between frames,
    so they fade), a pixel far above all eight same-colour neighbours."""
    imgs = []
    for p in _evenly(paths, n):
        try:
            m, meta = _frames.read_mosaic(Path(p))
        except Exception:  # noqa: BLE001
            continue
        imgs.append(calib_fn(m, meta))
    if len(imgs) < 5:
        return None
    med = np.median(np.stack(imgs), axis=0)
    hot = np.zeros(med.shape, bool)
    for _, sl in channel_slices(cfa).items():
        for s in sl:
            d = med[s]
            fp = np.ones((3, 3), bool)
            fp[1, 1] = False
            nmax = ndimage.maximum_filter(d, footprint=fp, mode="nearest")
            nmed = ndimage.median_filter(d, size=3, mode="nearest")
            noise = 1.4826 * float(np.median(np.abs(d[::3, ::3] - nmed[::3, ::3]))) or 1.0
            hot[s] |= (d - nmax > sigma * noise) & (d - nmed > 2 * sigma * noise)
    return hot


_OFFS = [(dy, dx) for dy in (-4, -2, 0, 2, 4) for dx in (-4, -2, 0, 2, 4) if (dy, dx) != (0, 0)]


def same_colour_highpass(x: np.ndarray) -> np.ndarray:
    """Each pixel minus the median of its same-colour 5x5 neighbourhood (Bayer-safe)."""
    out = np.empty_like(x, dtype=np.float32)
    for dy in (0, 1):
        for dx in (0, 1):
            p = x[dy::2, dx::2]
            out[dy::2, dx::2] = p - ndimage.median_filter(p, size=5, mode="nearest")
    return out


def _highpass_at(x: np.ndarray, idx: np.ndarray) -> np.ndarray:
    """same_colour_highpass at the given flat indices only (pixels at least 4 from the edge)."""
    w = x.shape[1]
    flat = x.ravel()
    neigh = np.stack([flat[idx + dy * w + dx] for dy, dx in _OFFS], axis=1)
    return flat[idx] - np.median(neigh, axis=1)


def fix_hot(img: np.ndarray, hot: np.ndarray, cfa) -> np.ndarray:
    """Replace hot pixels by the median of their same-colour neighbours (in place)."""
    if hot is None or not hot.any():
        return img
    for _, sl in channel_slices(cfa).items():
        for s in sl:
            h = hot[s]
            if not h.any():
                continue
            plane = img[s]
            plane[h] = ndimage.median_filter(plane, size=3, mode="nearest")[h]
    return img


# --------------------------------------------------------------------------- stage

def run_calibrate(out: Path, library: Path, settings: dict, reporter=None) -> dict:
    from .events import Reporter
    from .inventory import read_plan

    rep = reporter or Reporter(_program())
    cs = settings["calibrate"]
    cal = out / CAL_DIR
    cal.mkdir(parents=True, exist_ok=True)
    plan = read_plan(out / "calibration_plan.csv")
    sets = {s["id"]: s for s in json.loads((out / "calibration_sets.json").read_text(encoding="utf-8"))["sets"]}
    shared = library / settings["general"]["output_dirname"] / "_calibration" / SHARED_CALIBRATION_DIR / "masters"
    from .resources import workers_for
    workers = cs["workers"] or workers_for(0.5, 4)

    def dest_for(sid: str, kind: str, key: str) -> Path:
        s = sets[sid]
        if s["source"] == "library" and cs["share_library_masters"]:
            cam = _slug(s.get("camera") or "camera")
            return shared / cam / f"{kind}_{_slug(sid.split('/', 2)[-1])}_{key}.npy"
        return cal / f"{kind}_{_slug(sid)}_{key}.npy"

    # which masters: bias/dark first (flats need them), then flats
    jobs1, jobs2 = {}, {}
    for row in plan:
        for role in ("bias", "dark", "flat_dark", "flat_bias"):
            sid = row.get(role, "none")
            if sid and sid != "none" and sid in sets:
                kind = "bias" if role in ("bias", "flat_bias") else "dark"
                jobs1[sid] = kind
    entries: dict[str, dict] = {}

    def run_jobs(jobs: dict[str, tuple], label: str):
        todo = []
        for sid, (kind, under) in jobs.items():
            paths = _evenly(sets[sid]["files"], cs["max_frames"])
            key = master_key(kind, paths, cs, under or "")
            dest = dest_for(sid, kind, key)
            if dest.exists() and dest.with_suffix(".json").exists():
                entries[sid] = {**json.loads(dest.with_suffix(".json").read_text(encoding="utf-8")), "reused": True}
                rep.info(f"{kind} master for {sid}: reusing {dest.name}")
                continue
            todo.append((sid, kind, paths, str(dest), under))
        if not todo:
            return
        rep.info(f"building {len(todo)} {label} master(s) from {sum(len(t[2]) for t in todo)} frames")
        with _workers.pool(max_workers=min(workers, len(todo))) as pool:
            futs = {pool.submit(_build, kind, paths, dest, cs["clip_sigma"], under, cs["flat_min_level"]): sid
                    for sid, kind, paths, dest, under in todo}
            for done, fut in enumerate(as_completed(futs), 1):
                sid = futs[fut]
                try:
                    entries[sid] = fut.result()
                except Exception as e:  # noqa: BLE001
                    rep.warning(f"{sid}: master failed ({e})")
                rep.progress(done, len(todo), f"{label}: {sid}", every_s=0)

    run_jobs({sid: (kind, None) for sid, kind in jobs1.items()}, "bias/dark")
    for row in plan:
        sid = row.get("flat", "none")
        if sid and sid != "none" and sid in sets:
            under = None
            for role in ("flat_dark", "flat_bias"):
                u = row.get(role, "none")
                if u in entries:
                    under = entries[u]["file"]
                    break
            jobs2[sid] = ("flat", under)
    run_jobs(jobs2, "flat")

    # previews of every master used
    for sid, e in entries.items():
        pv = cal / "previews" / f"{e['kind']}_{_slug(sid.split('/', 2)[-1])}.png"
        if not pv.exists():
            save_preview(np.load(e["file"]), pv, e["kind"])

    # per light group: what it uses, plus a hot-pixel map
    groups = {}
    for row in plan:
        g = row["group"]
        info = {"bias": None, "dark": None, "dark_scale": None, "flat": None, "flat_mask": None,
                "hot": None, "dark_optimise": bool(cs.get("dark_optimise", True)), "notes": [],
                "sets": {r: row.get(r, "none") for r in ("bias", "dark", "flat")}}
        b, d, f = row.get("bias", "none"), row.get("dark", "none"), row.get("flat", "none")
        if b in entries:
            info["bias"] = entries[b]["file"]
        if d in entries:
            info["dark"] = entries[d]["file"]
            if row.get("dark_scale"):
                info["dark_scale"] = float(row["dark_scale"])
                if not info["bias"]:
                    info["notes"].append("scaled dark needs a bias; using the dark unscaled")
                    info["dark_scale"] = None
        if f in entries:
            info["flat"] = entries[f]["file"]
            info["flat_mask"] = entries[f].get("mask_file")
        # hot pixels
        hot = None
        if info["dark"]:
            dk = np.load(info["dark"])
            cfa = entries[d]["cfa"]
            hot = hot_from_dark(dk - (np.load(info["bias"]) if info["bias"] else 0.0), cfa, cs["hot_sigma"])
            info["notes"].append(f"hot pixels from the dark: {int(hot.sum())}")
        elif cs["hot_from_lights"]:
            lights = _group_lights(out, g)
            if lights:
                calib = Calibrator(cal, info_override={g: info})
                m0, meta0 = _frames.read_mosaic(Path(lights[0]))
                hot = hot_from_lights(lights, lambda m, meta: calib.apply(m, g, meta, cosmetic=False)[0],  # noqa: B023 (used in this iteration)
                                      meta0["cfa"], cs["hot_sigma"])
                if hot is not None:
                    info["notes"].append(f"hot pixels from the lights (no dark): {int(hot.sum())}")
        if hot is not None:
            hp = cal / f"hot_{_slug(g)}.npy"
            np.save(hp, hot.astype(np.uint8))
            info["hot"] = str(hp)
        if not info["flat"]:
            info["notes"].append("no flat")
        groups[g] = info
        rep.info(f"{g}: bias {'yes' if info['bias'] else 'no'}, dark "
                 f"{('scaled x%.3g' % info['dark_scale']) if info['dark_scale'] else ('yes' if info['dark'] else 'no')}, "
                 f"flat {'yes' if info['flat'] else 'no'}"
                 + (f", {int(np.load(info['hot']).sum())} hot pixels" if info["hot"] else ""))

    index = {"version": 1, "groups": groups,
             "masters": {sid: {k: v for k, v in e.items() if k != "sources"} for sid, e in entries.items()}}
    write_json(cal / "calibration.json", index)
    return {"status": "ok", "masters": len(entries),
            "by_kind": {k: sum(e["kind"] == k for e in entries.values()) for k in ("bias", "dark", "flat")},
            "reused": sum(bool(e.get("reused")) for e in entries.values()),
            "groups": {g: {"bias": bool(i["bias"]), "dark": bool(i["dark"]), "flat": bool(i["flat"])}
                       for g, i in groups.items()},
            "outputs": {"calibration": str(cal / "calibration.json"), "previews": str(cal / "previews"),
                        "shared_masters": str(shared)}}


def _group_lights(out: Path, group: str) -> list[str]:
    import csv
    with open(out / "manifest.csv", newline="", encoding="utf-8") as fh:
        return [r["path"] for r in csv.DictReader(fh) if r.get("group") == group and r.get("cls") == "light"]


# --------------------------------------------------------------------------- applying

class Calibrator:
    """Loads masters on demand and calibrates raw mosaics for the stack stage."""

    def __init__(self, cal_dir: Path, info_override: dict | None = None):
        self.dir = Path(cal_dir)
        idx = self.dir / "calibration.json"
        self.groups = json.loads(idx.read_text(encoding="utf-8"))["groups"] if idx.exists() else {}
        if info_override:
            self.groups = {**self.groups, **info_override}
        self._cache: dict[str, np.ndarray] = {}

    def _load(self, path: str) -> np.ndarray:
        if path not in self._cache:
            if len(self._cache) > 8:
                self._cache.pop(next(iter(self._cache)))
            self._cache[path] = np.load(path)
        return self._cache[path]

    def describe(self, group: str) -> dict:
        return self.groups.get(group, {})

    last_dark_k: float | None = None

    def _probe(self, g: dict, cfa) -> dict:
        """Pixels where the dark current has a strong pixel-to-pixel pattern (hot and warm
        pixels), with that pattern: what a light is compared with to fit its dark current."""
        key = f"probe|{g['dark']}|{g['bias']}"
        if key not in self._cache:
            thermal = self._load(g["dark"]) - self._load(g["bias"])
            hp = same_colour_highpass(thermal)
            h, w = thermal.shape
            edge = np.zeros(thermal.shape, bool)
            edge[4:h - 4, 4:w - 4] = True
            a = np.abs(hp)
            cut = float(np.percentile(a[edge], 99.5))
            idx = np.flatnonzero(edge & (a >= cut))
            self._cache[key] = {"idx": idx, "t": hp.ravel()[idx].astype(np.float64), "shape": thermal.shape}
        return self._cache[key]

    def fit_dark(self, raw_minus_bias: np.ndarray, g: dict, cfa) -> float | None:
        """Dark optimisation: the scale of the master's dark current that best matches this
        light's own hot/warm-pixel pattern (robust least squares). Corrects for a sensor
        warmer or cooler than when the darks were taken, and for scaled darks."""
        pr = self._probe(g, cfa)
        idx, t = pr["idx"], pr["t"]
        if idx.size < 200:
            return None
        lv = _highpass_at(raw_minus_bias, idx).astype(np.float64)
        k = float(np.dot(lv, t) / np.dot(t, t))
        for _ in range(3):
            e = lv - k * t
            s = 1.4826 * float(np.median(np.abs(e))) or 1e-9
            ok = np.abs(e) < 4 * s                  # stars, cosmic rays
            if ok.sum() < 100:
                return None
            k = float(np.dot(lv[ok], t[ok]) / np.dot(t[ok], t[ok]))
        return float(np.clip(k, 0.0, 3.0))

    def apply(self, mosaic: np.ndarray, group: str, meta: dict, cosmetic: bool = True):
        """Return (calibrated ADU above black as float32, usable-pixel mask or None)."""
        g = self.groups.get(group, {})
        img = mosaic.astype(np.float32, copy=True)
        self.last_dark_k = None
        if g.get("dark") and g.get("bias") and (g.get("dark_optimise") or g.get("dark_scale")):
            bias = self._load(g["bias"])
            img -= bias
            k = self.fit_dark(img, g, meta["cfa"]) if g.get("dark_optimise") else None
            if k is None:
                k = float(g.get("dark_scale") or 1.0)
            self.last_dark_k = k
            img -= (self._load(g["dark"]) - bias) * np.float32(k)
        elif g.get("dark"):
            img -= self._load(g["dark"])
        elif g.get("bias"):
            img -= self._load(g["bias"])
        else:
            img -= float(np.mean(meta["black"]))
        if cosmetic and g.get("hot"):
            fix_hot(img, self._load(g["hot"]).astype(bool), meta["cfa"])
        mask = None
        if g.get("flat"):
            flat = self._load(g["flat"])
            mask = self._load(g["flat_mask"]).astype(bool) if g.get("flat_mask") else flat > 0.05
            np.divide(img, flat, out=img, where=mask)
            img[~mask] = 0.0
        return img, mask
