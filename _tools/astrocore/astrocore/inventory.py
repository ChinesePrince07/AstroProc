"""Stage 1: inventory, grading and calibration plan.

For one night of one target: measures every raw frame, sorts frames into
classes, grades the lights within their group (same optics, ISO and
exposure), picks calibration frames for each light group (from the same night
or the calibration library) and writes:

  manifest.csv            one row per raw frame (edit `cls` to override: light, reject, bias, dark, flat, skip)
  calibration_plan.csv    one row per light group: which bias/dark/flat sets it gets (editable)
  calibration_sets.json   every calibration set that was considered, with its files
  summary.json            machine-readable summary for a wrapper program (with calibration_check: the
                          chosen flats against the lights, astrocore.calcheck)
  contact_sheets/*.jpg    labelled thumbnails per class, for checking by eye

Classes: light, reject (a light graded out), bias, dark, flat, error.
"""
from __future__ import annotations

import csv
import math
import statistics
import sys
from collections import defaultdict
from concurrent.futures import as_completed
from dataclasses import fields
from pathlib import Path

import numpy as np

from . import calib_library as CL
from . import frames as _frames
from .events import clean, write_json
from .frames import JPEG_EXTS, Frame, process_file
from . import program as _program
from . import workers as _workers

CLASS_ORDER = ("light", "reject", "flat", "dark", "bias", "error", "skip")
PLAN_ROLES = ("bias", "dark", "flat", "flat_dark", "flat_bias")
PLAN_FIELDS = ["group", "frames", "camera", "iso", "exposure_s", "optics", "bias", "dark", "dark_scale",
               "flat", "flat_dark", "flat_bias", "flat_score", "flat_alternatives", "notes",
               "auto_bias", "auto_dark", "auto_flat", "auto_flat_dark", "auto_flat_bias"]


# --------------------------------------------------------------------------- classification

def folder_hint(path: str, base: Path) -> str:
    """Calibration class from folder names below the target folder, if any say so."""
    try:
        rel = Path(path).resolve().relative_to(Path(base).resolve())
    except ValueError:
        rel = Path(path)
    return CL.kind_from_text(" / ".join(rel.parts[:-1]))


def classify_single(fr: Frame, inv: dict) -> str:
    """Class from the frame's own measurements (no timing context).

    Stars (or bright structure such as a nebula core) make a light. A starless
    frame lit well above its noise with a short exposure is a flat; any other
    starless frame is a dark (or a bias if very short). Starless frames taken
    between lights are turned back into lights by temporal_pass (cloud)."""
    snr = fr.sky / fr.noise if fr.noise > 0 else 0.0
    structure = (fr.p99_9 - fr.sky) / fr.noise if fr.noise > 0 else 0.0
    exp = fr.exposure_s if math.isfinite(fr.exposure_s) else 1.0
    if fr.stars >= inv["min_stars"] or (fr.stars >= 3 and structure >= inv["light_min_structure"]):
        return "light"
    if snr >= inv["flat_min_snr"] and exp <= inv["flat_max_exposure"]:
        return "flat"
    return "bias" if exp <= inv["bias_max_exposure"] else "dark"


def temporal_pass(frames: list[Frame]) -> None:
    """A dark-looking frame taken between two lights with the same settings is a light under cloud."""
    lights = sorted((f for f in frames if f.auto_class == "light" and f.time), key=lambda f: f.time)
    by_set = defaultdict(list)
    for f in lights:
        by_set[(f.iso, CL.fmt_exposure(f.exposure_s))].append(f.time)
    for f in frames:
        if f.auto_class not in ("dark", "bias") or "folder name" in f.notes or not f.time:
            continue
        ts = by_set.get((f.iso, CL.fmt_exposure(f.exposure_s)), [])
        before = [t for t in ts if t < f.time and (f.time - t).total_seconds() < 600]
        after = [t for t in ts if t > f.time and (t - f.time).total_seconds() < 600]
        if before and after:
            f.auto_class = "light"
            f.add_note("no stars, but taken between lights with the same settings (cloud?)")


def reject_lit_darks(frames: list[Frame], max_lit: float) -> None:
    """A 'dark' that is brighter in the middle than in the corners caught light through the
    optics (a leaky cover, cloud, twilight). Subtracting it would remove real sky in a
    vignetted pattern (negative sky, colour casts, dark corners), so it is not used."""
    for f in frames:
        if f.auto_class != "dark" or not math.isfinite(f.lit) or f.lit <= max_lit:
            continue
        f.auto_class = "reject"
        f.add_note(f"dark frame caught light ({f.lit:.2f} ADU brighter in the middle than the corners: "
                   "cover leak, cloud or twilight?); not used as a dark")


def assign_light_groups(frames: list[Frame], tol: float) -> dict[str, list[Frame]]:
    """Group lights by optics, ISO and exposure (exposures within tol stack together)."""
    by_key = defaultdict(list)
    for f in frames:
        if f.auto_class in ("light", "reject") or f.cls in ("light", "reject"):
            by_key[(f.optics, f.iso)].append(f)
    groups: dict[str, list[Frame]] = {}
    for (optics, iso), fs in sorted(by_key.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        fs = sorted(fs, key=lambda f: (f.exposure_s if math.isfinite(f.exposure_s) else 0.0, f.path))
        clusters: list[list[Frame]] = []
        for f in fs:
            e = f.exposure_s if math.isfinite(f.exposure_s) else 0.0
            if clusters:
                e0 = clusters[-1][0].exposure_s if math.isfinite(clusters[-1][0].exposure_s) else 0.0
                if e <= e0 * (1 + tol) + 1e-9:
                    clusters[-1].append(f)
                    continue
            clusters.append([f])
        for c in clusters:
            exp = statistics.median(f.exposure_s for f in c if math.isfinite(f.exposure_s)) \
                if any(math.isfinite(f.exposure_s) for f in c) else float("nan")
            name = f"{optics}_ISO{iso}_{CL.exposure_slug(exp)}"
            for f in c:
                f.group = name
            groups[name] = c
    return groups


def grade_group(fs: list[Frame], inv: dict) -> dict:
    """Mark poor frames of one light group as 'reject' (relative to the group's own medians)."""
    good = [f for f in fs if f.auto_class == "light"]
    if not good:
        return {}

    def med(vals):
        v = [x for x in vals if x is not None and math.isfinite(x)]
        return statistics.median(v) if v else float("nan")

    m = {"fwhm_px": med(f.fwhm_px for f in good), "elong": med(f.elong for f in good),
         "stars": med(f.stars for f in good), "sky": med(f.sky for f in good)}
    relative = len(good) >= 3
    for f in good:
        why = []
        if f.stars < 6:
            why.append(f"too few stars to align ({f.stars})")
        elif relative and f.stars < inv["reject_star_ratio"] * m["stars"]:
            why.append(f"few stars ({f.stars} vs {m['stars']:.0f}: cloud/haze?)")
        if relative and math.isfinite(f.fwhm_px) and f.fwhm_px > inv["reject_fwhm_ratio"] * m["fwhm_px"]:
            why.append(f"soft (FWHM {f.fwhm_px:.1f} vs {m['fwhm_px']:.1f} px)")
        lim = max(inv["reject_elongation"], inv["reject_elongation_ratio"] * m["elong"]) \
            if math.isfinite(m["elong"]) else inv["reject_elongation"]
        if math.isfinite(f.elong) and f.elong > lim:
            why.append(f"elongated stars ({f.elong:.2f}: trailing/wind?)")
        if relative and m["sky"] > 0 and f.sky > inv["reject_background_ratio"] * m["sky"]:
            why.append(f"bright sky ({f.sky / m['sky']:.1f}x median)")
        f.quality = "; ".join(why) if why else "ok"
        if why:
            f.auto_class = "reject"
    # score: average rank of sharpness (small FWHM) and transparency (many stars), 1 = best
    if len(good) >= 2:
        def ranks(key, reverse):
            order = sorted(good, key=key, reverse=reverse)
            return {id(f): i / (len(order) - 1) for i, f in enumerate(order)}
        r1 = ranks(lambda f: f.fwhm_px if math.isfinite(f.fwhm_px) else 1e9, True)
        r2 = ranks(lambda f: f.stars, False)
        for f in good:
            f.score = round((r1[id(f)] + r2[id(f)]) / 2, 3)
    return m


def load_overrides(manifest: Path) -> dict[str, str]:
    """Classes the user changed by hand in a previous manifest.csv."""
    if not manifest.exists():
        return {}
    out = {}
    with open(manifest, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            cls, auto = row.get("cls", "").strip(), row.get("auto_class", "").strip()
            if cls and cls != auto:
                out[row["path"]] = cls
    return out


# --------------------------------------------------------------------------- flat check

def _plane_residual(b: np.ndarray, f: np.ndarray) -> float:
    """How well a flat explains the lights' background: robust scatter of (lights / flat)
    around a fitted plane (the plane absorbs light pollution), relative to its level."""
    v = np.isfinite(b) & np.isfinite(f) & (f > 0.3)
    if v.sum() < 50:
        return float("inf")
    r = np.where(v, b / np.where(v, f, 1.0), 0.0)
    h, w = r.shape
    yy, xx = np.mgrid[0:h, 0:w]
    a = np.column_stack([np.ones(h * w), (xx.ravel() - w / 2) / w, (yy.ravel() - h / 2) / h])
    rv = r.ravel()
    keep = v.ravel().copy()
    s = 0.0
    for _ in range(5):
        coef, *_ = np.linalg.lstsq(a[keep], rv[keep], rcond=None)
        res = rv - a @ coef
        s = 1.4826 * float(np.median(np.abs(res[keep] - np.median(res[keep]))))
        if s <= 0:
            break
        keep = v.ravel() & (res < 2.0 * s) & (res > -4.0 * s)        # bright nebula is excluded
        if keep.sum() < 50:
            break
    level = float(np.median(rv[keep])) if keep.any() else 0.0
    return s / level if level > 0 else float("inf")


def _lowres(files: list[str], n: int, shape: tuple[int, int]) -> np.ndarray | None:
    """Median of up to n frames, black-subtracted, reduced like the inventory thumbnails (raw ADU)."""
    imgs = []
    idx = np.linspace(0, len(files) - 1, min(n, len(files))).round().astype(int)
    for i in sorted(set(idx)):
        try:
            m, meta = _frames.read_mosaic(Path(files[i]))
        except Exception:  # noqa: BLE001
            continue
        black = float(np.mean(meta["black"]))
        lum = (_frames.superpixel(m, meta["cfa"]) - black).mean(axis=2)
        f = max(1, int(round(lum.shape[1] / _frames.THUMB_WIDTH)))
        small = _frames.block_mean(lum, f)[:shape[0], :shape[1]]
        if small.shape == shape:
            imgs.append(small)
    return np.median(np.stack(imgs), axis=0) if imgs else None


def flat_check(light_smalls: list[np.ndarray], cands: list[tuple[CL.CalSet, CL.CalSet | None]],
               n_frames: int, cache: dict) -> dict[str, float]:
    """Score each candidate flat (lower = explains the lights' vignetting better); also 'none'.

    cands: (flat set, the set that calibrates it: dark flat or bias, or None)."""
    if not light_smalls:
        return {}
    b = np.median(np.stack([s.mean(axis=2) for s in light_smalls]), axis=0)
    scores = {"none": _plane_residual(b, np.ones_like(b))}
    for flat, under in cands:
        key = (flat.id, under.id if under else "")
        if key not in cache:
            f = _lowres(flat.files, n_frames, b.shape)
            if f is not None and under is not None:
                if under.id not in cache:
                    cache[under.id] = _lowres(under.files, n_frames, b.shape)
                if cache[under.id] is not None:
                    f = f - cache[under.id]
            p = float(np.percentile(f, 95)) if f is not None else 0.0
            cache[key] = f / p if p > 0 else None
        f = cache[key]
        if f is not None and f.shape == b.shape:
            scores[flat.id] = _plane_residual(b, f)
    return scores


# --------------------------------------------------------------------------- calibration plan

def plan_group(name: str, fs: list[Frame], sets: list[CL.CalSet], night: str, settings: dict,
               smalls: dict[str, np.ndarray], flat_cache: dict) -> dict:
    inv, cs = settings["inventory"], settings["calibrate"]
    lights = [f for f in fs if f.cls == "light"] or fs
    f0 = lights[0]
    camera, iso, optics = f0.camera, f0.iso, f0.optics
    exp = statistics.median(f.exposure_s for f in lights if math.isfinite(f.exposure_s)) \
        if any(math.isfinite(f.exposure_s) for f in lights) else float("nan")
    tol = cs["dark_exposure_tolerance"]
    notes = []
    row = {"group": name, "frames": sum(f.cls == "light" for f in fs), "camera": camera, "iso": iso,
           "exposure_s": exp, "optics": optics, "dark_scale": "", "flat_score": "", "flat_alternatives": ""}

    bias = CL.candidates(sets, "bias", camera, iso, exp, night)
    row["bias"] = bias[0].id if bias else "none"
    dark = CL.candidates(sets, "dark", camera, iso, exp, night, tol=tol)
    few = cs["min_dark_frames"]
    near = CL.nearest_dark_for_scaling(sets, camera, iso, exp, night, few) if cs["scale_darks"] and bias else None
    if dark and len(dark[0].files) < few and near is not None and len(near.files) >= few \
            and near.id != dark[0].id:
        # a master from one or two frames carries their noise into every light, where stacking
        # can't average it away: a well-averaged dark scaled to the exposure is better
        notes.append(f"{dark[0].id} has only {len(dark[0].files)} frame(s): using {near.id} scaled instead")
        dark = []
    if dark:
        row["dark"] = dark[0].id
    else:
        if near is not None:
            row["dark"] = near.id
            row["dark_scale"] = f"{exp / near.exposure_s:.4g}"
            notes.append(f"no {CL.fmt_exposure(exp)} dark at ISO{iso}: dark current scaled from {CL.fmt_exposure(near.exposure_s)}")
        else:
            row["dark"] = "none"
            notes.append(f"no dark at ISO{iso}" + (" (bias only)" if bias else " and no bias (camera black level only)"))

    flats = CL.candidates(sets, "flat", camera, iso, exp, night, optics=optics)
    if flats:

        def under(fl: CL.CalSet) -> tuple[CL.CalSet | None, CL.CalSet | None]:
            fd = CL.candidates(sets, "flat_dark", camera, fl.iso, fl.exposure_s, fl.date or night, tol=tol)
            fb = CL.candidates(sets, "bias", camera, fl.iso, fl.exposure_s, fl.date or night)
            return (fd[0] if fd else None), (fb[0] if fb else None)

        chosen = flats[0]
        if inv["flat_check"]:
            ls = sorted((f for f in lights if f.path in smalls),
                        key=lambda f: -(f.score if math.isfinite(f.score) else 0))[:8]
            pairs = [(fl, under(fl)[0] or under(fl)[1]) for fl in flats[:6]]
            scores = flat_check([smalls[f.path] for f in ls], pairs, inv["flat_check_frames"], flat_cache)
            ranked = sorted((s for s in flats[:6] if s.id in scores), key=lambda s: scores[s.id])
            if ranked:
                best = scores[ranked[0].id]
                # among flats that fit about as well as the best, take the one closest in time
                close = [s for s in ranked if scores[s.id] <= best * 1.15]
                chosen = min(close, key=lambda s: (s.source != "session", CL._days(s.date, night)))
                row["flat_score"] = f"{scores[chosen.id]:.4f}"
                alts = [f"{s.id} ({scores[s.id]:.4f})" for s in ranked if s is not chosen]
                alts.append(f"no flat ({scores['none']:.4f})")
                row["flat_alternatives"] = "; ".join(alts)
                if scores.get("none", float("inf")) <= scores[chosen.id]:
                    notes.append(f"CHECK flat: the lights' background fits no flat at all as well as {chosen.id} "
                                 f"({scores['none']:.4f} vs {scores[chosen.id]:.4f})")
        row["flat"] = chosen.id
        fd, fb = under(chosen)
        row["flat_dark"] = fd.id if fd else "none"
        row["flat_bias"] = fb.id if fb else "none"
        if not fd and not fb:
            notes.append("flat has no dark flat or bias: camera black level subtracted")
    else:
        row.update(flat="none", flat_dark="none", flat_bias="none")
        notes.append(f"no flats for optics '{optics}': vignetting and dust will not be corrected")
    row["notes"] = "; ".join(notes)
    for r in PLAN_ROLES:
        row[f"auto_{r}"] = row[r]
    return row


def _parse_alt(text: str) -> tuple[str, str]:
    """'<set id> (0.0123)' -> (set id, '0.0123')."""
    head, _, tail = text.rpartition(" (")
    return (head, tail.rstrip(")")) if head else (text, "")


def load_plan_overrides(path: Path) -> dict[str, dict]:
    """Calibration choices the user changed by hand in a previous calibration_plan.csv."""
    if not path.exists():
        return {}
    out: dict[str, dict] = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            for r in PLAN_ROLES:
                v, auto = (row.get(r) or "").strip(), (row.get(f"auto_{r}") or "").strip()
                if v and v != auto:
                    out.setdefault(row["group"], {})[r] = v
            if (row.get("dark_scale") or "").strip() and row.get("group") in out and "dark" in out[row["group"]]:
                out[row["group"]]["dark_scale"] = row["dark_scale"].strip()
    return out


# --------------------------------------------------------------------------- output

def write_manifest(frames: list[Frame], path: Path, frame_class=Frame) -> None:
    """manifest.csv: one row per frame, the columns frame_class's fields (eclipseproc has its own)."""
    names = [f.name for f in fields(frame_class)]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=names)
        w.writeheader()
        for fr in frames:
            row = {k: getattr(fr, k) for k in names}
            for k, v in row.items():
                if isinstance(v, float):
                    row[k] = "" if math.isnan(v) else f"{v:.6g}"
            w.writerow(row)


def write_plan(rows: list[dict], path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=PLAN_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{r[k]:.6g}" if isinstance(r.get(k), float) else r.get(k, "")) for k in PLAN_FIELDS})


def read_plan(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write_contact_sheets(frames: list[Frame], smalls: dict[str, np.ndarray], out_dir: Path,
                         per_page: int = 48, cols: int = 6) -> list[str]:
    from PIL import Image, ImageDraw, ImageFont

    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        font = ImageFont.load_default(size=13)
    except TypeError:
        font = ImageFont.load_default()
    written = []
    by_cls = defaultdict(list)
    for f in frames:
        if f.path in smalls:
            by_cls[f.cls].append(f)
    for cls, items in by_cls.items():
        items.sort(key=lambda f: (f.group, f.timestamp or "9999", f.path))
        thumbs = {f.path: _frames.make_thumb(smalls[f.path], "light" if cls in ("light", "reject") else "calib")
                  for f in items}
        tw = max(t.shape[1] for t in thumbs.values())
        th = max(t.shape[0] for t in thumbs.values())
        label_h, pad = 52, 6
        for page in range(0, len(items), per_page):
            chunk = items[page:page + per_page]
            rows = math.ceil(len(chunk) / cols)
            sheet = Image.new("RGB", (cols * (tw + pad) + pad, rows * (th + label_h + pad) + pad), (24, 24, 24))
            draw = ImageDraw.Draw(sheet)
            for i, f in enumerate(chunk):
                x = pad + (i % cols) * (tw + pad)
                y = pad + (i // cols) * (th + label_h + pad)
                sheet.paste(Image.fromarray(thumbs[f.path]).convert("RGB"), (x, y))
                clock = f.timestamp[11:19] if f.timestamp else "--:--:--"
                draw.text((x + 2, y + th + 2), Path(f.path).name, fill=(230, 230, 230), font=font)
                draw.text((x + 2, y + th + 18), f"{clock} {CL.fmt_exposure(f.exposure_s)} ISO{f.iso}",
                          fill=(170, 200, 255), font=font)
                if cls in ("light", "reject"):
                    line3 = f"FWHM {f.fwhm_px:.1f}px  {f.stars}*" if math.isfinite(f.fwhm_px) else f"{f.stars} stars"
                    colour = (150, 230, 150)
                    if cls == "reject":
                        line3 = (f.quality if f.quality and f.quality != "ok" else "set by hand")[:34]
                        colour = (255, 120, 110)
                    draw.text((x + 2, y + th + 34), line3, fill=colour, font=font)
            name = f"{cls}.jpg" if len(items) <= per_page else f"{cls}_p{page // per_page + 1}.jpg"
            sheet.save(out_dir / name, quality=88)
            written.append(str(out_dir / name))
    return written


# --------------------------------------------------------------------------- driver

# --------------------------------------------------------------------------- the steps of an inventory
# deepskyproc's run_inventory below, and cometproc's (with its own measurement, classes and grading),
# are made of these.

def pair_jpegs(session) -> list[tuple[Path, str]]:
    """The night's raw files, each with the JPEG of the same name beside it ("" when none)."""
    raws = [Path(p) for p in session.files]
    jpegs = {}
    for d in {p.parent for p in raws}:
        try:
            for q in d.iterdir():
                if q.suffix.lower() in JPEG_EXTS:
                    jpegs[(str(q.parent).lower(), q.stem.lower())] = q
        except OSError:
            pass
    return [(p, str(jpegs.get((str(p.parent).lower(), p.stem.lower()), ""))) for p in raws]


def measure_all(files: list[tuple[Path, str]], measure, args: tuple, workers: int, rep) -> list:
    """measure(path, jpeg, *args) for every file in worker processes; the results in the files'
    order (not the order the workers finish), so every run lists the frames alike."""
    results: list = [None] * len(files)
    with _workers.pool(max_workers=workers) as pool:
        futs = {pool.submit(measure, str(p), j, *args): i for i, (p, j) in enumerate(files)}
        for done, fut in enumerate(as_completed(futs), 1):
            results[futs[fut]] = fut.result()
            rep.progress(done, len(files), "measured")
    return results


def class_hint(fr: Frame, session, inv: dict) -> None:
    """The class a folder name ('bias', 'dark', 'flat' ...) or a FITS file's IMAGETYP gives a frame,
    over the measured one (a note says so)."""
    hint = folder_hint(fr.path, session.target) if inv["folder_hints"] else ""
    if not hint:
        t = _frames.declared_frame_type(fr.path)        # FITS: NINA/SharpCap/ASIAIR write IMAGETYP
        hint = t if t in ("bias", "dark", "flat", "darkflat") else ""
    if hint == "darkflat":
        hint = "dark"
    if hint and hint != fr.auto_class:
        fr.add_note(f"class from folder name (measured: {fr.auto_class})")
        fr.auto_class = hint


def hand_classes(frames: list[Frame], manifest_path: Path, groups: dict, tol: float) -> tuple[dict, dict]:
    """The classes set by hand in an earlier manifest.csv: (overrides, light groups again if any)."""
    overrides = load_overrides(manifest_path)
    for fr in frames:
        fr.cls = overrides.get(fr.path, fr.auto_class)
        if fr.path in overrides:
            fr.add_note(f"class set by hand (auto: {fr.auto_class})")
    if overrides:
        groups = assign_light_groups(frames, tol)
    return overrides, groups


def plan_calibration(groups: dict, sets: list, night: str, settings: dict, smalls: dict, out: Path, rep,
                     min_frames: int | None = None, hand_flat_alternatives: bool = True) -> list[dict]:
    """Each light group's calibration plan row, with the hand edits of an earlier
    calibration_plan.csv. hand_flat_alternatives: a flat picked by hand shows its own fit (and the
    automatic pick joins the alternatives). min_frames: a group with fewer lights says it isn't
    stacked."""
    plan_over = load_plan_overrides(out / "calibration_plan.csv")
    flat_cache: dict = {}
    plan = []
    for name, fs in sorted(groups.items()):
        n_light = sum(f.cls == "light" for f in fs)
        if n_light == 0:
            continue
        rep.progress(len(plan), len(groups), f"planning calibration for {name}", every_s=0)
        row = plan_group(name, fs, sets, night, settings, smalls, flat_cache)
        for role, val in plan_over.get(name, {}).items():
            if hand_flat_alternatives and role == "flat" and val != row["flat"]:
                # show the hand-picked flat's own fit, if it was scored
                scored = dict(_parse_alt(a) for a in row["flat_alternatives"].split("; ") if a)
                row["flat_alternatives"] = "; ".join(x for x in [f"{row['flat']} ({row['flat_score']})"
                                                                  if row["flat_score"] else ""] +
                                                     [a for a in row["flat_alternatives"].split("; ")
                                                      if a and _parse_alt(a)[0] != val] if x)
                row["flat_score"] = scored.get(val, "")
            row[role] = val
            if role in PLAN_ROLES:
                row["notes"] = (row["notes"] + "; " if row["notes"] else "") + f"{role} set by hand"
        if min_frames is not None and n_light < min_frames:
            row["notes"] = (row["notes"] + "; " if row["notes"] else "") + \
                f"only {n_light} frames: not stacked (stack.min_frames = {min_frames})"
        plan.append(row)
    return plan


def plan_warnings(plan: list[dict], sets: list, night: str) -> tuple[list[dict], list[str]]:
    """(the calibration check's findings, warnings): sets named in the plan that don't exist, the
    plan's own CHECK / no flats / no dark notes, and the calibration check's."""
    warnings = []
    known = {s.id for s in sets}
    for row in plan:
        for r in PLAN_ROLES:
            if row[r] not in known and row[r] != "none":
                warnings.append(f"{row['group']}: {r} set '{row[r]}' not found (typo in calibration_plan.csv?)")
        if "CHECK" in row["notes"] or "no flats" in row["notes"] or "no dark" in row["notes"]:
            warnings.append(f"{row['group']}: {row['notes']}")
    check, more = calibration_check(plan, sets, night)
    return check, warnings + more


def write_records(frames: list[Frame], plan: list[dict], sets: list, library_sets: list, smalls: dict,
                  out: Path, manifest_path: Path, inv: dict) -> list[str]:
    """manifest.csv, calibration_plan.csv, calibration_sets.json and (if asked) the contact sheets."""
    write_manifest(frames, manifest_path)
    write_plan(plan, out / "calibration_plan.csv")
    used = {row[r] for row in plan for r in PLAN_ROLES}
    write_json(out / "calibration_sets.json", {"sets": [s.as_dict() for s in sets if s.id in used or s.source == "session"],
                                                "library_sets": len(library_sets)})
    return write_contact_sheets(frames, smalls, out / "contact_sheets") if inv["contact_sheets"] else []


def counts_and_span(frames: list[Frame]) -> dict:
    """The summary's cameras, optics, counts by class and time span."""
    return {"cameras": sorted({f.camera for f in frames if f.camera}),
            "optics": sorted({f.optics for f in frames if f.cls in ("light", "reject")}),
            "counts": {c: n for c in CLASS_ORDER if (n := sum(f.cls == c for f in frames))}}


def time_span(frames: list[Frame]) -> dict:
    return {"first": min((f.timestamp for f in frames if f.timestamp), default=None),
            "last": max((f.timestamp for f in frames if f.timestamp), default=None),
            "clock": "camera clock, not corrected"}


def plan_summary(plan: list[dict]) -> list[dict]:
    return [{k: r[k] for k in ("group", "frames", "bias", "dark", "dark_scale", "flat", "flat_dark", "flat_bias",
                               "flat_score", "notes")} for r in plan]


def run_inventory(session, out: Path, settings: dict, library_sets: list[CL.CalSet], reporter=None) -> dict:
    from .events import Reporter
    rep = reporter or Reporter(_program())
    gen, inv = settings["general"], settings["inventory"]
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "manifest.csv"

    files = pair_jpegs(session)
    rep.info(f"{len(files)} raw files ({sum(1 for _, j in files if j)} with JPEG pairs)")
    if not files:
        return {"status": "no_raw_files", "source": str(session.target)}

    from .resources import workers_for
    workers = gen["workers"] or workers_for(0.4, 16)
    sat = settings["stack"]["saturation_level"]
    frames: list[Frame] = []
    smalls: dict[str, np.ndarray] = {}
    for d, small in measure_all(files, process_file, (inv["star_sigma"], sat, gen["night_split_hour"],
                                                      gen["telescope_label"]), workers, rep):
        fr = Frame(**d)
        frames.append(fr)
        if small is not None:
            smalls[fr.path] = small.astype(np.float32)

    for fr in frames:
        if fr.auto_class == "error":
            continue
        fr.auto_class = classify_single(fr, inv)
        class_hint(fr, session, inv)
    frames.sort(key=lambda f: (f.timestamp or "9999", f.path))
    temporal_pass(frames)
    reject_lit_darks(frames, inv["dark_max_lit_adu"])

    groups = assign_light_groups(frames, inv["exposure_tolerance"])
    medians = {name: grade_group(fs, inv) for name, fs in groups.items()}
    overrides, groups = hand_classes(frames, manifest_path, groups, inv["exposure_tolerance"])

    # calibration: this night's own frames first, then the library
    sets = CL.session_sets(frames, session.night) + list(library_sets)
    min_frames = settings["stack"]["min_frames"]
    plan = plan_calibration(groups, sets, session.night, settings, smalls, out, rep, min_frames=min_frames)
    check, warnings = plan_warnings(plan, sets, session.night)
    if any(f.cls == "error" for f in frames):
        warnings.append(f"{sum(f.cls == 'error' for f in frames)} file(s) could not be read")
    if not any(f.cls == "light" for f in frames):
        warnings.append("no light frames found; check the contact sheets and set classes by hand")

    sheets = write_records(frames, plan, sets, library_sets, smalls, out, manifest_path, inv)

    light_groups = []
    for name, fs in sorted(groups.items()):
        lights = [f for f in fs if f.cls == "light"]
        light_groups.append({
            "group": name, "light": len(lights), "reject": sum(f.cls == "reject" for f in fs),
            "exposure_total_s": round(sum(f.exposure_s for f in lights if math.isfinite(f.exposure_s)), 1),
            "fwhm_px": _r(medians.get(name, {}).get("fwhm_px")), "elongation": _r(medians.get(name, {}).get("elong")),
            "stars": _r(medians.get(name, {}).get("stars")),
            "stacked": len(lights) >= min_frames})
    summary = {
        "status": "ok",
        "source": str(session.target), "night": session.night,
        "raw_files": len(files), "jpeg_pairs": sum(1 for _, j in files if j),
        **counts_and_span(frames),
        "hand_overrides": len(overrides),
        "time_span": time_span(frames),
        "light_groups": light_groups,
        "calibration_plan": plan_summary(plan),
        "calibration_check": check,
        "warnings": warnings,
        "outputs": {"manifest": str(manifest_path), "summary": str(out / "summary.json"),
                    "calibration_plan": str(out / "calibration_plan.csv"), "contact_sheets": sheets},
    }
    write_json(out / "summary.json", summary)
    return clean(summary)


def calibration_check(plan: list[dict], sets: list, night: str) -> tuple[list[dict], list[str]]:
    """The calibration check of each group's flat (astrocore.calcheck.plan_check): (findings,
    warnings not already among the plan's own notes). Shared by deepskyproc's and cometproc's inventory."""
    from . import calcheck
    by_id = {s.id: s for s in sets}
    found = [f for row in plan for f in calcheck.plan_check(row, by_id, night)]
    # 'no flat' and 'fits no better than no flat' are in the plan's notes, which are warned already
    return found, [m for m, _i in calcheck.warnings([f for f in found if f["kind"] == "flat_age"])]


def _r(x, nd=2):
    return None if x is None or not isinstance(x, (int, float)) or not math.isfinite(x) else round(float(x), nd)


def print_summary(s: dict, file=None) -> None:
    file = file or sys.stderr
    if s.get("status") != "ok":
        print(f"Nothing to do: {s.get('status')}", file=file)
        return
    p = lambda *a: print(*a, file=file)  # noqa: E731
    p("")
    p("Frames by class: " + ", ".join(f"{k} {v}" for k, v in s["counts"].items()))
    p("Light groups:")
    for g in s["light_groups"]:
        p(f"  {g['group']:28s} {g['light']:4d} used, {g['reject']:3d} rejected, "
          f"{g['exposure_total_s'] / 60:6.1f} min, FWHM {g['fwhm_px']} px, {g['stars']} stars"
          + ("" if g["stacked"] else "  (too few to stack)"))
    p("Calibration:")
    for r in s["calibration_plan"]:
        p(f"  {r['group']}:")
        p(f"      bias {r['bias']}")
        p(f"      dark {r['dark']}" + (f"  (scaled x{r['dark_scale']})" if r["dark_scale"] else ""))
        p(f"      flat {r['flat']}" + (f"  (fit {r['flat_score']})" if r["flat_score"] else ""))
        if r["flat"] != "none":
            p(f"           calibrated with {r['flat_dark'] if r['flat_dark'] != 'none' else r['flat_bias']}")
    infos = [f for f in s.get("calibration_check", []) if f.get("level") == "info"]
    if infos:
        p("Calibration check:")
        for f in infos:
            p(f"  {f['message']}")
    for w in s["warnings"]:
        p(f"WARNING: {w}")
    p(f"\nManifest: {s['outputs']['manifest']}")
    p(f"Calibration plan: {s['outputs']['calibration_plan']}")
    if s["outputs"]["contact_sheets"]:
        p(f"Contact sheets: {Path(s['outputs']['contact_sheets'][0]).parent}")
