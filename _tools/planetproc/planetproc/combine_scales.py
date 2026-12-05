"""Combined across image scales: a night's stacks of one planet taken at different image scales (no
Barlow, 2x, 3x) put on one grid and combined, each detail size weighted by its signal-to-noise ratio.

The one-scale combined results (combine.py) pool frames of captures at one image scale. A Barlow
changes the image scale, so those frames cannot be pooled; their stacks can. Each stack (a capture's,
or a one-scale combined result's in place of its captures) is resampled to the finest image scale
among them by the ratio of the planet's measured disc sizes, lined up on the finest stack (a small
rotation and shift), scaled to its brightness and combined spatial frequency by spatial frequency
(astrocore.scales): fine detail comes from the stacks that hold it, and the coarser stacks lower the
noise at the sizes they share. The noise images are combined the same way, so the finish works as on
any stack.

The planet turns between captures: a stack taken minutes before or after the finest one has its
details moved by ω R Δt at the disc's centre. That counts against it as a blur of half that size (its
fine detail weighs less), and stacks whose details moved more than combine.scales_max_rotation_blur
times the finest stack's blur are left out. The derotated result (derotate.py) uses them.

    <library>\\_processed\\Jupiter\\2026-01-10\\combined_0300-0312_scales_processed-<stamp>_v<version>\\

Written beside the captures' own and the one-scale combined results when stacks at two or more image
scales fit.
"""
from __future__ import annotations

import time
import traceback
from pathlib import Path

import numpy as np

from . import __version__, combine
from . import _lucky  # noqa: F401  (astrocore found, or a clear error)
from astrocore import scales as S
from astrocore.lucky import sources
from .config import planet_profile
from .events import TOOL

SUFFIX = "_scales"


def _mid(rec):
    t0, t1 = combine._start_end(rec)
    return None if t0 is None else 0.5 * (t0 + t1)


def units(results, combined) -> list[tuple[dict, dict]]:
    """The stacks that may be combined across image scales, as (record, result): every processed capture
    and one-scale combined result with a stack, except the captures a one-scale combined result already
    holds and overexposed ones."""
    out, inside = [], set()
    for crec, cres, _cout in combined or []:
        if cres.get("status") == "ok":
            inside.update(crec.get("members") or [])
            out.append((crec, cres))
    for rec, res in results:
        if res.get("status") == "ok" and rec["id"] not in inside:
            out.append((rec, res))
    keep = []
    for rec, res in out:
        lin = res.get("linear") or {}
        note = str((res.get("post") or {}).get("note") or "")
        if not lin.get("stack") or note.startswith("overexposed") or _mid(rec) is None:
            continue
        keep.append((rec, res))
    return keep


def candidates(units_, cfg) -> list[list[tuple[dict, dict]]]:
    """Groups (two or more) of stacks of one planet and night, each starting within combine.max_gap_min
    of the end of the one before (whatever the camera)."""
    cc = cfg["combine"]
    if not cc.get("enabled", True) or not cc.get("across_scales", True):
        return []
    gap = float(cc["max_gap_min"]) * 60.0
    by_key: dict = {}
    for rec, res in units_:
        by_key.setdefault((rec.get("planet"), str(Path(rec["output"]).parent)), []).append((rec, res))
    groups = []
    for us in by_key.values():
        us.sort(key=lambda u: combine._start_end(u[0])[0])
        cur = [us[0]]
        for u in us[1:]:
            if combine._start_end(u[0])[0] - max(combine._start_end(c[0])[1] for c in cur) <= gap:
                cur.append(u)
            else:
                groups.append(cur)
                cur = [u]
        groups.append(cur)
    return [g for g in groups if len(g) >= 2]


def _read(res):
    """(stack, noise or None) of a result, from its folder, in the stack's units (float32)."""
    out = Path(res["output"])
    lin = res.get("linear") or {}
    img = sources._imread(str(out / lin["stack"]))
    if img is None:
        raise OSError(f"cannot read {out / lin['stack']}")
    a = img.astype(np.float32) / (65535.0 if img.dtype == np.uint16 else 255.0)
    noise = None
    if lin.get("noise") and (out / lin["noise"]).is_file():
        n = sources._imread(str(out / lin["noise"]))
        if n is not None and n.shape[:2] == a.shape[:2]:
            noise = n.astype(np.float32)
    return a, noise


def _bg(a, d):
    """The stack with its background (median outside the disc) taken off."""
    m = S.disc_mask(a.shape, d, grow=1.3) < 0.5
    if not m.any():
        return a
    if a.ndim == 3:
        return a - np.median(a[m], axis=0)[None, None, :]
    return a - float(np.median(a[m]))


def measure(group) -> list[dict]:
    """Each stack of a group with what combining needs: its image and noise (background off), its disc,
    blur (stack px) and the relative noise. Stacks without a measurable disc are dropped."""
    out = []
    for rec, res in group:
        try:
            a, n = _read(res)
        except OSError:
            continue
        d = S.disc(a)
        if d is None or d["diameter"] < 12:
            continue
        a = _bg(a, d)
        lum = a.mean(axis=2) if a.ndim == 3 else a
        inner = S.disc_mask(a.shape, d, grow=0.8) > 0.5
        level = float(np.median(lum[inner])) if inner.any() else 0.0
        nl = None if n is None else (n.mean(axis=2) if n.ndim == 3 else n)
        rel = float(np.std(nl[inner])) / level if (nl is not None and level > 0) else None
        sigma = float((res.get("post") or {}).get("psf_sigma_px") or 0) or 1.5 * float(res["linear"].get("scale") or 1)
        out.append({"rec": rec, "res": res, "image": a, "noise": n, "disc": d, "sigma": sigma, "rel_noise": rel,
                    "channels": 1 if a.ndim == 2 else a.shape[2], "mid": _mid(rec)})
    return out


def choose(stacks, cfg) -> tuple[dict | None, list, list]:
    """(the target stack, the stacks combined with it, [(id, why left out)]). The target is the finest
    image scale's least noisy stack; the others must have the same channels and have turned by no more
    than combine.scales_max_rotation_blur times the target's blur since it."""
    if len(stacks) < 2:
        return None, [], []
    tol = float(cfg["combine"]["max_scale_difference"])
    dmax = max(s["disc"]["diameter"] for s in stacks)
    finest = [s for s in stacks if s["disc"]["diameter"] >= dmax / (1 + tol)]
    tgt = min(finest, key=lambda s: s["rel_noise"] if s["rel_noise"] is not None else 1e9)
    period = planet_profile(cfg, tgt["rec"]["planet"]).get("rotation_period_h")
    limit = float(cfg["combine"]["scales_max_rotation_blur"]) * tgt["sigma"]
    used, left = [tgt], []
    for s in stacks:
        if s is tgt:
            continue
        off = S.rotation_offset_px(s["mid"] - tgt["mid"], 0.5 * tgt["disc"]["diameter"], period)
        s["offset_px"] = off
        if s["channels"] != tgt["channels"]:
            left.append((s["rec"]["id"], "colour and mono stacks are not combined"))
        elif off > limit:
            left.append((s["rec"]["id"], f"the planet turned too far between it and the finest stack "
                                         f"({off:.1f} px at the disc's centre, more than {limit:.1f})"))
        else:
            used.append(s)
    tgt["offset_px"] = 0.0
    if len(used) < 2 or len({_scale_group(s, used, tol) for s in used}) < 2:
        return None, [], left
    used.sort(key=lambda s: s["mid"])
    return tgt, used, left


def _scale_group(s, used, tol):
    """An index of the image scale `s` is at (stacks within max_scale_difference share one)."""
    ds = sorted({u["disc"]["diameter"] for u in used})
    groups = []
    for d in ds:
        if groups and d <= groups[-1][0] * (1 + tol):
            groups[-1].append(d)
        else:
            groups.append([d])
    return next(i for i, g in enumerate(groups) if s["disc"]["diameter"] in g)


def on_target_grid(tgt, used, log=print):
    """Every stack resampled onto the target's grid, lined up and scaled to its brightness. Sets each
    stack's "warped", "warped_noise", "factor", "matrix", "gain" and "registered"."""
    shape = tgt["image"].shape
    td = tgt["disc"]
    soft = max(s["sigma"] * td["diameter"] / s["disc"]["diameter"] for s in used)
    window = S.disc_mask(shape, td, grow=1.0, soft=max(2.0, 0.5 * soft))
    for s in used:
        f = td["diameter"] / s["disc"]["diameter"]
        s["factor"] = f
        if s is tgt:
            M, ok = np.eye(2, 3), True
        else:
            M0 = S.scale_matrix((s["disc"]["cx"], s["disc"]["cy"]), (td["cx"], td["cy"]), f)
            w0 = S.warp(s["image"], M0, shape)
            R, ok = S.register(tgt["image"], w0, sigma=soft)
            M = S.compose(R, M0)
            if not ok:
                log(f"    {s['rec']['id']}: lined up by its disc only (the fine alignment did not converge)")
        s["matrix"], s["registered"] = M, ok
        s["warped"] = tgt["image"] if s is tgt else S.warp(s["image"], M, shape)
        s["warped_noise"] = None if s["noise"] is None else (s["noise"] if s is tgt else S.warp(s["noise"], M, shape))
    inner = S.disc_mask(shape, td, grow=0.85) > 0.5
    for s in used:
        g = np.ones(1, np.float32) if s is tgt else S.match_gain(s["warped"], tgt["image"], inner, sigma=soft)
        s["gain"] = g
        if s is not tgt:
            gg = g if s["warped"].ndim == 3 else float(g[0])
            s["warped"] = s["warped"] * gg
            if s["warped_noise"] is not None:
                s["warped_noise"] = s["warped_noise"] * gg
    return window


def weights(tgt, used, window):
    """Per-frequency weights of the stacks (astrocore.scales.frequency_weights) and their summary."""
    shape = tgt["image"].shape
    members = []
    for s in used:
        f, sig = S.radial_power(s["warped"], window)
        if s["warped_noise"] is not None:
            _, nz = S.radial_power(s["warped_noise"], window)
        else:
            # no noise image (an older result): white noise of its measured level on its own pixels
            # (variance per own pixel, spread over factor^2 target pixels, up to its resolution limit)
            lum = s["warped"].mean(axis=2) if s["warped"].ndim == 3 else s["warped"]
            v = ((s["rel_noise"] or 0.01) * float(np.median(lum[window > 0.5]))) ** 2
            nz = v * float((window ** 2).sum()) * np.ones_like(f) * S.band_limit(f, 0.5 / s["factor"]) ** 2
        members.append({"f": f, "signal": sig, "noise": nz, "nyquist": 0.5 / s["factor"],
                        "offset_px": s.get("offset_px", 0.0)})
    return S.frequency_weights(shape[:2], members)


def run(group_stacks, cfg, out, prog, write_outputs, prev=None):
    """Combine the chosen stacks (choose()) into `out`. Returns (record, result)."""
    t0 = time.time()
    tgt, used = group_stacks
    rec = record(used)
    planet = rec["planet"]
    result = {k: rec.get(k) for k in ("id", "planet", "kind", "camera", "date", "start_utc", "duration_s",
                                      "files", "members")}
    result.update(tool=TOOL, version=__version__, output=str(out), base=rec["output"],
                  previous=str(prev) if prev else None, warnings=[])
    gear = tgt["res"].get("gear")
    if gear is not None:
        result["gear"] = dict(gear, mismatches=list(gear.get("mismatches") or []))
    try:
        prog.log(f"[{planet}] {rec['id']}  ({len(used)} stacks at "
                 f"{len({round(s['disc']['diameter']) for s in used})} image scales, on the grid of "
                 f"{tgt['rec']['id']})")
        window = on_target_grid(tgt, used, prog.log)
        ws, summary = weights(tgt, used, window)
        image = S.combine([s["warped"] for s in used], ws)
        noises = [s["warped_noise"] for s in used]
        noise = S.combine(noises, ws) if all(n is not None for n in noises) else None
        result["combined_scales"] = {
            "target": tgt["rec"]["id"], "target_time_utc": _iso(tgt["mid"]),
            "max_rotation_blur": cfg["combine"]["scales_max_rotation_blur"],
            "stacks": [{"id": s["rec"]["id"], "output": s["res"].get("output"),
                        "disc_px": round(s["disc"]["diameter"], 1), "factor": round(s["factor"], 4),
                        "rotation_deg": round(float(np.degrees(np.arctan2(s["matrix"][0][1], s["matrix"][0][0]))), 2),
                        "registered": bool(s["registered"]), "gain": [round(float(x), 4) for x in s["gain"]],
                        "rotation_offset_px": round(float(s.get("offset_px", 0.0)), 2),
                        "blur_sigma_px": round(s["sigma"], 2), "minutes_from_target": round((s["mid"] - tgt["mid"]) / 60, 2),
                        **sm} for s, sm in zip(used, summary, strict=True)]}
        for s, sm in zip(used, summary, strict=True):
            prog.log(f"    {s['rec']['id']}: x{s['factor']:.2f}, weight {sm['share_coarse']:.2f} at coarse detail"
                     + (f", {sm['share_fine']:.2f} at fine" if sm["share_fine"] is not None else ""))
        Path(out).mkdir(parents=True, exist_ok=True)
        lossy = any(bool((s["res"].get("linear") or {}).get("lossy")) for s in used)
        # the stacks are already the right way round (a mirrored setup was flipped back in each)
        g = None if gear is None else dict(gear, mirrored=False)
        scale = float(tgt["res"]["linear"].get("scale") or 1.0)
        write_outputs(result, Path(out), image, noise, scale, None, None, g, cfg, planet, lossy, prog)
        result["status"] = "ok"
        prog.log(f"    combined {len(used)} stacks in {time.time() - t0:.0f}s -> {out}")
    except Exception as e:  # noqa: BLE001 - a failed combination must not stop the run
        result.update(status="failed", reason=f"{type(e).__name__}: {e}", traceback=traceback.format_exc())
    result["elapsed_s"] = round(time.time() - t0, 1)
    return rec, result


def _iso(t):
    import datetime as dt
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record(used) -> dict:
    """A catalogue-like record of a result across image scales (for session.json and the events)."""
    recs = [s["rec"] for s in used]
    starts = [combine._start_end(r)[0] for r in recs]
    ends = [combine._start_end(r)[1] for r in recs]
    first = recs[int(np.argmin(starts))]
    name = f"combined_{combine._hhmm(min(starts))}-{combine._hhmm(max(starts))}{SUFFIX}"
    base = Path(first["output"]).parent / name
    rid = "/".join(Path(first["id"]).parent.parts + (name,))
    cams = sorted({str(r.get("camera")) for r in recs if r.get("camera")})
    return {"id": rid, "planet": first["planet"], "kind": "combined", "camera": ", ".join(cams) or None,
            "date": first.get("date"), "start_utc": first.get("start_utc"),
            "duration_s": round(max(ends) - min(starts), 1), "files": [f for r in recs for f in r.get("files") or []],
            "n_frames": sum(int(r.get("n_frames") or 0) for r in recs), "output": str(base),
            "members": [r["id"] for r in recs]}
