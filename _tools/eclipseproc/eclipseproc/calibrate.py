"""Stage 2: master calibration frames, and the Calibrator later stages use.

Masters are built from the classes in manifest.csv (stage 1):
  bias  per ISO                    raw ADU, includes the black level
  dark  per ISO and exposure       raw ADU, includes bias (subtract it whole)
  flat  per ISO                    bias-subtracted, normalised per Bayer colour, the
                                   two greens together (1.0 = brightest part of
                                   the field), plus a
                                   mask of the usable image circle
Each master is a sigma-clipped mean, computed in two streaming passes so
memory stays bounded however many frames there are. Calibrated light frames
are never written to disk: later stages call Calibrator.apply() on the fly.

Files (in <out>/calibration/):
  calibration.json      index of masters, frame counts, statistics
  *.npy                 master arrays (float32; masks are uint8)
  previews/*.png        stretched views of each master, for checking by eye
"""
from __future__ import annotations

import csv
import json
import math
import os
from concurrent.futures import as_completed
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from astrocore.calibrate import combine as _astrocore_combine
from astrocore.calibrate import flat_normaliser as _astrocore_flat_normaliser
from astrocore.values import to_float as _to_float
from scipy import ndimage

from . import frames as _frames
from .workers import pool as worker_pool

CAL_DIR = "calibration"


# --------------------------------------------------------------------------- planning

@dataclass
class MasterJob:
    kind: str                       # bias | dark | flat
    iso: int
    exposure_s: float               # nan for bias/flat
    paths: list[str] = field(default_factory=list)
    available: int = 0              # frames of this group in the manifest

    @property
    def name(self) -> str:
        if self.kind == "dark":
            return f"dark_ISO{self.iso}_{exposure_slug(self.exposure_s)}"
        return f"{self.kind}_ISO{self.iso}"


def exposure_slug(t: float) -> str:
    if t < 0.25:
        return f"1-{round(1 / t)}s"
    return f"{t:g}s".replace(".", "p")


def read_manifest(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


_f = _to_float          # a number, or the default (nan) if it can't be read: astrocore.values


def plan_masters(rows: list[dict], max_frames: int) -> list[MasterJob]:
    groups: dict[tuple, MasterJob] = {}
    for r in rows:
        cls = r.get("cls", "")
        if cls not in ("bias", "dark", "flat"):
            continue
        iso = int(_f(r.get("iso"), 0))
        exp = _f(r.get("exposure_s"))
        if cls == "dark":
            key = (cls, iso, round(exp, 6))
        else:
            key, exp = (cls, iso), float("nan")
        job = groups.setdefault(key, MasterJob(cls, iso, exp))
        job.paths.append(r["path"])
    for job in groups.values():
        job.paths.sort()
        job.available = len(job.paths)
        if max_frames and len(job.paths) > max_frames:
            idx = np.linspace(0, len(job.paths) - 1, max_frames).round().astype(int)
            job.paths = [job.paths[i] for i in sorted(set(idx))]
    order = {"bias": 0, "dark": 1, "flat": 2}
    return sorted(groups.values(), key=lambda j: (order[j.kind], j.iso, _nan0(j.exposure_s)))


def _nan0(x: float) -> float:
    return 0.0 if math.isnan(x) else x


# --------------------------------------------------------------------------- combining

def flat_normaliser(meta: dict):
    """Divide each Bayer colour by its 95th percentile (robust to dark corners), the two greens by
    one shared scale: astrocore's (calibrate.flat_normaliser, as deepskyproc, cometproc and the
    video flats). Kept in the flat, a sensor's difference between its greens is divided out of the
    lights; a scale for each would erase it from the flat and leave it in them."""
    return _astrocore_flat_normaliser(meta)


def combine(paths: list[str], clip_sigma: float, subtract: np.ndarray | float | None = None,
            normalise: bool = False, progress=None) -> tuple[np.ndarray, dict]:
    """astrocore's sigma-clipped mean (calibrate.combine), through eclipseproc's frame reader (the
    tests put their stand-ins there), with the first frame's whole layout info."""
    return _astrocore_combine(paths, clip_sigma, subtract, normalise, progress,
                              read=lambda p: _frames.read_mosaic(p), full_meta=True)


# --------------------------------------------------------------------------- jobs

def _build_job(job: MasterJob, cal_dir: str, clip_sigma: float, bias_file: str | None,
               flat_min_level: float) -> dict:
    """Runs in a worker process. Writes the master and returns its index entry."""
    cal = Path(cal_dir)
    subtract = None
    notes = []
    if job.kind == "flat":
        if bias_file:
            subtract = np.load(cal / bias_file)
        else:
            _, meta = _frames.read_mosaic(Path(job.paths[0]))
            subtract = float(np.mean(meta["black"]))
            notes.append("no bias at this ISO; subtracted the camera black level instead")
    master, info = combine(job.paths, clip_sigma, subtract=subtract, normalise=(job.kind == "flat"))
    entry = {"kind": job.kind, "iso": job.iso,
             "exposure_s": None if math.isnan(job.exposure_s) else job.exposure_s,
             "file": f"{job.name}.npy", "frames_used": info["stats"]["frames"],
             "frames_available": job.available, "stats": info["stats"],
             "cfa": info["meta"]["cfa"], "black": info["meta"]["black"],
             "bias_file": bias_file, "notes": notes}
    np.save(cal / entry["file"], master)
    if job.kind == "flat":
        smooth = ndimage.uniform_filter(master, size=31)
        mask = smooth >= flat_min_level
        np.save(cal / f"{job.name}_mask.npy", mask.astype(np.uint8))
        entry["mask_file"] = f"{job.name}_mask.npy"
        entry["stats"]["usable_fraction"] = float(mask.mean())
    _save_preview(master, cal / "previews" / f"{job.name}.png", job.kind)
    return entry


def _save_preview(img: np.ndarray, path: Path, kind: str) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    small = _frames.block_mean(img, max(1, img.shape[1] // 800))
    if kind == "flat":
        y = np.clip(small, 0, 1.2) / 1.2
    else:
        lo, hi = np.percentile(small, [1, 99.5])
        y = np.clip((small - lo) / max(hi - lo, 1e-6), 0, 1)
    Image.fromarray((y * 255).astype(np.uint8)).save(path)


def run_calibrate(manifest: Path, out: Path, settings: dict, reporter=None) -> dict:
    from astrocore.events import Reporter

    rep = reporter or Reporter("eclipseproc")
    cs = settings["calibrate"]
    cal = out / CAL_DIR
    cal.mkdir(parents=True, exist_ok=True)
    rows = read_manifest(manifest)
    jobs = plan_masters(rows, cs["max_frames"])
    if not jobs:
        rep.warning("no bias, dark or flat frames in the manifest; lights will use the camera black level")
    workers = cs["workers"] or max(1, min(4, (os.cpu_count() or 2) - 1))
    entries: list[dict] = []

    def run_batch(batch: list[MasterJob], label: str):
        total = len(batch)
        if not total:
            return
        bias_by_iso = {e["iso"]: e["file"] for e in entries if e["kind"] == "bias"}
        done = 0
        with worker_pool(max_workers=workers) as pool:
            futs = {pool.submit(_build_job, j, str(cal), cs["clip_sigma"],
                                bias_by_iso.get(j.iso), cs["flat_min_level"]): (i, j) for i, j in enumerate(batch)}
            got: dict[int, object] = {}
            for fut in as_completed(futs):
                i, j = futs[fut]
                try:
                    got[i] = fut.result()
                except Exception as e:  # noqa: BLE001
                    got[i] = e
                done += 1
                rep.progress(done, total, f"{label}: {j.name}", every_s=0)
        for i, j in enumerate(batch):            # in the batch's order, not the workers'
            r = got.get(i)
            if isinstance(r, Exception):
                rep.warning(f"{j.name}: failed ({r})")
            elif r is not None:
                entries.append(r)

    rep.info(f"{len(jobs)} masters to build from "
             f"{sum(len(j.paths) for j in jobs)} frames (max {cs['max_frames']} per master)")
    run_batch([j for j in jobs if j.kind in ("bias", "dark")], "bias/dark")
    run_batch([j for j in jobs if j.kind == "flat"], "flat")

    # hot pixels: from the longest dark at each ISO, relative to that ISO's bias
    for e in entries:
        e.setdefault("hot_pixels", None)
    for iso in sorted({e["iso"] for e in entries if e["kind"] == "dark"}):
        darks = sorted((e for e in entries if e["kind"] == "dark" and e["iso"] == iso),
                       key=lambda e: e["exposure_s"])
        bias = next((e for e in entries if e["kind"] == "bias" and e["iso"] == iso), None)
        if darks and bias:
            d = np.load(cal / darks[-1]["file"]) - np.load(cal / bias["file"])
            med = float(np.median(d[::7, ::7]))
            mad = 1.4826 * float(np.median(np.abs(d[::7, ::7] - med))) or 1.0
            hot = d > med + 8 * mad
            np.save(cal / f"hot_ISO{iso}.npy", hot.astype(np.uint8))
            darks[-1]["hot_pixels"] = int(hot.sum())
            darks[-1]["hot_file"] = f"hot_ISO{iso}.npy"

    entries.sort(key=lambda e: ({"bias": 0, "dark": 1, "flat": 2}[e["kind"]], e["iso"], e["exposure_s"] or 0))
    index = {"version": 1, "masters": entries}
    with open(cal / "calibration.json", "w", encoding="utf-8") as fh:
        json.dump(index, fh, indent=2)

    # what each light group will get
    calib = Calibrator(cal, dark_tolerance=cs["dark_exposure_tolerance"], flat_iso_match=cs["flat_iso_match"])
    light_groups = sorted({(int(_f(r["iso"], 0)), _f(r["exposure_s"]), r["cls"]) for r in rows
                           if r.get("cls") in ("partial", "contact", "totality", "annular", "lunar")},
                          key=lambda k: (k[2], k[0], _nan0(k[1])))
    plan = []
    for iso, exp, cls in light_groups:
        p = calib.plan(iso, exp)
        plan.append({"class": cls, "iso": iso, "exposure_s": exp, **p})
        if p["dark"] != "matched dark":
            rep.info(f"{cls} ISO{iso} {exp:g}s: {p['dark']}" + (f", flat: {p['flat']}" if p["flat"] else ""))
    if not any(e["kind"] == "flat" for e in entries):
        rep.warning("no flats: vignetting and dust will not be corrected")
    check = flat_check(entries, rows, cal, plan, rep)

    summary = {"status": "ok", "masters": len(entries),
               "by_kind": {k: sum(e["kind"] == k for e in entries) for k in ("bias", "dark", "flat")},
               "plan": plan, "calibration_check": check, "outputs": {"calibration": str(cal / "calibration.json"),
                                         "previews": str(cal / "previews")}}
    with open(cal / "plan.json", "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    return summary


def _median_day(rows: list[dict]) -> str | None:
    days = sorted(str(r.get("timestamp") or "")[:10] for r in rows if r.get("timestamp"))
    return days[len(days) // 2] if days else None


def flat_check(entries: list[dict], rows: list[dict], cal: Path, plan: list[dict], rep) -> list[dict]:
    """The calibration check (astrocore.calcheck.flat_check) of each master flat a light group
    uses: its dust spots, and its date against the lights' (a flat from another day that carries
    dust is a warning: the dust may have moved since). Into plan.json's calibration_check."""
    from astrocore import calcheck
    lights = [r for r in rows if r.get("cls") in ("partial", "contact", "totality", "annular", "lunar")]
    lights_day = _median_day(lights)
    used = {p.get("flat_file") for p in plan if p.get("flat_file")}
    out = []
    for e in entries:
        if e["kind"] != "flat" or e["file"] not in used:
            continue
        flat_rows = [r for r in rows if r.get("cls") == "flat" and int(_f(r.get("iso"), 0)) == e["iso"]]
        try:
            img = np.load(cal / e["file"]).astype(np.float32)
            if e.get("mask_file") and (cal / e["mask_file"]).exists():
                img = np.where(np.load(cal / e["mask_file"]) > 0, img, np.nan)
            found = calcheck.flat_check(img, flat_name=f"ISO{e['iso']} flat", flat_date=_median_day(flat_rows),
                                        lights_date=lights_day, bayer_mosaic=img.ndim == 2)
        except Exception as ex:  # noqa: BLE001  (a check, never a reason to stop)
            found = [{"kind": "check_failed", "level": "info", "group": "", "message": f"flat check failed: {ex}"}]
        for f in found:
            f["flat_file"] = e["file"]
            if f["level"] == "warning":
                rep.warning(f["message"], items=f.get("items"))
            else:
                rep.info(f["message"])
        out += found
    return out


# --------------------------------------------------------------------------- applying

class Calibrator:
    """Loads masters on demand and calibrates raw mosaics for later stages."""

    def __init__(self, cal_dir: Path, dark_tolerance: float = 0.15, flat_iso_match: bool = False):
        self.dir = Path(cal_dir)
        idx_path = self.dir / "calibration.json"
        self.masters = json.loads(idx_path.read_text())["masters"] if idx_path.exists() else []
        self.tol = dark_tolerance
        self.flat_iso_match = flat_iso_match
        self._cache: dict[str, np.ndarray] = {}

    def _load(self, name: str) -> np.ndarray:
        if name not in self._cache:
            if len(self._cache) > 6:
                self._cache.pop(next(iter(self._cache)))
            self._cache[name] = np.load(self.dir / name)
        return self._cache[name]

    def _find(self, kind, iso=None):
        return [m for m in self.masters if m["kind"] == kind and (iso is None or m["iso"] == iso)]

    def plan(self, iso: int, exposure_s: float) -> dict:
        """Which masters a light with this ISO and exposure will use (no I/O)."""
        darks = self._find("dark", iso)
        bias = (self._find("bias", iso) or [None])[0]
        match = [d for d in darks if abs(d["exposure_s"] - exposure_s) <= self.tol * exposure_s]
        p = {"dark_file": None, "bias_file": None, "scale": None, "flat_file": None, "flat": None}
        if match:
            d = min(match, key=lambda d: abs(d["exposure_s"] - exposure_s))
            p.update(dark="matched dark", dark_file=d["file"])
        elif bias and darks:
            d = min(darks, key=lambda d: abs(math.log(d["exposure_s"] / exposure_s)))
            p.update(dark=f"bias + dark current scaled from {d['exposure_s']:g}s",
                     dark_file=d["file"], bias_file=bias["file"], scale=exposure_s / d["exposure_s"])
        elif bias:
            p.update(dark="bias only (no dark at this ISO)", bias_file=bias["file"])
        else:
            p.update(dark="camera black level only (no bias or dark at this ISO)")
        flats = self._find("flat", iso) if self.flat_iso_match else []
        flats = flats or self._find("flat")
        if flats:
            # one flat for everything unless asked otherwise: the most uniform
            # (largest usable area), so every exposure gets identical correction
            f = max(flats, key=lambda f: (f["stats"].get("usable_fraction", 0.0), f["frames_used"]))
            p.update(flat_file=f["file"], flat=f"ISO{f['iso']} flat", mask_file=f.get("mask_file"))
        return p

    def apply(self, mosaic: np.ndarray, iso: int, exposure_s: float, meta: dict | None = None,
              min_flat: float = 0.0):
        """Return (calibrated ADU above black as float32, usable-pixel mask or None, plan).

        min_flat: also treat pixels where the flat is below this level as unusable
        (the noisy fringe of the image circle)."""
        p = self.plan(iso, exposure_s)
        img = mosaic.astype(np.float32, copy=True)
        if p["dark_file"] and p["scale"] is None:
            img -= self._load(p["dark_file"])
        elif p["dark_file"]:
            bias = self._load(p["bias_file"])
            img -= bias + (self._load(p["dark_file"]) - bias) * np.float32(p["scale"])
        elif p["bias_file"]:
            img -= self._load(p["bias_file"])
        elif meta is not None:
            img -= float(np.mean(meta["black"]))
        mask = None
        if p["flat_file"]:
            flat = self._load(p["flat_file"])
            mask = self._load(p["mask_file"]).astype(bool) if p.get("mask_file") else flat > 0.05
            if min_flat > 0:
                mask = mask & (flat >= min_flat)
            np.divide(img, flat, out=img, where=mask)
            img[~mask] = 0.0
        return img, mask, p
